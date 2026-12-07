"""The AML replay on real Postgres: one day per step, alerts per run, retries change nothing.

Synthetic transactions on the replay days (7-10 Sep 2022) and the small `hot` model the window
tests train; no IBM file, no served weights.
"""

from datetime import date

import pytest
from sqlmodel import Session, col, select

from app.models import AlertRow, BusinessClock, DriftReportRow, InvestigationNoteRow
from app.replay import DayReplayed, ReplayError, advance_to, current_run, start_run
from ekyc.contracts.thresholds import Thresholds
from ekyc.policy.thresholds import load_thresholds
from ekyc.risk.aml.model import AmlModel
from ekyc.risk.replay.config import C1Config
from ekyc.risk.replay.prepare import DayFrames
from ekyc.service.monitoring import c1_thresholds, drift_baseline
from tests.unit.test_aml_replay_window import FX, _model
from tests.unit.test_replay_cli import THRESHOLD, _csv

DAYS = tuple(date(2022, 9, d) for d in (7, 8, 9, 10))


@pytest.fixture(scope="module")
def served(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[DayFrames, AmlModel, Thresholds]:
    root = tmp_path_factory.mktemp("replay")
    model, sha = _model(root / "weights", hot=True)
    frames = DayFrames(
        _csv(root / "data", days=(7, 8, 9, 10)) / "HI-Small_Trans.csv",
        cache_dir=None,
        split=False,
    )
    th = c1_thresholds(load_thresholds(), C1Config("aml-1/r01", sha, THRESHOLD))
    return frames, model, th


Served = tuple[DayFrames, AmlModel, Thresholds]


def _play(
    db: Session, run_id: str, day: date, served: Served, *, baseline: bool = False
) -> DayReplayed:
    frames, model, th = served
    # the first replay day stands in for the train days: its own report then reads 0
    ref = drift_baseline(frames(DAYS[0]), model, FX) if baseline else None
    return advance_to(
        db, run_id, day, frames=frames, model=model, thresholds=th, fx=FX, baseline=ref
    )


def _alerts(db: Session, run_id: str) -> list[AlertRow]:
    return list(db.exec(select(AlertRow).where(AlertRow.run_id == run_id)).all())


def test_a_run_plays_the_days_in_order_and_shows_them_on_the_business_calendar(
    db: Session, served: Served
) -> None:
    run = start_run(db, date(2026, 12, 23))
    played = [_play(db, run.run_id, d, served, baseline=True) for d in DAYS]
    db.commit()

    assert [p.business_date for p in played] == [
        date(2026, 12, d) for d in (23, 24, 25, 26)
    ]
    assert [p.kind for p in played] == ["validation", "validation", "test", "test"]
    assert all(p.alerts > 0 and not p.already for p in played)
    assert sum(p.alerts for p in played) == len(_alerts(db, run.run_id))
    assert current_run(db) == run and run.last_day == DAYS[-1]
    reports = list(
        db.exec(
            select(DriftReportRow)
            .where(DriftReportRow.run_id == run.run_id)
            .order_by(col(DriftReportRow.window_start))
        ).all()
    )
    assert len(reports) == len(DAYS)
    assert reports[0].score_psi == pytest.approx(0.0, abs=1e-9)
    assert all(r.score_psi is not None and r.feature_psi for r in reports)
    assert [r.alert_count for r in reports] == [p.alerts for p in played]


def test_without_a_baseline_the_report_has_no_psi(db: Session, served: Served) -> None:
    run = start_run(db, date(2026, 12, 23))
    _play(db, run.run_id, DAYS[0], served)
    db.commit()

    (report,) = db.exec(
        select(DriftReportRow).where(DriftReportRow.run_id == run.run_id)
    ).all()
    assert report.score_psi is None and report.feature_psi == {} and not report.flagged


def test_the_same_day_again_changes_nothing(db: Session, served: Served) -> None:
    run = start_run(db, date(2026, 12, 23))
    first = _play(db, run.run_id, DAYS[0], served)
    again = _play(db, run.run_id, DAYS[0], served)
    db.commit()

    assert again.already and again.alerts == first.alerts
    assert len(_alerts(db, run.run_id)) == first.alerts


def test_a_day_out_of_order_is_refused(db: Session, served: Served) -> None:
    run = start_run(db, date(2026, 12, 23))
    with pytest.raises(ReplayError):
        _play(db, run.run_id, DAYS[1], served)
    db.rollback()


def test_a_reset_starts_a_new_current_run_with_its_own_alerts(
    db: Session, served: Served
) -> None:
    first = start_run(db, date(2026, 12, 23))
    _play(db, first.run_id, DAYS[0], served)
    second = start_run(db, date(2026, 12, 23))
    _play(db, second.run_id, DAYS[0], served)
    db.commit()

    assert current_run(db) == second
    assert db.exec(
        select(BusinessClock).where(col(BusinessClock.is_current))
    ).all() == [second]
    assert len(_alerts(db, first.run_id)) == len(_alerts(db, second.run_id)) > 0


def test_nothing_is_kept_when_the_day_is_not_committed(
    db: Session, served: Served
) -> None:
    run = start_run(db, date(2026, 12, 23))
    db.commit()
    _play(db, run.run_id, DAYS[0], served)
    db.rollback()  # the job failed before commit

    assert _alerts(db, run.run_id) == []
    assert (
        db.exec(select(DriftReportRow).where(DriftReportRow.run_id == run.run_id)).all()
        == []
    )
    db.refresh(run)
    assert run.last_day is None


def test_every_alert_a_day_opens_gets_one_investigator_note(
    db: Session, served: Served
) -> None:
    run = start_run(db, date(2026, 12, 23))
    _play(db, run.run_id, DAYS[0], served)
    db.commit()

    alerts = {a.alert_id: a for a in _alerts(db, run.run_id)}
    notes = list(
        db.exec(
            select(InvestigationNoteRow).where(
                InvestigationNoteRow.run_id == run.run_id
            )
        ).all()
    )
    assert alerts and sorted(n.alert_id for n in notes) == sorted(alerts)
    for row in notes:
        note = row.to_note()
        assert note.provenance_checked
        assert alerts[note.alert_id].account_id == note.facts.account_id
        assert note.summary is note.prompt_version is None

    _play(db, run.run_id, DAYS[0], served)  # played already: no second note
    db.commit()
    again = db.exec(
        select(InvestigationNoteRow).where(InvestigationNoteRow.run_id == run.run_id)
    ).all()
    assert len(again) == len(notes)
