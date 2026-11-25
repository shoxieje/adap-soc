"""LIVE-1 r02 on a Colab GPU, after scripts/colab/liveness_r01.py has set up /content/lv.

All 93 CelebA-Spoof train shards; early stopping, temperature and the cut-off chosen on 4
CelebA-Spoof TEST shards that are not in the golden set (people disjoint from train, unlike the
mirror's 'valid', which reuses training people). The crop builder reads data/raw/celeba-spoof/
valid/, so the 4 test shards go there and the mirror's valid shards move aside.
"""

import glob
import os
import shutil
import subprocess
import time
from pathlib import Path

import huggingface_hub as hh

T0 = time.time()
LV = Path("/content/lv")
RAW = LV / "data/raw/celeba-spoof"
W = LV / "data/weights"
PY = "/content/venv/bin/python"  # the repo needs Python 3.14
ENV = dict(os.environ, PYTHONPATH=str(LV / "backend"), WEIGHTS_DIR=str(W))
REPO = "Ar4ikov/celebA_spoof"
GOLD = {"test-00000", "test-00016", "test-00032", "test-00048", "test-00064"}


def say(*a):
    print(f"[{(time.time() - T0) / 60:6.1f} min]", *a, flush=True)


def sh(c, cwd=None):
    say("$", c)
    subprocess.run(c, shell=True, check=True, cwd=cwd, env=ENV)


files = sorted(
    f.split("/")[1]
    for f in hh.list_repo_files(REPO, repo_type="dataset")
    if f.startswith("data/")
)
calib = [
    f
    for f in files
    if f.startswith(("test-00008", "test-00024", "test-00040", "test-00056"))
]
assert len(calib) == 4 and not any(f[:10] in GOLD for f in calib)
(RAW / "valid_hf").mkdir(exist_ok=True)
for f in glob.glob(str(RAW / "valid/valid-*.parquet")):
    shutil.move(f, RAW / "valid_hf")
jobs = [(f, RAW / "valid") for f in calib]
jobs += [(f, RAW / "train") for f in files if f.startswith("train")]
for f, d in jobs:
    d.mkdir(parents=True, exist_ok=True)
    if (d / f).exists():
        continue
    for k in range(6):
        try:
            p = hh.hf_hub_download(
                REPO, f"data/{f}", repo_type="dataset", local_dir="/content/hfdl"
            )
            break
        except Exception as e:  # noqa: BLE001
            say("retry", f, e)
            time.sleep(30 * (k + 1))
    shutil.move(p, d / f)
    say("downloaded", f)
G = LV / "data/generated/liveness-crops-v1"
for f in glob.glob(str(G / "_rows/valid_*.json")):
    os.remove(f)
shutil.rmtree(G / "valid", ignore_errors=True)
(LV / "data/manifests/liveness-crops-v1.csv").unlink(missing_ok=True)
# SCRFD on the GPU for the crops only; the served CPU path is restored before training and scoring
faces = LV / "backend/ekyc/checks/person/faces.py"
orig = faces.read_text()
faces.write_text(
    orig.replace(
        'providers=["CPUExecutionProvider"]',
        'providers=["CUDAExecutionProvider", "CPUExecutionProvider"]',
    )
)
try:
    sh(f"{PY} {LV}/data/build_liveness_crops.py --workers 6", cwd=LV / "backend")
finally:
    faces.write_text(orig)
assert 'providers=["CPUExecutionProvider"]' in faces.read_text()
shutil.rmtree(W / "LIVE-1/r02", ignore_errors=True)
sh(
    f"{PY} -m ekyc.checks.person.train_spoof --run r02 --workers 8 --valid-limit 20000",
    cwd=LV / "backend",
)
sh(f"{PY} {LV}/eval/l1/liveness_val.py --run r02", cwd=LV / "backend")
say("R02 DONE")
