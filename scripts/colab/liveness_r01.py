"""LIVE-1 r01 on a Colab GPU, end to end and resumable: deps, code, weights, data, crops,
fine-tune, golden-val score, results zip. Each step is skipped when its output exists.

Run with the repo code unpacked at /content/lv. The repo needs Python 3.14, so the `sh` steps used
/content/venv/bin/python (a uv venv with torch, onnxruntime-gpu, opencv); r01 used 60 train shards
(TRAIN_SHARDS=60), 3 valid shards, 6 crop workers and 8 loader workers on an L4."""
import csv, glob, hashlib, os, shutil, subprocess, sys, time, zipfile
from pathlib import Path

T0 = time.time()
LV = Path("/content/lv")
RAW = LV / "data/raw"
W = LV / "data/weights"
RUN = "r01"
TRAIN_SHARDS = int(os.environ.get("TRAIN_SHARDS", "30"))  # of 93; crops are the slow step
VALID_SHARDS = int(os.environ.get("VALID_SHARDS", "3"))   # of 9; the trainer reads 12,000 rows
REPO = "Ar4ikov/celebA_spoof"
GOLD = ["test-00000-of-00065-614c441fff1726c6.parquet", "test-00016-of-00065-5784b7ffc3290ddb.parquet",
        "test-00032-of-00065-4aa5aed45782cf09.parquet", "test-00048-of-00065-71fe4c08f95a3bf3.parquet",
        "test-00064-of-00065-00ef56a019f34b55.parquet"]
ENV = dict(os.environ, PYTHONPATH=str(LV / "backend"), WEIGHTS_DIR=str(W))


def say(*a):
    print(f"[{(time.time() - T0) / 60:6.1f} min]", *a, flush=True)


def sh(cmd, cwd=None):
    say("$", cmd)
    subprocess.run(cmd, shell=True, check=True, cwd=cwd, env=ENV)


def patch(path, old, new):
    p = LV / path
    s = p.read_text()
    if new in s:
        return
    assert s.count(old) == 1, f"patch target not found once in {path}: {old[:60]}"
    p.write_text(s.replace(old, new))
    say("patched", path)


# 1. dependencies (Colab's own CUDA torch) and code
sh("pip -q install onnxruntime-gpu onnx safetensors pyarrow huggingface_hub")
if not (LV / "backend/ekyc").exists():
    tar = "/content/p163-liveness-code.tar.xz"
    assert os.path.exists(tar), "upload p163-liveness-code.tar.xz first"
    LV.mkdir(exist_ok=True)
    sh(f"tar -xJf {tar} -C {LV} 2>/dev/null || tar -xJf {tar} -C {LV}")

# The trainer picks cuda when present (float16 + GradScaler on a GPU without fast bfloat16).

# 2. weights (sha-checked by the repo's own downloader)
sh(f"/content/venv/bin/python {LV}/data/download/face_models.py")

# 3. data, straight from the HF mirror, resumable
import huggingface_hub as hh  # noqa: E402

files = sorted(f.split("/")[1] for f in hh.list_repo_files(REPO, repo_type="dataset") if f.startswith("data/"))
jobs = [(g, RAW / "golden/celeba-spoof") for g in GOLD]
jobs += [(f, RAW / "celeba-spoof/valid") for f in [f for f in files if f.startswith("valid")][:VALID_SHARDS]]
jobs += [(f, RAW / "celeba-spoof/train") for f in [f for f in files if f.startswith("train")][:TRAIN_SHARDS]]
for old in glob.glob("/content/p163/data/raw/**/*.parquet", recursive=True):  # last night's download
    name = Path(old).name
    for f, d in jobs:
        if f == name and not (d / f).exists():
            d.mkdir(parents=True, exist_ok=True)
            shutil.move(old, d / f)
for i, (f, d) in enumerate(jobs, 1):
    d.mkdir(parents=True, exist_ok=True)
    if (d / f).exists():
        continue
    for k in range(6):
        try:
            p = hh.hf_hub_download(REPO, f"data/{f}", repo_type="dataset", local_dir="/content/hfdl")
            break
        except Exception as e:  # noqa: BLE001
            say("retry", f, e)
            time.sleep(30 * (k + 1))
    shutil.move(p, d / f)
    say(f"downloaded {i}/{len(jobs)} {f}")

# golden val images must be the exact bytes of the golden manifest
want = {}
with open(LV / "data/manifests/golden-person-v1.csv", encoding="utf-8") as fh:
    for r in csv.DictReader(fh):
        if r["task"] == "liveness" and r["split"] == "val":
            want[r["ref"]] = r["sha256"]
import pyarrow.parquet as pq  # noqa: E402

bad = 0
for g in GOLD:
    col = pq.read_table(RAW / "golden/celeba-spoof" / g, columns=["Filepath"]).column("Filepath").to_pylist()
    for ref, sha in want.items():
        name, _, i = ref.partition("#")
        if name == g and hashlib.sha256(col[int(i)]["bytes"]).hexdigest() != sha:
            bad += 1
assert bad == 0, f"{bad} golden val images differ from the manifest"
say(f"golden val: {len(want)} images match the manifest")

# 4. crops through the check's own SCRFD. On the GPU here, then the CPU path is restored.
faces = LV / "backend/ekyc/checks/person/faces.py"
orig = faces.read_text()
if not (LV / "data/manifests/liveness-crops-v1.csv").exists():
    faces.write_text(orig.replace('providers=["CPUExecutionProvider"]',
                                  'providers=["CUDAExecutionProvider", "CPUExecutionProvider"]'))
    try:
        sh(f"/content/venv/bin/python {LV}/data/build_liveness_crops.py --workers 6", cwd=LV / "backend")
    finally:
        faces.write_text(orig)
assert 'providers=["CPUExecutionProvider"]' in faces.read_text()

# 5. fine-tune on the GPU; threshold and temperature on CelebA valid (inside the trainer)
if not (W / "LIVE-1" / RUN / "manifest.json").exists():
    shutil.rmtree(W / "LIVE-1" / RUN, ignore_errors=True)
    sh(f"/content/venv/bin/python -m ekyc.checks.person.train_spoof --run {RUN} --workers 8", cwd=LV / "backend")

# 6. golden val, CPU path as served; test stays sealed
if not (W / "LIVE-1" / RUN / "golden_val.json").exists():
    sh(f"/content/venv/bin/python {LV}/eval/l1/liveness_val.py --run {RUN}", cwd=LV / "backend")

# 7. results to one zip (weights + manifests + reports), for the Mac
out = Path(f"/content/live-1-{RUN}.zip")
with zipfile.ZipFile(out, "w") as z:
    for f in sorted((W / "LIVE-1" / RUN).iterdir()):
        z.write(f, f"LIVE-1/{RUN}/{f.name}")
    z.write(LV / "data/manifests/liveness-crops-v1.csv", "liveness-crops-v1.csv")
say("ALL DONE", out, out.stat().st_size)
