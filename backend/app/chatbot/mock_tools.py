"""Executable mock implementations for AML Reviewer Copilot tools (Modules 2A & 2B).

Conforms 100% to `backend/ekyc/contracts/chatbot.py` (Pydantic v2) and is verified directly
inside `make check` by `backend/tests/unit/test_chatbot_contract.py`.

Fixes incorporated from Person 1's codebase audit:
- `review_case.status`: `open | in_review | decided` (replaced invalid `claimed`).
- Unified `alert_rate_pct` = alert_count / total_transactions_monitored * 100 (matches
  `drift_report.alert_rate`), plus `flagged_txn_rate_pct` = flagged_transaction_count / total * 100.
- Consistent `meta` keys on every response (keys always present, `None` when N/A).
- D-049 USD estimate clarity (`*_usd_estimate_fx_v1`, `meta.usd_basis="estimate"`, `meta.fx_sha256`).
- Real `calendar_mode` (`business` shifted by `MOCK_OFFSET_DAYS` vs `file` `2022-09-07..10`).
- No fabricated per-rule transaction count (`flagged_transaction_count=None` for `velocity_rule`).
- `CHECK_ERROR` uses `role="system_flag"`; `PSI_DRIFT_FLAG` / `AML_NETWORK_CLUSTER` marked as catalog IDs.
- Legal citations kept at general law level pending Person 1's verification with official text/link/date.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from app.chatbot import tools_legal

Status = Literal["ok", "empty", "not_found", "error"]

MOCK_RUN_ID = "run_20220910_demo"
MODEL_VERSION = "aml-1/r04"
ACTIVE_THRESHOLD = 0.05291630327701569
PSI_FLAG_THRESHOLD = 0.2
HUB_EXCLUSION_THRESHOLD = 10
FX_VERSION = "fx_v1"
FX_SHA256 = "5d51d0af"
# Shifts IBM AML replay days (2022-09-07..10) onto a realistic business calendar (2026-11-26..29).
MOCK_OFFSET_DAYS = 1541
MOCK_FILE_DATES: tuple[str, ...] = (
    "2022-09-07",
    "2022-09-08",
    "2022-09-09",
    "2022-09-10",
)
MOCK_BUSINESS_DATES: tuple[str, ...] = tuple(
    (date.fromisoformat(d) + timedelta(days=MOCK_OFFSET_DAYS)).isoformat()
    for d in MOCK_FILE_DATES
)

PAYMENT_FORMATS: dict[str, str] = {
    "ACH": "ACH (chuyển khoản tự động)",
    "Bitcoin": "Bitcoin",
    "Cash": "Tiền mặt",
    "Cheque": "Séc",
    "Credit Card": "Thẻ tín dụng",
    "Reinvestment": "Tái đầu tư",
    "Wire": "Chuyển khoản ngân hàng (wire)",
}

FX_UNITS_PER_USD: dict[str, Decimal] = {
    "Australian Dollar": Decimal("1.412800000"),
    "Bitcoin": Decimal("0.00008416079636"),
    "Brazil Real": Decimal("5.646500000"),
    "Canadian Dollar": Decimal("1.319300000"),
    "Euro": Decimal("0.8534000000"),
    "Mexican Peso": Decimal("21.14310000"),
    "Ruble": Decimal("77.80400000"),
    "Rupee": Decimal("73.44400000"),
    "Saudi Riyal": Decimal("3.751099991"),
    "Shekel": Decimal("3.377000000"),
    "Swiss Franc": Decimal("0.9150000002"),
    "UK Pound": Decimal("0.7742000001"),
    "US Dollar": Decimal("1"),
    "Yen": Decimal("105.4000000"),
    "Yuan": Decimal("6.697600003"),
}

VELOCITY_RULE_LABELS: dict[str, str] = {
    "RAPID_FAN_OUT": "Phân tán tiền nhanh",
    "RAPID_FAN_IN": "Tiền dồn về nhanh",
    "BURST_OUT": "Chuyển liên tiếp",
    "PASS_THROUGH": "Chuyển tiếp",
}

_MOCK_DAILY_DATA: dict[str, dict[str, Any]] = {
    "2022-09-07": {
        "txn_count_monitored": 482751,
        "total_alerts": 148,
        "flagged_transaction_count": 219,
        "check_error_alerts": 0,
        "account_ids": [f"70/{100000 + i}" for i in range(148)],
        "avg_score": 0.4126,
        "max_score": 0.9612,
        "score_psi": 0.084,
        "feature_psi": {
            "amount_usd_equiv": 0.041,
            "from_out_degree": 0.052,
            "from_fan_out": 0.049,
            "to_fan_in": 0.063,
            "from_n_txns": 0.058,
        },
        "drift_flagged": False,
        "review_status": {"open": 34, "in_review": 12, "decided": 102},
        "reviewer_outcomes": {"GREEN_dismiss": 58, "AMBER_watch": 27, "RED_lock": 17},
        "cross_currency_txns": 21,
        "by_format": {
            "ACH": {"alerts": 121, "txns": 180, "usd": Decimal("9840200.00")},
            "Wire": {"alerts": 13, "txns": 18, "usd": Decimal("1920500.00")},
            "Bitcoin": {"alerts": 7, "txns": 10, "usd": Decimal("745300.00")},
            "Cheque": {"alerts": 4, "txns": 6, "usd": Decimal("285000.00")},
            "Credit Card": {"alerts": 3, "txns": 5, "usd": Decimal("149000.00")},
            "Cash": {"alerts": 0, "txns": 0, "usd": Decimal("0.00")},
            "Reinvestment": {"alerts": 0, "txns": 0, "usd": Decimal("0.00")},
        },
        "by_currency": {
            "US Dollar": {
                "alerts": 96,
                "txns": 134,
                "exact": Decimal("7620400.00"),
                "usd": Decimal("7620400.00"),
            },
            "Euro": {
                "alerts": 32,
                "txns": 41,
                "exact": Decimal("2315100.00"),
                "usd": Decimal("2712795.88"),
            },
            "UK Pound": {
                "alerts": 15,
                "txns": 19,
                "exact": Decimal("918200.00"),
                "usd": Decimal("1185998.45"),
            },
            "Bitcoin": {
                "alerts": 7,
                "txns": 10,
                "exact": Decimal("62.725000"),
                "usd": Decimal("745300.00"),
            },
            "Yuan": {
                "alerts": 11,
                "txns": 15,
                "exact": Decimal("4524276.00"),
                "usd": Decimal("675505.67"),
            },
        },
        "velocity_hits": {
            "RAPID_FAN_OUT": {
                "alerts": 38,
                "avg_score": 0.5621,
                "usd": Decimal("3890100.00"),
            },
            "PASS_THROUGH": {
                "alerts": 31,
                "avg_score": 0.6104,
                "usd": Decimal("4120400.00"),
            },
            "RAPID_FAN_IN": {
                "alerts": 22,
                "avg_score": 0.5318,
                "usd": Decimal("2105000.00"),
            },
            "BURST_OUT": {
                "alerts": 14,
                "avg_score": 0.4982,
                "usd": Decimal("1340500.00"),
            },
        },
    },
    "2022-09-08": {
        "txn_count_monitored": 482773,
        "total_alerts": 164,
        "flagged_transaction_count": 248,
        "check_error_alerts": 0,
        # 20 accounts overlap with 2022-09-07 so multi-day DISTINCT count < sum of daily alerts
        "account_ids": [f"70/{100128 + i}" for i in range(164)],
        "avg_score": 0.4389,
        "max_score": 0.9784,
        "score_psi": 0.112,
        "feature_psi": {
            "amount_usd_equiv": 0.055,
            "from_out_degree": 0.068,
            "from_fan_out": 0.071,
            "to_fan_in": 0.079,
            "from_n_txns": 0.064,
        },
        "drift_flagged": False,
        "review_status": {"open": 92, "in_review": 18, "decided": 54},
        "reviewer_outcomes": {"GREEN_dismiss": 29, "AMBER_watch": 16, "RED_lock": 9},
        "cross_currency_txns": 29,
        "by_format": {
            "ACH": {"alerts": 134, "txns": 205, "usd": Decimal("11240120.00")},
            "Wire": {"alerts": 14, "txns": 19, "usd": Decimal("2185330.00")},
            "Bitcoin": {"alerts": 8, "txns": 11, "usd": Decimal("890500.00")},
            "Cheque": {"alerts": 5, "txns": 8, "usd": Decimal("342000.00")},
            "Credit Card": {"alerts": 3, "txns": 5, "usd": Decimal("162500.00")},
            "Cash": {"alerts": 0, "txns": 0, "usd": Decimal("0.00")},
            "Reinvestment": {"alerts": 0, "txns": 0, "usd": Decimal("0.00")},
        },
        "by_currency": {
            "US Dollar": {
                "alerts": 108,
                "txns": 152,
                "exact": Decimal("8740200.00"),
                "usd": Decimal("8740200.00"),
            },
            "Euro": {
                "alerts": 36,
                "txns": 48,
                "exact": Decimal("2698500.00"),
                "usd": Decimal("3162057.65"),
            },
            "UK Pound": {
                "alerts": 16,
                "txns": 21,
                "exact": Decimal("1022400.00"),
                "usd": Decimal("1320588.99"),
            },
            "Bitcoin": {
                "alerts": 8,
                "txns": 11,
                "exact": Decimal("74.945200"),
                "usd": Decimal("890500.00"),
            },
            "Yuan": {
                "alerts": 12,
                "txns": 16,
                "exact": Decimal("4735912.00"),
                "usd": Decimal("707103.36"),
            },
        },
        "velocity_hits": {
            "RAPID_FAN_OUT": {
                "alerts": 45,
                "avg_score": 0.5912,
                "usd": Decimal("4650200.00"),
            },
            "PASS_THROUGH": {
                "alerts": 37,
                "avg_score": 0.6345,
                "usd": Decimal("4980300.00"),
            },
            "RAPID_FAN_IN": {
                "alerts": 26,
                "avg_score": 0.5490,
                "usd": Decimal("2410950.00"),
            },
            "BURST_OUT": {
                "alerts": 17,
                "avg_score": 0.5120,
                "usd": Decimal("1520000.00"),
            },
        },
    },
    "2022-09-09": {
        "txn_count_monitored": 654467,
        "total_alerts": 212,
        "flagged_transaction_count": 324,
        "check_error_alerts": 2,
        "account_ids": [f"70/{100270 + i}" for i in range(212)],
        "avg_score": 0.4715,
        "max_score": 0.9891,
        "score_psi": 0.236,
        "feature_psi": {
            "amount_usd_equiv": 0.142,
            "from_out_degree": 0.218,
            "from_fan_out": 0.205,
            "to_fan_in": 0.161,
            "from_n_txns": 0.189,
        },
        "drift_flagged": True,
        "review_status": {"open": 176, "in_review": 21, "decided": 15},
        "reviewer_outcomes": {"GREEN_dismiss": 7, "AMBER_watch": 5, "RED_lock": 3},
        "cross_currency_txns": 41,
        "by_format": {
            "ACH": {"alerts": 175, "txns": 269, "usd": Decimal("15420800.00")},
            "Wire": {"alerts": 17, "txns": 24, "usd": Decimal("3110200.00")},
            "Bitcoin": {"alerts": 11, "txns": 16, "usd": Decimal("1420000.00")},
            "Cheque": {"alerts": 5, "txns": 8, "usd": Decimal("395000.00")},
            "Credit Card": {"alerts": 3, "txns": 5, "usd": Decimal("184000.00")},
            "Cash": {"alerts": 1, "txns": 2, "usd": Decimal("62000.00")},
            "Reinvestment": {"alerts": 0, "txns": 0, "usd": Decimal("0.00")},
        },
        "by_currency": {
            "US Dollar": {
                "alerts": 136,
                "txns": 196,
                "exact": Decimal("11980000.00"),
                "usd": Decimal("11980000.00"),
            },
            "Euro": {
                "alerts": 47,
                "txns": 62,
                "exact": Decimal("3680400.00"),
                "usd": Decimal("4312631.83"),
            },
            "UK Pound": {
                "alerts": 21,
                "txns": 27,
                "exact": Decimal("1462000.00"),
                "usd": Decimal("1888400.93"),
            },
            "Bitcoin": {
                "alerts": 11,
                "txns": 16,
                "exact": Decimal("119.508300"),
                "usd": Decimal("1420000.00"),
            },
            "Yuan": {
                "alerts": 17,
                "txns": 23,
                "exact": Decimal("6637100.00"),
                "usd": Decimal("990967.24"),
            },
        },
        "velocity_hits": {
            "RAPID_FAN_OUT": {
                "alerts": 64,
                "avg_score": 0.6240,
                "usd": Decimal("6720500.00"),
            },
            "PASS_THROUGH": {
                "alerts": 52,
                "avg_score": 0.6588,
                "usd": Decimal("6910200.00"),
            },
            "RAPID_FAN_IN": {
                "alerts": 34,
                "avg_score": 0.5812,
                "usd": Decimal("3320100.00"),
            },
            "BURST_OUT": {
                "alerts": 25,
                "avg_score": 0.5405,
                "usd": Decimal("2190200.00"),
            },
        },
    },
    "2022-09-10": {
        "txn_count_monitored": 208325,
        "total_alerts": 96,
        "flagged_transaction_count": 141,
        "check_error_alerts": 0,
        "account_ids": [f"70/{100460 + i}" for i in range(96)],
        "avg_score": 0.4510,
        "max_score": 0.9540,
        "score_psi": 0.164,
        "feature_psi": {
            "amount_usd_equiv": 0.092,
            "from_out_degree": 0.138,
            "from_fan_out": 0.144,
            "to_fan_in": 0.119,
            "from_n_txns": 0.125,
        },
        "drift_flagged": False,
        "review_status": {"open": 88, "in_review": 8, "decided": 0},
        "reviewer_outcomes": {"GREEN_dismiss": 0, "AMBER_watch": 0, "RED_lock": 0},
        "cross_currency_txns": 17,
        "by_format": {
            "ACH": {"alerts": 79, "txns": 116, "usd": Decimal("6840000.00")},
            "Wire": {"alerts": 8, "txns": 11, "usd": Decimal("1390500.00")},
            "Bitcoin": {"alerts": 5, "txns": 8, "usd": Decimal("625000.00")},
            "Cheque": {"alerts": 2, "txns": 3, "usd": Decimal("145000.00")},
            "Credit Card": {"alerts": 2, "txns": 3, "usd": Decimal("98500.00")},
            "Cash": {"alerts": 0, "txns": 0, "usd": Decimal("0.00")},
            "Reinvestment": {"alerts": 0, "txns": 0, "usd": Decimal("0.00")},
        },
        "by_currency": {
            "US Dollar": {
                "alerts": 62,
                "txns": 86,
                "exact": Decimal("5290000.00"),
                "usd": Decimal("5290000.00"),
            },
            "Euro": {
                "alerts": 19,
                "txns": 26,
                "exact": Decimal("1580000.00"),
                "usd": Decimal("1851417.86"),
            },
            "UK Pound": {
                "alerts": 9,
                "txns": 12,
                "exact": Decimal("650000.00"),
                "usd": Decimal("839576.34"),
            },
            "Bitcoin": {
                "alerts": 5,
                "txns": 8,
                "exact": Decimal("52.600500"),
                "usd": Decimal("625000.00"),
            },
            "Yuan": {
                "alerts": 7,
                "txns": 9,
                "exact": Decimal("3301960.00"),
                "usd": Decimal("493005.80"),
            },
        },
        "velocity_hits": {
            "RAPID_FAN_OUT": {
                "alerts": 29,
                "avg_score": 0.6020,
                "usd": Decimal("2980000.00"),
            },
            "PASS_THROUGH": {
                "alerts": 24,
                "avg_score": 0.6295,
                "usd": Decimal("3120500.00"),
            },
            "RAPID_FAN_IN": {
                "alerts": 16,
                "avg_score": 0.5640,
                "usd": Decimal("1490000.00"),
            },
            "BURST_OUT": {
                "alerts": 11,
                "avg_score": 0.5210,
                "usd": Decimal("980000.00"),
            },
        },
    },
}

_MOCK_SHAP_REASON_STATS: list[dict[str, Any]] = [
    {
        "reason_code": "PAYMENT_FORMAT",
        "group": "payment_format",
        "label_vi": "Hình thức thanh toán: ACH (chuyển khoản tự động)",
        "share_ratio": 0.78,
        "avg_positive_shap": 1.425,
    },
    {
        "reason_code": "PASS_THROUGH_DAYS",
        "group": "activity",
        "label_vi": "Tỷ lệ tiền vào và tiền ra trong ba ngày",
        "share_ratio": 0.54,
        "avg_positive_shap": 1.184,
    },
    {
        "reason_code": "FAN_OUT_DAYS",
        "group": "counterparty",
        "label_vi": "Số tài khoản đã chuyển đến trong ba ngày",
        "share_ratio": 0.46,
        "avg_positive_shap": 0.962,
    },
    {
        "reason_code": "SHORT_CYCLE",
        "group": "graph",
        "label_vi": "Độ dài vòng chuyển tiền ngắn nhất",
        "share_ratio": 0.31,
        "avg_positive_shap": 0.895,
    },
    {
        "reason_code": "SENT_TODAY_SHARE",
        "group": "activity",
        "label_vi": "Phần tiền gửi trong ngày so với ba ngày",
        "share_ratio": 0.28,
        "avg_positive_shap": 0.742,
    },
    {
        "reason_code": "CROSS_CURRENCY",
        "group": "currency",
        "label_vi": "Tỷ lệ giao dịch đổi tiền tệ",
        "share_ratio": 0.19,
        "avg_positive_shap": 0.618,
    },
]

_MOCK_NETWORK_CLUSTERS: list[dict[str, Any]] = [
    {
        "cluster_id": "70/100428660",
        "max_score": 0.9891,
        "alert_count": 6,
        "node_count": 14,
        "edge_count": 19,
        "total_amount_usd_estimate_fx_v1": "3420800.00",
        "top_reason_codes": ["PASS_THROUGH", "RAPID_FAN_OUT", "SHORT_CYCLE"],
        "top_reason_names_vi": [
            "Chuyển tiếp",
            "Phân tán tiền nhanh",
            "Độ dài vòng chuyển tiền ngắn nhất",
        ],
    },
    {
        "cluster_id": "12/800912441",
        "max_score": 0.9612,
        "alert_count": 4,
        "node_count": 9,
        "edge_count": 11,
        "total_amount_usd_estimate_fx_v1": "1985400.00",
        "top_reason_codes": ["RAPID_FAN_IN", "PASS_THROUGH_DAYS", "PAYMENT_FORMAT"],
        "top_reason_names_vi": [
            "Tiền dồn về nhanh",
            "Tỷ lệ tiền vào và tiền ra trong ba ngày; Tỷ lệ tiền vào và tiền ra trong năm ngày",
            "Hình thức thanh toán: ACH (chuyển khoản tự động); Hình thức thanh toán: Bitcoin; Hình thức thanh toán: tiền mặt; Hình thức thanh toán: séc; Hình thức thanh toán: thẻ tín dụng; Hình thức thanh toán: tái đầu tư; Hình thức thanh toán: chuyển khoản ngân hàng (wire)",
        ],
    },
    {
        "cluster_id": "20/331049210",
        "max_score": 0.9145,
        "alert_count": 3,
        "node_count": 8,
        "edge_count": 9,
        "total_amount_usd_estimate_fx_v1": "1240500.00",
        "top_reason_codes": ["BURST_OUT", "MANY_PATHS_OUT", "CROSS_CURRENCY"],
        "top_reason_names_vi": [
            "Chuyển liên tiếp",
            "Số trung gian nhiều nhất, chiều ra",
            "Tỷ lệ giao dịch đổi tiền tệ",
        ],
    },
    {
        "cluster_id": "11/504118902",
        "max_score": 0.8720,
        "alert_count": 2,
        "node_count": 5,
        "edge_count": 5,
        "total_amount_usd_estimate_fx_v1": "890250.00",
        "top_reason_codes": ["RAPID_FAN_OUT", "SENT_TODAY_SHARE", "PAYMENT_FORMAT"],
        "top_reason_names_vi": [
            "Phân tán tiền nhanh",
            "Phần tiền gửi trong ngày so với ba ngày; Phần tiền gửi trong ngày so với năm ngày",
            "Hình thức thanh toán: ACH (chuyển khoản tự động); Hình thức thanh toán: Bitcoin; Hình thức thanh toán: tiền mặt; Hình thức thanh toán: séc; Hình thức thanh toán: thẻ tín dụng; Hình thức thanh toán: tái đầu tư; Hình thức thanh toán: chuyển khoản ngân hàng (wire)",
        ],
    },
    {
        "cluster_id": "70/209881734",
        "max_score": 0.8190,
        "alert_count": 1,
        "node_count": 4,
        "edge_count": 3,
        "total_amount_usd_estimate_fx_v1": "415000.00",
        "top_reason_codes": ["PASS_THROUGH", "MULTI_CURRENCY", "PAYMENT_FORMAT"],
        "top_reason_names_vi": [
            "Chuyển tiếp",
            "Số loại tiền tệ",
            "Hình thức thanh toán: ACH (chuyển khoản tự động); Hình thức thanh toán: Bitcoin; Hình thức thanh toán: tiền mặt; Hình thức thanh toán: séc; Hình thức thanh toán: thẻ tín dụng; Hình thức thanh toán: tái đầu tư; Hình thức thanh toán: chuyển khoản ngân hàng (wire)",
        ],
    },
]

_AML_RULES_CATALOG: dict[str, dict[str, Any]] = {
    "T1": {
        "rule_id": "T1",
        "name_vi": "Chính sách kích hoạt cảnh báo rửa tiền (Policy T1)",
        "category": "policy",
        "role": "alert_trigger",
        "threshold_summary": "score >= 0.05291630327701569 (aml-1/r04, FAR 0.1% trên val)",
        "exact_logic": (
            "Mở 1 cảnh báo AML (alert) và hồ sơ thẩm định HITL (review_case) cho mỗi tài khoản gửi "
            "trong cửa sổ 24 giờ khi mô hình #12 (XGBoost aml-1/r04) chấm điểm xác suất score >= "
            "c1_threshold (0.05291630327701569, chọn tại Validation FAR 0.1%, Recall 61.2%, AP 0.604). "
            "Theo nguyên tắc D-008, T1 không bao giờ tự động khóa tài khoản; chỉ chuyên viên thẩm định "
            "mới có quyền ra quyết định dismiss (GREEN), watch (AMBER) hoặc lock (RED)."
        ),
        "parameters": {
            "model_version": MODEL_VERSION,
            "c1_threshold": ACTIVE_THRESHOLD,
            "validation_far_pct": 0.1,
            "validation_recall_pct": 61.2,
            "validation_ap": 0.604,
            "scoring_window": "24h calendar day [00:00, 24:00)",
        },
        "source_code_ref": "backend/ekyc/policy/engine.py::transaction_alert & backend/ekyc/models.yaml",
        "reviewer_guidance": (
            "Ưu tiên xử lý các cảnh báo có điểm rủi ro cao nhất hoặc gắn cờ CHECK_ERROR. Kết hợp xem "
            "velocity_rule_hits, các mã lý do TreeSHAP và bản đồ mạng lưới cụm tài khoản trước khi quyết định."
        ),
        "auto_locks_account": False,
    },
    "CHECK_ERROR": {
        "rule_id": "CHECK_ERROR",
        "name_vi": "Cờ cảnh báo lỗi chấm điểm mô hình #12",
        "category": "policy",
        "role": "error_flag",
        "threshold_summary": "score is None hoặc không hữu hạn / lỗi tải model (MODEL_MISSING, MODEL_HASH_MISMATCH...)",
        "exact_logic": (
            "Khi mô hình #12 gặp lỗi kỹ thuật (thiếu tệp model.json, sai mã băm SHA-256 được ghim, "
            "không đọc được tệp hoặc trả về NaN/inf), chính sách T1 vẫn mở cảnh báo với flag='CHECK_ERROR', "
            "score=null và error_reasons chi tiết, xếp lên đầu hàng đợi để không bao giờ bỏ lọt giao dịch."
        ),
        "parameters": {
            "flag": "CHECK_ERROR",
            "possible_error_reasons": [
                "MODEL_MISSING",
                "MODEL_HASH_MISMATCH",
                "MODEL_UNREADABLE",
            ],
        },
        "source_code_ref": "backend/ekyc/policy/engine.py::transaction_alert & backend/ekyc/contracts/alert.py",
        "reviewer_guidance": (
            "Kiểm tra trường error_reasons và thông báo đội vận hành mô hình nếu lỗi tái diễn; "
            "kiểm tra thủ công các giao dịch đính kèm trong cảnh báo."
        ),
        "auto_locks_account": False,
    },
    "RAPID_FAN_OUT": {
        "rule_id": "RAPID_FAN_OUT",
        "name_vi": "Phân tán tiền nhanh",
        "category": "velocity",
        "role": "feature_and_evidence",
        "threshold_summary": ">= 5 tài khoản nhận khác nhau trong 1 giờ",
        "exact_logic": (
            "Trong 1 khung giờ đồng hồ [hh:00, hh+1:00), tài khoản gửi (from_account) chuyển tiền đến "
            "từ 5 tài khoản khác nhau trở lên (RAPID_FAN_OUT_MIN = 5). Loại trừ giao dịch tự chuyển "
            "(from_account != to_account). Là đặc trưng nhị phân (0/1) của mô hình #12 và bằng chứng "
            "trong alert.velocity_rule_hits, không tự kích hoạt cảnh báo độc lập."
        ),
        "parameters": {
            "RAPID_FAN_OUT_MIN": 5,
            "window": "1 clock hour [hh:00, hh+1:00)",
            "self_transfer_excluded": True,
        },
        "source_code_ref": "backend/ekyc/risk/aml/rules.py & backend/ekyc/risk/aml/labels.py",
        "reviewer_guidance": (
            "Đối chiếu danh sách tài khoản nhận để kiểm tra mối quan hệ đối tác và mục đích phân bổ dòng tiền."
        ),
        "auto_locks_account": False,
    },
    "RAPID_FAN_IN": {
        "rule_id": "RAPID_FAN_IN",
        "name_vi": "Tiền dồn về nhanh",
        "category": "velocity",
        "role": "feature_and_evidence",
        "threshold_summary": ">= 3 tài khoản gửi khác nhau trong 1 giờ",
        "exact_logic": (
            "Trong 1 khung giờ đồng hồ [hh:00, hh+1:00), tài khoản nhận (to_account) nhận tiền từ "
            "từ 3 tài khoản khác nhau trở lên (RAPID_FAN_IN_MIN = 3). Loại trừ giao dịch tự chuyển."
        ),
        "parameters": {
            "RAPID_FAN_IN_MIN": 3,
            "window": "1 clock hour [hh:00, hh+1:00)",
            "self_transfer_excluded": True,
        },
        "source_code_ref": "backend/ekyc/risk/aml/rules.py & backend/ekyc/risk/aml/labels.py",
        "reviewer_guidance": (
            "Kiểm tra tài khoản nhận trong counterparty_account_ids và đối chiếu xem dòng tiền có tiếp tục đi ra ngay sau đó không."
        ),
        "auto_locks_account": False,
    },
    "BURST_OUT": {
        "rule_id": "BURST_OUT",
        "name_vi": "Chuyển liên tiếp",
        "category": "velocity",
        "role": "feature_and_evidence",
        "threshold_summary": ">= 10 giao dịch gửi đi trong 1 giờ",
        "exact_logic": (
            "Trong 1 khung giờ đồng hồ [hh:00, hh+1:00), tài khoản gửi thực hiện từ 10 giao dịch trở lên "
            "sang các tài khoản khác (BURST_OUT_MIN = 10). Loại trừ giao dịch tự chuyển."
        ),
        "parameters": {
            "BURST_OUT_MIN": 10,
            "window": "1 clock hour [hh:00, hh+1:00)",
            "self_transfer_excluded": True,
        },
        "source_code_ref": "backend/ekyc/risk/aml/rules.py & backend/ekyc/risk/aml/labels.py",
        "reviewer_guidance": (
            "Đối chiếu tần suất và quy mô từng giao dịch trong giờ với lịch sử giao dịch bình thường của tài khoản."
        ),
        "auto_locks_account": False,
    },
    "PASS_THROUGH": {
        "rule_id": "PASS_THROUGH",
        "name_vi": "Chuyển tiếp",
        "category": "velocity",
        "role": "feature_and_evidence",
        "threshold_summary": "Tổng tiền gửi đi bằng 90%–110% tổng tiền đã nhận trong 1 giờ (cent USD, fx_v1)",
        "exact_logic": (
            "Trong 1 khung giờ đồng hồ [hh:00, hh+1:00), tài khoản gửi có nhận tiền từ các tài khoản khác "
            "(received > 0) và tổng tiền gửi đi cho các tài khoản khác nằm trong khoảng 90% đến 110% "
            "(PASS_THROUGH_TENTHS = (9, 11)) tổng tiền đã nhận, tính chính xác theo cent USD nguyên qua fx_v1. "
            "Loại trừ giao dịch tự chuyển."
        ),
        "parameters": {
            "PASS_THROUGH_TENTHS": [9, 11],
            "ratio_range_pct": "90% - 110%",
            "fx_version": FX_VERSION,
            "window": "1 clock hour [hh:00, hh+1:00)",
        },
        "source_code_ref": "backend/ekyc/risk/aml/rules.py & backend/ekyc/risk/aml/labels.py",
        "reviewer_guidance": (
            "Đối chiếu tài khoản nguồn và đích trong cửa sổ 1 giờ, kiểm tra kênh thanh toán và liên kết cụm mạng lưới."
        ),
        "auto_locks_account": False,
    },
    "PSI_DRIFT_FLAG": {
        "rule_id": "PSI_DRIFT_FLAG",
        "name_vi": "Cảnh báo trôi phân phối dữ liệu / điểm (PSI)",
        "category": "drift",
        "role": "monitoring_flag",
        "threshold_summary": "PSI > 0.2 trên score_psi hoặc 1 trong 5 DRIFT_FEATURES",
        "exact_logic": (
            "Hàng ngày tính Population Stability Index (10 bin phân vị so với baseline tập train, làm mượt "
            "EPS = 1e-6) cho score_psi và 5 đặc trưng DRIFT_FEATURES: amount_usd_equiv, from_out_degree, "
            "from_fan_out, to_fan_in, from_n_txns. Gắn cờ drift_report.flagged = true khi bất kỳ PSI nào > 0.2."
        ),
        "parameters": {
            "PSI_FLAG_THRESHOLD": PSI_FLAG_THRESHOLD,
            "DEFAULT_BINS": 10,
            "EPS": 1e-6,
            "DRIFT_FEATURES": [
                "amount_usd_equiv",
                "from_out_degree",
                "from_fan_out",
                "to_fan_in",
                "from_n_txns",
            ],
        },
        "source_code_ref": "[catalog_id] backend/ekyc/risk/drift/psi.py (PSI_FLAG_THRESHOLD=0.2)",
        "reviewer_guidance": (
            "Khi cờ drift bật, theo dõi đặc trưng nào vượt ngưỡng 0.2 và báo đội mô hình xem xét đánh giá lại."
        ),
        "auto_locks_account": False,
    },
    "AML_NETWORK_CLUSTER": {
        "rule_id": "AML_NETWORK_CLUSTER",
        "name_vi": "Gom cụm mạng lưới cảnh báo rửa tiền",
        "category": "network",
        "role": "network_grouping",
        "threshold_summary": "Thành phần liên thông cảnh báo mở; loại trừ đối tác hub > 10 tài khoản cảnh báo",
        "exact_logic": (
            "Gom các cảnh báo đang mở (review_case.status != 'decided') thành cụm liên thông khi một "
            "tài khoản cảnh báo chuyển tiền trực tiếp cho tài khoản cảnh báo khác, hoặc hai tài khoản cảnh báo "
            "cùng giao dịch với 1 đối tác trung gian chung có số liên kết <= 10 (HUB = 10)."
        ),
        "parameters": {"HUB": HUB_EXCLUSION_THRESHOLD, "TOP_FEATURES": 3},
        "source_code_ref": "[catalog_id] backend/app/aml_network.py (HUB=10)",
        "reviewer_guidance": (
            "Xem toàn cụm trên màn hình 'Rửa tiền' (/network) để đối chiếu các tài khoản có giao dịch liên thông."
        ),
        "auto_locks_account": False,
    },
    "SHORT_CYCLE": {
        "rule_id": "SHORT_CYCLE",
        "name_vi": "Độ dài vòng chuyển tiền ngắn nhất",
        "category": "model_reason",
        "role": "shap_reason_code",
        "threshold_summary": "Vòng khép kín độ dài 2–4 bước trong cùng ngày (0 nếu không có vòng)",
        "exact_logic": (
            "Đặc trưng đồ thị trong ngày (cycle_len, D-042, CAP = 50 láng giềng/nút): đo độ dài từ 2 đến 4 "
            "của vòng chuyển tiền ngắn nhất đưa tiền từ tài khoản nhận quay lại tài khoản gửi trong ngày; 0 nếu không có."
        ),
        "parameters": {"cycle_lengths_detected": [2, 3, 4], "neighbor_cap": 50},
        "source_code_ref": "backend/ekyc/risk/aml/graph_features.py & backend/ekyc/risk/aml/labels.py",
        "reviewer_guidance": (
            "Kiểm tra các mắt xích trung gian trên bản đồ dòng tiền để xem có vòng chuyển tiền quay lại hay không."
        ),
        "auto_locks_account": False,
    },
    "PASS_THROUGH_DAYS": {
        "rule_id": "PASS_THROUGH_DAYS",
        "name_vi": "Tỷ lệ tiền vào và tiền ra trong nhiều ngày",
        "category": "model_reason",
        "role": "shap_reason_code",
        "threshold_summary": "min(tổng gửi, tổng nhận) / max(tổng gửi, tổng nhận) trong cửa sổ 3 ngày",
        "exact_logic": (
            "Đặc trưng đa ngày (pass_through_ratio_3d): tỷ lệ giữa giá trị nhỏ hơn và lớn hơn trong tổng "
            "tiền nhận và tổng tiền gửi của tài khoản trong 3 ngày gần nhất (không tính tự chuyển)."
        ),
        "parameters": {
            "lookback_days_active_model": 3,
            "formula": "min(out_usd, in_usd) / max(out_usd, in_usd)",
        },
        "source_code_ref": "backend/ekyc/risk/aml/multiday.py & backend/ekyc/risk/aml/labels.py",
        "reviewer_guidance": (
            "Đối chiếu tổng dòng tiền vào–ra qua nhiều ngày kết hợp với các cảnh báo trong cùng cụm."
        ),
        "auto_locks_account": False,
    },
    "SENT_TODAY_SHARE": {
        "rule_id": "SENT_TODAY_SHARE",
        "name_vi": "Phần tiền gửi trong ngày so với nhiều ngày",
        "category": "model_reason",
        "role": "shap_reason_code",
        "threshold_summary": "out_amount_today / out_amount_3d",
        "exact_logic": (
            "Đặc trưng đa ngày (out_burst_share_3d): tỷ trọng tổng tiền tài khoản gửi đi trong ngày "
            "trên tổng tiền đã gửi trong 3 ngày gần nhất."
        ),
        "parameters": {"lookback_days_active_model": 3},
        "source_code_ref": "backend/ekyc/risk/aml/multiday.py & backend/ekyc/risk/aml/labels.py",
        "reviewer_guidance": (
            "Kiểm tra lịch sử hoạt động những ngày trước để đối chiếu biến động dòng tiền gửi ra trong ngày."
        ),
        "auto_locks_account": False,
    },
    "CROSS_CURRENCY": {
        "rule_id": "CROSS_CURRENCY",
        "name_vi": "Tỷ lệ giao dịch đổi tiền tệ",
        "category": "model_reason",
        "role": "shap_reason_code",
        "threshold_summary": "Tỷ lệ giao dịch trong ngày có payment_currency != receiving_currency",
        "exact_logic": (
            "Đo tỷ lệ giao dịch của tài khoản trong cửa sổ 24h có loại tiền thanh toán khác loại tiền nhận."
        ),
        "parameters": {"supported_currencies_count": 15, "fx_version": FX_VERSION},
        "source_code_ref": "backend/ekyc/risk/aml/features.py & backend/ekyc/risk/aml/labels.py",
        "reviewer_guidance": (
            "Đối chiếu cặp tiền tệ chuyển đổi và kênh thanh toán với hoạt động giao dịch xuyên biên giới của tài khoản."
        ),
        "auto_locks_account": False,
    },
    "PAYMENT_FORMAT": {
        "rule_id": "PAYMENT_FORMAT",
        "name_vi": "Hình thức thanh toán của giao dịch",
        "category": "model_reason",
        "role": "shap_reason_code",
        "threshold_summary": "7 kênh: ACH, Bitcoin, Cash, Cheque, Credit Card, Reinvestment, Wire",
        "exact_logic": (
            "Biến chỉ báo one-hot cho 7 kênh thanh toán chuẩn trong bank_transaction.payment_format."
        ),
        "parameters": {"payment_formats": list(PAYMENT_FORMATS.keys())},
        "source_code_ref": "backend/ekyc/risk/aml/features.py & frontend/src/components/Model/aml-r04.json",
        "reviewer_guidance": (
            "Đánh giá kênh thanh toán kết hợp với hành vi đối tác, tốc độ và quy mô dòng tiền thay vì xét riêng lẻ."
        ),
        "auto_locks_account": False,
    },
}

_BANKING_GLOSSARY: dict[str, dict[str, Any]] = {
    "smurfing": {
        "term_id": "smurfing",
        "aliases": ["structuring", "chia nho giao dich", "chia nhỏ giao dịch", "smurf"],
        "term_vi": "Chia nhỏ giao dịch (Smurfing / Structuring)",
        "term_en": "Smurfing / Structuring",
        "definition_vi": (
            "Kỹ thuật chia một khoản tiền lớn thành nhiều giao dịch nhỏ hơn hoặc phân tán qua nhiều tài khoản "
            "nhằm che giấu quy mô thực của dòng tiền hoặc né tránh ngưỡng báo cáo giao dịch có giá trị lớn."
        ),
        "relevance_in_system": (
            "Trong hệ thống, hành vi này thường gắn với các chỉ báo BURST_OUT (>= 10 giao dịch gửi/giờ), "
            "RAPID_FAN_OUT (>= 5 tài khoản nhận/giờ), RAPID_FAN_IN (>= 3 tài khoản gửi/giờ) và đặc trưng đồ thị MANY_PATHS_OUT."
        ),
        "related_rule_ids": ["BURST_OUT", "RAPID_FAN_OUT", "RAPID_FAN_IN", "T1"],
        "standard_reference": "Luật Phòng, chống rửa tiền Việt Nam hiện hành & FATF Recommendations (đang rà soát trích dẫn chi tiết theo văn bản mới nhất)",
    },
    "large_value_txn": {
        "term_id": "large_value_txn",
        "aliases": [
            "giao dich gia tri lon",
            "giao dịch giá trị lớn",
            "giao dịch có giá trị lớn",
            "ctr",
        ],
        "term_vi": "Giao dịch có giá trị lớn phải báo cáo (Large-Value Transaction / CTR)",
        "term_en": "Large-Value Transaction Reporting (CTR)",
        "definition_vi": (
            "Giao dịch có giá trị vượt mức quy định của cơ quan quản lý mà tổ chức tài chính có trách nhiệm "
            "báo cáo định kỳ dựa trên ngưỡng số tiền, phân biệt với báo cáo giao dịch đáng ngờ (STR) dựa trên dấu hiệu hành vi."
        ),
        "relevance_in_system": (
            "Dữ liệu IBM AML HI-Small gồm 15 loại tiền tệ gốc (không dùng VND); hệ thống lưu nguyên tệ dạng Decimal "
            "và hiển thị ước tính quy đổi USD qua fx_v1 (D-049). Chính sách T1 chấm điểm hành vi tổng hợp bằng mô hình #12."
        ),
        "related_rule_ids": ["T1", "CROSS_CURRENCY"],
        "standard_reference": "Luật Phòng, chống rửa tiền Việt Nam hiện hành & văn bản hướng dẫn của NHNN (chờ gắn link + ngày hiệu lực chính thức)",
    },
    "layering": {
        "term_id": "layering",
        "aliases": [
            "phan lop",
            "phân lớp",
            "quay vong tien",
            "round tripping",
            "scatter gather",
        ],
        "term_vi": "Phân lớp dòng tiền (Layering)",
        "term_en": "Layering",
        "definition_vi": (
            "Giai đoạn thực hiện chuỗi giao dịch chuyển khoản qua nhiều tài khoản, nhiều kênh hoặc nhiều loại tiền tệ "
            "nhằm làm phức tạp hóa đường đi và che giấu nguồn gốc dòng tiền."
        ),
        "relevance_in_system": (
            "Hệ thống theo dõi dấu hiệu liên quan qua PASS_THROUGH (1 giờ), PASS_THROUGH_DAYS (3 ngày), "
            "SHORT_CYCLE (vòng khép kín 2–4 bước), CROSS_CURRENCY và cụm mạng lưới AML_NETWORK_CLUSTER."
        ),
        "related_rule_ids": [
            "PASS_THROUGH",
            "PASS_THROUGH_DAYS",
            "SHORT_CYCLE",
            "CROSS_CURRENCY",
            "AML_NETWORK_CLUSTER",
        ],
        "standard_reference": "Khung phân tích rửa tiền 3 giai đoạn (Placement - Layering - Integration)",
    },
    "mule_account": {
        "term_id": "mule_account",
        "aliases": [
            "mule",
            "tai khoan trung gian",
            "tài khoản trung gian",
            "money mule",
        ],
        "term_vi": "Tài khoản trung gian nhận/chuyển tiền hộ (Money Mule Account)",
        "term_en": "Money Mule Account",
        "definition_vi": (
            "Tài khoản đóng vai trò trung chuyển để nhận tiền từ một hoặc nhiều nguồn rồi nhanh chóng "
            "chuyển tiếp sang tài khoản khác nhằm che giấu người thụ hưởng cuối cùng."
        ),
        "relevance_in_system": (
            "Thường kích hoạt đồng thời RAPID_FAN_IN và PASS_THROUGH (1 giờ) hoặc PASS_THROUGH_DAYS (3 ngày). "
            "Với RAPID_FAN_IN, cần kiểm tra kỹ tài khoản nhận trong alert.counterparty_account_ids."
        ),
        "related_rule_ids": ["RAPID_FAN_IN", "PASS_THROUGH", "PASS_THROUGH_DAYS"],
        "standard_reference": "Tài liệu nghiệp vụ AML về tài khoản trung gian (Money Mule)",
    },
    "str": {
        "term_id": "str",
        "aliases": [
            "bao cao giao dich dang ngo",
            "báo cáo giao dịch đáng ngờ",
            "sar",
            "suspicious transaction report",
        ],
        "term_vi": "Báo cáo giao dịch đáng ngờ (STR / SAR)",
        "term_en": "Suspicious Transaction Report (STR)",
        "definition_vi": (
            "Báo cáo tổ chức tài chính gửi cơ quan phòng chống rửa tiền có thẩm quyền khi phát hiện giao dịch "
            "có dấu hiệu đáng ngờ liên quan đến rửa tiền hoặc tài trợ khủng bố."
        ),
        "relevance_in_system": (
            "Cảnh báo T1 là bước sàng lọc đầu vào cho chuyên viên thẩm định (HITL); chỉ sau khi thẩm định viên "
            "kiểm tra chứng cứ mới phục vụ quy trình tuân thủ và báo cáo nội bộ."
        ),
        "related_rule_ids": ["T1", "AML_NETWORK_CLUSTER"],
        "standard_reference": "Luật Phòng, chống rửa tiền Việt Nam hiện hành & FATF Recommendations (chờ gắn link + ngày hiệu lực chính thức)",
    },
    "treeshap": {
        "term_id": "treeshap",
        "aliases": ["shap", "giai thich mo hinh", "feature contribution", "log-odds"],
        "term_vi": "Giải thích đóng góp đặc trưng TreeSHAP",
        "term_en": "TreeSHAP Feature Attribution",
        "definition_vi": (
            "Phương pháp phân tách điểm dự đoán (log-odds) của mô hình XGBoost thành phần đóng góp của từng "
            "đặc trưng đầu vào (dương làm tăng điểm rủi ro, âm làm giảm điểm)."
        ),
        "relevance_in_system": (
            "Lưu trong alert.explanation và ánh xạ sang nhãn tiếng Việt qua ekyc/risk/aml/reasons.py. "
            "TreeSHAP chỉ giải thích dự đoán của mô hình, không phải kết luận về hành vi tài khoản."
        ),
        "related_rule_ids": [
            "T1",
            "SHORT_CYCLE",
            "PASS_THROUGH_DAYS",
            "PAYMENT_FORMAT",
        ],
        "standard_reference": "backend/ekyc/risk/aml/model.py & backend/ekyc/risk/aml/reasons.py",
    },
    "fx_v1": {
        "term_id": "fx_v1",
        "aliases": [
            "ty gia",
            "tỷ giá",
            "quy doi usd",
            "quy đổi usd",
            "currency conversion",
        ],
        "term_vi": "Bảng tỷ giá đóng băng fx_v1",
        "term_en": "Frozen Exchange Rate Table (fx_v1)",
        "definition_vi": (
            "Bảng tỷ giá cố định cho 15 loại tiền tệ so với US Dollar suy diễn từ tập huấn luyện IBM AML "
            "và ghim mã băm SHA-256."
        ),
        "relevance_in_system": (
            "Dùng để tạo ước tính quy đổi USD đặt cạnh số nguyên tệ Decimal (D-049) và tính luật PASS_THROUGH theo cent USD."
        ),
        "related_rule_ids": ["PASS_THROUGH", "CROSS_CURRENCY"],
        "standard_reference": "data/manifests/fx-v1.json, backend/ekyc/risk/aml/fx.py & D-049",
    },
    "hitl_alert_actions": {
        "term_id": "hitl_alert_actions",
        "aliases": [
            "dismiss",
            "watch",
            "lock",
            "bo qua",
            "theo doi",
            "khoa tai khoan",
            "hanh dong tham dinh",
        ],
        "term_vi": "Ba hành động thẩm định cảnh báo AML (HITL Actions)",
        "term_en": "HITL Alert Reviewer Actions (dismiss / watch / lock)",
        "definition_vi": (
            "Ba quyết định của chuyên viên thẩm định trên cảnh báo AML: Bỏ qua (dismiss -> GREEN), "
            "Theo dõi (watch -> AMBER, bắt buộc ghi lý do), Khóa tài khoản (lock -> RED, bắt buộc ghi lý do)."
        ),
        "relevance_in_system": (
            "Lưu append-only trong bảng decision và audit_event. Hệ thống không tự động khóa tài khoản (D-008); "
            "Chatbot chỉ đọc và không có quyền thực thi các hành động này."
        ),
        "related_rule_ids": ["T1", "AML_NETWORK_CLUSTER"],
        "standard_reference": "frontend/src/components/Staff/DecisionForm.tsx & backend/ekyc/service/review.py",
    },
    "psi_drift": {
        "term_id": "psi_drift",
        "aliases": [
            "psi",
            "drift",
            "troi mo hinh",
            "trôi mô hình",
            "population stability index",
        ],
        "term_vi": "Chỉ số ổn định phân phối (PSI Drift)",
        "term_en": "Population Stability Index (PSI)",
        "definition_vi": (
            "Thước đo mức độ dịch chuyển phân phối điểm mô hình hoặc đặc trưng đầu vào so với tập baseline."
        ),
        "relevance_in_system": (
            "Tính hàng ngày trong bảng drift_report với ngưỡng PSI_FLAG_THRESHOLD = 0.2 cho score_psi và 5 đặc trưng DRIFT_FEATURES."
        ),
        "related_rule_ids": ["PSI_DRIFT_FLAG"],
        "standard_reference": "backend/ekyc/risk/drift/psi.py",
    },
}


def _wrap(
    status: Status,
    data: dict[str, Any],
    *,
    source: str,
    latency_ms: int,
    run_id: str | None = None,
    calendar_mode: Literal["business", "file"] | None = None,
    fx_version: str | None = None,
    fx_sha256: str | None = None,
    usd_basis: Literal["estimate"] | None = None,
    available_date_range: dict[str, str] | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Always emit the exact same `meta` keys (null when N/A) so consumers never hit KeyError."""
    return {
        "status": status,
        "data": data,
        "meta": {
            "source": f"mock:{source}",
            "latency_ms": latency_ms,
            "run_id": run_id,
            "calendar_mode": calendar_mode,
            "fx_version": fx_version,
            "fx_sha256": fx_sha256,
            "usd_basis": usd_basis,
            "available_date_range": available_date_range,
            "note": note,
        },
    }


