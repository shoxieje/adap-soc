"""Bản nháp v1 (30/11/2026) do M3 soạn – chờ anh phụ trách duyệt. Trích dẫn pháp lý đã đối
chiếu số hiệu, ngày ban hành, hiệu lực ngày 30/11/2026; thông tin tham khảo, không phải tư vấn
pháp lý.

The words of the chatbot's banking glossary (`lookup_banking_term`), and nothing else:

- **Group A** (`REPO_TERMS`): terms the repo already defines, rewritten short from their
  source (`source_ref`, file:line), with nothing added. Each takes its English name and its
  "relevance in the app" from one line of `GLOSSARY_A_EXTRA`. One exception, the four
  laundering patterns, which the repo only names: định nghĩa mô tả hình dạng mẫu theo tên
  kiểu trong dữ liệu IBM (`fan_in`, `fan_out`, `cycle`, `scatter_gather`,
  experiment-log.md:26), do M3 viết, chờ duyệt.
- **Group B** (`LEGAL_TERMS`, `LEGAL_REFS`, `GLOSSARY_B_EXTRA`): legal and business terms,
  word for word as supplied by the chatbot lead.
"""

from typing import NotRequired, TypedDict

from ekyc.contracts.chatbot import ReferenceKind


class LegalRef(TypedDict):
    doc_number: str
    title: str
    issued: str  # ISO date
    effective_from: str  # ISO date
    status_note: str
    url: str


class LegalTerm(TypedDict):
    term_id: str
    term: str
    aliases: list[str]
    definition_vi: str
    legal: list[
        tuple[str, str]
    ]  # (a `LEGAL_REFS` key, the article; "" for the whole text)
    related_rule_ids: list[str]


class TermExtra(TypedDict):
    term_en: str
    relevance_in_system: str
    standard_reference: NotRequired[str]  # only for a term with no legal text


class RepoTerm(TypedDict):
    term_id: str
    term: str
    aliases: list[str]
    definition_vi: str
    source_ref: str  # "path:line[-line]", several joined by "; "
    extra: str  # its line of `GLOSSARY_A_EXTRA`
    related_rule_ids: list[str]  # the catalog codes its relevance line names
    term_en: NotRequired[str]  # overrides the line's: a laundering pattern's IBM name


# ---- group B ----------------------------------------------------------------------------

LEGAL_REFS: dict[str, LegalRef] = {
    "LPCRT_2022": {
        "doc_number": "14/2022/QH15",
        "title": "Luật Phòng, chống rửa tiền",
        "issued": "2022-11-15",
        "effective_from": "2023-03-01",
        "status_note": "Được sửa đổi, bổ sung bởi Luật số 23/2026/QH16 (ban hành 24/8/2026, hiệu lực 01/12/2026), trong đó bổ sung Điều 33a về dấu hiệu đáng ngờ trong lĩnh vực tài sản mã hoá; số các điều 25–33 giữ nguyên. Link là văn bản hợp nhất năm 2026.",
        "url": "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/10/159-vbhn-vpqh.signed.pdf",
    },
    "TT_27_2025": {
        "doc_number": "27/2025/TT-NHNN",
        "title": "Thông tư hướng dẫn thực hiện một số điều của Luật Phòng, chống rửa tiền",
        "issued": "2025-09-15",
        "effective_from": "2025-11-01",
        "status_note": "Thay thế Thông tư 09/2023/TT-NHNN; giai đoạn chuyển tiếp đến hết 31/12/2025.",
        "url": "https://congbaocdn.chinhphu.vn/CongBaoCP/VanBan/2025/9/46268/59074-1-20251413-141427-2025-tt-nhnn.pdf",
    },
    "QD_11_2023": {
        "doc_number": "11/2023/QĐ-TTg",
        "title": "Quyết định quy định mức giao dịch có giá trị lớn phải báo cáo",
        "issued": "2023-04-27",
        "effective_from": "2023-12-01",
        "status_note": "Thay thế Quyết định 20/2013/QĐ-TTg; ban hành theo khoản 2 Điều 25 Luật Phòng, chống rửa tiền.",
        "url": "https://congbaocdn.chinhphu.vn/CongBaoCP/VanBan/2023/4/39262/44602-1-2023693-69411-2023-qd-ttg.pdf",
    },
}

