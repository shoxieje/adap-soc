"""The shared pieces every check is built from: Timer, Score, ScoredCheck, PinnedModel, load_image."""

import hashlib
import io
import math
from datetime import date
from pathlib import Path

import pytest
from PIL import Image

from ekyc.checks.base import CheckFailure, Score, ScoredCheck
from ekyc.checks.images import load_image
from ekyc.checks.pinned import PinnedModel
from ekyc.contracts.check import CheckInput
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.storage.store import ImageStore, new_ref
from ekyc.timing import Timer

INP = CheckInput(subject_id="case-1", as_of=date(2026, 11, 21))
RISKIER = CheckThreshold(
    direction="higher_is_riskier",
    threshold=0.5,
    grey_zone=(0.5, 0.9),
    hard_threshold=0.9,
)


class FakeClock:
    def __init__(self, *ticks: float) -> None:
        self.ticks = list(ticks)

    def __call__(self) -> float:
        return self.ticks.pop(0)


# Timer


def test_timer_records_each_stage_and_the_total_in_whole_ms() -> None:
    # start 0; load 0.000-0.004; infer 0.004-0.2165; total read at 0.25
    t = Timer(clock=FakeClock(0.0, 0.0, 0.004, 0.004, 0.2165, 0.25))
    with t.stage("load"):
        pass
    with t.stage("infer"):
        pass
    assert t.stages_ms == {"load": 4, "infer": 212}
    assert t.total_ms == 250


def test_a_stage_is_timed_even_when_it_raises() -> None:
    t = Timer(clock=FakeClock(0.0, 1.0, 1.5))
    with pytest.raises(RuntimeError), t.stage("infer"):
        raise RuntimeError
    assert t.stages_ms == {"infer": 500}


def test_a_repeated_stage_adds_up() -> None:
    t = Timer(clock=FakeClock(0.0, 0.0, 0.1, 0.1, 0.3))
    for _ in range(2):
        with t.stage("infer"):
            pass
    assert t.stages_ms == {"infer": 300}


# Score


@pytest.mark.parametrize("value", [-0.01, 1.01, math.nan, math.inf])
def test_a_score_outside_0_to_1_is_refused(value: float) -> None:
    with pytest.raises(ValueError):
        Score(value=value)


# ScoredCheck


class Fixed(ScoredCheck):
    name = "forgery"
    number = 4
    model_version = "FRG-1/r01"

    def __init__(self, value: float | None, failure: str | None = None) -> None:
        self.value, self.failure = value, failure

    def _score(self, inp: CheckInput, t: Timer) -> Score:
        with t.stage("infer"):
            if self.failure:
                raise CheckFailure(self.failure)
        assert self.value is not None
        return Score(value=self.value, reasons=["X"], evidence={"side": "front"})


@pytest.mark.parametrize(
    ("value", "status"), [(0.1, "pass"), (0.6, "grey"), (0.95, "hard_fail")]
)
def test_a_scored_check_maps_its_score_through_the_thresholds(
    value: float, status: str
) -> None:
    res = Fixed(value).run(INP, RISKIER)
    assert (res.score, res.status) == (value, status)
    assert (res.direction, res.threshold, res.grey_zone) == (
        "higher_is_riskier",
        0.5,
        (0.5, 0.9),
    )
    assert res.check == "forgery"
    assert res.model_version == "FRG-1/r01"
    assert res.reasons == ["X"]
    assert res.evidence == {"side": "front"}
    assert "infer" in res.timings_ms


def test_a_check_that_cannot_score_is_an_error_never_a_pass() -> None:
    res = Fixed(None, failure="CARD_NOT_FOUND").run(INP, RISKIER)
    assert res.status == "error"
    assert res.score is None
    assert res.reasons == ["CARD_NOT_FOUND"]
    assert "infer" in res.timings_ms  # the time spent before failing is kept


def test_a_score_outside_0_to_1_from_a_check_is_an_error_not_an_exception() -> None:
    res = Fixed(-0.3).run(INP, RISKIER)  # e.g. a raw cosine not mapped to [0, 1]
    assert res.status == "error"
    assert res.score is None
    assert res.reasons == ["SCORE_OUT_OF_RANGE"]


# PinnedModel


def _weights(tmp_path: Path, data: bytes = b"weights") -> tuple[Path, str]:
    run = tmp_path / "FRG-1" / "r01"
    run.mkdir(parents=True)
    (run / "model.onnx").write_bytes(data)
    return tmp_path, hashlib.sha256(data).hexdigest()


def test_a_pinned_model_loads_once_and_times_the_load(tmp_path: Path) -> None:
    root, sha = _weights(tmp_path)
    loads: list[Path] = []

    def loader(path: Path) -> str:
        loads.append(path)
        return "session"

    m = PinnedModel("FRG-1", "r01", "model.onnx", sha, loader, root=root)
    assert m.version == "FRG-1/r01"
    first, second = Timer(), Timer()
    assert m.get(first) == "session"
    assert "model_load" in first.stages_ms  # a cold start shows in the timings
    assert m.get(second) == "session"
    assert "model_load" not in second.stages_ms
    assert loads == [root / "FRG-1" / "r01" / "model.onnx"]


def test_a_missing_weights_file_makes_the_model_unavailable(tmp_path: Path) -> None:
    m = PinnedModel("FRG-1", "r01", "model.onnx", "0" * 64, lambda p: p, root=tmp_path)
    with pytest.raises(CheckFailure) as e:
        m.get(Timer())
    assert e.value.code == "MODEL_UNAVAILABLE"


def test_a_weights_file_with_another_hash_is_never_loaded(tmp_path: Path) -> None:
    root, _ = _weights(tmp_path)
    loads: list[Path] = []
    m = PinnedModel("FRG-1", "r01", "model.onnx", "0" * 64, loads.append, root=root)
    with pytest.raises(CheckFailure) as e:
        m.get(Timer())
    assert e.value.code == "MODEL_UNAVAILABLE"
    assert loads == []


# load_image


def _store(tmp_path: Path) -> ImageStore:
    return ImageStore(tmp_path, "test-key")


def test_load_image_applies_the_exif_orientation(tmp_path: Path) -> None:
    store, ref = _store(tmp_path), new_ref("img")
    img = Image.new("RGB", (40, 20))
    exif = img.getexif()
    exif[0x0112] = 6  # stored sideways: displayed rotated 90 degrees
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    store.put(ref, buf.getvalue())
    out = load_image(store, ref)
    assert (out.width, out.height) == (20, 40)
    assert out.mode == "RGB"


@pytest.mark.parametrize("data", [None, b"not an image"])
def test_a_missing_or_broken_image_is_unreadable(
    tmp_path: Path, data: bytes | None
) -> None:
    store, ref = _store(tmp_path), new_ref("img")
    if data is not None:
        store.put(ref, data)
    with pytest.raises(CheckFailure) as e:
        load_image(store, ref)
    assert e.value.code == "IMAGE_UNREADABLE"


def test_a_loader_that_fails_makes_the_model_unavailable(tmp_path: Path) -> None:
    root, sha = _weights(tmp_path)

    def broken(_path: Path) -> str:
        raise RuntimeError("corrupt graph")

    m = PinnedModel("FRG-1", "r01", "model.onnx", sha, broken, root=root)
    with pytest.raises(CheckFailure) as e:
        m.get(Timer())
    assert e.value.code == "MODEL_UNAVAILABLE"