def _offset_for(calendar_mode: Literal["business", "file"]) -> int:
    return MOCK_OFFSET_DAYS if calendar_mode == "business" else 0


def _to_display_date(file_day: str, calendar_mode: Literal["business", "file"]) -> str:
    return (
        date.fromisoformat(file_day) + timedelta(days=_offset_for(calendar_mode))
    ).isoformat()


def _available_range(calendar_mode: Literal["business", "file"]) -> dict[str, str]:
    days = MOCK_BUSINESS_DATES if calendar_mode == "business" else MOCK_FILE_DATES
    return {"start_date": days[0], "end_date": days[-1]}


def _parse_range(
    start_date: str | None,
    end_date: str | None,
    *,
    calendar_mode: Literal["business", "file"],
) -> tuple[list[str] | None, str | None]:
    if calendar_mode not in ("business", "file"):
        return None, f"calendar_mode không hợp lệ: {calendar_mode}"
    offset = _offset_for(calendar_mode)
    if start_date is None and end_date is None:
        return list(MOCK_FILE_DATES), None
    try:
        start_in = (
            date.fromisoformat(start_date)
            if start_date
            else date.fromisoformat(MOCK_FILE_DATES[0]) + timedelta(days=offset)
        )
        end_in = (
            date.fromisoformat(end_date)
            if end_date
            else date.fromisoformat(MOCK_FILE_DATES[-1]) + timedelta(days=offset)
        )
    except ValueError:
        return None, "Định dạng ngày không hợp lệ. Vui lòng dùng chuẩn ISO YYYY-MM-DD."
    if start_in > end_in:
        return (
            None,
            f"start_date ({start_date}) không được lớn hơn end_date ({end_date}).",
        )
    # Reverse-map business calendar dates back to file dates by subtracting offset_days.
    start_file = start_in - timedelta(days=offset)
    end_file = end_in - timedelta(days=offset)
    matched = [
        d for d in MOCK_FILE_DATES if start_file <= date.fromisoformat(d) <= end_file
    ]
    return matched, None


