"""Train DOC-1 on train; choose epoch, temperature and confidence on validation only.

uv run --group train python -m ekyc.checks.document.train_type --manifest PATH --out PATH
Test images are never opened. Artifacts are write-once, outside git (D-038).
"""

import argparse
import copy
import importlib.metadata
import json
import os
import platform
import random
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torchvision  # type: ignore[import-untyped]
from PIL import Image, ImageEnhance, ImageFilter
from safetensors.torch import save
from torch import nn
from torch.utils.data import DataLoader, Dataset

from ekyc.checks.document.type_dataset import load_development
from ekyc.checks.document.type_features import CLASSES, INPUT_SIZE, prepare_input
from ekyc.io import file_sha256, write_once


def save_checkpoint(model: nn.Module, path: Path) -> str:
    """Write an immutable CPU state; never pickle and never overwrite an earlier epoch."""
    state = {
        key: value.detach().cpu().contiguous()
        for key, value in model.state_dict().items()
    }
    write_once(path, save(state))
    return file_sha256(path)


class Documents(Dataset[tuple[torch.Tensor, int]]):
    def __init__(self, rows: list[dict[str, str]], root: Path, augment: bool) -> None:
        self.rows, self.root, self.augment = rows, root, augment

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, int]:
        row = self.rows[index]
        with Image.open(self.root / row["path"]) as opened:
            image = opened.convert("RGB")
        if self.augment:
            image = ImageEnhance.Brightness(image).enhance(random.uniform(0.65, 1.35))
            image = ImageEnhance.Color(image).enhance(random.uniform(0.0, 1.5))
            image = image.rotate(random.uniform(-4, 4), expand=False)
            image = image.filter(ImageFilter.GaussianBlur(random.uniform(0, 0.7)))
        return torch.from_numpy(prepare_input(image)), CLASSES.index(row["label"])


