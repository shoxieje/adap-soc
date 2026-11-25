from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.api.routes.captures import get_store
from app.core.config import settings
from app.models import Capture, CaptureKind
from ekyc.storage.captures import load_card, load_liveness
from tests.integration.api.routes.test_captures import _applicant, _post
from tests.media import make_jpeg

API = f"{settings.API_V1_STR}/demo/samples"


@pytest.fixture
def samples(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for sid in ("ok", "forged"):
        d = tmp_path / sid
        (d / "face").mkdir(parents=True)
        (d / "front.jpg").write_bytes(make_jpeg(1280, 800))
        (d / "back.jpg").write_bytes(make_jpeg(1280, 800))
        for i in range(3):
            (d / "face" / f"{i:03d}.jpg").write_bytes(make_jpeg(480, 480))
    monkeypatch.setattr(settings, "DEMO_SAMPLES_DIR", str(tmp_path))
    return tmp_path


def test_no_samples_folder_means_no_picker_and_404(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "DEMO_SAMPLES_DIR", None)
    headers, _ = _applicant(client, db)
    assert client.get(API, headers=headers).json() == []
    assert _post(client, f"{API}/ok", headers=headers).status_code == 404


@pytest.mark.usefixtures("samples")
def test_only_built_samples_are_listed(client: TestClient, db: Session) -> None:
    headers, _ = _applicant(client, db)
    assert [s["id"] for s in client.get(API, headers=headers).json()] == [
        "ok",
        "forged",
    ]
    assert _post(client, f"{API}/face", headers=headers).status_code == 404
    assert _post(client, f"{API}/nope", headers=headers).status_code == 404


@pytest.mark.usefixtures("samples")
def test_a_sample_becomes_three_captures_the_applicant_owns(
    client: TestClient, db: Session
) -> None:
    headers, owner = _applicant(client, db)
    r = _post(client, f"{API}/ok", headers=headers)
    assert r.status_code == 200, r.text
    ids = r.json()
    store = get_store()
    assert load_card(store, ids["card_front"]).side == "front"
    assert load_card(store, ids["card_back"]).side == "back"
    assert len(load_liveness(store, ids["liveness_capture"]).frames) == 3
    rows = db.exec(select(Capture).where(Capture.owner_id == owner)).all()
    assert {(c.id, c.kind) for c in rows} == {
        (ids["card_front"], CaptureKind.card_front),
        (ids["card_back"], CaptureKind.card_back),
        (ids["liveness_capture"], CaptureKind.liveness),
    }


@pytest.mark.usefixtures("samples")
def test_staff_cannot_use_samples(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    assert client.get(API, headers=superuser_token_headers).status_code == 403