# ==============================================================================
# MODULE 2A: ANALYTICS TOOLS (READ-ONLY, PARAMETERIZED, ZERO FREE TEXT-TO-SQL)
# ==============================================================================


def get_aml_summary(
    start_date: str,
    end_date: str,
    *,
    calendar_mode: Literal["business", "file"] = "business",
    payment_format: str | None = None,
    currency: str | None = None,
    review_status: Literal["all", "open", "in_review", "decided"] = "all",
) -> dict[str, Any]:
    """Mock 2A: Tổng hợp cảnh báo AML, ước tính USD (D-049) & trạng thái thẩm định."""
    source = "postgres:alert,bank_transaction,review_case,decision,drift_report"
    # Validate enums BEFORE date lookup so invalid enum values always return status="error".
    if payment_format is not None and payment_format not in PAYMENT_FORMATS:
        return _wrap(
            "error",
            {
                "error": f"payment_format không hợp lệ: {payment_format}",
                "valid_values": list(PAYMENT_FORMATS),
            },
            source=source,
            latency_ms=2,
            calendar_mode=calendar_mode
            if calendar_mode in ("business", "file")
            else None,
        )
    if currency is not None and currency not in FX_UNITS_PER_USD:
        return _wrap(
            "error",
            {
                "error": f"currency không nằm trong fx_v1: {currency}",
                "valid_values": sorted(FX_UNITS_PER_USD),
            },
            source=source,
            latency_ms=2,
            calendar_mode=calendar_mode
            if calendar_mode in ("business", "file")
            else None,
        )
    if review_status not in ("all", "open", "in_review", "decided"):
        return _wrap(
            "error",
            {
                "error": f"review_status không hợp lệ: {review_status}",
                "valid_values": ["all", "open", "in_review", "decided"],
            },
            source=source,
            latency_ms=2,
            calendar_mode=calendar_mode
            if calendar_mode in ("business", "file")
            else None,
        )

    days, err = _parse_range(start_date, end_date, calendar_mode=calendar_mode)
    if err is not None:
        return _wrap("error", {"error": err}, source=source, latency_ms=2)

    assert days is not None
    avail = _available_range(calendar_mode)
    if not days:
        return _wrap(
            "empty",
            {},
            source=source,
            latency_ms=8,
            run_id=MOCK_RUN_ID,
            calendar_mode=calendar_mode,
            fx_version=FX_VERSION,
            fx_sha256=FX_SHA256,
            usd_basis="estimate",
            available_date_range=avail,
            note=f"Không có dữ liệu cảnh báo AML trong khoảng {start_date} đến {end_date} ({calendar_mode}).",
        )

    total_monitored = 0
    total_alerts = 0
    flagged_txns = 0
    check_errors = 0
    distinct_accounts: set[str] = set()
    weighted_score_sum = 0.0
    max_score: float | None = None
    total_usd = Decimal("0.00")
    review_counts = {"open": 0, "in_review": 0, "decided": 0}
    outcome_counts = {"GREEN_dismiss": 0, "AMBER_watch": 0, "RED_lock": 0}
    currency_acc: dict[str, dict[str, Any]] = {}

    for d in days:
        row = _MOCK_DAILY_DATA[d]
        total_monitored += row["txn_count_monitored"]
        if payment_format is not None:
            fmt_row = row["by_format"][payment_format]
            day_alerts = fmt_row["alerts"]
            day_txns = fmt_row["txns"]
            day_usd = fmt_row["usd"]
            day_accounts = row["account_ids"][:day_alerts]
        elif currency is not None:
            cur_row = row["by_currency"].get(currency)
            day_alerts = cur_row["alerts"] if cur_row else 0
            day_txns = cur_row["txns"] if cur_row else 0
            day_usd = cur_row["usd"] if cur_row else Decimal("0.00")
            day_accounts = row["account_ids"][:day_alerts]
        else:
            day_alerts = row["total_alerts"]
            day_txns = row["flagged_transaction_count"]
            day_usd = sum(
                (v["usd"] for v in row["by_format"].values()), Decimal("0.00")
            )
            day_accounts = row["account_ids"]

        if review_status != "all":
            status_total = max(sum(row["review_status"].values()), 1)
            ratio = row["review_status"][review_status] / status_total
            day_alerts = int(round(day_alerts * ratio))
            day_txns = int(round(day_txns * ratio))
            day_usd = (day_usd * Decimal(str(round(ratio, 4)))).quantize(
                Decimal("0.01")
            )
            day_accounts = day_accounts[:day_alerts]

        total_alerts += day_alerts
        flagged_txns += day_txns
        total_usd += day_usd
        distinct_accounts.update(day_accounts)
        check_errors += (
            row["check_error_alerts"]
            if payment_format is None and currency is None and review_status == "all"
            else 0
        )
        weighted_score_sum += row["avg_score"] * day_alerts
        if day_alerts > 0:
            max_score = (
                row["max_score"]
                if max_score is None
                else max(max_score, row["max_score"])
            )

        for k in review_counts:
            review_counts[k] += (
                row["review_status"][k] if review_status in ("all", k) else 0
            )
        for k in outcome_counts:
            outcome_counts[k] += (
                row["reviewer_outcomes"][k]
                if review_status in ("all", "decided")
                else 0
            )

        for cur_name, cur_val in row["by_currency"].items():
            if currency is not None and cur_name != currency:
                continue
            entry = currency_acc.setdefault(
                cur_name, {"txns": 0, "exact": Decimal("0"), "usd": Decimal("0.00")}
            )
            entry["txns"] += cur_val["txns"]
            entry["exact"] += cur_val["exact"]
            entry["usd"] += cur_val["usd"]

    if total_alerts == 0 and flagged_txns == 0:
        return _wrap(
            "empty",
            {},
            source=source,
            latency_ms=11,
            run_id=MOCK_RUN_ID,
            calendar_mode=calendar_mode,
            fx_version=FX_VERSION,
            fx_sha256=FX_SHA256,
            usd_basis="estimate",
            available_date_range=avail,
            note="Không có cảnh báo nào khớp bộ lọc đã chọn trong khoảng ngày yêu cầu.",
        )

    by_currency_list = [
        {
            "currency": c,
            "transaction_count": v["txns"],
            "total_amount": format(v["exact"], "f"),
            "amount_usd_estimate_fx_v1": f"{v['usd']:.2f}",
        }
        for c, v in sorted(currency_acc.items(), key=lambda kv: -kv[1]["usd"])
    ]
    # Unified formula: alert_rate_pct = alert_count / txn_count * 100 (matches drift_report.alert_rate)
    alert_rate_pct = (
        round((total_alerts / total_monitored) * 100.0, 4) if total_monitored else 0.0
    )
    flagged_txn_rate_pct = (
        round((flagged_txns / total_monitored) * 100.0, 4) if total_monitored else 0.0
    )
    avg_score = round(weighted_score_sum / total_alerts, 4) if total_alerts else None

    return _wrap(
        "ok",
        {
            "date_range": {
                "start_date": start_date,
                "end_date": end_date,
                "days_with_data": len(days),
            },
            "total_transactions_monitored": total_monitored,
            "total_alerts": total_alerts,
            "flagged_transaction_count": flagged_txns,
            "alert_rate_pct": alert_rate_pct,
            "flagged_txn_rate_pct": flagged_txn_rate_pct,
            "check_error_alerts": check_errors,
            "unique_flagged_accounts": len(distinct_accounts),
            "risk_score_stats": {
                "model_version": MODEL_VERSION,
                "active_threshold": ACTIVE_THRESHOLD,
                "avg_score": avg_score,
                "max_score": max_score,
            },
            "flagged_volume_usd_estimate_fx_v1": f"{total_usd:.2f}",
            "flagged_volume_by_currency": by_currency_list,
            "review_status_breakdown": review_counts,
            "reviewer_outcome_breakdown": outcome_counts,
        },
        source=source,
        latency_ms=19,
        run_id=MOCK_RUN_ID,
        calendar_mode=calendar_mode,
        fx_version=FX_VERSION,
        fx_sha256=FX_SHA256,
        usd_basis="estimate",
        available_date_range=avail,
    )


