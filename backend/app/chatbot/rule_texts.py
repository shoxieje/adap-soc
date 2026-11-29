"""Every sentence of the chatbot's AML rule catalog that the code does not already have.

One place for the words, so a reviewer reads and approves them here, not across the tools.
What the code already says is read from it instead (`tools_knowledge`): the velocity rules'
and reason codes' names and descriptions are `ekyc.risk.aml.labels.LABELS`.

Every number in a sentence is an imported constant, never typed: change `rules.py`, `psi.py`,
`aml_network.py` or `models.yaml` and the sentence changes with it.

Written by M3 for the chatbot (Người 1), to be reviewed by the chatbot lead: the names and
logic of the four codes `LABELS` has no entry for (T1, CHECK_ERROR, PSI_DRIFT_FLAG,
AML_NETWORK_CLUSTER), the threshold summaries, and `REVIEWER_GUIDANCE`.
"""

from typing import Final

from app.aml_network import HUB, TOP_FEATURES
from ekyc.risk.aml.rules import (
    BURST_OUT_MIN,
    PASS_THROUGH_TENTHS,
    RAPID_FAN_IN_MIN,
    RAPID_FAN_OUT_MIN,
)
from ekyc.risk.drift.psi import DEFAULT_BINS, DRIFT_FEATURES, PSI_FLAG_THRESHOLD

# The threshold summary of every reason code that is not a velocity rule. `LABELS` gives a
# column no threshold (`labels.py:68-74`), and a model input is a feature, never a trigger
# (`rules.py:10-12`; T1 alerts on the #12 score alone, `engine.py:227-233`).
THRESHOLD_SUMMARY_FEATURE: Final = (
    "Không có ngưỡng riêng: đây là đặc trưng đầu vào của mô hình AML-1, chỉ tác động gián "
    "tiếp qua điểm rủi ro so với ngưỡng T1."
)

_LOW, _HIGH = PASS_THROUGH_TENTHS

# The four velocity rules (`rules.py:17-25`) and the two codes the chatbot names.
RULE_THRESHOLD_SUMMARY: Final[dict[str, str]] = {
    "RAPID_FAN_OUT": (
        f"Từ {RAPID_FAN_OUT_MIN} tài khoản nhận khác nhau trở lên trong một giờ "
        f"(RAPID_FAN_OUT_MIN = {RAPID_FAN_OUT_MIN})."
    ),
    "RAPID_FAN_IN": (
        f"Từ {RAPID_FAN_IN_MIN} tài khoản gửi khác nhau trở lên trong một giờ "
        f"(RAPID_FAN_IN_MIN = {RAPID_FAN_IN_MIN})."
    ),
    "BURST_OUT": (
        f"Từ {BURST_OUT_MIN} giao dịch gửi cho tài khoản khác trở lên trong một giờ "
        f"(BURST_OUT_MIN = {BURST_OUT_MIN})."
    ),
    "PASS_THROUGH": (
        f"Tiền gửi đi bằng {_LOW * 10}% đến {_HIGH * 10}% tiền đã nhận từ tài khoản khác "
        f"trong một giờ (PASS_THROUGH_TENTHS = {PASS_THROUGH_TENTHS})."
    ),
    "PSI_DRIFT_FLAG": (
        f"PSI > {PSI_FLAG_THRESHOLD} trên điểm của mô hình hoặc trên một trong "
        f"{len(DRIFT_FEATURES)} đặc trưng theo dõi (PSI_FLAG_THRESHOLD = {PSI_FLAG_THRESHOLD})."
    ),
    "AML_NETWORK_CLUSTER": (
        f"Một đối tác mà hơn {HUB} tài khoản cảnh báo cùng giao dịch thì không nối các tài "
        f"khoản đó thành một cụm (HUB = {HUB})."
    ),
}

# CHECK_ERROR has no threshold: it is the flag of an alert #12 could not score
# (`engine.py:227-245`).
CHECK_ERROR_THRESHOLD_SUMMARY: Final = (
    "Không có ngưỡng: gắn khi mô hình #12 lỗi hoặc cho điểm không phải số hữu hạn."
)


