"""The replay command: file -> windows -> #12 -> T1 -> alerts -> a JSON summary.

Synthetic data only: a small CSV in the IBM AML layout and the small model the window tests
train, pinned by a config written here. No IBM file, no served weights.
"""

import io
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from ekyc.policy.thresholds import load_thresholds
from ekyc.risk.aml.data import load_hismall
from ekyc.risk.replay import cli
from ekyc.risk.replay.cli import DATA_ENV, FILE, main
from ekyc.risk.replay.config import C1_CONFIG, load_c1
from ekyc.risk.replay.prepare import CACHE_DIR, LABEL, load_part, prepare
from ekyc.risk.replay.store import InMemoryAlertStore
from ekyc.service.monitoring import c1_thresholds, replay_aml_windows
from tests.unit.test_aml_replay_window import FORMATS, FX, HEADER, _model

THRESHOLD = (
    0.5829714536666871  # the shipped C1 value: the `hot` model's scores reach it
)


def _csv(folder: Path, days: tuple[int, ...] = (1, 2), per_day: int = 80) -> Path:
    rng = np.random.default_rng(4)
    lines = [HEADER]
    for day in days:
        for _ in range(per_day):
            hour, minute = rng.integers(0, 24), rng.integers(0, 60)
            src, dst = rng.choice(6, 2, replace=False)
            amount = float(np.round(rng.lognormal(6, 1.5), 2))
            fmt = FORMATS[int(rng.integers(0, 7))]
            lines.append(
                f"2022/09/{day:02} {hour:02}:{minute:02},0{src},A{src},0{dst},A{dst},"
                f"{amount},US Dollar,{amount},US Dollar,{fmt},0"
            )
    folder.mkdir(parents=True, exist_ok=True)
    (folder / FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return folder


def _config(tmp_path: Path, sha: str) -> Path:
    path = tmp_path / "models.yaml"
    path.write_text(
        "aml-1:\n"
        "  run: r01\n"
        "  filename: model.json\n"
        f"  sha256: {sha}\n"
        "  stage: active\n"
        f"  c1_threshold: {THRESHOLD}\n",
        encoding="utf-8",
    )
    return path


def _run(
    args: list[str], store: InMemoryAlertStore | None = None
) -> tuple[int, Any, str, InMemoryAlertStore]:
    store = store or InMemoryAlertStore()
    out, err = io.StringIO(), io.StringIO()
    code = main(
        args,
        replay=replay_aml_windows,
        thresholds=lambda c1: c1_thresholds(load_thresholds(), c1),
        store=store,
        out=out,
        err=err,
    )
    return (
        code,
        json.loads(out.getvalue()) if out.getvalue() else None,
        err.getvalue(),
        store,
    )


@pytest.fixture
def served(tmp_path: Path) -> list[str]:
    """Arguments for a run with the model present: data, weights and the pin."""
    _, sha = _model(tmp_path / "weights", hot=True)
    return [
        "--data", str(_csv(tmp_path / "data")),
        "--weights", str(tmp_path / "weights"),
        "--config", str(_config(tmp_path, sha)),
        "--part", "all",
    ]  # fmt: skip


def test_a_replay_opens_alerts_and_summarises_them(served: list[str]) -> None:
    code, summary, err, store = _run(served)

    assert code == 0 and err == ""
    assert summary == {
        "part": "all",
        "as_of": None,
        "cache": "miss",
        "windows": 2,
        "alerts": len(store.alerts),
        "check_error_alerts": 0,
        "model_version": "aml-1/r01",
        "threshold": THRESHOLD,
        "dry_run": False,
    }
    assert summary["alerts"] > 0


def test_a_dry_run_scores_but_stores_nothing(served: list[str]) -> None:
    _, real, _, _ = _run(served)
    code, dry, _, store = _run([*served, "--dry-run"])

    assert code == 0
    assert store.alerts == {} and store.explanations == {}
    assert dry == real | {"dry_run": True, "cache": "hit"}  # the first run built it


def test_max_windows_replays_only_the_first_days(served: list[str]) -> None:
    _, all_days, _, _ = _run(served)
    _, first, _, store = _run([*served, "--max-windows", "1"])

    assert (all_days["windows"], first["windows"]) == (2, 1)
    assert 0 < first["alerts"] < all_days["alerts"]
    assert {a.window_start.day for a in store.alerts.values()} == {1}


def test_a_missing_model_still_runs_and_opens_check_error_alerts(
    served: list[str], tmp_path: Path
) -> None:
    empty = tmp_path / "no-weights"
    empty.mkdir()
    args = [*served[:2], "--weights", str(empty), *served[4:]]

    code, summary, err, store = _run(args)

    assert code == 0
    assert "WARNING" in err and "MODEL_MISSING" in err
    assert summary["model_version"] == "unavailable"
    assert summary["alerts"] > 0
    assert summary["check_error_alerts"] == summary["alerts"] == len(store.alerts)


def test_missing_data_exits_nonzero_and_says_where_to_put_it(tmp_path: Path) -> None:
    code, summary, err, store = _run(["--data", str(tmp_path / "nowhere")])

    assert code == 2 and summary is None
    assert FILE in err and DATA_ENV in err
    assert store.alerts == {}


def test_a_file_that_is_not_the_frozen_split_is_refused(served: list[str]) -> None:
    code, summary, err, _ = _run([*served[:-2], "--part", "test"])

    assert code == 2 and summary is None
    assert "not the file the split describes" in err


def test_the_data_folder_comes_from_the_environment(
    served: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(DATA_ENV, served[1])
    code, summary, _, _ = _run(served[2:])

    assert code == 0 and summary["windows"] == 2


ANCHOR = "2026-11-25"


def test_as_of_moves_every_alert_in_time_and_changes_nothing_else(
    served: list[str],
) -> None:
    _, plain, _, p = _run(served)
    _, moved, _, m = _run([*served, "--as-of", ANCHOR])
    shift = datetime(2026, 11, 25) - datetime(
        2022, 9, 2
    )  # the file's last day is 2 Sep

    assert moved == plain | {"as_of": ANCHOR, "cache": "hit"}
    assert len(m.alerts) == len(p.alerts) > 0
    for (account, start), a in p.alerts.items():
        b = m.alerts[(account, start + shift)]
        assert (b.window_start, b.window_end, b.opened_at) == (
            a.window_start + shift,
            a.window_end + shift,
            a.opened_at + shift,
        )
        # same account, same transactions, same score, same explanation: only the dates move
        assert (b.account_id, b.transaction_ids, b.score, b.velocity_rule_hits) == (
            a.account_id,
            a.transaction_ids,
            a.score,
            a.velocity_rule_hits,
        )
        assert b.counterparty_account_ids == a.counterparty_account_ids
        assert a.explanation_ref and b.explanation_ref
        assert m.explanations[b.explanation_ref] == p.explanations[a.explanation_ref]
        # `aml-<digest of the account>-<yyyymmdd>`: the digest stays, the date moves
        assert a.alert_id.rsplit("-", 1)[0] == b.alert_id.rsplit("-", 1)[0]
        assert a.alert_id.endswith(f"-{a.window_start:%Y%m%d}")
        assert b.alert_id.endswith(f"-{b.window_start:%Y%m%d}")


def test_the_last_day_of_the_part_lands_on_the_anchor(served: list[str]) -> None:
    _, _, _, m = _run([*served, "--as-of", ANCHOR])

    assert {a.window_start for a in m.alerts.values()} == {
        datetime(2026, 11, 24),
        datetime(2026, 11, 25),
    }


def test_the_same_anchor_gives_the_same_alert_ids_however_many_windows_run(
    served: list[str],
) -> None:
    _, _, _, once = _run([*served, "--as-of", ANCHOR])
    _, _, _, again = _run([*served, "--as-of", ANCHOR])
    _, _, _, first_day = _run([*served, "--as-of", ANCHOR, "--max-windows", "1"])

    assert {a.alert_id for a in once.alerts.values()} == {
        a.alert_id for a in again.alerts.values()
    }
    # the first of the two days keeps its own date (24 Nov) when only it is run
    assert {a.window_start for a in first_day.alerts.values()} == {
        datetime(2026, 11, 24)
    }
    by_id = {a.alert_id for a in once.alerts.values()}
    assert {a.alert_id for a in first_day.alerts.values()} <= by_id


def test_an_anchor_that_is_not_a_date_is_refused(served: list[str]) -> None:
    with pytest.raises(SystemExit):
        _run([*served, "--as-of", "today"])


@pytest.fixture(autouse=True)
def _cache_in_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The default cache folder is the repo's: tests keep theirs in `tmp_path`."""
    monkeypatch.setattr(cli, "CACHE_DIR", tmp_path / "cache")


def _cache_files(tmp_path: Path) -> list[Path]:
    return sorted((tmp_path / "cache").glob("*.npz"))


def _same_alerts(a: InMemoryAlertStore, b: InMemoryAlertStore) -> None:
    assert a.alerts == b.alerts and a.explanations == b.explanations
    assert len(a.alerts) > 0


def test_the_cache_is_built_once_then_read(served: list[str], tmp_path: Path) -> None:
    first = _run(served)
    second = _run(served)
    off = _run([*served, "--no-cache"])

    assert [first[1]["cache"], second[1]["cache"], off[1]["cache"]] == [
        "miss",
        "hit",
        "off",
    ]
    assert len(_cache_files(tmp_path)) == 1  # `--no-cache` wrote nothing


def test_a_cached_run_gives_the_same_alerts_scores_and_explanations(
    served: list[str],
) -> None:
    uncached = _run([*served, "--no-cache"])
    built = _run(served)
    read = _run(served)

    for run in (built, read):
        assert {**run[1], "cache": "off"} == uncached[1]
        _same_alerts(run[3], uncached[3])


def test_the_prepared_frame_is_the_same_cached_or_not(
    served: list[str], tmp_path: Path
) -> None:
    del served  # only its CSV is used
    source = tmp_path / "data" / FILE
    cache = tmp_path / "frames"
    built = load_part(source, "all", cache_dir=cache)
    read = load_part(source, "all", cache_dir=cache)

    assert (built.cache, read.cache) == ("miss", "hit")
    pd.testing.assert_frame_equal(built.df, read.df)  # values, dtypes, index, order
    assert load_part(source, "all", cache_dir=None).cache == "off"


def test_preparing_the_frame_does_not_change_the_alerts(tmp_path: Path) -> None:
    """Account columns as sorted categoricals: same alerts, same order, same explanations."""
    model, _ = _model(tmp_path / "w", hot=True)
    raw = load_hismall(_csv(tmp_path / "d") / FILE)
    th = c1_thresholds(load_thresholds(), load_c1(C1_CONFIG))
    one, two = InMemoryAlertStore(), InMemoryAlertStore()

    a = replay_aml_windows(raw, model=model, thresholds=th, fx=FX, store=one)
    b = replay_aml_windows(prepare(raw), model=model, thresholds=th, fx=FX, store=two)

    assert a == b and len(a) > 0
    _same_alerts(one, two)
    assert LABEL not in prepare(raw).columns


def test_a_changed_csv_drops_the_cache(served: list[str], tmp_path: Path) -> None:
    _run(served)
    (old,) = _cache_files(tmp_path)
    _csv(tmp_path / "data", days=(1, 2, 3))  # the file changes: size and mtime

    again = _run(served)

    assert again[1]["cache"] == "miss" and again[1]["windows"] == 3
    (new,) = _cache_files(tmp_path)  # the old file is deleted, not kept beside it
    assert new != old


def test_a_touched_csv_drops_the_cache(served: list[str], tmp_path: Path) -> None:
    _run(served)
    source = tmp_path / "data" / FILE
    stat = source.stat()
    os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))

    assert _run(served)[1]["cache"] == "miss"