def get_aml_trends(
    start_date: str,
    end_date: str,
    *,
    group_by: Literal["day", "payment_format", "velocity_rule", "currency"] = "day",
    calendar_mode: Literal["business", "file"] = "business",
    rule_id: str | None = None,
    payment_format: str | None = None,
) -> dict[str, Any]:
    """Mock 2A: Chuỗi thời gian xu hướng AML theo ngày / kênh / luật tốc độ / tiền tệ."""
    source = "postgres:alert,bank_transaction,drift_report"
    if group_by not in ("day", "payment_format", "velocity_rule", "currency"):
        return _wrap(
            "error",
            {
                "error": f"group_by không hợp lệ: {group_by}",
                "valid_values": ["day", "payment_format", "velocity_rule", "currency"],
            },
            source=source,
            latency_ms=2,
        )
    if rule_id is not None and rule_id not in VELOCITY_RULE_LABELS:
        return _wrap(
            "error",
            {
                "error": f"rule_id không thuộc 4 luật tốc độ: {rule_id}",
                "valid_values": list(VELOCITY_RULE_LABELS),
            },
            source=source,
            latency_ms=2,
        )
    if payment_format is not None and payment_format not in PAYMENT_FORMATS:
        return _wrap(
            "error",
            {
                "error": f"payment_format không hợp lệ: {payment_format}",
                "valid_values": list(PAYMENT_FORMATS),
            },
            source=source,
            latency_ms=2,
        )

    days, err = _parse_range(start_date, end_date, calendar_mode=calendar_mode)
    if err is not None:
        return _wrap("error", {"error": err}, source=source, latency_ms=2)

    assert days is not None
    avail = _available_range(calendar_mode)
    if not days:
        return _wrap(
            "empty",
            {},
            source=source,
            latency_ms=9,
            run_id=MOCK_RUN_ID,
            calendar_mode=calendar_mode,
            fx_version=FX_VERSION,
            fx_sha256=FX_SHA256,
            usd_basis="estimate",
            available_date_range=avail,
        )

    series: list[dict[str, Any]] = []
    prev_by_dim: dict[str, int] = {}
    day_totals_for_summary: list[tuple[str, int, Decimal]] = []

    for d in days:
        shown_d = _to_display_date(d, calendar_mode)
        row = _MOCK_DAILY_DATA[d]
        monitored = row["txn_count_monitored"]
        if group_by == "day":
            if rule_id is not None:
                v = row["velocity_hits"][rule_id]
                a_cnt = v["alerts"]
                dim = rule_id
                prev = prev_by_dim.get(dim)
                delta_pct = (
                    round(((a_cnt - prev) / prev) * 100.0, 2)
                    if prev and prev > 0
                    else None
                )
                prev_by_dim[dim] = a_cnt
                day_totals_for_summary.append((shown_d, a_cnt, Decimal("0.00")))
                series.append(
                    {
                        "date": shown_d,
                        "dimension_value": dim,
                        "txn_count_monitored": monitored,
                        "alert_count": a_cnt,
                        "alert_rate_pct": round((a_cnt / monitored) * 100.0, 4),
                        "avg_score": v["avg_score"],
                        "score_psi": row["score_psi"],
                        "drift_flagged": row["drift_flagged"],
                        "alert_count_delta_pct_vs_prev_day": delta_pct,
                    }
                )
            elif payment_format is not None:
                v = row["by_format"][payment_format]
                a_cnt, t_cnt, usd = v["alerts"], v["txns"], v["usd"]
                dim = payment_format
                prev = prev_by_dim.get(dim)
                delta_pct = (
                    round(((a_cnt - prev) / prev) * 100.0, 2)
                    if prev and prev > 0
                    else None
                )
                prev_by_dim[dim] = a_cnt
                day_totals_for_summary.append((shown_d, a_cnt, usd))
                series.append(
                    {
                        "date": shown_d,
                        "dimension_value": dim,
                        "txn_count_monitored": monitored,
                        "alerts_touching_count": a_cnt,
                        "flagged_transaction_count": t_cnt,
                        "total_amount_paid": None,
                        "flagged_volume_usd_estimate_fx_v1": f"{usd:.2f}",
                        "avg_score": row["avg_score"],
                        "score_psi": row["score_psi"],
                        "drift_flagged": row["drift_flagged"],
                        "alerts_touching_delta_pct_vs_prev_day": delta_pct,
                    }
                )
            else:
                a_cnt = row["total_alerts"]
                t_cnt = row["flagged_transaction_count"]
                usd = sum(
                    (x["usd"] for x in row["by_format"].values()), Decimal("0.00")
                )
                dim = "ALL"
                prev = prev_by_dim.get(dim)
                delta_pct = (
                    round(((a_cnt - prev) / prev) * 100.0, 2)
                    if prev and prev > 0
                    else None
                )
                prev_by_dim[dim] = a_cnt
                day_totals_for_summary.append((shown_d, a_cnt, usd))
                series.append(
                    {
                        "date": shown_d,
                        "dimension_value": dim,
                        "txn_count_monitored": monitored,
                        "alert_count": a_cnt,
                        "flagged_transaction_count": t_cnt,
                        "alert_rate_pct": round((a_cnt / monitored) * 100.0, 4),
                        "flagged_txn_rate_pct": round((t_cnt / monitored) * 100.0, 4),
                        "flagged_volume_usd_estimate_fx_v1": f"{usd:.2f}",
                        "avg_score": row["avg_score"],
                        "score_psi": row["score_psi"],
                        "drift_flagged": row["drift_flagged"],
                        "alert_count_delta_pct_vs_prev_day": delta_pct,
                    }
                )
        elif group_by == "payment_format":
            day_a, day_u = 0, Decimal("0.00")
            for fmt, v in row["by_format"].items():
                if payment_format is not None and fmt != payment_format:
                    continue
                if v["alerts"] == 0 and v["txns"] == 0:
                    continue
                prev = prev_by_dim.get(fmt)
                delta_pct = (
                    round(((v["alerts"] - prev) / prev) * 100.0, 2)
                    if prev and prev > 0
                    else None
                )
                prev_by_dim[fmt] = v["alerts"]
                day_a += v["alerts"]
                day_u += v["usd"]
                series.append(
                    {
                        "date": shown_d,
                        "dimension_value": fmt,
                        "txn_count_monitored": monitored,
                        "alerts_touching_count": v["alerts"],
                        "flagged_transaction_count": v["txns"],
                        "total_amount_paid": None,
                        "flagged_volume_usd_estimate_fx_v1": f"{v['usd']:.2f}",
                        "avg_score": row["avg_score"],
                        "score_psi": row["score_psi"],
                        "drift_flagged": row["drift_flagged"],
                        "alerts_touching_delta_pct_vs_prev_day": delta_pct,
                    }
                )
            day_totals_for_summary.append((shown_d, day_a, day_u))
        elif group_by == "velocity_rule":
            day_a = 0
            for r_id, v in row["velocity_hits"].items():
                if rule_id is not None and r_id != rule_id:
                    continue
                prev = prev_by_dim.get(r_id)
                delta_pct = (
                    round(((v["alerts"] - prev) / prev) * 100.0, 2)
                    if prev and prev > 0
                    else None
                )
                prev_by_dim[r_id] = v["alerts"]
                day_a += v["alerts"]
                # Velocity rule hits are stored at alert level only (rules.py:88-91), never per txn.
                series.append(
                    {
                        "date": shown_d,
                        "dimension_value": r_id,
                        "txn_count_monitored": monitored,
                        "alert_count": v["alerts"],
                        "alert_rate_pct": round((v["alerts"] / monitored) * 100.0, 4),
                        "avg_score": v["avg_score"],
                        "score_psi": row["score_psi"],
                        "drift_flagged": row["drift_flagged"],
                        "alert_count_delta_pct_vs_prev_day": delta_pct,
                    }
                )
            day_totals_for_summary.append((shown_d, day_a, Decimal("0.00")))
        else:  # currency
            day_a, day_u = 0, Decimal("0.00")
            for cur, v in row["by_currency"].items():
                a_cnt = v["alerts"]
                prev = prev_by_dim.get(cur)
                delta_pct = (
                    round(((a_cnt - prev) / prev) * 100.0, 2)
                    if prev and prev > 0
                    else None
                )
                prev_by_dim[cur] = a_cnt
                day_a += a_cnt
                day_u += v["usd"]
                series.append(
                    {
                        "date": shown_d,
                        "dimension_value": cur,
                        "txn_count_monitored": monitored,
                        "alerts_touching_count": a_cnt,
                        "flagged_transaction_count": v["txns"],
                        "total_amount_paid": format(v["exact"], "f"),
                        "flagged_volume_usd_estimate_fx_v1": f"{v['usd']:.2f}",
                        "avg_score": row["avg_score"],
                        "score_psi": row["score_psi"],
                        "drift_flagged": row["drift_flagged"],
                        "alerts_touching_delta_pct_vs_prev_day": delta_pct,
                    }
                )
            day_totals_for_summary.append((shown_d, day_a, day_u))

    if not series:
        return _wrap(
            "empty",
            {},
            source=source,
            latency_ms=10,
            run_id=MOCK_RUN_ID,
            calendar_mode=calendar_mode,
            fx_version=FX_VERSION,
            fx_sha256=FX_SHA256,
            usd_basis="estimate",
            available_date_range=avail,
        )

    if len(day_totals_for_summary) >= 2:
        first_d, first_a, first_u = day_totals_for_summary[0]
        last_d, last_a, last_u = day_totals_for_summary[-1]
        a_delta = last_a - first_a
        a_delta_pct = round((a_delta / first_a) * 100.0, 2) if first_a > 0 else None
        u_delta_pct = (
            round(float((last_u - first_u) / first_u) * 100.0, 2)
            if first_u > 0
            else None
        )
        direction = (
            "increasing"
            if (a_delta_pct or 0) > 5.0
            else "decreasing"
            if (a_delta_pct or 0) < -5.0
            else "stable"
        )
    else:
        first_d = last_d = day_totals_for_summary[0][0]
        a_delta, a_delta_pct, u_delta_pct = 0, None, None
        direction = "insufficient_points"

    return _wrap(
        "ok",
        {
            "group_by": group_by,
            "series": series,
            "period_change_summary": {
                "first_date": first_d,
                "last_date": last_d,
                "count_delta": a_delta,
                "count_delta_pct": a_delta_pct,
                "volume_delta_pct": u_delta_pct,
                "trend_direction": direction,
            },
        },
        source=source,
        latency_ms=24,
        run_id=MOCK_RUN_ID,
        calendar_mode=calendar_mode,
        fx_version=FX_VERSION,
        fx_sha256=FX_SHA256,
        usd_basis="estimate",
        available_date_range=avail,
    )


