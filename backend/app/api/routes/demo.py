"""Demo only: prepared applicants a presenter can pick instead of the camera.

Each sample is a folder of synthetic MẪU images (`data/build_demo_samples.py`). The wizard walks
its steps as usual and shows the sample's image where the camera would be (`GET .../card/{side}`,
`GET .../face/{i}`); each step's button makes that step's capture through the same ingest the
camera's upload uses, owned by the applicant (`POST .../card/{side}`, `POST .../face`). The
frontend then sends the three with `POST /onboarding/sessions` like any other, so every check,
the policy and the review queue run as usual. Off unless `DEMO_SAMPLES_DIR` is set.
"""

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.api.deps import ApplicantUser, SessionDep
from app.api.idempotency import IdempotencyKey, once, request_hash
from app.api.routes.captures import StoreDep
from app.core.config import settings
from app.models import Capture, CaptureKind, CapturePublic
from ekyc.capture.card import ingest_card
from ekyc.capture.images import check_image
from ekyc.capture.rejection import CaptureRejected
from ekyc.contracts.capture import CardSide
from ekyc.contracts.liveness import LivenessCapture, LivenessFrame
from ekyc.storage.captures import new_capture_id, save_capture
from ekyc.storage.store import ImageStore, new_ref

router = APIRouter(prefix="/demo", tags=["demo"])

FPS = 10


class Sample(BaseModel):
    id: str
    label: str
    hint: str


class SampleFace(BaseModel):
    frames: int  # GET .../face/{i} for i in range(frames), in order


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
        and any(p.suffix.lower() == ".jpg" for p in (folder / "face").iterdir())
    )


def _folder(sample_id: str) -> Path:
    root = _root()
    if root is None or sample_id not in {s.id for s in SAMPLES}:
        raise _not_found()
    folder = root / sample_id
    if not _complete(folder):
        raise _not_found()
    return folder


def _frames(folder: Path) -> list[Path]:
    paths = sorted(p for p in (folder / "face").iterdir() if p.suffix.lower() == ".jpg")
    if not paths:
        raise _not_found()
    return paths


def ingest_liveness_frames(store: ImageStore, paths: list[Path]) -> LivenessCapture:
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


@router.get("/samples/{sample_id}/card/{side}", response_class=FileResponse)
def read_card(sample_id: str, side: CardSide, _: ApplicantUser) -> Any:
    """The sample's card side, shown where the camera would be."""
    return FileResponse(_folder(sample_id) / f"{side}.jpg", media_type="image/jpeg")


@router.get("/samples/{sample_id}/face", response_model=SampleFace)
def read_face(sample_id: str, _: ApplicantUser) -> Any:
    return SampleFace(frames=len(_frames(_folder(sample_id))))


@router.get("/samples/{sample_id}/face/{index}", response_class=FileResponse)
def read_face_frame(sample_id: str, index: int, _: ApplicantUser) -> Any:
    """One frame of the sample's face video, in order."""
    paths = _frames(_folder(sample_id))
    if not 0 <= index < len(paths):
        raise _not_found()
    return FileResponse(paths[index], media_type="image/jpeg")


@router.post("/samples/{sample_id}/card/{side}", response_model=CapturePublic)
def take_card(
    sample_id: str,
    side: CardSide,
    session: SessionDep,
    applicant: ApplicantUser,
    store: StoreDep,
    key: IdempotencyKey,
) -> Any:
    """The card step's capture from the sample, through the camera upload's ingest."""
    folder = _folder(sample_id)

    def work() -> CapturePublic:
        try:
            card = ingest_card(store, (folder / f"{side}.jpg").read_bytes(), side)
        except CaptureRejected as e:
            raise HTTPException(status_code=422, detail={"code": e.code})
        kind = CaptureKind.card_front if side == "front" else CaptureKind.card_back
        session.add(Capture(id=card.capture_id, owner_id=applicant.id, kind=kind))
        return CapturePublic(capture_id=card.capture_id, kind=kind)

    return once(
        session,
        owner_id=applicant.id,
        scope="demo.card",
        key=key,
        request=request_hash(sample_id, side),
        work=work,
    )


@router.post("/samples/{sample_id}/face", response_model=CapturePublic)
def take_face(
    sample_id: str,
    session: SessionDep,
    applicant: ApplicantUser,
    store: StoreDep,
    key: IdempotencyKey,
) -> Any:
    """The face step's capture: the sample's frames as a liveness capture."""
    paths = _frames(_folder(sample_id))

    def work() -> CapturePublic:
        try:
            live = ingest_liveness_frames(store, paths)
        except CaptureRejected as e:
            raise HTTPException(status_code=422, detail={"code": e.code})
        session.add(
            Capture(
                id=live.capture_id, owner_id=applicant.id, kind=CaptureKind.liveness
            )
        )
        return CapturePublic(capture_id=live.capture_id, kind=CaptureKind.liveness)

    return once(
        session,
        owner_id=applicant.id,
        scope="demo.face",
        key=key,
        request=request_hash(sample_id),
        work=work,
    )
