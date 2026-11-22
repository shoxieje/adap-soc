"""Train FRG-1, the #4 forgery / recapture classifier (D-018, D-038).

    uv run --group train python -m ekyc.checks.document.train --run r01 [--linear-probe]
        [--epochs 12] [--limit-per-class N]

Reads only data/manifests/forgery-split-v2.csv: fits on `train`, picks the epoch, the
temperature and the operating points on `val`, and never reads `test` (that is L1's, once, for
the run that is served). EfficientNet-B0 from ImageNet weights, three classes (`CLASSES`), on
the straightened card at full resolution (`forgery_features`, the same code serving uses).
Mixed precision (bf16) on the GPU, batch 8: the full-resolution input needs ~10 GB at batch
16 in fp32, too much for a laptop that shares RAM with the GPU.
Every image goes through a simulated phone capture at training time (perspective, blur, light,
noise, JPEG), so a flat template and a camera frame look alike apart from what the label is
about. `--linear-probe` freezes the backbone: the eval-plan baseline for #4.

Score = 1 - P(genuine) after temperature scaling (the check's score, higher is riskier).
Operating points on val (attacks positive): `threshold` at APCER 5% (95% of attacks reach at
least a reviewer, D-028); `hard_threshold` at BPCER 0.1% (RED is rare for genuine cards),
raised to `threshold` if the model cannot separate them that well.

Writes data/weights/FRG-1/<run>/: model.safetensors, model.onnx (softmax of the scaled
logits), manifest.json (enough to rerun it), history.jsonl (per epoch). Never overwrites a run.
"""

import argparse
import csv
import hashlib
import io
import json
import math
import os
import platform
import random
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

import numpy as np
import torch
import torchvision  # type: ignore[import-untyped]
from PIL import Image, ImageEnhance, ImageFilter
from safetensors.torch import save_file
from torch import nn
from torch.utils.data import DataLoader, Dataset

from ekyc.checks.document.forgery_features import (
    CLASSES,
    INPUT_SIZE,
    attack_score,
    model_input,
    straighten,
)
from ekyc.eval.metrics import false_alarm_rate_at_recall, recall_at_false_alarm_rate
from ekyc.weights import weights_dir

SEED = 20261121
MODEL_ID = "FRG-1"
DATA = Path(__file__).resolve().parents[4] / "data"
SPLIT = DATA / "manifests" / "forgery-split-v2.csv"
APCER_TARGET = 0.05
BPCER_HARD = 0.001


def _say(msg: object) -> None:
    sys.stdout.write(f"{msg}\n")
    sys.stdout.flush()


# ---- data ----------------------------------------------------------------------------------


def load_split(part: str, limit_per_class: int | None = None) -> list[dict[str, str]]:
    if part not in ("train", "val"):
        raise ValueError("training reads train and val only, never test")
    with SPLIT.open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["split"] == part]
    if limit_per_class:
        random.Random(SEED).shuffle(rows)
        kept: list[dict[str, str]] = []
        seen: Counter[str] = Counter()
        for r in rows:
            if seen[r["label"]] < limit_per_class:
                seen[r["label"]] += 1
                kept.append(r)
        rows = kept
    return rows


def _quad(raw: str) -> tuple[tuple[float, float], ...] | None:
    if not raw:
        return None
    return tuple((float(x), float(y)) for x, y in json.loads(raw))


def capture(img: Image.Image, quad: tuple[tuple[float, float], ...] | None,
            rng: random.Random) -> Image.Image:  # fmt: skip
    """A simulated phone capture of the card, then straightened (training only)."""
    w, h = img.size
    if quad is None:
        quad = ((0.0, 0.0), (w - 1.0, 0.0), (w - 1.0, h - 1.0), (0.0, h - 1.0))
    j = 0.02 * min(w, h)  # corner noise: the detector at serving time is not exact
    quad = tuple((x + rng.uniform(-j, j), y + rng.uniform(-j, j)) for x, y in quad)
    card = straighten(img, quad)
    if rng.random() < 0.5:
        card = card.filter(ImageFilter.GaussianBlur(rng.uniform(0.2, 1.2)))
    card = ImageEnhance.Brightness(card).enhance(rng.uniform(0.75, 1.25))
    card = ImageEnhance.Contrast(card).enhance(rng.uniform(0.8, 1.2))
    card = ImageEnhance.Color(card).enhance(rng.uniform(0.8, 1.2))
    if rng.random() < 0.5:
        arr = np.asarray(card, dtype=np.float32)
        arr += np.random.default_rng(rng.randrange(1 << 30)).normal(
            0, rng.uniform(1, 6), arr.shape
        )
        card = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    buf = io.BytesIO()
    card.save(buf, "JPEG", quality=rng.randint(70, 96))
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGB")