def get_top_flagged_rules(
    start_date: str,
    end_date: str,
    *,
    calendar_mode: Literal["business", "file"] = "business",
    include_shap_reasons: bool = True,
    top_k: int = 5,
) -> dict[str, Any]:
    """Mock 2A: Xếp hạng 4 luật tốc độ và các mã lý do SHAP xuất hiện nhiều nhất."""
    source = "postgres:alert,bank_transaction"
    if not 1 <= top_k <= 20:
        return _wrap(
            "error",
            {"error": "top_k phải nằm trong khoảng 1..20."},
            source=source,
            latency_ms=2,
        )
    days, err = _parse_range(start_date, end_date, calendar_mode=calendar_mode)
    if err is not None:
        return _wrap("error", {"error": err}, source=source, latency_ms=2)

    assert days is not None
    avail = _available_range(calendar_mode)
    if not days:
        return _wrap(
            "empty",
            {},
            source=source,
            latency_ms=7,
            run_id=MOCK_RUN_ID,
            calendar_mode=calendar_mode,
            fx_version=FX_VERSION,
            fx_sha256=FX_SHA256,
            usd_basis="estimate",
            available_date_range=avail,
        )

    total_alerts = sum(_MOCK_DAILY_DATA[d]["total_alerts"] for d in days)
    agg: dict[str, dict[str, Any]] = {}
    for d in days:
        for r_id, v in _MOCK_DAILY_DATA[d]["velocity_hits"].items():
            slot = agg.setdefault(
                r_id, {"alerts": 0, "score_sum": 0.0, "usd": Decimal("0.00")}
            )
            slot["alerts"] += v["alerts"]
            slot["score_sum"] += v["avg_score"] * v["alerts"]
            slot["usd"] += v["usd"]

    velocity_ranking = [
        {
            "rule_id": r_id,
            "label_vi": VELOCITY_RULE_LABELS[r_id],
            "alert_count": v["alerts"],
            "share_of_alerts_pct": round((v["alerts"] / total_alerts) * 100.0, 2),
            "avg_score": round(v["score_sum"] / v["alerts"], 4)
            if v["alerts"]
            else None,
            "flagged_volume_usd_estimate_fx_v1": f"{v['usd']:.2f}",
        }
        for r_id, v in sorted(agg.items(), key=lambda kv: -kv[1]["alerts"])
    ][:top_k]

    shap_ranking = []
    if include_shap_reasons:
        for item in _MOCK_SHAP_REASON_STATS[:top_k]:
            cnt = int(round(total_alerts * item["share_ratio"]))
            shap_ranking.append(
                {
                    "reason_code": item["reason_code"],
                    "group": item["group"],
                    "label_vi": item["label_vi"],
                    "alert_count": cnt,
                    "share_of_alerts_pct": round((cnt / total_alerts) * 100.0, 2),
                    "avg_positive_shap": item["avg_positive_shap"],
                }
            )

    return _wrap(
        "ok",
        {
            "total_alerts_analyzed": total_alerts,
            "velocity_rules_ranking": velocity_ranking,
            "shap_reasons_ranking": shap_ranking,
        },
        source=source,
        latency_ms=17,
        run_id=MOCK_RUN_ID,
        calendar_mode=calendar_mode,
        fx_version=FX_VERSION,
        fx_sha256=FX_SHA256,
        usd_basis="estimate",
        available_date_range=avail,
    )


