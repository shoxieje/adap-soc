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
- **Group B** (`LEGAL_TERMS`, `GLOSSARY_B_EXTRA`): legal and business terms,
  word for word as supplied by the chatbot lead.
"""

from typing import NotRequired, TypedDict

from ekyc.contracts.chatbot import ReferenceKind


class LegalTerm(TypedDict):
    term_id: str
    term: str
    aliases: list[str]
    definition_vi: str
    legal_refs: list[str]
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

# The supplied entries, word for word, but one sentence: the last sentence of
# `giao_dich_dang_ngo`'s definition ("Trong ứng dụng này, …") is its relevance now.
LEGAL_TERMS: list[LegalTerm] = [
    {
        "term_id": "giao_dich_dang_ngo",
        "term": "Giao dịch đáng ngờ",
        "aliases": ["STR", "báo cáo giao dịch đáng ngờ", "suspicious transaction"],
        "definition_vi": "Giao dịch có dấu hiệu bất thường hoặc có cơ sở hợp lý để nghi ngờ tài sản trong giao dịch có nguồn gốc từ tội phạm hoặc liên quan đến rửa tiền. Khi phát hiện, đối tượng báo cáo phải gửi báo cáo đến Cục Phòng, chống rửa tiền thuộc Ngân hàng Nhà nước.",
        "legal_refs": [
            "LPCRT_2022/D26",
            "LPCRT_2022/D27",
            "LPCRT_2022/D28",
            "LPCRT_2022/D29",
            "LPCRT_2022/D30",
            "LPCRT_2022/D31",
            "LPCRT_2022/D32",
            "LPCRT_2022/D33",
            "LPCRT_2022/D33a",
            "TT27_2025/D7",
        ],
        "related_rule_ids": [],
    },
    {
        "term_id": "giao_dich_gia_tri_lon",
        "term": "Giao dịch có giá trị lớn phải báo cáo",
        "aliases": ["large value transaction", "giao dịch giá trị lớn"],
        "definition_vi": "Giao dịch có giá trị từ mức do Thủ tướng Chính phủ quy định trở lên phải báo cáo Ngân hàng Nhà nước. Mức hiện hành là từ 400 triệu đồng, theo Quyết định 11/2023/QĐ-TTg, áp dụng từ ngày 01/12/2023.",
        "legal_refs": ["LPCRT_2022/D25/K2", "QD11_2023/D3"],
        "related_rule_ids": [],
    },
    {
        "term_id": "chuyen_tien_dien_tu_phai_bao_cao",
        "term": "Giao dịch chuyển tiền điện tử phải báo cáo",
        "aliases": ["chuyển tiền điện tử", "báo cáo chuyển tiền điện tử"],
        "definition_vi": "Theo Thông tư 27/2025/TT-NHNN, giao dịch chuyển tiền điện tử trong nước từ 500 triệu đồng trở lên, hoặc chuyển tiền quốc tế từ 1.000 USD trở lên, phải báo cáo Cục Phòng, chống rửa tiền.",
        "legal_refs": ["TT27_2025/D9"],
        "related_rule_ids": [],
    },
    {
        "term_id": "chia_nho_giao_dich",
        "term": "Chia nhỏ giao dịch",
        "aliases": ["smurfing", "structuring"],
        "definition_vi": 'Cách chia một khoản tiền lớn thành nhiều giao dịch nhỏ, chuyển qua nhiều tài khoản hoặc ví, hoặc thực hiện nhiều giao dịch có giá trị gần mức phải báo cáo. Luật Phòng, chống rửa tiền nêu các biểu hiện này trong dấu hiệu đáng ngờ của lĩnh vực ngân hàng (Điều 28 khoản 2) và trung gian thanh toán (Điều 29 khoản 3); với tài sản mã hoá, Điều 33a khoản 1 dùng đúng cụm "chia nhỏ giao dịch".',
        "legal_refs": ["LPCRT_2022/D28/K2", "LPCRT_2022/D29/K3", "LPCRT_2022/D33a/K1"],
        "related_rule_ids": ["RAPID_FAN_OUT", "RAPID_FAN_IN", "BURST_OUT"],
    },
    {
        "term_id": "phan_lop",
        "term": "Phân lớp dòng tiền",
        "aliases": ["layering"],
        "definition_vi": "Giai đoạn chuyển tiền qua nhiều tài khoản, nhiều hình thức thanh toán hoặc nhiều loại tiền để làm khó truy vết nguồn gốc. Đây là khái niệm nghiệp vụ chung, không phải thuật ngữ được định nghĩa trong luật.",
        "legal_refs": [],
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
        "legal_refs": [],
        "related_rule_ids": ["PASS_THROUGH", "RAPID_FAN_IN"],
    },
    {
        "term_id": "cuc_pcrt",
        "term": "Cục Phòng, chống rửa tiền",
        "aliases": ["Cục PCRT"],
        "definition_vi": "Đơn vị thuộc Ngân hàng Nhà nước Việt Nam tiếp nhận báo cáo giao dịch đáng ngờ và các báo cáo phòng, chống rửa tiền khác.",
        "legal_refs": ["TT27_2025/D7"],
        "related_rule_ids": [],
    },
    {
        "term_id": "luat_pcrt",
        "term": "Luật Phòng, chống rửa tiền",
        "aliases": ["Luật PCRT", "14/2022/QH15"],
        "definition_vi": "Luật số 14/2022/QH15, có hiệu lực từ ngày 01/03/2023, được sửa đổi, bổ sung bởi Luật số 23/2026/QH16 có hiệu lực từ ngày 01/12/2026.",
        "legal_refs": ["LPCRT_2022"],
        "related_rule_ids": [],
    },
    {
        "term_id": "thong_tu_27_2025",
        "term": "Thông tư 27/2025/TT-NHNN",
        "aliases": ["Thông tư 27", "TT 27/2025"],
        "definition_vi": "Thông tư của Ngân hàng Nhà nước hướng dẫn thực hiện một số điều của Luật Phòng, chống rửa tiền, ban hành ngày 15/9/2025, có hiệu lực từ ngày 01/11/2025, thay thế Thông tư 09/2023/TT-NHNN.",
        "legal_refs": ["TT27_2025"],
        "related_rule_ids": [],
    },
    {
        "term_id": "fatf",
        "term": "FATF",
        "aliases": ["Lực lượng đặc nhiệm tài chính", "Financial Action Task Force"],
        "definition_vi": "Lực lượng đặc nhiệm tài chính, tổ chức liên chính phủ ban hành các khuyến nghị quốc tế về phòng, chống rửa tiền. Luật Phòng, chống rửa tiền 2022 được xây dựng để thực hiện các khuyến nghị này.",
        "legal_refs": [],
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
    # no English name of its own: each pattern takes its IBM name (`REPO_TERMS` `term_en`)
    "kiểu rửa tiền (gom, phân tán, chuyển vòng, phân tán rồi gom…)": (
        "",
        "Các kiểu mẫu có trong dữ liệu IBM HI-Small. Luật vận tốc và đặc trưng đồ thị như RAPID_FAN_IN, RAPID_FAN_OUT, SHORT_CYCLE nhắm vào một số kiểu này.",
    ),
    "hình thức thanh toán": (
        "Payment format",
        "Hình thức thanh toán là đặc trưng đầu vào của mô hình (mã PAYMENT_FORMAT).",
    ),
    "fx_v1": (
        "Fixed exchange rate table",
        "Hệ thống dùng bảng này để ước tính giá trị theo USD trên cùng một cơ sở và giữ số tiền theo nguyên tệ khi báo cáo. Cộng trực tiếp số tiền khác nguyên tệ sẽ trộn các đơn vị tiền tệ.",
    ),
    "quyết định cảnh báo AML": (
        "AML alert decisions",
        "Bỏ qua hoặc Theo dõi gỡ hạn chế do cảnh báo đó gây ra. Tài khoản vẫn bị hạn chế nếu còn cảnh báo mở hoặc một quyết định Khoá tài khoản trong đợt phát lại hiện tại.",
    ),
}

_PATTERNS = "kiểu rửa tiền (gom, phân tán, chuyển vòng, phân tán rồi gom…)"
_PATTERN_SOURCE = "docs/product/prd.md:94; docs/logs/experiment-log.md:26"
_PATTERN_RULES = ["RAPID_FAN_IN", "RAPID_FAN_OUT", "SHORT_CYCLE"]

# Each rewritten short from its `source_ref`, nothing added.
REPO_TERMS: list[RepoTerm] = [
    {
        "term_id": "fx_v1",
        "term": "fx_v1",
        "aliases": ["bảng tỷ giá cố định", "fixed exchange rate table"],
        "definition_vi": "Bảng tỷ giá cố định ghi số đơn vị tiền tệ trên một USD, suy ra từ tập huấn luyện IBM AML HI-Small. Chia số tiền nguyên tệ cho tỷ giá tương ứng để quy đổi sang USD.",
        "source_ref": "data/manifests/fx-v1.json; backend/ekyc/risk/aml/fx.py:174-193; backend/ekyc/risk/tools/README.md:12-16",
        "extra": "fx_v1",
        "related_rule_ids": [],
    },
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
        "term": "Quyết định cảnh báo AML",
        "aliases": [
            "Bỏ qua",
            "Theo dõi",
            "Khoá tài khoản",
            "dismiss",
            "watch",
            "lock",
            "GREEN_dismiss",
            "AMBER_watch",
            "RED_lock",
        ],
        "definition_vi": "Thẩm định viên chọn Bỏ qua (GREEN) cho giao dịch bình thường, Theo dõi (AMBER) khi cần xem tiếp hoặc Khoá tài khoản (RED) để hạn chế giao dịch. Thẩm định viên phải ghi lý do khi chọn Theo dõi hoặc Khoá tài khoản.",
        "source_ref": "frontend/src/components/Staff/DecisionForm.tsx:19-33; backend/app/bank.py:132-148",
        "extra": "quyết định cảnh báo AML",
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
    "kieu_gom_tien": [_WIKI_AML, _WIKI_MULE],
    "kieu_phan_tan_tien": [_WIKI_AML, _WIKI_STRUCTURING],
    "kieu_chuyen_vong": [_WIKI_AML],
    "kieu_phan_tan_roi_gom": [_WIKI_AML],
    "chia_nho_giao_dich": [_WIKI_STRUCTURING],
    "phan_lop": [_WIKI_AML],
    "tai_khoan_trung_chuyen": [_WIKI_MULE],
    "fatf": [_FATF_REC, _WIKI_FATF],
}
