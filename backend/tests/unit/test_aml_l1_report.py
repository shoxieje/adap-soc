"""L1 for #12: the report in words. Synthetic numbers only: no IBM file, no served model."""

from ekyc.risk.aml.l1_report import B1TrainCheck, Summary, markdown
from tests.unit.test_aml_l1 import World
from tests.unit.test_aml_l1_extras import World as ExtrasWorld


def summary(check: B1TrainCheck | None = None) -> Summary:
    core, extras = World().run(), ExtrasWorld().run()
    return {
        **core,
        "numbers": core["numbers"] | extras["numbers"],
        "c1_alerts": extras["c1_alerts"],
        "patterns": extras["patterns"],
        "run_id": "l1-aml-val-test",
        "sources": {
            "dataset": "IBM AML HI-Small (AMLworld), HI-Small_Trans.csv",
            "csv_bytes": 475664283,
            "split": "ibmaml-hismall-split v1",
            "manifest_file": "ibmaml-hismall-split-v1.json",
            "manifest_sha256": "a" * 64,
            "part": "val",
            "part_range": ["2022-09-07T00:00:00", "2022-09-09T00:00:00"],
            "model": "aml-1/r02",
            "model_sha256": "b" * 64,
            "fx_sha256": "c" * 64,
            "c1_threshold": 0.5829714536666871,
            "c1_config": "ekyc/models.yaml",
            "bootstrap": {
                "seed": 1,
                "resamples": 40,
                "level": 0.95,
                "groups": "from_account",
            },
            "git": "abc",
        },
        "b1_train_check": check,
    }


def test_the_report_names_its_sources_and_its_limits() -> None:
    text = markdown(summary())

    assert "Không đạt recall 80%: tối đa 50,00%" in text
    assert "aml-1/r02" in text and "sha256" in text and "seed 1" in text
    for limit in (
        "val không phải tập đánh giá",
        "B1 vừa là mốc so sánh",
        "ACH",
        "AML-FEAT/r01",
    ):
        assert limit in text
    assert "--skip-train-b1" in text
    assert (
        "không xác định" in text
    )  # a perfect model has FAR 0: no ratio, not a huge one
    assert (
        "166,7 [" in text
    )  # flagged per 10,000: a decimal comma, not a thousands point


def test_the_report_has_the_f1_the_alerts_and_the_recall_per_pattern() -> None:
    text = markdown(summary())

    assert "F1 của lớp rửa tiền" in text
    assert (
        "một cảnh báo = các giao dịch bị gắn cờ của một tài khoản gửi trong một ngày"
        in text
    )
    assert "| `fan_out` | 60 |" in text and "| `unpatterned` | 10 |" in text
    assert "`valid`" in text  # how the resamples with no value are handled is said


def test_a_train_check_that_matches_the_log_is_shown_as_matching() -> None:
    check: B1TrainCheck = {
        "transactions": 3248921,
        "laundering": 2530,
        "flagged": 332676,
        "flagged_share": 0.1024,
        "caught": 733,
        "recall": 733 / 2530,
        "false_alarm_rate": 0.1022,
        "reference": {"flagged": 332676, "caught": 733, "recall": 0.2897},
        "matches": True,
    }

    text = markdown(summary(check))

    assert "| 332.676 (10,24%) | 332.676 |" in text  # thousands point, decimal comma
    assert "| Recall | 28,97% | 28,97% |" in text
    assert "Khớp nhật ký | có" in text
    assert "--skip-train-b1" not in text


def test_a_finite_ratio_says_on_how_many_resamples_it_stands() -> None:
    s = summary()
    s["numbers"]["far_ratio_k1"] = {
        "value": 5.9,
        "lo": 4.0,
        "hi": 8.0,
        "valid": 35,
        "resamples": 40,
    }

    text = markdown(s)

    assert "5,9 [4,0; 8,0], trên 35/40 lần lấy mẫu có giá trị" in text


def test_commas_in_the_sources_stay_commas() -> None:
    text = markdown(summary())

    assert (
        "| Dữ liệu | IBM AML HI-Small (AMLworld), HI-Small_Trans.csv, 475.664.283 byte |"
        in text
    )
    assert "(không gồm), 6.000 giao dịch, 100 rửa tiền, 600 tài khoản gửi |" in text
    assert "bootstrap 40 lần, 95%, lấy mẫu theo nhóm from_account" in text


def test_the_run_facts_come_from_the_summary_not_the_text() -> None:
    s = summary()
    s["sources"]["model"] = "aml-1/r09"
    s["sources"]["c1_threshold"] = 0.61234
    text = markdown(s)

    assert "aml-1/r09" in text and "0,6123" in text
    assert "r02" not in text and "0,5830" not in text and "0,5173" not in text


def test_the_test_part_is_not_called_unofficial() -> None:
    s = summary()
    s["sources"]["part"] = "test"
    text = markdown(s)

    assert "số chính thức trên tập test" in text
    assert "không phải số chính thức" not in text
    assert "không phải tập đánh giá" not in text


def test_a_missing_value_is_one_na_and_a_thin_interval_says_so() -> None:
    s = summary()
    s["numbers"]["c1_precision"] = {
        "value": None,
        "lo": None,
        "hi": None,
        "valid": 0,
        "resamples": 40,
    }
    s["numbers"]["recall_fan_out"] = {
        "value": 0.5,
        "lo": None,
        "hi": None,
        "valid": 12,
        "resamples": 40,
    }
    text = markdown(s)

    assert "| Tại ngưỡng C1: precision | n/a |" in text
    assert "n/a [" not in text
    assert "| `fan_out` | 60 | 50,00% [không đủ mẫu: 12/40] |" in text