# The supplied entries, word for word, but one sentence: the last sentence of
# `giao_dich_dang_ngo`'s definition ("Trong ứng dụng này, …") is its relevance now.
LEGAL_TERMS: list[LegalTerm] = [
    {
        "term_id": "giao_dich_dang_ngo",
        "term": "Giao dịch đáng ngờ",
        "aliases": ["STR", "báo cáo giao dịch đáng ngờ", "suspicious transaction"],
        "definition_vi": "Giao dịch có dấu hiệu bất thường hoặc có cơ sở hợp lý để nghi ngờ tài sản trong giao dịch có nguồn gốc từ tội phạm hoặc liên quan đến rửa tiền. Khi phát hiện, đối tượng báo cáo phải gửi báo cáo đến Cục Phòng, chống rửa tiền thuộc Ngân hàng Nhà nước.",
        "legal": [
            ("LPCRT_2022", "Điều 26"),
            ("LPCRT_2022", "Điều 27–33 và Điều 33a"),
            ("TT_27_2025", "Điều 7"),
        ],
        "related_rule_ids": [],
    },
    {
        "term_id": "giao_dich_gia_tri_lon",
        "term": "Giao dịch có giá trị lớn phải báo cáo",
        "aliases": ["large value transaction", "giao dịch giá trị lớn"],
        "definition_vi": "Giao dịch có giá trị từ mức do Thủ tướng Chính phủ quy định trở lên phải báo cáo Ngân hàng Nhà nước. Mức hiện hành là từ 400 triệu đồng, theo Quyết định 11/2023/QĐ-TTg, áp dụng từ ngày 01/12/2023.",
        "legal": [("LPCRT_2022", "Điều 25 khoản 2"), ("QD_11_2023", "")],
        "related_rule_ids": [],
    },
    {
        "term_id": "chuyen_tien_dien_tu_phai_bao_cao",
        "term": "Giao dịch chuyển tiền điện tử phải báo cáo",
        "aliases": ["chuyển tiền điện tử", "báo cáo chuyển tiền điện tử"],
        "definition_vi": "Theo Thông tư 27/2025/TT-NHNN, giao dịch chuyển tiền điện tử trong nước từ 500 triệu đồng trở lên, hoặc chuyển tiền quốc tế từ 1.000 USD trở lên, phải báo cáo Cục Phòng, chống rửa tiền.",
        "legal": [("TT_27_2025", "Điều 9")],
        "related_rule_ids": [],
    },
    {
        "term_id": "chia_nho_giao_dich",
        "term": "Chia nhỏ giao dịch",
        "aliases": ["smurfing", "structuring"],
        "definition_vi": 'Cách chia một khoản tiền lớn thành nhiều giao dịch nhỏ, chuyển qua nhiều tài khoản hoặc ví, hoặc thực hiện nhiều giao dịch có giá trị gần mức phải báo cáo. Luật Phòng, chống rửa tiền nêu các biểu hiện này trong dấu hiệu đáng ngờ của lĩnh vực ngân hàng (Điều 28 khoản 2) và trung gian thanh toán (Điều 29 khoản 3); với tài sản mã hoá, Điều 33a khoản 1 dùng đúng cụm "chia nhỏ giao dịch".',
        "legal": [
            ("LPCRT_2022", "Điều 28 khoản 2"),
            ("LPCRT_2022", "Điều 29 khoản 3"),
            ("LPCRT_2022", "Điều 33a khoản 1"),
        ],
        "related_rule_ids": ["RAPID_FAN_OUT", "RAPID_FAN_IN", "BURST_OUT"],
    },
    {
        "term_id": "phan_lop",
        "term": "Phân lớp dòng tiền",
        "aliases": ["layering"],
        "definition_vi": "Giai đoạn chuyển tiền qua nhiều tài khoản, nhiều hình thức thanh toán hoặc nhiều loại tiền để làm khó truy vết nguồn gốc. Đây là khái niệm nghiệp vụ chung, không phải thuật ngữ được định nghĩa trong luật.",
        "legal": [],
        "related_rule_ids": [
            "PASS_THROUGH",
            "MULTI_PAYMENT_FORMAT",
            "CROSS_CURRENCY",
            "SHORT_CYCLE",
        ],
    },
    {
        "term_id": "tai_khoan_trung_chuyen",
        "term": "Tài khoản trung chuyển",
        "aliases": ["mule account", "money mule", "tài khoản mượn"],
        "definition_vi": "Tài khoản nhận tiền rồi chuyển đi tiếp trong thời gian ngắn, thường đứng tên người khác với người thực sự điều khiển dòng tiền. Đây là khái niệm nghiệp vụ chung, không phải thuật ngữ được định nghĩa trong luật.",
        "legal": [],
        "related_rule_ids": ["PASS_THROUGH", "RAPID_FAN_IN"],
    },
    {
        "term_id": "cuc_pcrt",
        "term": "Cục Phòng, chống rửa tiền",
        "aliases": ["Cục PCRT"],
        "definition_vi": "Đơn vị thuộc Ngân hàng Nhà nước Việt Nam tiếp nhận báo cáo giao dịch đáng ngờ và các báo cáo phòng, chống rửa tiền khác.",
        "legal": [("TT_27_2025", "Điều 7")],
        "related_rule_ids": [],
    },
    {
        "term_id": "luat_pcrt",
        "term": "Luật Phòng, chống rửa tiền",
        "aliases": ["Luật PCRT", "14/2022/QH15"],
        "definition_vi": "Luật số 14/2022/QH15, có hiệu lực từ ngày 01/03/2023, được sửa đổi, bổ sung bởi Luật số 23/2026/QH16 có hiệu lực từ ngày 01/12/2026.",
        "legal": [("LPCRT_2022", "")],
        "related_rule_ids": [],
    },
    {
        "term_id": "thong_tu_27_2025",
        "term": "Thông tư 27/2025/TT-NHNN",
        "aliases": ["Thông tư 27", "TT 27/2025"],
        "definition_vi": "Thông tư của Ngân hàng Nhà nước hướng dẫn thực hiện một số điều của Luật Phòng, chống rửa tiền, ban hành ngày 15/9/2025, có hiệu lực từ ngày 01/11/2025, thay thế Thông tư 09/2023/TT-NHNN.",
        "legal": [("TT_27_2025", "")],
        "related_rule_ids": [],
    },
    {
        "term_id": "fatf",
        "term": "FATF",
        "aliases": ["Lực lượng đặc nhiệm tài chính", "Financial Action Task Force"],
        "definition_vi": "Lực lượng đặc nhiệm tài chính, tổ chức liên chính phủ ban hành các khuyến nghị quốc tế về phòng, chống rửa tiền. Luật Phòng, chống rửa tiền 2022 được xây dựng để thực hiện các khuyến nghị này.",
        "legal": [],
        "related_rule_ids": [],
    },
]