def get_channel_and_currency_breakdown(
    start_date: str,
    end_date: str,
    *,
    calendar_mode: Literal["business", "file"] = "business",
    breakdown_by: Literal["both", "payment_format", "currency"] = "both",
    top_k: int = 7,
) -> dict[str, Any]:
    """Mock 2A: Phân rã giao dịch bị gắn cờ theo 7 kênh & 15 nguyên tệ (chân trả amount_paid)."""
    source = "postgres:alert,bank_transaction"
    if breakdown_by not in ("both", "payment_format", "currency"):
        return _wrap(
            "error",
            {
                "error": f"breakdown_by không hợp lệ: {breakdown_by}",
                "valid_values": ["both", "payment_format", "currency"],
            },
            source=source,
            latency_ms=2,
        )
    if not 1 <= top_k <= 15:
        return _wrap(
            "error",
            {"error": "top_k phải nằm trong khoảng 1..15."},
            source=source,
            latency_ms=2,
        )
    days, err = _parse_range(start_date, end_date, calendar_mode=calendar_mode)
    if err is not None:
        return _wrap("error", {"error": err}, source=source, latency_ms=2)

    assert days is not None
    avail = _available_range(calendar_mode)
    if not days:
        return _wrap(
            "empty",
            {},
            source=source,
            latency_ms=8,
            run_id=MOCK_RUN_ID,
            calendar_mode=calendar_mode,
            fx_version=FX_VERSION,
            fx_sha256=FX_SHA256,
            usd_basis="estimate",
            available_date_range=avail,
        )

    total_txns = sum(_MOCK_DAILY_DATA[d]["flagged_transaction_count"] for d in days)
    cross_txns = sum(_MOCK_DAILY_DATA[d]["cross_currency_txns"] for d in days)

    fmt_acc: dict[str, dict[str, Any]] = {}
    cur_acc: dict[str, dict[str, Any]] = {}
    for d in days:
        for fmt, v in _MOCK_DAILY_DATA[d]["by_format"].items():
            slot = fmt_acc.setdefault(
                fmt, {"alerts": 0, "txns": 0, "usd": Decimal("0.00")}
            )
            slot["alerts"] += v["alerts"]
            slot["txns"] += v["txns"]
            slot["usd"] += v["usd"]
        for cur, v in _MOCK_DAILY_DATA[d]["by_currency"].items():
            slot = cur_acc.setdefault(
                cur, {"txns": 0, "exact": Decimal("0"), "usd": Decimal("0.00")}
            )
            slot["txns"] += v["txns"]
            slot["exact"] += v["exact"]
            slot["usd"] += v["usd"]

    by_format = []
    if breakdown_by in ("both", "payment_format"):
        by_format = [
            {
                "payment_format": fmt,
                "label_vi": PAYMENT_FORMATS[fmt],
                "alerts_touching_count": v["alerts"],
                "flagged_transaction_count": v["txns"],
                "share_of_flagged_txns_pct": (
                    round((v["txns"] / total_txns) * 100.0, 2) if total_txns else 0.0
                ),
                "flagged_volume_usd_estimate_fx_v1": f"{v['usd']:.2f}",
            }
            for fmt, v in sorted(fmt_acc.items(), key=lambda kv: -kv[1]["txns"])
            if v["txns"] > 0
        ][:top_k]

    total_usd = sum((v["usd"] for v in cur_acc.values()), Decimal("0.00"))
    by_currency = []
    if breakdown_by in ("both", "currency"):
        by_currency = [
            {
                "currency": cur,
                "flagged_transaction_count": v["txns"],
                "total_amount_paid_exact": format(v["exact"], "f"),
                "amount_usd_estimate_fx_v1": f"{v['usd']:.2f}",
                "share_of_volume_pct": (
                    round(float(v["usd"] / total_usd) * 100.0, 2)
                    if total_usd > 0
                    else 0.0
                ),
            }
            for cur, v in sorted(cur_acc.items(), key=lambda kv: -kv[1]["usd"])
        ][:top_k]

    return _wrap(
        "ok",
        {
            "total_flagged_transactions": total_txns,
            "cross_currency_transactions": cross_txns,
            "cross_currency_share_pct": (
                round((cross_txns / total_txns) * 100.0, 2) if total_txns else 0.0
            ),
            "by_payment_format": by_format,
            "by_currency": by_currency,
        },
        source=source,
        latency_ms=26,
        run_id=MOCK_RUN_ID,
        calendar_mode=calendar_mode,
        fx_version=FX_VERSION,
        fx_sha256=FX_SHA256,
        usd_basis="estimate",
        available_date_range=avail,
    )


