"""Demo only: prepared applicants a presenter can pick instead of the camera.

Each sample is a folder of synthetic MẪU images (`data/build_demo_samples.py`). Picking one
makes the same three captures the wizard would upload, through the same ingest, owned by the
applicant; the frontend then sends them with `POST /onboarding/sessions` like any other, so
every check, the policy and the review queue run as usual. Off unless `DEMO_SAMPLES_DIR` is set.
"""

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.deps import ApplicantUser, SessionDep
from app.api.idempotency import IdempotencyKey, once, request_hash
from app.api.routes.captures import StoreDep
from app.core.config import settings
from app.models import Capture, CaptureKind
from ekyc.capture.card import ingest_card
from ekyc.capture.images import check_image
from ekyc.capture.rejection import CaptureRejected
from ekyc.contracts.liveness import LivenessCapture, LivenessFrame
from ekyc.storage.captures import new_capture_id, save_capture
from ekyc.storage.store import ImageStore, new_ref

router = APIRouter(prefix="/demo", tags=["demo"])

FPS = 10


class Sample(BaseModel):
    id: str
    label: str
    hint: str


class SampleCaptures(BaseModel):
    card_front: str
    card_back: str
    liveness_capture: str


SAMPLES = [
    Sample(id="ok", label="Hồ sơ hợp lệ", hint="Thẻ và khuôn mặt khớp nhau"),
    Sample(
        id="face",
        label="Khuôn mặt hơi khác ảnh thẻ",
        hint="Người khác với ảnh trên thẻ",
    ),
    Sample(
        id="forged", label="Thẻ bị sửa thông tin", hint="Một dòng trên thẻ đã bị sửa"
    ),
    Sample(
        id="duplicate",
        label="Khuôn mặt đã có ở hồ sơ khác",
        hint="Gửi sau hồ sơ hợp lệ: cùng khuôn mặt, số thẻ khác",
    ),
]


def _root() -> Path | None:
    return Path(settings.DEMO_SAMPLES_DIR) if settings.DEMO_SAMPLES_DIR else None


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail={"code": "SAMPLE_NOT_FOUND"})


@router.get("/samples", response_model=list[Sample])
def list_samples(_: ApplicantUser) -> Any:
    root = _root()
    if root is None:
        return []
    return [s for s in SAMPLES if _complete(root / s.id)]


def _complete(folder: Path) -> bool:
    """A sample is usable only with both card sides and its face frames."""
    return (
        (folder / "front.jpg").is_file()
        and (folder / "back.jpg").is_file()
        and (folder / "face").is_dir()
    )


def _liveness(store: ImageStore, folder: Path) -> LivenessCapture:
    paths = sorted(p for p in folder.iterdir() if p.suffix.lower() == ".jpg")
    if not paths:
        raise _not_found()
    images = [check_image(p.read_bytes(), min_short_side=1) for p in paths]
    frames = []
    for i, image in enumerate(images):
        ref = new_ref("img")
        store.put(ref, image.data)
        frames.append(LivenessFrame(t_ms=i * 1000 // FPS, image=ref))
    still = new_ref("img")
    store.put(still, images[-1].data)
    capture = LivenessCapture(
        capture_id=new_capture_id(),
        session_nonce=f"demo-{new_capture_id()}",
        challenge=["straight"],
        still=still,
        frames=frames,
        decode_fps=FPS,
        duration_ms=len(frames) * 1000 // FPS,
        width=images[0].width,
        height=images[0].height,
    )
    save_capture(store, capture)
    return capture


@router.post("/samples/{sample_id}", response_model=SampleCaptures)
def use_sample(
    sample_id: str,
    session: SessionDep,
    applicant: ApplicantUser,
    store: StoreDep,
    key: IdempotencyKey,
) -> Any:
    root = _root()
    if root is None or sample_id not in {s.id for s in SAMPLES}:
        raise _not_found()
    folder = root / sample_id
    if not _complete(folder):
        raise _not_found()

    def work() -> SampleCaptures:
        try:
            front = ingest_card(store, (folder / "front.jpg").read_bytes(), "front")
            back = ingest_card(store, (folder / "back.jpg").read_bytes(), "back")
            live = _liveness(store, folder / "face")
        except CaptureRejected as e:
            raise HTTPException(status_code=422, detail={"code": e.code})
        for cid, kind in (
            (front.capture_id, CaptureKind.card_front),
            (back.capture_id, CaptureKind.card_back),
            (live.capture_id, CaptureKind.liveness),
        ):
            session.add(Capture(id=cid, owner_id=applicant.id, kind=kind))
        return SampleCaptures(
            card_front=front.capture_id,
            card_back=back.capture_id,
            liveness_capture=live.capture_id,
        )

    return once(
        session,
        owner_id=applicant.id,
        scope="demo.sample",
        key=key,
        request=request_hash(sample_id),
        work=work,
    )