GLOSSARY_B_EXTRA: dict[str, TermExtra] = {
    "giao_dich_dang_ngo": {
        "term_en": "Suspicious transaction (STR)",
        "relevance_in_system": "Cảnh báo của mô hình AML-1 chỉ là tín hiệu để thẩm định viên xem xét và quyết định. Ứng dụng không tự kết luận giao dịch đáng ngờ và không tự gửi báo cáo.",
    },
    "giao_dich_gia_tri_lon": {
        "term_en": "Large-value transaction report",
        "relevance_in_system": "Ứng dụng không theo dõi ngưỡng báo cáo giao dịch giá trị lớn. Dữ liệu demo là dữ liệu tổng hợp với nhiều loại tiền, không quy đổi sang đồng Việt Nam.",
    },
    "chuyen_tien_dien_tu_phai_bao_cao": {
        "term_en": "Electronic funds transfer report",
        "relevance_in_system": "Ứng dụng không lập báo cáo chuyển tiền điện tử; thông tin chỉ để tham khảo nghiệp vụ.",
    },
    "chia_nho_giao_dich": {
        "term_en": "Smurfing / structuring",
        "relevance_in_system": "Luật vận tốc RAPID_FAN_OUT, RAPID_FAN_IN và BURST_OUT bắt một số biểu hiện gần với chia nhỏ giao dịch trong cùng một giờ: tiền đi tới hoặc dồn về từ nhiều tài khoản, nhiều giao dịch gửi liên tiếp. Đây là tín hiệu tương ứng với dấu hiệu trong luật, không phải việc áp dụng trực tiếp điều luật.",
    },
    "phan_lop": {
        "term_en": "Layering",
        "relevance_in_system": "Các tín hiệu PASS_THROUGH, MULTI_PAYMENT_FORMAT, CROSS_CURRENCY và SHORT_CYCLE phản ánh việc tiền đi qua nhiều tài khoản, nhiều hình thức thanh toán hoặc nhiều loại tiền.",
        "standard_reference": "Khái niệm nghiệp vụ chung về phòng, chống rửa tiền; không có định nghĩa trong các văn bản pháp luật được trích dẫn.",
    },
    "tai_khoan_trung_chuyen": {
        "term_en": "Money mule account",
        "relevance_in_system": "Luật PASS_THROUGH và RAPID_FAN_IN giúp nhận ra tài khoản nhận rồi chuyển tiền đi nhanh. Thẩm định viên cần xem thêm thông tin chủ tài khoản trước khi quyết định.",
        "standard_reference": "Khái niệm nghiệp vụ chung về phòng, chống rửa tiền; không có định nghĩa trong các văn bản pháp luật được trích dẫn.",
    },
    "cuc_pcrt": {
        "term_en": "Anti-Money Laundering Department, State Bank of Vietnam",
        "relevance_in_system": "Ứng dụng không gửi báo cáo tới Cục; việc báo cáo do bộ phận nghiệp vụ của tổ chức thực hiện.",
    },
    "luat_pcrt": {
        "term_en": "Law on Anti-Money Laundering",
        "relevance_in_system": "Khung pháp lý tham chiếu cho các dấu hiệu đáng ngờ. Chatbot chỉ liên hệ tín hiệu của mô hình với điều luật tương ứng, không kết luận vi phạm.",
    },
    "thong_tu_27_2025": {
        "term_en": "Circular 27/2025/TT-NHNN",
        "relevance_in_system": "Văn bản hướng dẫn hiện hành về chế độ báo cáo; chatbot dùng để trích dẫn, ứng dụng không tự lập báo cáo.",
    },
    "fatf": {
        "term_en": "Financial Action Task Force (FATF)",
        "relevance_in_system": "Chỉ dùng làm bối cảnh khi giải thích khái niệm; ứng dụng không kiểm tra danh sách hay tiêu chuẩn của FATF.",
        "standard_reference": "Tổ chức liên chính phủ quốc tế; không phải văn bản pháp luật Việt Nam.",
    },
}

