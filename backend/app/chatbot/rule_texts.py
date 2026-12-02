"""Every sentence of the chatbot's AML rule catalog that the code does not already have.

One place for the words, so a reviewer reads and approves them here, not across the tools.
What the code already says is read from it instead (`tools_knowledge`): the velocity rules'
and reason codes' names and descriptions are `ekyc.risk.aml.labels.LABELS`.

Every number in a sentence is an imported constant, never typed: change `rules.py`, `psi.py`,
`aml_network.py` or `models.yaml` and the sentence changes with it.

Written by M3, to be reviewed by the chatbot lead: the names and
logic of the four codes `LABELS` has no entry for (T1, CHECK_ERROR, PSI_DRIFT_FLAG,
AML_NETWORK_CLUSTER), the threshold summaries, and `REVIEWER_GUIDANCE`.
"""

from typing import Final

from app.aml_network import HUB, TOP_FEATURES
from ekyc.contracts.chatbot import ReferenceKind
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

# What a reviewer should check when they see a code, one entry per catalog code. A code
# with no entry here makes `get_aml_rule_detail` answer `error`, never a placeholder.
REVIEWER_GUIDANCE: dict[str, str] = {
    "T1": "Cảnh báo được mở vì điểm rủi ro của mô hình đạt ngưỡng. Xem các lý do chính và luật vận tốc đi kèm, đối chiếu với lịch sử giao dịch của tài khoản rồi chọn Bỏ qua, Theo dõi hoặc Khoá tài khoản. Hệ thống không tự khoá; quyết định thuộc về thẩm định viên.",
    "CHECK_ERROR": "Mô hình không chấm được điểm nên cảnh báo này không có lý do từ mô hình. Xem trực tiếp danh sách giao dịch, đối tác và số tiền theo từng loại tiền. Nếu nhiều cảnh báo trong cùng ngày gặp lỗi này, báo nhóm kỹ thuật kiểm tra mô hình.",
    "RAPID_FAN_OUT": "Tài khoản chuyển tiền tới nhiều tài khoản khác nhau trong cùng một giờ. Kiểm tra các tài khoản nhận có liên quan với nhau không, có nhận số tiền gần bằng nhau không, hay đây là hoạt động chi trả thông thường như trả lương.",
    "RAPID_FAN_IN": "Tài khoản nhận tiền từ nhiều tài khoản khác nhau trong cùng một giờ. Kiểm tra các nguồn gửi có rời rạc bất thường không và tiền nhận về có bị chuyển đi tiếp ngay sau đó không.",
    "BURST_OUT": "Tài khoản thực hiện nhiều giao dịch gửi liên tiếp trong cùng một giờ. Xem số tiền từng giao dịch có bị chia nhỏ hoặc gần bằng nhau không, và so với mức hoạt động thường ngày của tài khoản.",
    "PASS_THROUGH": "Số tiền gửi đi trong giờ gần bằng số tiền vừa nhận. Kiểm tra tài khoản có đóng vai trò trung chuyển không: tiền đến từ đâu, đi đâu và được giữ lại trong bao lâu.",
    "PSI_DRIFT_FLAG": "Cờ này cho biết dữ liệu trong ngày khác đáng kể so với dữ liệu huấn luyện, không nói về một giao dịch cụ thể. Khi cờ bật, đánh giá các cảnh báo của ngày đó thận trọng hơn và báo nhóm kỹ thuật theo dõi chất lượng mô hình.",
    "AML_NETWORK_CLUSTER": "Các cảnh báo đang mở được gom thành cụm khi các tài khoản có giao dịch qua lại với nhau. Xem cả cụm trên màn hình mạng lưới thay vì từng cảnh báo riêng lẻ để thấy dòng tiền đi qua nhiều tài khoản.",
    "TXN_COUNT": "Đo số giao dịch gửi và nhận của tài khoản trong ngày. So sánh với mức giao dịch thường ngày của tài khoản và xem các giao dịch có dồn vào một khoảng thời gian ngắn không.",
    "FAN_OUT_COUNTERPARTIES": "Đo số tài khoản mà tài khoản này chuyển tiền tới trong ngày. Kiểm tra các tài khoản nhận là ai và có phải tài khoản mới hoặc ít hoạt động không.",
    "FAN_IN_COUNTERPARTIES": "Đo số tài khoản đã chuyển tiền tới tài khoản này trong ngày. Kiểm tra các nguồn gửi và việc tiền có bị chuyển đi ngay sau khi nhận không.",
    "MANY_COUNTERPARTIES": "Đo tổng số đối tác gửi và nhận của tài khoản trong ngày. Xem tài khoản có phải điểm giao nhau của nhiều dòng tiền không.",
    "MULTI_CURRENCY": "Đo số loại tiền tài khoản dùng trong ngày. Xem số tiền theo từng loại tiền, không cộng gộp, và lý do cần dùng nhiều loại tiền nếu có.",
    "CROSS_CURRENCY": "Đo tỷ lệ giao dịch có loại tiền trả khác loại tiền nhận. Kiểm tra mục đích đổi tiền và so với hoạt động thường ngày của tài khoản.",
    "MULTI_PAYMENT_FORMAT": "Đo số hình thức thanh toán tài khoản dùng trong ngày. Xem việc chuyển qua lại giữa tiền mặt, séc, chuyển khoản hay tiền mã hoá có làm khó truy vết dòng tiền không.",
    "AMOUNT_SENT": "Đo số tiền tài khoản gửi đi trong ngày: tổng, trung bình và lớn nhất. Xem số tiền theo từng loại tiền, giao dịch lớn nhất và người nhận tương ứng.",
    "AMOUNT_RECEIVED": "Đo số tiền tài khoản nhận về trong ngày: tổng, trung bình và lớn nhất. Xem số tiền theo từng loại tiền, giao dịch lớn nhất và người gửi tương ứng.",
    "REACH_IN_TWO_STEPS": "Đo số tài khoản chuyển tiền tới tài khoản này qua tối đa hai bước trung gian. Xem màn hình mạng lưới để thấy tiền được gom về từ đâu.",
    "REACH_OUT_TWO_STEPS": "Đo số tài khoản nhận tiền từ tài khoản này qua tối đa hai bước trung gian. Xem màn hình mạng lưới để thấy tiền đi tới đâu.",
    "MANY_PATHS_IN": "Đo số tài khoản trung gian nhiều nhất cùng dẫn tiền về tài khoản này. Kiểm tra các trung gian có liên kết với nhau không.",
    "MANY_PATHS_OUT": "Đo số tài khoản trung gian nhiều nhất mà tiền từ tài khoản này đi qua. Kiểm tra các trung gian và điểm đến cuối cùng của dòng tiền.",
    "TXN_COUNT_DAYS": "Đo số giao dịch của tài khoản trong nhiều ngày gần đây. So sánh hôm nay với các ngày trước để xem hoạt động thay đổi đột ngột hay ổn định.",
    "FAN_OUT_DAYS": "Đo số tài khoản nhận tiền từ tài khoản này trong nhiều ngày gần đây. Xem danh sách người nhận thay đổi thế nào qua từng ngày.",
    "FAN_IN_DAYS": "Đo số tài khoản gửi tiền tới tài khoản này trong nhiều ngày gần đây. Xem các nguồn gửi mới xuất hiện qua từng ngày.",
    "COUNTERPARTIES_DAYS": "Đo tổng số đối tác của tài khoản trong nhiều ngày gần đây. Xem tài khoản có thường xuyên giao dịch với đối tác mới không.",
    "ACTIVE_DAYS": "Đo số ngày có giao dịch trong khoảng gần đây. Xem tài khoản hoạt động đều đặn hay im lặng rồi hoạt động đột ngột, kèm số tiền và đối tác.",
    "AMOUNT_SENT_DAYS": "Đo tổng tiền tài khoản gửi đi trong nhiều ngày gần đây. Xem số tiền theo từng loại tiền và xu hướng qua từng ngày.",
    "AMOUNT_RECEIVED_DAYS": "Đo tổng tiền tài khoản nhận về trong nhiều ngày gần đây. Xem số tiền theo từng loại tiền và xu hướng qua từng ngày.",
    "PASS_THROUGH_DAYS": "Đo tỷ lệ giữa tiền vào và tiền ra của tài khoản trong nhiều ngày gần đây. Kiểm tra tài khoản có trung chuyển tiền qua nhiều ngày không.",
    "SENT_TODAY_SHARE": "Đo phần tiền gửi trong hôm nay so với cả những ngày gần đây. Xem có phải một đợt chuyển hoặc rút tiền đột ngột không.",
    "SHORT_CYCLE": "Đo độ dài vòng chuyển tiền ngắn nhất quay về tài khoản. Xem màn hình mạng lưới để xác nhận có vòng chuyển và các tài khoản nằm trong vòng.",
    "AMOUNT_THIS_TXN": "Đo số tiền của chính giao dịch được chấm điểm. Đối chiếu với các giao dịch thường ngày của tài khoản cùng loại tiền.",
    "PAYMENT_FORMAT": "Cho biết hình thức thanh toán của giao dịch, một trong những yếu tố mô hình dựa vào nhiều nhất. Đánh giá cùng các lý do khác, không kết luận chỉ dựa vào hình thức thanh toán.",
}
_LAW_LPCRT_URL: Final = (
    "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/10/159-vbhn-vpqh.signed.pdf"
)
_CIRCULAR_27_URL: Final = (
    "https://congbaocdn.chinhphu.vn/CongBaoCP/VanBan/2025/9/46268/"
    "59074-1-20251413-141427-2025-tt-nhnn.pdf"
)
_FATF_URL: Final = (
    "https://www.fatf-gafi.org/en/publications/Fatfrecommendations/"
    "Fatf-recommendations.html"
)
_WIKI_AML: Final = (
    "Wikipedia: Money laundering",
    "https://en.wikipedia.org/wiki/Money_laundering",
    "wikipedia",
)
_WIKI_STRUCTURING: Final = (
    "Wikipedia: Structuring (smurfing)",
    "https://en.wikipedia.org/wiki/Structuring",
    "wikipedia",
)
_WIKI_MULE: Final = (
    "Wikipedia: Money mule",
    "https://en.wikipedia.org/wiki/Money_mule",
    "wikipedia",
)
_WIKI_DRIFT: Final = (
    "Wikipedia: Concept drift",
    "https://en.wikipedia.org/wiki/Concept_drift",
    "wikipedia",
)
_WIKI_GRAPH: Final = (
    "Wikipedia: Connected component (graph theory)",
    "https://en.wikipedia.org/wiki/Component_(graph_theory)",
    "wikipedia",
)
_WIKI_SHAP: Final = (
    "Wikipedia: Shapley value",
    "https://en.wikipedia.org/wiki/Shapley_value",
    "wikipedia",
)
_WIKI_FAILSAFE: Final = (
    "Wikipedia: Fail-safe",
    "https://en.wikipedia.org/wiki/Fail-safe",
    "wikipedia",
)
_LAW_STR: Final = (
    "Luật Phòng, chống rửa tiền 14/2022/QH15 (Điều 26–28)",
    _LAW_LPCRT_URL,
    "law",
)
_LAW_TT27: Final = ("Thông tư 27/2025/TT-NHNN", _CIRCULAR_27_URL, "law")
_STD_FATF: Final = ("FATF Recommendations", _FATF_URL, "standard")