def get_aml_drift_and_network_overview(
    start_date: str | None = None,
    end_date: str | None = None,
    *,
    calendar_mode: Literal["business", "file"] = "business",
    top_clusters: int = 5,
) -> dict[str, Any]:
    """Mock 2A: Tình trạng trôi mô hình (PSI > 0.2) và tổng quan cụm mạng lưới cảnh báo mở."""
    source = "postgres:drift_report,alert,review_case"
    if not 1 <= top_clusters <= 10:
        return _wrap(
            "error",
            {"error": "top_clusters phải nằm trong khoảng 1..10."},
            source=source,
            latency_ms=2,
        )
    days, err = _parse_range(start_date, end_date, calendar_mode=calendar_mode)
    if err is not None:
        return _wrap("error", {"error": err}, source=source, latency_ms=2)

    assert days is not None
    avail = _available_range(calendar_mode)
    if not days:
        return _wrap(
            "empty",
            {},
            source=source,
            latency_ms=7,
            run_id=MOCK_RUN_ID,
            calendar_mode=calendar_mode,
            fx_version=FX_VERSION,
            fx_sha256=FX_SHA256,
            usd_basis="estimate",
            available_date_range=avail,
        )

    drift_days = []
    for d in days:
        row = _MOCK_DAILY_DATA[d]
        drift_days.append(
            {
                "date": _to_display_date(d, calendar_mode),
                "txn_count": row["txn_count_monitored"],
                "alert_count": row["total_alerts"],
                "alert_rate_pct": round(
                    (row["total_alerts"] / row["txn_count_monitored"]) * 100.0, 4
                ),
                "score_psi": row["score_psi"],
                "feature_psi": row["feature_psi"],
                "flagged": row["drift_flagged"],
            }
        )

    # Open network covers all non-decided alerts of the current run (not date-filtered).
    open_total = sum(
        _MOCK_DAILY_DATA[d]["review_status"]["open"]
        + _MOCK_DAILY_DATA[d]["review_status"]["in_review"]
        for d in MOCK_FILE_DATES
    )
    selected_clusters = _MOCK_NETWORK_CLUSTERS[:top_clusters]
    return _wrap(
        "ok",
        {
            "psi_threshold": PSI_FLAG_THRESHOLD,
            "any_drift_flagged": any(item["flagged"] for item in drift_days),
            "drift_days": drift_days,
            "open_network_summary": {
                "open_alerts_total": open_total,
                "cluster_count": 38,
                "multi_account_clusters": 11,
                "hub_exclusion_threshold": HUB_EXCLUSION_THRESHOLD,
                "top_clusters": selected_clusters,
            },
        },
        source=source,
        latency_ms=21,
        run_id=MOCK_RUN_ID,
        calendar_mode=calendar_mode,
        fx_version=FX_VERSION,
        fx_sha256=FX_SHA256,
        usd_basis="estimate",
        available_date_range=avail,
    )