class Cards(Dataset[tuple[torch.Tensor, int]]):
    def __init__(self, rows: list[dict[str, str]], augment: bool) -> None:
        self.rows, self.augment = rows, augment

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, int]:
        r = self.rows[index]
        img = Image.open(DATA / r["path"]).convert("RGB")
        quad = _quad(r["quad"])
        if self.augment:
            card = capture(
                img, quad, random.Random(f"{torch.initial_seed()}:{index}")
            )  # torch's per-worker seed: from the run's seed, new each epoch
        else:
            card = straighten(img, quad)
        return torch.from_numpy(model_input(card)), CLASSES.index(r["label"])


# ---- model ---------------------------------------------------------------------------------


def build(linear_probe: bool, freeze_blocks: int = 0) -> nn.Module:
    """EfficientNet-B0 from ImageNet. `freeze_blocks` keeps the first feature blocks fixed
    (generic edges and colour), which cuts the backward pass; a linear probe freezes them all."""
    m = torchvision.models.efficientnet_b0(  # untyped: Any
        weights=torchvision.models.EfficientNet_B0_Weights.IMAGENET1K_V1
    )
    head = m.classifier[1]
    m.classifier[1] = nn.Linear(head.in_features, len(CLASSES))
    frozen = list(m.features) if linear_probe else list(m.features)[:freeze_blocks]
    for block in frozen:
        for p in block.parameters():
            p.requires_grad = False
    net: nn.Module = m
    return net


def train_mode(net: nn.Module) -> None:
    """Training mode, except for frozen blocks: in eval mode their BatchNorm layers keep
    ImageNet's running statistics, so a frozen block is exactly the block that was loaded."""
    net.train()
    for block in net.get_submodule("features").children():
        if not any(p.requires_grad for p in block.parameters()):
            block.eval()


class Calibrated(nn.Module):
    """What is exported: class probabilities from temperature-scaled logits."""

    def __init__(self, net: nn.Module, temperature: float) -> None:
        super().__init__()
        self.net, self.t = net, temperature

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return torch.softmax(self.net(x) / self.t, dim=1)


@torch.no_grad()
def logits_of(
    net: nn.Module, loader: DataLoader[tuple[torch.Tensor, int]], dev: torch.device
) -> tuple[torch.Tensor, torch.Tensor]:
    net.eval()
    out, ys = [], []
    for x, y in loader:
        with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=dev.type != "cpu"):
            out.append(net(x.to(dev)).float().cpu())
        ys.append(y)
    return torch.cat(out), torch.cat(ys)