# ---- group A ----------------------------------------------------------------------------

# Supplied by the chatbot lead, word for word: (English name, relevance in the app).
GLOSSARY_A_EXTRA: dict[str, tuple[str, str]] = {
    "KYC/eKYC": (
        "Know Your Customer / electronic KYC",
        "Ứng dụng tự động hoá các bước eKYC khi mở tài khoản, sau đó theo dõi giao dịch; màn chống rửa tiền thuộc phần theo dõi giao dịch.",
    ),
    "AML": (
        "Anti-Money Laundering",
        "Màn chống rửa tiền dùng mô hình AML-1 để mở cảnh báo trên dữ liệu giao dịch tổng hợp IBM HI-Small cho thẩm định viên xem xét.",
    ),
    "CCCD": (
        "Citizen Identity Card",
        "Ảnh CCCD là đầu vào của luồng eKYC; không dùng trong màn chống rửa tiền.",
    ),
    "GREEN/AMBER/RED": (
        "GREEN / AMBER / RED",
        "Trong luồng eKYC, đây là kết luận của bộ quy tắc khi duyệt hồ sơ. Ở màn chống rửa tiền, kết luận của thẩm định viên với một cảnh báo cũng dùng ba mức này: Bỏ qua tương ứng GREEN, Theo dõi tương ứng AMBER, Khoá tài khoản tương ứng RED.",
    ),
    "HITL": (
        "Human-in-the-loop",
        "Mọi cảnh báo đều do thẩm định viên quyết định; AI không tự khoá, duyệt hay gỡ hạn chế tài khoản.",
    ),
    "rule trace": (
        "Rule trace",
        "Mỗi quyết định ghi lại luật đã áp dụng, ví dụ T1, để truy vết vì sao cảnh báo được mở.",
    ),
    "SHAP": (
        "SHapley Additive exPlanations",
        "Lý do chính của mỗi cảnh báo được tính từ giá trị SHAP; chiều tăng hoặc giảm điểm hiện trong phần lý do của cảnh báo.",
    ),
    "vùng xám": (
        "Grey zone",
        "Kết quả không đủ chắc chắn được chuyển cho thẩm định viên thay vì để hệ thống tự quyết định.",
    ),
    "tỷ lệ báo động giả": (
        "False alarm rate",
        "Ngưỡng T1 của mô hình được chọn theo giới hạn tỷ lệ báo động giả trên tập chọn ngưỡng; xem chi tiết luật T1.",
    ),
    "recall/precision": (
        "Recall / Precision",
        "Dùng để báo cáo chất lượng mô hình AML-1 trên tập chọn ngưỡng; tập đánh giá cuối được niêm phong.",
    ),
    "tập chọn ngưỡng/tập đánh giá": (
        "Validation set / Test set",
        "Ngưỡng T1 được chọn trên tập chọn ngưỡng; tập đánh giá được niêm phong và chỉ đọc một lần cho mô hình đang dùng.",
    ),
    "APCER/BPCER": (
        "Attack / Bona fide Presentation Classification Error Rate",
        "Chỉ số đánh giá kiểm tra chống giả mạo khuôn mặt trong luồng eKYC; không dùng ở màn chống rửa tiền.",
    ),
    "FAR/FRR": (
        "False Acceptance Rate / False Rejection Rate",
        "Dùng cho so khớp khuôn mặt trong luồng eKYC. Ở màn chống rửa tiền, tỷ lệ báo động giả dùng để chọn ngưỡng T1.",
    ),
    "PSI": (
        "Population Stability Index",
        "Dùng theo dõi trôi dữ liệu theo từng ngày replay; cờ PSI_DRIFT_FLAG bật khi chỉ số vượt ngưỡng, xem chi tiết luật PSI_DRIFT_FLAG.",
    ),
    "L1/L2/L3": (
        "Evaluation levels L1 / L2 / L3",
        "Các mức đánh giá của dự án; mô hình AML-1 được đánh giá ở mức L1, tức đánh giá riêng từng mô hình hoặc check.",
    ),
    # no English name of its own: each pattern takes its IBM name (`REPO_TERMS` `term_en`)
    "kiểu rửa tiền (gom, phân tán, chuyển vòng, phân tán rồi gom…)": (
        "",
        "Các kiểu mẫu có trong dữ liệu IBM HI-Small. Luật vận tốc và đặc trưng đồ thị như RAPID_FAN_IN, RAPID_FAN_OUT, SHORT_CYCLE nhắm vào một số kiểu này.",
    ),
    "nút quyết định HITL (Bỏ qua/Theo dõi/Khoá tài khoản)": (
        "Dismiss / Watch / Lock account (backend actions: approve / request_documents / reject)",
        # the restriction rule: `app/bank.py:12-14`, `:135-142`
        "Ba nút quyết định trên màn cảnh báo, lưu ở backend là approve, request_documents và reject, tương ứng kết luận GREEN, AMBER và RED. Tài khoản bị hạn chế khi còn cảnh báo chưa quyết định hoặc có kết luận RED, nên Bỏ qua và Theo dõi đều gỡ hạn chế. Chỉ thẩm định viên bấm các nút này; chatbot và AI không thực hiện.",
    ),
    "fx_v1": (
        "FX rate table v1",
        "Bảng tỷ giá cố định dùng quy đổi số tiền sang USD ước tính; số tiền gốc luôn giữ theo từng loại tiền, không cộng gộp.",
    ),
    "hình thức thanh toán": (
        "Payment format",
        "Hình thức thanh toán là đặc trưng đầu vào của mô hình (mã PAYMENT_FORMAT).",
    ),
}