# ==============================================================================
# MODULE 2B: STRUCTURED KNOWLEDGE TOOLS (NO RAG / NO VECTOR DB)
# ==============================================================================


def list_aml_rules(
    category: Literal[
        "all", "policy", "velocity", "drift", "network", "model_reason"
    ] = "all",
) -> dict[str, Any]:
    """Mock 2B: Liệt kê các quy chuẩn AML trích xuất từ mã nguồn hệ thống."""
    source = "registry:ekyc.policy,ekyc.risk.aml,ekyc.risk.drift,app.aml_network"
    valid_categories = {"all", "policy", "velocity", "drift", "network", "model_reason"}
    if category not in valid_categories:
        return _wrap(
            "error",
            {
                "error": f"category không hợp lệ: {category}",
                "valid_values": sorted(valid_categories),
            },
            source=source,
            latency_ms=1,
        )

    items = [
        {
            "rule_id": r["rule_id"],
            "name_vi": r["name_vi"],
            "category": r["category"],
            "role": r["role"],
            "threshold_summary": r["threshold_summary"],
            "auto_locks_account": False,
        }
        for r in _AML_RULES_CATALOG.values()
        if category == "all" or r["category"] == category
    ]
    return _wrap(
        "ok",
        {"category": category, "count": len(items), "rules": items},
        source=source,
        latency_ms=2,
    )


def get_aml_rule_detail(rule_id: str) -> dict[str, Any]:
    """Mock 2B: Tra cứu chi tiết định nghĩa & ngưỡng cho 1 mã quy chuẩn AML cụ thể."""
    source = "registry:ekyc.policy,ekyc.risk.aml,ekyc.risk.drift,app.aml_network"
    key = rule_id.strip().upper()
    if not key:
        return _wrap(
            "error",
            {"error": "rule_id không được để trống."},
            source=source,
            latency_ms=1,
        )

    rule = _AML_RULES_CATALOG.get(key)
    if rule is None:
        return _wrap(
            "not_found",
            {
                "error": f"Không tìm thấy mã quy chuẩn '{rule_id}' trong hệ thống.",
                "valid_values": list(_AML_RULES_CATALOG.keys()),
            },
            source=source,
            latency_ms=2,
            note=f"Không tìm thấy mã quy chuẩn '{rule_id}' trong hệ thống.",
        )

    detail = {k: v for k, v in rule.items() if k != "threshold_summary"}
    return _wrap("ok", detail, source=source, latency_ms=2)


def lookup_banking_term(term: str) -> dict[str, Any]:
    """Mock 2B: Tra cứu từ điển chuẩn hóa thuật ngữ AML / nghiệp vụ ngân hàng (không RAG)."""
    source = "registry:aml_banking_glossary_v1"
    needle = term.strip().lower()
    if not needle:
        return _wrap(
            "error", {"error": "term không được để trống."}, source=source, latency_ms=1
        )

    tokens = set(re.findall(r"[a-z0-9_]+", needle))
    for term_id, entry in _BANKING_GLOSSARY.items():
        haystack = [
            term_id,
            entry["term_vi"].lower(),
            entry["term_en"].lower(),
            *entry["aliases"],
        ]
        exact_or_token = needle in haystack or any(
            (h in tokens) if len(h) <= 4 else (h in needle) for h in haystack
        )
        prefix_match = len(needle) >= 4 and any(needle in h for h in haystack)
        if exact_or_token or prefix_match:
            payload = {k: v for k, v in entry.items() if k != "aliases"}
            payload.setdefault("legal_refs", [])
            return _wrap("ok", payload, source=source, latency_ms=2)

    return _wrap(
        "not_found",
        {
            "error": f"Không tìm thấy thuật ngữ '{term}' trong từ điển nghiệp vụ AML chuẩn hóa.",
            "valid_values": list(_BANKING_GLOSSARY.keys()),
        },
        source=source,
        latency_ms=2,
        note=f"Không tìm thấy thuật ngữ '{term}' trong từ điển nghiệp vụ AML chuẩn hóa.",
    )


# ==============================================================================
# MODULE 2C: LEGAL TEXTS (the checked-in legal corpus, no database)
# ==============================================================================


def get_legal_article(ref: str) -> dict[str, Any]:
    """Mock 2C: one article, clause or point word for word, from the legal corpus file."""
    return tools_legal.article(tools_legal.corpus_library(), ref).as_dict()


def search_legal_articles(
    query: str, doc_id: str | None = None, limit: int = 5
) -> dict[str, Any]:
    """Mock 2C: the rows of the legal corpus file matching `query`."""
    return tools_legal.search(
        tools_legal.corpus_library(), query, doc_id, limit
    ).as_dict()


def list_legal_documents() -> dict[str, Any]:
    """Mock 2C: the legal texts of the corpus file."""
    return tools_legal.documents(tools_legal.corpus_library()).as_dict()


def search_banking_web(query: str, limit: int = 3) -> dict[str, Any]:
    """Mock 2D: deterministic offline banking web search response."""
    clean = query.strip()
    hits = [
        {
            "title": "Hướng dẫn nạp tiền và chuyển tiền ngân hàng tại Việt Nam",
            "snippet": (
                "Khách hàng có thể nạp tiền mặt tại quầy/CDM hoặc chuyển khoản liên ngân hàng "
                "qua Napas 24/7, VietQR, Mobile Banking hoặc hệ thống thanh toán điện tử liên ngân hàng CITAD."
            ),
            "url": "https://vi.wikipedia.org/wiki/Ng%C3%A2n_h%C3%A0ng",
            "source_domain": "vi.wikipedia.org",
        }
    ][: max(1, min(limit, 5))]
    return _wrap(
        "ok",
        {"query": clean, "total_results": len(hits), "results": hits},
        source="mock:web",
        latency_ms=1,
    )


MOCK_TOOL_REGISTRY: dict[str, Callable[..., dict[str, Any]]] = {
    "get_aml_summary": get_aml_summary,
    "get_aml_trends": get_aml_trends,
    "get_top_flagged_rules": get_top_flagged_rules,
    "get_channel_and_currency_breakdown": get_channel_and_currency_breakdown,
    "get_aml_drift_and_network_overview": get_aml_drift_and_network_overview,
    "list_aml_rules": list_aml_rules,
    "get_aml_rule_detail": get_aml_rule_detail,
    "lookup_banking_term": lookup_banking_term,
    "get_legal_article": get_legal_article,
    "search_legal_articles": search_legal_articles,
    "list_legal_documents": list_legal_documents,
    "search_banking_web": search_banking_web,
}


def dispatch_mock_tool(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Unified dispatcher for Person 2's Orchestrator to invoke any mocked 2A/2B tool."""
    fn = MOCK_TOOL_REGISTRY.get(tool_name)
    if fn is None:
        return _wrap(
            "not_found",
            {
                "requested_tool": tool_name,
                "available_tools": list(MOCK_TOOL_REGISTRY.keys()),
            },
            source="mock_dispatcher",
            latency_ms=1,
        )
    try:
        return fn(**arguments)
    except TypeError as exc:
        return _wrap(
            "error",
            {"error": f"Sai tham số cho tool '{tool_name}': {exc}"},
            source="mock_dispatcher",
            latency_ms=1,
        )