def roc_auc(y: np.ndarray, s: np.ndarray) -> float:
    """Attack (1) vs genuine (0); rank formula, ties averaged."""
    order = s.argsort()
    ranks = np.empty(len(s))
    ranks[order] = np.arange(1, len(s) + 1)
    for v in np.unique(s):  # average tied ranks
        tie = s == v
        if tie.sum() > 1:
            ranks[tie] = ranks[tie].mean()
    n1, n0 = int(y.sum()), int((1 - y).sum())
    return float((ranks[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def fit_temperature(logits: torch.Tensor, y: torch.Tensor) -> float:
    log_t = torch.zeros(1, requires_grad=True)
    opt = torch.optim.LBFGS([log_t], lr=0.1, max_iter=100)
    nll = nn.CrossEntropyLoss()

    def closure() -> torch.Tensor:
        opt.zero_grad()
        loss: torch.Tensor = nll(logits / log_t.exp(), y)
        loss.backward()  # type: ignore[no-untyped-call]
        return loss

    opt.step(closure)  # type: ignore[no-untyped-call]
    return float(log_t.exp())


def breakdown(
    rows: list[dict[str, str]], s: np.ndarray, threshold: float, hard: float
) -> dict[str, dict[str, dict[str, float | None]]]:
    """The operating points per source and per attack type: a good overall number can hide a
    source or an attack the model does not catch. `flagged` = score >= threshold (a reviewer
    sees it), `red` = score >= hard threshold."""
    by_source: dict[str, dict[str, float | None]] = {}
    for src in sorted({r["source"] for r in rows}):
        idx = np.array([r["source"] == src for r in rows])
        y = np.array([r["label"] != "genuine" for r in rows])[idx].astype(int)
        ss = s[idx]
        g, a = ss[y == 0], ss[y == 1]
        by_source[src] = {
            "genuine": int(len(g)),
            "attacks": int(len(a)),
            "roc_auc": roc_auc(y, ss) if len(g) and len(a) else None,
            "genuine_flagged": float((g >= threshold).mean()) if len(g) else None,
            "genuine_red": float((g >= hard).mean()) if len(g) else None,
            "attacks_flagged": float((a >= threshold).mean()) if len(a) else None,
            "attacks_red": float((a >= hard).mean()) if len(a) else None,
        }
    by_attack: dict[str, dict[str, float | None]] = {}
    for att in sorted({r["attack_type"] for r in rows if r["label"] != "genuine"}):
        a = s[
            np.array(
                [r["attack_type"] == att and r["label"] != "genuine" for r in rows]
            )
        ]
        by_attack[att] = {
            "n": int(len(a)),
            "flagged": float((a >= threshold).mean()),
            "red": float((a >= hard).mean()),
        }
    return {"by_source": by_source, "by_attack": by_attack}


def scores(logits: torch.Tensor, temperature: float) -> np.ndarray:
    probs = torch.softmax(logits / temperature, dim=1).numpy()
    return np.array([attack_score(p) for p in probs])


# ---- run -----------------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--run", required=True, help="r01, r02, ... (never overwritten)")
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--batch", type=int, default=8)  # 768x480: ~0.3 GB a card in bf16
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--patience", type=int, default=3)
    ap.add_argument("--linear-probe", action="store_true")
    ap.add_argument(
        "--freeze-blocks",
        type=int,
        default=3,
        help="first EfficientNet blocks kept fixed",
    )
    ap.add_argument(
        "--per-epoch", type=int, default=10000, help="random train images per epoch"
    )
    ap.add_argument("--limit-per-class", type=int, help="a quick smoke run")
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()

    out = weights_dir() / MODEL_ID / a.run
    if out.exists():
        raise SystemExit(f"{out} exists: runs are never overwritten")
    random.seed(SEED)
    np.random.seed(SEED)
    torch.manual_seed(SEED)
    dev = torch.device("mps" if torch.backends.mps.is_available() else "cpu")

    train_rows = load_split("train", a.limit_per_class)
    val_rows = load_split("val", a.limit_per_class)
    counts = Counter(r["label"] for r in train_rows)
    _say(f"train {len(train_rows)} {dict(counts)}  val {len(val_rows)}  device {dev}")
    g = torch.Generator().manual_seed(SEED)
    sampler = torch.utils.data.RandomSampler(
        train_rows, num_samples=min(a.per_epoch, len(train_rows)), generator=g
    )
    train = DataLoader(Cards(train_rows, augment=True), batch_size=a.batch, sampler=sampler,
                       num_workers=a.workers, persistent_workers=a.workers > 0, generator=g)  # fmt: skip
    val = DataLoader(Cards(val_rows, augment=False), batch_size=a.batch,
                     num_workers=a.workers, persistent_workers=a.workers > 0)  # fmt: skip

    net = build(a.linear_probe, a.freeze_blocks).to(dev)
    weight = torch.tensor(
        [len(train_rows) / (len(CLASSES) * max(counts[c], 1)) for c in CLASSES]
    )
    loss_fn = nn.CrossEntropyLoss(weight=weight.to(dev))
    params = [p for p in net.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=a.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=a.epochs)

    out.mkdir(parents=True)
    history = (out / "history.jsonl").open("w")
    y_val = np.array([0 if r["label"] == "genuine" else 1 for r in val_rows])
    best_auc, best_state, best_epoch, stale, t0 = -1.0, None, -1, 0, time.time()
    for epoch in range(a.epochs):
        train_mode(net)
        te, total, n = time.time(), 0.0, 0
        for x, y in train:
            opt.zero_grad()
            # bf16 activations: half the memory on the shared-RAM GPU; no loss scaling needed
            with torch.autocast(
                dev.type, dtype=torch.bfloat16, enabled=dev.type != "cpu"
            ):
                loss = loss_fn(net(x.to(dev)), y.to(dev))
            loss.backward()
            opt.step()
            total, n = total + float(loss.detach()) * len(y), n + len(y)
        sched.step()
        logits, _ = logits_of(net, val, dev)
        auc = roc_auc(y_val, scores(logits, 1.0))
        rec = {"epoch": epoch, "train_loss": total / n, "val_auc": auc,
               "epoch_s": round(time.time() - te, 1)}  # fmt: skip
        history.write(json.dumps(rec) + "\n")
        history.flush()
        _say(rec)
        if auc > best_auc:
            best_auc, best_epoch, stale = auc, epoch, 0
            best_state = {
                k: v.detach().cpu().clone() for k, v in net.state_dict().items()
            }
        else:
            stale += 1
            if stale >= a.patience:
                break
    history.close()
    assert best_state is not None
    net.load_state_dict(best_state)

    logits, y = logits_of(net, val, dev)
    temperature = fit_temperature(logits, y)
    s = scores(logits, temperature)
    amber = false_alarm_rate_at_recall(y_val, s, recall=1 - APCER_TARGET)
    red = recall_at_false_alarm_rate(y_val, s, false_alarm_rate=BPCER_HARD)
    hard = max(red.threshold, amber.threshold)
    if math.isinf(hard):
        hard = 1.0
    pred = logits.argmax(1).numpy()
    per_class = {c: float((pred[y.numpy() == i] == i).mean()) for i, c in enumerate(CLASSES)
                 if (y.numpy() == i).any()}  # fmt: skip

    save_file(
        {k: v.contiguous() for k, v in best_state.items()},
        str(out / "model.safetensors"),
    )
    cal = Calibrated(net.cpu().eval(), temperature)
    torch.onnx.export(cal, (torch.zeros(1, 3, INPUT_SIZE[1], INPUT_SIZE[0]),),
                      str(out / "model.onnx"), input_names=["card"], output_names=["probs"],
                      dynamic_axes={"card": {0: "n"}, "probs": {0: "n"}}, dynamo=False)  # fmt: skip
    git = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    # the SHA reruns the run only if the code was committed: say when it was not
    dirty = bool(
        subprocess.run(
            ["git", "status", "--porcelain", "--", "backend/ekyc"],
            capture_output=True, text=True, cwd=DATA.parent,
        ).stdout.strip()
    )  # fmt: skip
    manifest = {
        "model_id": MODEL_ID,
        "run": a.run,
        "git_sha": git,
        "git_dirty": dirty,
        "split": {"file": SPLIT.name, "sha256": _sha256(SPLIT)},
        "seed": SEED,
        "config": vars(a) | {"input_size": INPUT_SIZE, "classes": CLASSES},
        "train_counts": dict(counts),
        "val_counts": dict(Counter(r["label"] for r in val_rows)),
        "versions": {
            "torch": torch.__version__,
            "torchvision": torchvision.__version__,
            "python": platform.python_version(),
        },  # fmt: skip
        "hardware": f"{platform.machine()} {dev}",
        "deterministic": False,  # MPS kernels are not bit-for-bit reproducible
        "best_epoch": best_epoch,
        "temperature": temperature,
        "val": {
            "roc_auc": roc_auc(y_val, s),
            "per_class_accuracy": per_class,
            "threshold": amber.threshold,
            "bpcer_at_threshold": amber.false_alarm_rate,
            "apcer_at_threshold": 1 - amber.recall,
            "hard_threshold": hard,
            "apcer_at_hard": 1
            - recall_at_false_alarm_rate(y_val, s, BPCER_HARD).recall,
            "bpcer_at_hard": float(
                ((s >= hard) & (y_val == 0)).sum() / max((y_val == 0).sum(), 1)
            ),
        }
        | breakdown(val_rows, s, amber.threshold, hard),
        "files": {f: _sha256(out / f) for f in ("model.safetensors", "model.onnx")},
        "train_minutes": round((time.time() - t0) / 60, 1),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    _say(json.dumps(manifest["val"], indent=2))
    _say(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