_PATTERNS = "kiểu rửa tiền (gom, phân tán, chuyển vòng, phân tán rồi gom…)"
_PATTERN_SOURCE = "docs/product/prd.md:94; docs/logs/experiment-log.md:26"
_PATTERN_RULES = ["RAPID_FAN_IN", "RAPID_FAN_OUT", "SHORT_CYCLE"]

# Each rewritten short from its `source_ref`, nothing added.
REPO_TERMS: list[RepoTerm] = [
    {
        "term_id": "kyc_ekyc",
        "term": "KYC / eKYC",
        "aliases": ["KYC", "eKYC", "KYC/eKYC", "Nhận biết khách hàng"],
        "definition_vi": "Nhận biết khách hàng, thuật ngữ trong Luật Phòng, chống rửa tiền, gồm cả xác minh danh tính; eKYC là làm việc đó trực tuyến.",
        "source_ref": "docs/product/prd.md:303",
        "extra": "KYC/eKYC",
        "related_rule_ids": [],
    },
    {
        "term_id": "aml",
        "term": "AML",
        "aliases": ["Phòng, chống rửa tiền"],
        "definition_vi": "Phòng, chống rửa tiền: phát hiện tiền được chuyển để che giấu nguồn gốc, như gom tiền, phân tán tiền, chuyển vòng hoặc chuyển qua nhiều lớp.",
        "source_ref": "docs/product/prd.md:304",
        "extra": "AML",
        "related_rule_ids": [],
    },
    {
        "term_id": "cccd",
        "term": "CCCD",
        "aliases": ["Căn cước công dân"],
        "definition_vi": "Căn cước công dân.",
        "source_ref": "docs/product/prd.md:305",
        "extra": "CCCD",
        "related_rule_ids": [],
    },
    {
        "term_id": "green_amber_red",
        "term": "GREEN / AMBER / RED",
        "aliases": ["GREEN", "AMBER", "RED", "GREEN/AMBER/RED"],
        "definition_vi": "Kết luận của bộ quy tắc: GREEN là kích hoạt, AMBER là chuyển thẩm định viên, RED là chuyển thẩm định viên với mức rủi ro cao.",
        "source_ref": "docs/product/prd.md:306",
        "extra": "GREEN/AMBER/RED",
        "related_rule_ids": [],
    },
    {
        "term_id": "hitl",
        "term": "HITL",
        "aliases": ["Con người trong vòng quyết định", "human-in-the-loop"],
        "definition_vi": "Con người trong vòng quyết định: thẩm định viên là người quyết định.",
        "source_ref": "docs/product/prd.md:307",
        "extra": "HITL",
        "related_rule_ids": [],
    },
    {
        "term_id": "rule_trace",
        "term": "Danh sách quy tắc đã áp dụng",
        "aliases": ["rule trace"],
        "definition_vi": "Các quy tắc đã khớp và đầu vào của chúng, được lưu cùng mọi quyết định.",
        "source_ref": "docs/product/prd.md:308",
        "extra": "rule trace",
        "related_rule_ids": ["T1"],
    },
    {
        "term_id": "shap",
        "term": "SHAP",
        "aliases": [],
        "definition_vi": "Mức đóng góp của từng đặc trưng vào điểm của mô hình, hiện cùng mọi cảnh báo giao dịch.",
        "source_ref": "docs/product/prd.md:309",
        "extra": "SHAP",
        "related_rule_ids": [],
    },
    {
        "term_id": "vung_xam",
        "term": "Vùng xám",
        "aliases": [],
        "definition_vi": "Khoảng điểm sát ngưỡng, sinh ra cảnh báo độ tin cậy (AMBER).",
        "source_ref": "docs/product/prd.md:310",
        "extra": "vùng xám",
        "related_rule_ids": [],
    },
    {
        "term_id": "ty_le_bao_dong_gia",
        "term": "Tỷ lệ báo động giả",
        "aliases": [],
        "definition_vi": "Phần trăm trường hợp hợp lệ bị gắn cờ; với rửa tiền, giới hạn này được đặt ở 0,1%.",
        "source_ref": "docs/product/prd.md:311",
        "extra": "tỷ lệ báo động giả",
        "related_rule_ids": ["T1"],
    },
    {
        "term_id": "recall_precision",
        "term": "Tỷ lệ phát hiện (recall) / tỷ lệ cảnh báo đúng (precision)",
        "aliases": ["recall", "precision", "Tỷ lệ phát hiện", "Tỷ lệ cảnh báo đúng"],
        "definition_vi": "Tỷ lệ phát hiện (recall) là phần trăm trường hợp xấu thật sự bị phát hiện; tỷ lệ cảnh báo đúng (precision) là phần trăm cảnh báo là đúng.",
        "source_ref": "docs/product/prd.md:312",
        "extra": "recall/precision",
        "related_rule_ids": [],
    },
    {
        "term_id": "tap_chon_nguong_tap_danh_gia",
        "term": "Tập chọn ngưỡng / tập đánh giá",
        "aliases": ["Tập chọn ngưỡng", "Tập đánh giá", "tập validation", "tập test"],
        "definition_vi": "Ngưỡng chỉ được chọn trên tập chọn ngưỡng (validation); kết quả được báo cáo trên tập đánh giá (test), tập mà không ai dùng để chỉnh.",
        "source_ref": "docs/product/prd.md:313",
        "extra": "tập chọn ngưỡng/tập đánh giá",
        "related_rule_ids": ["T1"],
    },
    {
        "term_id": "apcer_bpcer",
        "term": "APCER / BPCER",
        "aliases": ["APCER", "BPCER"],
        "definition_vi": "Tỷ lệ tấn công giả mạo bị chấp nhận (APCER) và tỷ lệ người thật bị từ chối (BPCER), dùng khi kiểm tra người thật và giả mạo giấy tờ.",
        "source_ref": "docs/product/prd.md:314",
        "extra": "APCER/BPCER",
        "related_rule_ids": [],
    },
    {
        "term_id": "far_frr",
        "term": "FAR / FRR",
        "aliases": ["FAR", "FRR", "Tỷ lệ chấp nhận nhầm", "Tỷ lệ từ chối nhầm"],
        "definition_vi": "Tỷ lệ chấp nhận nhầm (FAR) và tỷ lệ từ chối nhầm (FRR) khi khớp khuôn mặt.",
        "source_ref": "docs/product/prd.md:315",
        "extra": "FAR/FRR",
        "related_rule_ids": ["T1"],
    },
    {
        "term_id": "psi",
        "term": "PSI",
        "aliases": ["Chỉ số ổn định của phân phối"],
        "definition_vi": "Chỉ số ổn định của phân phối, dùng đo thay đổi dữ liệu; lớn hơn 0,2 nghĩa là dữ liệu đã thay đổi.",
        "source_ref": "docs/product/prd.md:316",
        "extra": "PSI",
        "related_rule_ids": ["PSI_DRIFT_FLAG"],
    },
    {
        "term_id": "l1_l2_l3",
        "term": "L1 / L2 / L3",
        "aliases": ["L1", "L2", "L3"],
        "definition_vi": "Ba mức đánh giá: L1 đánh giá từng bước kiểm tra trên dữ liệu chuẩn, L2 chạy toàn hệ thống, L3 là bộ tình huống tấn công thử về an toàn.",
        "source_ref": "docs/product/prd.md:317",
        "extra": "L1/L2/L3",
        "related_rule_ids": [],
    },
    {
        "term_id": "kieu_gom_tien",
        "term": "Gom tiền",
        "aliases": ["fan_in", "fan-in"],
        "definition_vi": "Nhiều tài khoản cùng chuyển tiền về một tài khoản.",
        "source_ref": _PATTERN_SOURCE,
        "extra": _PATTERNS,
        "related_rule_ids": _PATTERN_RULES,
        "term_en": "fan_in",
    },
    {
        "term_id": "kieu_phan_tan_tien",
        "term": "Phân tán tiền",
        "aliases": ["fan_out", "fan-out"],
        "definition_vi": "Một tài khoản chuyển tiền tới nhiều tài khoản khác.",
        "source_ref": _PATTERN_SOURCE,
        "extra": _PATTERNS,
        "related_rule_ids": _PATTERN_RULES,
        "term_en": "fan_out",
    },
    {
        "term_id": "kieu_chuyen_vong",
        "term": "Chuyển vòng",
        "aliases": ["cycle"],
        "definition_vi": "Tiền đi qua một chuỗi tài khoản rồi quay về tài khoản ban đầu.",
        "source_ref": _PATTERN_SOURCE,
        "extra": _PATTERNS,
        "related_rule_ids": _PATTERN_RULES,
        "term_en": "cycle",
    },
    {
        "term_id": "kieu_phan_tan_roi_gom",
        "term": "Phân tán rồi gom lại",
        "aliases": ["scatter_gather", "scatter-gather"],
        "definition_vi": "Tiền từ một tài khoản tách ra qua nhiều tài khoản trung gian rồi được gom lại về một tài khoản.",
        "source_ref": _PATTERN_SOURCE,
        "extra": _PATTERNS,
        "related_rule_ids": _PATTERN_RULES,
        "term_en": "scatter_gather",
    },
    {
        "term_id": "nut_quyet_dinh_hitl",
        "term": "Nút quyết định của thẩm định viên",
        "aliases": [
            "Bỏ qua",
            "Theo dõi",
            "Khoá tài khoản",
            "dismiss",
            "watch",
            "lock",
            "approve",
            "request_documents",
            "reject",
        ],
        "definition_vi": "Ba quyết định của thẩm định viên với một cảnh báo: Bỏ qua (giao dịch bình thường), Theo dõi (chưa chắc, xem tiếp; phải ghi lý do) và Khoá tài khoản (khách không giao dịch được). Ứng dụng lưu chúng thành GREEN, AMBER và RED.",
        "source_ref": "frontend/src/components/Staff/DecisionForm.tsx:19-33; frontend/src/api/real.ts:207-216",
        "extra": "nút quyết định HITL (Bỏ qua/Theo dõi/Khoá tài khoản)",
        "related_rule_ids": [],
    },
    {
        "term_id": "fx_v1",
        "term": "fx_v1",
        "aliases": ["fx-v1", "bảng tỷ giá fx_v1"],
        "definition_vi": "Bảng tỷ giá cố định, mỗi loại tiền một tỷ giá tính theo số đơn vị trên một US Dollar, suy ra từ phần train của dữ liệu IBM AML HI-Small; bảng chỉ được dùng khi mọi giao dịch đổi tiền khớp với nó.",
        "source_ref": "backend/ekyc/risk/aml/fx.py:1-12; data/manifests/fx-v1.json",
        "extra": "fx_v1",
        "related_rule_ids": [],
    },
    {
        "term_id": "hinh_thuc_thanh_toan",
        "term": "Hình thức thanh toán",
        "aliases": ["payment format", "payment_format"],
        "definition_vi": "Kênh thanh toán của một giao dịch trong dữ liệu IBM AML HI-Small, gồm bảy hình thức: ACH (chuyển khoản tự động), Bitcoin, tiền mặt, séc, thẻ tín dụng, tái đầu tư và chuyển khoản ngân hàng (wire).",
        "source_ref": "backend/ekyc/risk/aml/labels.py:277-285; backend/ekyc/risk/aml/features.py:44-52",
        "extra": "hình thức thanh toán",
        "related_rule_ids": ["PAYMENT_FORMAT"],
    },
]