RefSpec = tuple[str, str, ReferenceKind]

RULE_REFERENCES: Final[dict[str, tuple[RefSpec, ...]]] = {
    "T1": (_LAW_STR, _STD_FATF, _WIKI_AML),
    "CHECK_ERROR": (_WIKI_FAILSAFE, _LAW_TT27),
    "RAPID_FAN_OUT": (_LAW_STR, _WIKI_STRUCTURING),
    "RAPID_FAN_IN": (_LAW_STR, _WIKI_MULE, _WIKI_STRUCTURING),
    "BURST_OUT": (_LAW_STR, _WIKI_STRUCTURING),
    "PASS_THROUGH": (_LAW_STR, _WIKI_AML, _WIKI_MULE),
    "PSI_DRIFT_FLAG": (_WIKI_DRIFT, _STD_FATF),
    "AML_NETWORK_CLUSTER": (_WIKI_GRAPH, _WIKI_AML, _LAW_STR),
    "TXN_COUNT": (_WIKI_SHAP, _LAW_STR),
    "FAN_OUT_COUNTERPARTIES": (_WIKI_SHAP, _WIKI_STRUCTURING),
    "FAN_IN_COUNTERPARTIES": (_WIKI_SHAP, _WIKI_MULE),
    "MANY_COUNTERPARTIES": (_WIKI_SHAP, _WIKI_AML),
    "MULTI_CURRENCY": (_WIKI_SHAP, _WIKI_AML),
    "CROSS_CURRENCY": (_WIKI_SHAP, _WIKI_AML, _LAW_STR),
    "MULTI_PAYMENT_FORMAT": (_WIKI_SHAP, _WIKI_AML),
    "AMOUNT_SENT": (_WIKI_SHAP, _LAW_STR),
    "AMOUNT_RECEIVED": (_WIKI_SHAP, _LAW_STR),
    "REACH_IN_TWO_STEPS": (_WIKI_GRAPH, _WIKI_SHAP),
    "REACH_OUT_TWO_STEPS": (_WIKI_GRAPH, _WIKI_SHAP),
    "MANY_PATHS_IN": (_WIKI_GRAPH, _WIKI_SHAP),
    "MANY_PATHS_OUT": (_WIKI_GRAPH, _WIKI_SHAP),
    "TXN_COUNT_DAYS": (_WIKI_SHAP, _LAW_STR),
    "FAN_OUT_DAYS": (_WIKI_SHAP, _WIKI_STRUCTURING),
    "FAN_IN_DAYS": (_WIKI_SHAP, _WIKI_MULE),
    "COUNTERPARTIES_DAYS": (_WIKI_SHAP, _WIKI_AML),
    "ACTIVE_DAYS": (_WIKI_SHAP, _LAW_STR),
    "AMOUNT_SENT_DAYS": (_WIKI_SHAP, _LAW_STR),
    "AMOUNT_RECEIVED_DAYS": (_WIKI_SHAP, _LAW_STR),
    "PASS_THROUGH_DAYS": (_WIKI_SHAP, _WIKI_AML, _WIKI_MULE),
    "SENT_TODAY_SHARE": (_WIKI_SHAP, _WIKI_AML),
    "SHORT_CYCLE": (_WIKI_GRAPH, _WIKI_AML, _WIKI_SHAP),
    "AMOUNT_THIS_TXN": (_WIKI_SHAP, _LAW_STR),
    "PAYMENT_FORMAT": (_WIKI_SHAP, _LAW_TT27),
}

"""Bản nháp v2 (30/11/2026): reason code viết trung tính vì SHAP có thể tăng hoặc giảm
điểm; chiều tác động lấy từ reasons().direction. Do M3 soạn ngày 30/11/2026 – chờ anh
phụ trách duyệt. Chỉ gợi ý điều cần kiểm tra, không gợi ý kết luận; không chứa số (ngưỡng
nằm ở parameters, lấy từ code)."""
