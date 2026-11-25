"""Train LIVE-1, a passive liveness classifier for #6 (D-038), on CelebA-Spoof face crops.

    uv run --group train python -m ekyc.checks.person.train_spoof --run r01 [--epochs 8]

Reads data/manifests/liveness-crops-v1.csv (`data/build_liveness_crops.py`): fits on the
`train` rows, picks the epoch, the temperature and the threshold on `valid`. The evaluation set
(golden person val, CelebA-Spoof TEST shards) is never read here: `eval/l1/liveness_val.py`
scores it once per run. EfficientNet-B0 from ImageNet weights (as FRG-1), two classes
(`CLASSES`), on the 224 x 224 crop of 2.7 times the SCRFD face box (the served crop's geometry).

Score = P(live) after temperature scaling (higher is safer). Threshold on valid: the score where
the larger of APCER (spoofs accepted) and BPCER (live refused) is smallest; the acceptance bar
is both at most 10% on the evaluation set.

Writes data/weights/LIVE-1/<run>/: model.safetensors, model.onnx (softmax of the scaled
logits, [spoof, live]), manifest.json, history.jsonl. Never overwrites a run.
"""

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import random
import sys
import time
from pathlib import Path

os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

import numpy as np
import torch
import torchvision  # type: ignore[import-untyped]
from PIL import Image
from safetensors.torch import save_file
from torch import nn
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from torchvision.transforms import v2 as T  # type: ignore[import-untyped]

from ekyc.checks.document.train import fit_temperature, logits_of, roc_auc
from ekyc.weights import weights_dir

SEED = 20261125
MODEL_ID = "LIVE-1"
DATA = Path(__file__).resolve().parents[4] / "data"
MANIFEST = DATA / "manifests" / "liveness-crops-v1.csv"
CLASSES = ("spoof", "live")
SIZE = 224
MEAN, STD = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]


def load_rows(split: str, limit: int | None = None) -> list[dict[str, str]]:
    with MANIFEST.open(encoding="utf-8") as f:
        rows = [
            r for r in csv.DictReader(f) if r["split"] == split and r["face"] == "1"
        ]
    if limit and len(rows) > limit:
        rows = random.Random(SEED).sample(rows, limit)
    return rows


def transform(train: bool) -> T.Compose:
    norm = [T.ToImage(), T.ToDtype(torch.float32, scale=True), T.Normalize(MEAN, STD)]
    if not train:
        return T.Compose(norm)
    return T.Compose(
        [
            T.RandomResizedCrop(SIZE, scale=(0.75, 1.0), ratio=(0.9, 1.1)),
            T.RandomHorizontalFlip(),
            T.RandomRotation(10),
            T.ColorJitter(0.25, 0.25, 0.2, 0.02),
            T.RandomApply([T.GaussianBlur(5, (0.2, 1.0))], p=0.2),
            T.JPEG((60, 95)),
            *norm,
        ]
    )


class Crops(Dataset[tuple[torch.Tensor, int]]):
    def __init__(self, rows: list[dict[str, str]], train: bool) -> None:
        self.rows, self.tf = rows, transform(train)

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, i: int) -> tuple[torch.Tensor, int]:
        r = self.rows[i]
        img = Image.open(DATA / r["path"]).convert("RGB")
        live = 1 if r["label"] == "0" else 0  # manifest: 1 = spoof
        return self.tf(img), live


def build() -> nn.Module:
    m = torchvision.models.efficientnet_b0(
        weights=torchvision.models.EfficientNet_B0_Weights.IMAGENET1K_V1
    )
    m.classifier[1] = nn.Linear(m.classifier[1].in_features, len(CLASSES))
    for block in list(m.features)[:2]:  # generic edges and colour stay ImageNet's
        for p in block.parameters():
            p.requires_grad = False
    net: nn.Module = m
    return net


class Calibrated(nn.Module):
    def __init__(self, net: nn.Module, temperature: float) -> None:
        super().__init__()
        self.net, self.t = net, temperature

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return torch.softmax(self.net(x) / self.t, dim=1)


