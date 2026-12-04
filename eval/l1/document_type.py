"""Evaluate DOC-1 on validation through its real crop, pinned ONNX and encrypted store.

Never opens the test rows. Run from backend:
uv run python ../eval/l1/document_type.py --manifest PATH --out PATH
"""

import argparse
import json
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from ekyc.checks.document.document_type import DocumentType
from ekyc.checks.document.type_features import CLASSES
from ekyc.checks.document.type_dataset import load_development
from ekyc.capture.card import ingest_card
from ekyc.contracts.capture import CardCapture
from ekyc.contracts.check import CheckInput
from ekyc.policy.thresholds import load_thresholds
from ekyc.storage.captures import new_capture_id, save_capture
from ekyc.storage.store import ImageStore, new_ref
from ekyc.service.admission import assess_card


def evaluate(
    manifest: Path, root: Path, out: Path, demo_captures: Path | None = None
) -> None:
    _, rows = load_development(manifest, root)
    confusion = Counter()
    statuses = Counter()
    errors = []
    with TemporaryDirectory() as tmp:
        store = ImageStore(Path(tmp), "synthetic-doc-eval-key")
        model = DocumentType(store=lambda: store)
        for row in rows:
            image = root / row["path"]
            with Image.open(image) as opened:
                width, height = opened.size
            ref = new_ref("img")
            store.put(ref, image.read_bytes())
            side = "back" if row["label"] == "specimen_back" else "front"
            capture = CardCapture(
                capture_id=new_capture_id(),
                side=side,
                image=ref,
                mime="image/jpeg",
                width=width,
                height=height,
                captured_at=datetime(2026, 12, 3, tzinfo=UTC),
            )
            save_capture(store, capture)
            result = model.run(
                CheckInput(
                    subject_id=capture.capture_id,
                    as_of=date(2026, 12, 3),
                    refs={f"card_{side}": capture.capture_id},
                ),
                load_thresholds().checks["document_type"],
            )
            predicted = result.evidence.get(side, {}).get("label", "error")
            confusion[(row["label"], predicted)] += 1
            statuses[(row["label"], result.status)] += 1
            if result.status == "error":
                errors.append(result.reasons)
    report = {
        "run": model.model_version,
        "split": "val",
        "count": len(rows),
        "classes": CLASSES,
        "confusion": {f"{a}->{b}": n for (a, b), n in sorted(confusion.items())},
        "statuses": {f"{a}:{b}": n for (a, b), n in sorted(statuses.items())},
        "errors": errors,
        "test_read": False,
    }
    if demo_captures is not None:
        counts = Counter()
        non_ready = []
        with TemporaryDirectory() as tmp:
            store = ImageStore(Path(tmp), "synthetic-demo-eval")
            for path in sorted(demo_captures.rglob("*.jpg")):
                if path.stem not in {"front", "back"}:
                    continue
                card = ingest_card(store, path.read_bytes(), path.stem)
                admission = assess_card(card, store, load_thresholds())
                counts[f"{path.stem}:{admission.action}"] += 1
                if admission.action != "ready":
                    non_ready.append(
                        {
                            "sample": path.parent.name,
                            "side": path.stem,
                            "action": admission.action,
                            "code": admission.code,
                        }
                    )
        report["development_demo"] = {"counts": dict(counts), "non_ready": non_ready}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--demo-captures",
        type=Path,
        help="existing development demo captures, not an independent test set",
    )
    args = parser.parse_args()
    evaluate(args.manifest, args.data_root, args.out, args.demo_captures)