ExternalRefSpec = tuple[str, str, ReferenceKind]

_WIKI_KYC: ExternalRefSpec = (
    "Wikipedia: Know your customer",
    "https://en.wikipedia.org/wiki/Know_your_customer",
    "wikipedia",
)
_WIKI_AML: ExternalRefSpec = (
    "Wikipedia: Money laundering",
    "https://en.wikipedia.org/wiki/Money_laundering",
    "wikipedia",
)
_WIKI_STRUCTURING: ExternalRefSpec = (
    "Wikipedia: Structuring",
    "https://en.wikipedia.org/wiki/Structuring",
    "wikipedia",
)
_WIKI_MULE: ExternalRefSpec = (
    "Wikipedia: Money mule",
    "https://en.wikipedia.org/wiki/Money_mule",
    "wikipedia",
)
_WIKI_SHAP: ExternalRefSpec = (
    "Wikipedia: Shapley value",
    "https://en.wikipedia.org/wiki/Shapley_value",
    "wikipedia",
)
_WIKI_PSI: ExternalRefSpec = (
    "Wikipedia: Concept drift",
    "https://en.wikipedia.org/wiki/Concept_drift",
    "wikipedia",
)
_WIKI_HITL: ExternalRefSpec = (
    "Wikipedia: Human-in-the-loop",
    "https://en.wikipedia.org/wiki/Human-in-the-loop",
    "wikipedia",
)
_WIKI_PR: ExternalRefSpec = (
    "Wikipedia: Precision and recall",
    "https://en.wikipedia.org/wiki/Precision_and_recall",
    "wikipedia",
)
_WIKI_FATF: ExternalRefSpec = (
    "Wikipedia: Financial Action Task Force",
    "https://en.wikipedia.org/wiki/Financial_Action_Task_Force",
    "wikipedia",
)
_FATF_REC: ExternalRefSpec = (
    "FATF Recommendations",
    "https://www.fatf-gafi.org/en/publications/Fatfrecommendations/Fatf-recommendations.html",
    "standard",
)

EXTERNAL_REFS: dict[str, list[ExternalRefSpec]] = {
    "kyc_ekyc": [_WIKI_KYC],
    "aml": [_WIKI_AML, _FATF_REC],
    "hitl": [_WIKI_HITL],
    "nut_quyet_dinh_hitl": [_WIKI_HITL],
    "shap": [_WIKI_SHAP],
    "psi": [_WIKI_PSI],
    "recall_precision": [_WIKI_PR],
    "kieu_gom_tien": [_WIKI_AML, _WIKI_MULE],
    "kieu_phan_tan_tien": [_WIKI_AML, _WIKI_STRUCTURING],
    "kieu_chuyen_vong": [_WIKI_AML],
    "kieu_phan_tan_roi_gom": [_WIKI_AML],
    "chia_nho_giao_dich": [_WIKI_STRUCTURING],
    "phan_lop": [_WIKI_AML],
    "tai_khoan_trung_chuyen": [_WIKI_MULE],
    "fatf": [_FATF_REC, _WIKI_FATF],
}