def balanced_point(live: np.ndarray, s: np.ndarray) -> dict[str, float]:
    """The threshold (accept live when score >= it) that minimises max(APCER, BPCER)."""
    cands = np.unique(s)
    spoof_s, live_s = np.sort(s[live == 0]), np.sort(s[live == 1])
    apcer = 1 - np.searchsorted(spoof_s, cands, side="left") / len(spoof_s)
    bpcer = np.searchsorted(live_s, cands, side="left") / len(live_s)
    i = int(np.argmin(np.maximum(apcer, bpcer)))
    return {
        "threshold": float(cands[i]),
        "apcer": float(apcer[i]),
        "bpcer": float(bpcer[i]),
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--run", required=True)
    p.add_argument("--epochs", type=int, default=8)
    p.add_argument("--per-epoch", type=int, default=30000)
    p.add_argument("--batch", type=int, default=64)
    p.add_argument("--lr", type=float, default=3e-4)
    p.add_argument("--valid-limit", type=int, default=12000)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--patience", type=int, default=3)
    a = p.parse_args()

    run_dir = weights_dir() / MODEL_ID / a.run
    run_dir.mkdir(parents=True, exist_ok=False)
    torch.manual_seed(SEED)
    random.seed(SEED)
    dev = torch.device(
        "cuda"
        if torch.cuda.is_available()
        else "mps"
        if torch.backends.mps.is_available()
        else "cpu"
    )
    # a T4 has no fast bfloat16: float16 with a loss scaler there
    amp_dtype = (
        torch.bfloat16
        if dev.type != "cuda" or torch.cuda.is_bf16_supported(including_emulation=False)
        else torch.float16
    )
    scaler = torch.amp.GradScaler(enabled=amp_dtype == torch.float16)

    train_rows, valid_rows = load_rows("train"), load_rows("valid", a.valid_limit)
    live = np.array([r["label"] == "0" for r in train_rows])
    weights = np.where(live, 0.5 / live.sum(), 0.5 / (~live).sum())  # 1:1 live / spoof
    sampler = WeightedRandomSampler(weights.tolist(), a.per_epoch, replacement=True)
    tl = DataLoader(
        Crops(train_rows, True),
        a.batch,
        sampler=sampler,
        num_workers=a.workers,
        persistent_workers=a.workers > 0,
    )
    vl = DataLoader(Crops(valid_rows, False), 128, num_workers=a.workers)

    net = build().to(dev)
    opt = torch.optim.AdamW(
        [q for q in net.parameters() if q.requires_grad], lr=a.lr, weight_decay=1e-4
    )
    steps = a.epochs * math.ceil(a.per_epoch / a.batch)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt, a.lr, total_steps=steps, pct_start=0.1
    )
    loss_fn = nn.CrossEntropyLoss(label_smoothing=0.05)
    best, best_auc, bad = None, -1.0, 0
    history = run_dir / "history.jsonl"
    t0 = time.time()
    for epoch in range(1, a.epochs + 1):
        net.train()
        for block in list(net.get_submodule("features"))[:2]:
            block.eval()
        total, n = 0.0, 0
        for x, y in tl:
            x, y = x.to(dev), y.to(dev)
            with torch.autocast(dev.type, dtype=amp_dtype, enabled=dev.type != "cpu"):
                loss = loss_fn(net(x).float(), y)
            opt.zero_grad()
            scaler.scale(loss).backward()  # type: ignore[no-untyped-call]
            scaler.step(opt)
            scaler.update()
            sched.step()
            total, n = total + float(loss) * len(y), n + len(y)
        logits, ys = logits_of(net, vl, dev)
        s = torch.softmax(logits, 1)[:, 1].numpy()
        yv = ys.numpy()
        auc = roc_auc(1 - yv, 1 - s)  # spoof positive, riskier = lower P(live)
        point = balanced_point(yv, s)
        rec = {
            "epoch": epoch,
            "train_loss": total / n,
            "valid_auc": auc,
            **{f"valid_{k}": v for k, v in point.items()},
            "minutes": (time.time() - t0) / 60,
        }
        history.open("a").write(json.dumps(rec) + "\n")
        sys.stdout.write(json.dumps(rec) + "\n")
        sys.stdout.flush()
        if auc > best_auc:
            best_auc, bad = auc, 0
            best = {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}
            best_epoch = epoch
        else:
            bad += 1
            if bad >= a.patience:
                break

    assert best is not None
    net.load_state_dict(best)
    logits, ys = logits_of(net, vl, dev)
    temp = fit_temperature(logits, ys)
    s = torch.softmax(logits / temp, 1)[:, 1].numpy()
    point = balanced_point(ys.numpy(), s)
    net = net.cpu().eval()
    save_file(
        {k: v.contiguous() for k, v in net.state_dict().items()},
        str(run_dir / "model.safetensors"),
    )
    onnx = run_dir / "model.onnx"
    torch.onnx.export(
        Calibrated(net, temp),
        torch.zeros(1, 3, SIZE, SIZE),
        str(onnx),
        input_names=["input"],
        output_names=["probs"],
        dynamic_axes={"input": {0: "n"}, "probs": {0: "n"}},
        opset_version=17,
        dynamo=False,
    )
    manifest = {
        "model_id": MODEL_ID,
        "run": a.run,
        "seed": SEED,
        "classes": list(CLASSES),
        "input": {
            "size": SIZE,
            "crop_scale": 2.7,
            "mean": MEAN,
            "std": STD,
            "rgb": True,
        },
        "data": {
            "manifest": MANIFEST.name,
            "sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
            "train_rows": len(train_rows),
            "valid_rows": len(valid_rows),
        },
        "config": vars(a),
        "best_epoch": best_epoch,
        "temperature": temp,
        "valid": {"roc_auc": best_auc, "balanced_point": point},
        "versions": {
            "torch": torch.__version__,
            "torchvision": torchvision.__version__,
            "python": platform.python_version(),
        },
        "hardware": f"{platform.machine()} {dev.type}",
        "files": {
            f.name: hashlib.sha256(f.read_bytes()).hexdigest()
            for f in (onnx, run_dir / "model.safetensors")
        },
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    sys.stdout.write(json.dumps(manifest["valid"]) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