def t1_threshold_summary(threshold: float | None, model_version: str) -> str:
    """T1's cut (`engine.py:218-224`): score >= the pinned model's C1 threshold, or no
    alert at all while the threshold is unset."""
    if threshold is None:
        return f"Chưa đặt ngưỡng cho {model_version}: T1 không mở cảnh báo nào."
    return f"score >= {threshold!r} (ngưỡng C1 của {model_version}, ekyc/models.yaml)."


# Names and logic of the codes `LABELS` has no entry for.
NAME_VI: Final[dict[str, str]] = {
    "T1": "Luật mở cảnh báo rửa tiền T1",
    "CHECK_ERROR": "Cờ CHECK_ERROR: mô hình #12 không chấm được điểm",
    "PSI_DRIFT_FLAG": "Cờ trôi phân phối (PSI)",
    "AML_NETWORK_CLUSTER": "Gom cụm mạng lưới cảnh báo",
}


def t1_logic(threshold: float | None, model_version: str) -> str:
    """`engine.py:218-249`, `service/monitoring.py:145-210`, D-008."""
    cut = "chưa đặt" if threshold is None else repr(threshold)
    return (
        f"Mở một cảnh báo cho mỗi tài khoản gửi trong một ngày khi điểm AML của mô hình "
        f"{model_version} cho ít nhất một giao dịch của tài khoản đó lớn hơn hoặc bằng ngưỡng "
        f"({cut}). Cảnh báo mở một hồ sơ cho thẩm định viên; không tài khoản nào bị khoá tự "
        "động (D-008). Các luật vận tốc là đặc trưng và bằng chứng, không phải điều kiện mở "
        "cảnh báo."
    )


EXACT_LOGIC: Final[dict[str, str]] = {
    # `engine.py:227-245`, `contracts/alert.py:36-39`, `service/monitoring.py:104-106`
    "CHECK_ERROR": (
        "Đây là flag của cảnh báo, không phải luật: khi mô hình #12 lỗi (không có tệp được "
        "ghim, sai mã băm, không đọc được) hoặc cho điểm không phải số hữu hạn, T1 vẫn mở "
        "cảnh báo với flag CHECK_ERROR, không có điểm, kèm lý do lỗi trong error_reasons, "
        "để không cảnh báo nào bị bỏ."
    ),
    # `psi.py:11-21`, `:160-193`; `service/monitoring.py:62-85`
    "PSI_DRIFT_FLAG": (
        f"Mỗi ngày replay, so phân phối điểm của mô hình #12 và của {len(DRIFT_FEATURES)} "
        f"đặc trưng ({', '.join(DRIFT_FEATURES)}) với các ngày train bằng PSI trên "
        f"{DEFAULT_BINS} khoảng; drift_report.flagged bật khi một giá trị PSI lớn hơn "
        f"{PSI_FLAG_THRESHOLD}."
    ),
    # `aml_network.py:1-8`, `:91-106`; `api/routes/network.py:26-42`
    "AML_NETWORK_CLUSTER": (
        "Các cảnh báo chưa quyết định của run hiện tại được nối thành một cụm khi tài khoản "
        "cảnh báo chuyển tiền trực tiếp cho nhau, hoặc cùng giao dịch với một đối tác chung; "
        f"đối tác mà hơn {HUB} tài khoản cảnh báo cùng chạm không nối ai. Mỗi cụm liệt kê mã "
        f"lý do: các luật vận tốc đã chạm và tối đa {TOP_FEATURES} đặc trưng có tổng SHAP "
        "dương lớn nhất của mỗi cảnh báo."
    ),
}

# What a reviewer should check when they see a code, one entry per catalog code.
# Nội dung chờ duyệt, do Người 1 soạn, anh phụ trách duyệt. Until a code has an approved
# entry, `get_aml_rule_detail` answers `error` for it instead of a placeholder.
REVIEWER_GUIDANCE: dict[str, str] = {}