def run(
    manifest: Path, root: Path, out: Path, epochs: int, batch: int, dry_run: bool
) -> None:
    if out.exists():
        raise FileExistsError(out)
    if epochs < 1 or batch < 1:
        raise ValueError("epochs and batch must be positive")
    started = time.monotonic()
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    random.seed(20261203)
    np.random.seed(20261203)
    torch.manual_seed(20261203)
    torch.set_num_threads(4)
    cv2.setNumThreads(1)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True
    train, val = load_development(manifest, root)
    device = torch.device(
        "cuda"
        if torch.cuda.is_available()
        else "mps"
        if torch.backends.mps.is_available()
        else "cpu"
    )
    model = torchvision.models.efficientnet_b0(
        weights=None
        if dry_run
        else torchvision.models.EfficientNet_B0_Weights.IMAGENET1K_V1
    )
    model.classifier[1] = nn.Linear(model.classifier[1].in_features, len(CLASSES))
    for block in list(model.features)[:6]:
        for parameter in block.parameters():
            parameter.requires_grad_(False)
    model.to(device)
    workers = 2 if device.type == "cuda" else 0
    train_loader = DataLoader(
        Documents(train, root, True),
        batch_size=batch,
        shuffle=True,
        num_workers=workers,
        pin_memory=device.type == "cuda",
        persistent_workers=workers > 0,
    )
    val_loader = DataLoader(
        Documents(val, root, False),
        batch_size=batch,
        num_workers=workers,
        pin_memory=device.type == "cuda",
        persistent_workers=workers > 0,
    )
    if dry_run:
        model.eval()
        with torch.no_grad():
            x, _ = next(iter(val_loader))
            logits = model(x.to(device))
        report = {
            "dry_run": True,
            "device": str(device),
            "train": len(train),
            "val": len(val),
            "batch_shape": list(x.shape),
            "output_shape": list(logits.shape),
            "optimizer_steps": 0,
            "test_read": False,
            "weights_initialization": "random, forward check only",
            "manifest_sha256": file_sha256(manifest),
        }
        write_once(out / "preparation.json", json.dumps(report, indent=2) + "\n")
        print(json.dumps(report), flush=True)  # noqa: T201 -- training CLI
        return
    out.mkdir(parents=True)
    provenance = {
        "git_sha": os.environ.get("DOC1_SOURCE_GIT_SHA"),
        "dirty_source": os.environ.get("DOC1_SOURCE_DIRTY") == "1",
        "package_sha256": os.environ.get("DOC1_PACKAGE_SHA256"),
        "trainer_sha256": file_sha256(Path(__file__)),
        "feature_sha256": file_sha256(Path(__file__).with_name("type_features.py")),
        "development_manifest_sha256": file_sha256(manifest),
        "dataset_lock_sha256": file_sha256(root / "dataset.json"),
        "seed": 20261203,
        "epochs": epochs,
        "batch": batch,
        "learning_rate": 1e-3,
        "frozen_blocks": 6,
        "data_loader_workers": workers,
        "device": str(device),
        "hardware": torch.cuda.get_device_name(0)
        if device.type == "cuda"
        else platform.machine(),
        "python": platform.python_version(),
        "libraries": {
            name: importlib.metadata.version(name)
            for name in (
                "torch",
                "torchvision",
                "numpy",
                "Pillow",
                "opencv-python-headless",
                "onnx",
                "safetensors",
            )
        },
        "test_read": False,
    }
    write_once(out / "run.json", json.dumps(provenance, indent=2) + "\n")
    optimizer = torch.optim.AdamW(
        (p for p in model.parameters() if p.requires_grad), lr=1e-3
    )
    scaler = torch.amp.GradScaler("cuda", enabled=device.type == "cuda")
    best_loss = float("inf")
    best = copy.deepcopy(model.state_dict())
    history: list[dict[str, float | int | bool | str]] = []
    best_epoch = 0
    optimizer_steps = 0
    for epoch in range(epochs):
        epoch_started = time.monotonic()
        model.train()
        for block in list(model.features)[:6]:
            block.eval()
        for x, y in train_loader:
            optimizer.zero_grad()
            with torch.autocast(
                device_type=device.type,
                dtype=torch.float16,
                enabled=device.type == "cuda",
            ):
                loss = nn.functional.cross_entropy(model(x.to(device)), y.to(device))
            if not bool(torch.isfinite(loss)):
                raise FloatingPointError("non-finite training loss")
            scaler.scale(loss).backward()  # type: ignore[no-untyped-call]
            previous_scale = scaler.get_scale()
            scaler.step(optimizer)
            scaler.update()
            if scaler.get_scale() >= previous_scale:
                optimizer_steps += 1
        model.eval()
        with torch.no_grad():
            batches: list[torch.Tensor] = []
            labels: list[torch.Tensor] = []
            for x, y in val_loader:
                batches.append(model(x.to(device)).cpu())
                labels.append(y)
            v, target = torch.cat(batches), torch.cat(labels)
            if not bool(torch.isfinite(v).all()):
                raise FloatingPointError("non-finite validation logits")
            value = float(nn.functional.cross_entropy(v, target))
            accuracy = float((v.argmax(1) == target).float().mean())
        improved = value < best_loss
        record: dict[str, float | int | bool | str] = {
            "epoch": epoch + 1,
            "val_loss": value,
            "val_accuracy": accuracy,
            "optimizer_steps": optimizer_steps,
            "epoch_seconds": round(time.monotonic() - epoch_started, 3),
            "best": improved,
        }
        if improved:
            record["checkpoint_sha256"] = save_checkpoint(
                model, out / f"checkpoint-epoch-{epoch + 1:02d}.safetensors"
            )
            best_epoch = epoch + 1
        history.append(record)
        with (out / "history.jsonl").open("a") as stream:
            stream.write(json.dumps(record) + "\n")
            stream.flush()
        print(json.dumps(record), flush=True)  # noqa: T201 -- training CLI
        if value < best_loss:
            best_loss, best = value, copy.deepcopy(model.state_dict())
    model.load_state_dict(best)
    model.eval()
    with torch.no_grad():
        logits = torch.cat([model(x.to(device)).cpu() for x, _ in val_loader])
    target = torch.tensor([CLASSES.index(r["label"]) for r in val])
    temperatures = np.geomspace(0.5, 3.0, 40)
    temperature = min(
        temperatures,
        key=lambda t: float(nn.functional.cross_entropy(logits / float(t), target)),
    )
    probs = torch.softmax(logits / float(temperature), 1).numpy()
    # Select the lowest confidence >= .8 with zero wrong confident labels on validation.
    predicted = probs.argmax(1)
    confidence = probs.max(1)
    threshold = next(
        (
            float(t)
            for t in np.linspace(0.8, 1.0, 201)
            if not np.any((confidence >= t) & (predicted != target.numpy()))
        ),
        1.0,
    )
    report = {
        "classes": CLASSES,
        "train": len(train),
        "val": len(val),
        "manifest_sha256": file_sha256(manifest),
        "history": history,
        "temperature": float(temperature),
        "threshold": threshold,
        "val_confusion": [
            [int(np.sum((target.numpy() == i) & (predicted == j))) for j in range(3)]
            for i in range(3)
        ],
        "val_confident": int((confidence >= threshold).sum()),
        "val_confident_errors": int(
            ((confidence >= threshold) & (predicted != target.numpy())).sum()
        ),
        "confidence_rule_satisfied": not bool(
            np.any((confidence >= threshold) & (predicted != target.numpy()))
        ),
        "best_epoch": best_epoch,
        "optimizer_steps": optimizer_steps,
        "training_seconds": round(time.monotonic() - started, 3),
        "provenance": provenance,
        "test_read": False,
        "scope": "Own specimen layout only; synthetic validation is not real CCCD accuracy.",
        "dataset_version": json.loads((root / "dataset.json").read_text())["version"],
        "seed": 20261203,
        "epochs": epochs,
        "batch": batch,
        "device": str(device),
        "torch_version": torch.__version__,
        "numpy_version": np.__version__,
        "feature_sha256": file_sha256(Path(__file__).with_name("type_features.py")),
    }
    save_checkpoint(model, out / "model.safetensors")
    np.savez_compressed(
        out / "validation.npz",
        allow_pickle=False,
        probabilities=probs,
        labels=target.numpy(),
        groups=np.asarray([r["group"] for r in val]),
        sources=np.asarray([r["source"] for r in val]),
    )
    export = nn.Sequential(model.cpu(), nn.Identity()).eval()

    class Calibrated(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.network = export

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            return torch.softmax(self.network(x) / float(temperature), 1)

    # Legacy exporter avoids adding another runtime/export dependency.
    torch.onnx.export(
        Calibrated(),
        (torch.zeros(1, 3, INPUT_SIZE[1], INPUT_SIZE[0]),),
        str(out / "model.onnx"),
        input_names=["image"],
        output_names=["probabilities"],
        opset_version=17,
        dynamo=False,
    )
    report["model_sha256"] = file_sha256(out / "model.onnx")
    report["safetensors_sha256"] = file_sha256(out / "model.safetensors")
    write_once(out / "manifest.json", json.dumps(report, indent=2) + "\n")
    print(json.dumps(report), flush=True)  # noqa: T201 -- training CLI


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="verify data and one forward batch; zero optimizer steps",
    )
    args = parser.parse_args()
    run(args.manifest, args.data_root, args.out, args.epochs, args.batch, args.dry_run)