def test_clear_cache_deletes_it_and_the_run_rebuilds_it(
    served: list[str], tmp_path: Path
) -> None:
    _run(served)
    assert _run([*served, "--clear-cache"])[1]["cache"] == "miss"
    assert len(_cache_files(tmp_path)) == 1
    assert _run(served)[1]["cache"] == "hit"


def test_an_unreadable_cache_file_is_a_miss_not_an_error(
    served: list[str], tmp_path: Path
) -> None:
    _run(served)
    (path,) = _cache_files(tmp_path)
    path.write_bytes(b"not a cache")

    code, summary, _, _ = _run(served)

    assert code == 0 and summary["cache"] == "miss"
    assert _run(served)[1]["cache"] == "hit"  # rebuilt


def test_the_cache_lives_in_a_git_ignored_folder() -> None:
    assert CACHE_DIR.parent.name == "generated"  # `.gitignore`: data/generated/


def test_show_top_only_displays_the_highest_scores(served: list[str]) -> None:
    _, plain, _, store = _run([*served, "--no-cache"])
    _, shown, _, with_top = _run([*served, "--no-cache", "--show-top", "3"])
    _, many, _, _ = _run([*served, "--no-cache", "--show-top", "10000"])

    assert "top_alerts" not in plain
    # the same alerts and explanations are stored, whatever N is
    _same_alerts(with_top, store)
    assert {k: v for k, v in shown.items() if k != "top_alerts"} == plain

    top = shown["top_alerts"]
    assert len(top) == 3 and len(many["top_alerts"]) == len(store.alerts)
    assert top == many["top_alerts"][:3]  # N cuts the list, nothing else
    scores = [t["score"] for t in many["top_alerts"]]
    assert scores == sorted(scores, reverse=True)
    best = max(store.alerts.values(), key=lambda a: (a.score or 0, a.alert_id))
    assert top[0]["score"] == best.score

    first = top[0]
    assert set(first) == {
        "alert_id",
        "account_id",
        "transactions",
        "score",
        "top_features",
    }
    alert = next(a for a in store.alerts.values() if a.alert_id == first["alert_id"])
    assert first["transactions"] == len(alert.transaction_ids)
    terms = store.explanations[alert.explanation_ref or ""].items[0].contributions
    assert first["top_features"] == [t.model_dump() for t in terms[:3]]
    assert len(first["top_features"]) == 3
    assert all(set(t) == {"feature", "value", "shap"} for t in first["top_features"])


def test_show_top_lists_no_check_error_alert(served: list[str], tmp_path: Path) -> None:
    empty = tmp_path / "no-weights"
    empty.mkdir()
    args = [*served[:2], "--weights", str(empty), *served[4:]]

    _, summary, _, _ = _run([*args, "--show-top", "5"])

    assert summary["check_error_alerts"] > 0 and summary["top_alerts"] == []


def test_show_top_must_be_positive(served: list[str]) -> None:
    with pytest.raises(SystemExit):
        _run([*served, "--show-top", "0"])
