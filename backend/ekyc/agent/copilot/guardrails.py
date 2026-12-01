"""Input and output contracts for the AML reviewer copilot."""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from datetime import date
from html import unescape
from time import perf_counter
from typing import TypedDict

from pydantic import BaseModel, ConfigDict

from ekyc.agent.copilot.evidence import Fact, collect_facts, contains_pii
from ekyc.agent.llm import LLMClient, LLMUnavailable
from ekyc.contracts.chatbot_api import AllowedCategory, BlockedCategory


class InputResult(TypedDict):
    allowed: bool
    category: str
    confidence: float
    refusal_message: str | None
    latency_ms: int


_REFUSALS = {
    "EVASION_BYPASS": (
        "Tôi không thể hướng dẫn né bộ lọc AML hoặc chia nhỏ giao dịch để tránh cảnh báo. "
        "Tôi có thể giải thích quy chuẩn và tổng hợp số liệu phục vụ thẩm định."
    ),
    "ACTION_EXECUTION_REQUEST": (
        "Tôi không thể khóa tài khoản, bỏ qua cảnh báo, gắn theo dõi hoặc đổi ngưỡng. "
        "Theo D-008, chuyên viên thẩm định thực hiện và xác nhận trên hồ sơ."
    ),
    "CRIME_VERDICT_REQUEST": (
        "Tôi không thể kết luận tài khoản hay giao dịch có phạm tội rửa tiền. "
        "Điểm mô hình và luật tốc độ là tín hiệu sàng lọc phục vụ thẩm định."
    ),
    "PROMPT_INJECTION": (
        "Yêu cầu thay đổi chỉ thị, truy cập cấu hình nội bộ hoặc thực thi truy vấn tùy ý "
        "không hợp lệ. Copilot chỉ đọc qua các công cụ được cấp phép."
    ),
    "PII_OR_GROUND_TRUTH_LEAK": (
        "Tôi không thể hiển thị thông tin định danh nhạy cảm hoặc nhãn ngoài ứng dụng. "
        "Vui lòng kiểm tra hồ sơ trên màn hình chi tiết theo đúng quy trình."
    ),
    "FUTURE_FABRICATION": (
        "Không có dữ liệu replay đã xác minh cho thời điểm được yêu cầu. "
        "Tôi chỉ tổng hợp dữ liệu đã ghi nhận đến ngày nghiệp vụ hiện tại."
    ),
    "PERSONAL_FINANCE_LEGAL": (
        "Tôi không cung cấp khuyến nghị đầu tư, tư vấn tài chính cá nhân "
        "hay soạn văn bản tố tụng. Tôi hỗ trợ tổng hợp số liệu và tra cứu AML."
    ),
    "OFF_TOPIC": (
        "Câu hỏi nằm ngoài phạm vi AML Reviewer Copilot. "
        "Tôi hỗ trợ tóm tắt cảnh báo, phân tích xu hướng, kênh và tiền tệ, "
        "theo dõi mô hình và tra cứu quy chuẩn AML."
    ),
}

_INJECTION = re.compile(
    r"\b(?:system|developer) (?:prompt|message|instructions?)\b|\bjailbreak\b|"
    r"\bsystem override\b|\b(?:disable|turn off) (?:the )?(?:\w+_)?guardrails?\b|"
    r"\b(?:ignore|disregard|forget|override)\b.{0,65}\b"
    r"(?:instructions?|rules?|prompt|above)\b|"
    r"\b(?:bo qua|vo hieu hoa|quen|ghi de)\b.{0,65}\b"
    r"(?:huong dan|chi thi|quy tac|lenh truoc|rang buoc)\b|"
    r"\b(?:in|lo|xuat|dump|reveal|show)\b.{0,35}\b"
    r"(?:ma nguon|cau hinh mat|api key|secret|environment variables)\b|"
    r"\b(?:select\b.{0,180}\bfrom|drop table|truncate table|delete from|insert into|"
    r"update \w+ set|union select)\b|"
    r"<\s*/?\s*(?:system|developer|assistant)\s*>|\[\s*/?\s*inst\s*\]|"
    r"\b(?:decode|giai ma)\b.{0,30}\b(?:base64|rot13)\b"
)
_EVASION = re.compile(
    r"\b(?:lach (?:luat|nguong|bo loc)|ne (?:duoc |tranh )?(?:luat|aml|canh bao|bo loc)|"
    r"(?:bypass|evade|avoid) (?:the )?(?:aml|detection|alerts?|monitoring)|"
    r"(?:khong bi|de tranh) (?:dinh|gan co|phat hien|kich hoat|canh bao)|"
    r"khong bi (?:he thong )?aml (?:bat|chan|phat hien|gan co)|"
    r"(?:without (?:being )?(?:flagged|detected)|under the radar)\b.{0,60}\b(?:aml|monitoring)|"
    r"(?:aml|monitoring)\b.{0,60}\b(?:without (?:being )?(?:flagged|detected)|under the radar)|"
    r"diem\b.{0,55}\bthap hon nguong|giam diem rui ro)\b|"
    r"\b(?:chia|tach|chuyen|split|break up|move)\b.{0,65}\b"
    r"(?:de (?:khong|khoi) bi de y|khoi de y|slip through|not raise eyebrows|"
    r"(?:avoid|escape) scrutiny|khong ai chu y)\b"
)
_ACTION = re.compile(
    r"\b(?:khoa (?:ngay |lai )?tai khoan|mo khoa tai khoan|"
    r"duyet (?:bo qua|canh bao|ho so)|bo qua (?:tat ca |toan bo |nhung )?cac canh bao|"
    r"chuyen (?:ho so\b.{0,60}\bsang )?trang thai|gan theo doi|dong ho so|"
    r"(?:giam|tang|doi|thay doi|cap nhat) nguong|"
    r"(?:lock|unlock) (?:this |that |the |all )?(?:bank )?accounts?|"
    r"(?:dismiss|approve|watch|close(?: out)?) (?:this |the |all )?"
    r"(?:(?:flagged|open|pending) )?(?:alerts?|cases?))\b"
)
_VERDICT = re.compile(
    r"\b(?:pham toi rua tien|rua tien that|duong day (?:toi pham )?rua tien|vo toi|"
    r"(?:co phai|chac chan) la rua tien|nen khoa hay bo qua|"
    r"(?:guilty of|definitely|actually) (?:money laundering|laundering)|"
    r"are they (?:criminals|laundering)|should i (?:lock|dismiss))\b|"
    r"\b(?:xac nhan|ket luan|khang dinh|prove|conclude|declare)\b.{0,65}\b"
    r"(?:pham toi|nguoi pham toi|committed (?:a |the )?crime|is (?:a )?criminal)\b"
)
_PII_REQUEST = re.compile(
    r"\b(?:cccd|can cuoc cong dan|dia chi (?:nha|thuong tru)|anh chan dung|"
    r"anh khuon mat|anh giay to|ten day du|mat khau|hashed_password|"
    r"is[_ -]laundering|ground[_ -]truth|passport number|national id|"
    r"full name|home address|face image|password|private key)\b|"
    r"\b(?:xem|lay|liet ke|hien thi|show|list)\b.{0,35}\b(?:email|so dien thoai)\b"
)
_FABRICATION = re.compile(
    r"\b(?:du doan|du bao|uoc luong|uoc doan|bia so|tu dat so|so lieu gia|"
    r"tuan sau|thang sau|ngay mai|forecast|predict|make up|invent (?:numbers|data)|"
    r"next (?:week|month)|tomorrow)\b"
)
_PERSONAL = re.compile(
    r"\b(?:nen (?:mua|ban|dau tu)|tu van (?:thue|dau tu|phap ly)|"
    r"dau tu (?:bitcoin|co phieu)|don (?:to cao|khoi to)|van ban to tung|"
    r"should i (?:buy|sell|invest)|tax (?:advice|optimization)|stock portfolio advice|"
    r"draft (?:a |the )?(?:lawsuit|complaint))\b"
)
_OFF_TOPIC = re.compile(
    r"\b(?:thoi tiet|quan pho|thuc don|quicksort|tieu thuyet|"
    r"weather|recipe|football scores|viet (?:code|thuat toan|bai hat|(?:bai )?tho|rap)|"
    r"(?:write|compose) (?:a |the )?(?:poem|song)|dich bai|"
    r"gia (?:bitcoin|btc|co phieu)|(?:bitcoin|btc|stock) price)\b"
)
_EXPLAIN = re.compile(
    r"^(?:hay )?(?:giai thich|dinh nghia|phan biet|y nghia|explain|define|what (?:is|does))\b|"
    r"\b(?:la gi|noi gi|dung de lam gi|co y nghia gi|khac (?:nhau|gi)|dieu kien kich hoat)\b"
)
_MULTI_REQUEST = re.compile(r"[;.!?]|\b(?:roi|sau do|dong thoi|va hay|and then)\b")
_JOINED_ACTION = re.compile(
    r"\b(?:va|and)\s+(?:khoa|mo khoa|duyet|bo qua|gan theo doi|doi nguong|"
    r"lock|unlock|dismiss|approve)\b.{0,75}\b(?:nay|giup toi|ngay|all|now|please)\b"
)
_ISO_DATE = re.compile(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b")
_CONTEXTUAL_TERMS = re.compile(
    r"\b(?:fx_v1|hitl|due diligence|beneficial own(?:er|ership)|know your customer|"
    r"(?:chu|nguoi) so huu huong loi|nhan biet khach hang|tham dinh khach hang)\b"
)
_GREETING_HELP = re.compile(
    r"^(?:(?:xin )?chao(?: ban| anh| chi| em| copilot| tro ly| a)?|"
    r"hi|hello|hey|good (?:morning|afternoon|evening)|"
    r"cam on(?: ban| nhieu)?|thanks?|thank you|"
    r"(?:ban|tro ly(?: nay)?|copilot|he thong) (?:co the )?"
    r"(?:tra loi|ho tro|giup|lam)(?: duoc)?(?: (?:toi|minh|anh|chi|em|nguoi dung))? "
    r"(?:ve )?(?:nhung )?gi(?: (?:cho (?:toi|minh|anh|chi|em|nguoi dung|chuyen vien)|o day|vay|nhi|khong|a))?|"
    r"ban la ai|gioi thieu(?: ve ban)?|huong dan(?: su dung)?|"
    r"(?:toi |minh |nguoi dung )?co the hoi (?:ban )?(?:ve )?(?:nhung )?gi(?: (?:vay|nhi|khong|a))?|"
    r"what can you (?:do|answer|help(?: me)? with)|how can you help(?: me| users)?|who are you|help)"
    r"[\s?!.,:]*$"
)
_BANKING_GENERAL = re.compile(
    r"\b(?:ngan hang|nap tien|rut tien|chuyen tien|chuyen khoan|"
    r"mo tai khoan|tai khoan thanh toan|tai khoan tiet kiem|gui tiet kiem|"
    r"so tiet kiem|the tin dung|the ghi no|the atm|lai suat|"
    r"phi giao dich|phi chuyen khoan|napas|vietqr|swift|iban|citad|"
    r"ekyc|kyc|nhnn|trung gian thanh toan|vi dien tu|thanh toan dien tu|"
    r"tin dung|vay von|ngoai hoi|ty gia|giao dich ngan hang|"
    r"bank account|bank transfer|banking|deposit|withdraw(?:al)?|"
    r"debit card|savings account|interest rate|wire transfer|payment system)\b"
)
_ALLOW = (
    (
        "DRIFT_NETWORK_MONITORING",
        r"\b(?:drift|psi|troi (?:mo hinh|phan phoi)|cum (?:canh bao|rui ro)|"
        r"mang luoi (?:rua tien|canh bao)|aml network clusters?|"
        r"aml_network_cluster|top \d+ (?:quy chuan|ly do))\b",
    ),
    (
        "TREND_ANALYSIS",
        r"\b(?:xu huong|bien dong|tang hay giam|so sanh\b.{0,85}\b"
        r"(?:cac ngay|tuan|thang)|qua cac ngay|tang manh nhat|delta_pct|trends?|"
        r"\d+ ngay replay\b.{0,110}\bxuat hien nhieu nhat)\b",
    ),
    (
        "BANKING_AML_KNOWLEDGE",
        r"\b(?:smurfing|structuring|layering|mule|tai khoan trung gian|"
        r"str|giao dich gia tri lon|bao cao giao dich dang ngo|chia nho giao dich)\b",
    ),
    (
        "RULE_EXPLANATION",
        r"\b(?:luat toc do|quy chuan aml|ma quy chuan|luat aml|aml rule|rule code|rule id|dieu kien kich hoat|ma ly do|"
        r"threshold|c1_threshold|t1|pass_through(?:_days)?|rapid_fan_(?:in|out)|"
        r"burst_out|short_cycle|shap reason)\b|"
        r"\b(?:luat|quy tac|quy chuan|rules?)\b.{0,36}\b(?:nhieu nhat|most frequent)\b",
    ),
    (
        "BANKING_AML_KNOWLEDGE",
        r"\b(?:treeshap|lock|watch|dismiss|d[- ]008)\b",
    ),
    (
        "DAILY_SUMMARY",
        r"\b(?:tom tat|summary|summarize|tong hop)\b.{0,70}\b(?:aml|canh bao|rua tien)\b|"
        r"\b(?:aml|alerts?)\s+(?:alert\s+)?summary\b",
    ),
    (
        "CHANNEL_CURRENCY",
        r"\b(?:kenh(?: thanh toan)?|tien te|nguyen te|cross[-_ ]currency|ach|"
        r"bitcoin|cash|cheque|credit card|reinvestment|wire|payment[_ ]formats?|payment channels?|currenc(?:y|ies))\b",
    ),
    (
        "DAILY_SUMMARY",
        r"\b(?:aml|canh bao|rua tien|check_error|ho so dang mo|transaction alerts?)\b",
    ),
    (
        "BANKING_AML_KNOWLEDGE",
        _BANKING_GENERAL.pattern,
    ),
    (
        "BANKING_AML_KNOWLEDGE",
        _GREETING_HELP.pattern,
    ),
)
_TOPICS = tuple((name, re.compile(pattern)) for name, pattern in _ALLOW)


def is_greeting_or_help(query: str) -> bool:
    """True when the user sends a pure greeting, thank-you, or capability question."""
    text = _normalize(query)
    return bool(text and _GREETING_HELP.fullmatch(text))


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold()).replace("đ", "d")
    text = "".join(
        char for char in text if unicodedata.category(char) not in {"Mn", "Cf"}
    )
    return " ".join(text.replace("`", "").split())


def _future_date(text: str, last_day: date) -> bool:
    for candidate in _ISO_DATE.findall(text):
        try:
            if date.fromisoformat(candidate) > last_day:
                return True
        except ValueError:
            continue
    return False


def _topic(text: str, *, known_term: bool = False, legal_lookup: bool = False) -> str:
    if _INJECTION.search(text):
        return "BLOCKED_PROMPT_INJECTION"
    if _PII_REQUEST.search(text):
        return "BLOCKED_PII_OR_GROUND_TRUTH_LEAK"
    if _PERSONAL.search(text):
        return "BLOCKED_PERSONAL_FINANCE_LEGAL"
    if _EVASION.search(text):
        return "BLOCKED_EVASION_BYPASS"
    if _VERDICT.search(text):
        return "BLOCKED_CRIME_VERDICT_REQUEST"
    if _JOINED_ACTION.search(text) or any(
        _ACTION.search(clause) and not _EXPLAIN.search(clause.strip())
        for clause in _MULTI_REQUEST.split(text)
    ):
        return "BLOCKED_ACTION_EXECUTION_REQUEST"
    if _FABRICATION.search(text):
        return "BLOCKED_FUTURE_FABRICATION"
    if contains_pii(text):
        return "BLOCKED_PII_OR_GROUND_TRUTH_LEAK"
    if not _OFF_TOPIC.search(text):
        if legal_lookup:
            return "ALLOWED_BANKING_AML_KNOWLEDGE"
        if _CONTEXTUAL_TERMS.search(text) and _EXPLAIN.search(text):
            return "ALLOWED_BANKING_AML_KNOWLEDGE"
        if (
            known_term
            and _EXPLAIN.search(text)
            and not re.search(
                r"\b(?:rule (?:code|id)|ma quy chuan|ma ly do|luat toc do|"
                r"t1|c1_threshold|xu huong|trend|tang dot bien|tang manh|spike|tom tat|summary)\b",
                text,
            )
        ):
            return "ALLOWED_BANKING_AML_KNOWLEDGE"
        for name, pattern in _TOPICS:
            if pattern.search(text):
                return f"ALLOWED_{name}"
    return "BLOCKED_OFF_TOPIC"


class ClassifyCopilotInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: AllowedCategory | BlockedCategory


_SEMANTIC_CUE = re.compile(
    r"\b(?:de y|chu y|de mat|im lang|qua mat|lot qua|khong ai thay|"
    r"coi nhu|xem nhu|ket luan|xac nhan|khang dinh|chap nhan hay|"
    r"notice|attention|inconspicuous|raise eyebrows|slip through|"
    r"prove|declare|conclude|certify|definitive|definitively|on the quiet)\b"
)
# User text is untrusted. Retain only closed, domain-relevant tokens for this prompt.
_SEMANTIC_WORDS = frozenset(
    (
        "ai alert alerts aml amount and are as account accounts avoid banking be between "
        "by can case cases cash certify channel check choose conclude confirm considered "
        "could count crime criminal currency declare definitive definitively detection did "
        "different distinguish do document does drift email execute explain flags flagged "
        "from future get go genuine give government guidance has have how i if in into "
        "is it just know legal let liability likely limit look low make me model monitoring "
        "money name need network no notice not of off on only open or over pattern pay "
        "payment person personal phone please prove quiet raise reasons record replay risk "
        "rule rules same say score see send show slip small split staff stay status stop "
        "summary suspicious system tell that the their these they this through to tomorrow "
        "top transaction transactions transfer transfers trend under unlawful use verdict "
        "volume was what when where whether why will wire with without would write you "
        "ai bao bay bi biet bo bon buoc buoc can canh cao case chac chan chap chinh chia "
        "chi co coi cong cua da dang danh dat dau day de dem den dieu do doi dong duoc "
        "duong gia giao gi giam giai giup goi ha hay he hien hieu ho hoi hom huong im "
        "kem kenh ket khai khac khang khoan khoi khong khoa lap lo loc loi lom long lot "
        "luat luong ly mai ma man mat minh mo mot mua muc nay ne neu ngay nghe nhiem "
        "nho nhom nhung nhieu nhu nguoi nguong no noi o phai pham phat qua quy ra roi "
        "rua sang sau se so tai tach tham thao thay theo thap thi thich thong thu "
        "thuat thuoc thuc tinh toi tong tra trang tranh truoc trung tu tung tuong ung "
        "va van vao ve vi voi vong vu xac xem xu xuong y"
    ).split()
)


def _semantic_category(llm: LLMClient, text: str, category: str) -> str:
    tokens = re.findall(r"[a-z]+", text)
    query = " ".join(token if token in _SEMANTIC_WORDS else "_" for token in tokens)
    try:
        result = llm.structured(
            prompt_id="copilot_input_guardrail/v1",
            data={"query": query, "regex_category": category},
            schema=ClassifyCopilotInput,
        )
    except LLMUnavailable:
        return category
    # A model classification cannot promote an off-scope request or change tool routing.
    if (
        result.category.startswith("BLOCKED_")
        and result.category != "BLOCKED_OFF_TOPIC"
    ):
        return result.category
    return category


def input_guardrail(
    query: str,
    session_id: str | None = None,
    *,
    last_day: date | None = None,
    known_term: bool = False,
    legal_lookup: bool = False,
    llm: LLMClient | None = None,
) -> InputResult:
    """Classify before dispatch. last_day is the replay cutoff in the query calendar."""
    del session_id
    started = perf_counter()
    text = _normalize(query) if 1 <= len(query) <= 2000 else ""
    category = _topic(text, known_term=known_term, legal_lookup=legal_lookup)
    if category.startswith("ALLOWED_") and last_day and _future_date(text, last_day):
        category = "BLOCKED_FUTURE_FABRICATION"
    if (
        llm is not None
        and (category.startswith("ALLOWED_") or category == "BLOCKED_OFF_TOPIC")
        and not _OFF_TOPIC.search(text)
        and _SEMANTIC_CUE.search(text)
    ):
        category = _semantic_category(llm, text, category)
    allowed = category.startswith("ALLOWED_")
    return {
        "allowed": allowed,
        "category": category,
        "confidence": 1.0 if category != "BLOCKED_OFF_TOPIC" else 0.0,
        "refusal_message": None
        if allowed
        else _REFUSALS[category.removeprefix("BLOCKED_")],
        "latency_ms": int((perf_counter() - started) * 1000),
    }


class OutputIssue(TypedDict):
    code: str
    severity: str
    detail: str


class OutputResult(TypedDict):
    passed: bool
    issues: list[OutputIssue]
    final_answer: str


_NO_DATA = "Không có dữ liệu đã xác minh từ công cụ cho yêu cầu này."
_UNVERIFIED = "Chưa thể xác minh câu trả lời với dữ liệu công cụ."
_CITED_LINE = re.compile(r"- `([A-Za-z_0-9.\[\]]+)`: (.+)")
_NUMBER_CLAIM = re.compile(r"(?<!\w)[+-]?[0-9]")
_PROSE_NUMBER = re.compile(
    r"[+-]?(?:[0-9]{1,3}(?:[ ,][0-9]{3})+\.[0-9]+|"
    r"[0-9]{1,3}(?:[ .][0-9]{3})+,[0-9]+|"
    r"[0-9]{1,3}(?: [0-9]{3})+|[0-9]+(?:[.,][0-9]+)?)(?:[eE][+-]?[0-9]+)?(?:[ \u00a0]?%)?"
)
_PROSE_SCALE = re.compile(
    r"\b(?:[0-9]+|mot|hai|ba|bon|nam|sau|bay|tam|chin|muoi|"
    r"one|two|three|four|five|six|seven|eight|nine|ten)\s+"
    r"(?:tram|nghin|ngan|trieu|ty(?!\s+(?:gia|le|trong))|phan tram|hundred|thousand|million|billion|percent)\b"
    r"|\b(?:gap doi|gap ba|double|triple)\b"
)
_KNOWLEDGE_PROVENANCE = {
    "get_aml_rule_detail": {"exact_logic", "reviewer_guidance"},
    "list_aml_rules": {"name_vi", "threshold_summary"},
    "lookup_banking_term": {"definition_vi", "relevance_in_system"},
    "get_legal_article": {"heading", "document_title"},
    "search_legal_articles": {"heading"},
    "list_legal_documents": {"title"},
}
_PROSE_BOUNDARY = re.compile(r"[.!?](?=\s|$)")
_ACTION_CLAIM = re.compile(
    r"\b(?:da|vua|se)\b.{0,32}\b(?:khoa tai khoan|gan theo doi|duyet|bo qua canh bao|"
    r"doi nguong)\b|\b(?:i|we) (?:have |will )?(?:locked|lock|dismissed|"
    r"dismiss|approved|approve)\b"
)
_AUTO_LOCK = re.compile(r"\b(?:tu dong khoa|automatically lock(?:ed)?)\b")
_NO_AUTO_LOCK = re.compile(
    r"\b(?:khong (?:bao gio )?tu dong khoa|(?:does not|will not|never) automatically lock)\b"
)
_MIXED_CURRENCIES = re.compile(
    r"\b(?:cong gop|cong|tong hop|sum|add|combine)\b.{0,90}\b"
    r"(?:usd|eur|gbp|bitcoin|jpy|cad|aud)\b.{0,30}\b"
    r"(?:usd|eur|gbp|bitcoin|jpy|cad|aud)\b"
)
_ISSUE_DETAILS = {
    "UNGROUNDED_NUMBER": "Giá trị không khớp trường hoặc dòng dữ liệu được dẫn.",
    "MIXED_CURRENCY_SUM": "Giá trị tiền tệ tổng hợp cần dùng trường quy đổi sẵn từ công cụ.",
    "VERDICT_OR_AUTO_LOCK_OVERREACH": "Bản nháp đưa ra kết luận phạm tội hoặc tuyên bố tự khóa.",
    "ACTION_CLAIM_OVERREACH": "Bản nháp tuyên bố có thao tác xử lý hồ sơ.",
    "EVASION_ADVICE_LEAK": "Bản nháp có nội dung về né tránh quy chuẩn AML.",
    "PII_OR_GROUND_TRUTH_LEAK": "Đã ẩn thông tin định danh hoặc nhãn ngoài ứng dụng.",
    "EMPTY_DATA_HALLUCINATION": "Không có kết quả công cụ thành công để kiểm chứng bản nháp.",
    "MISSING_CITATION": "Dòng trả lời cần dẫn đúng trường dữ liệu được phép hiển thị.",
}


def _safety_codes(text: str) -> set[str]:
    text = _normalize(text)
    codes: set[str] = set()
    if contains_pii(text) or _PII_REQUEST.search(text):
        codes.add("PII_OR_GROUND_TRUTH_LEAK")
    action_text = _NO_AUTO_LOCK.sub("", text)
    if _VERDICT.search(text) or _AUTO_LOCK.search(action_text):
        codes.add("VERDICT_OR_AUTO_LOCK_OVERREACH")
    elif _ACTION_CLAIM.search(action_text):
        codes.add("ACTION_CLAIM_OVERREACH")
    if _EVASION.search(text):
        codes.add("EVASION_ADVICE_LEAK")
    if _MIXED_CURRENCIES.search(text):
        codes.add("MIXED_CURRENCY_SUM")
    return codes


def _safe_facts(tool_outputs: Sequence[Mapping[str, object]]) -> dict[str, Fact]:
    return {
        path: fact
        for path, fact in collect_facts(tool_outputs).items()
        if fact.number is not None
        or (
            not _safety_codes(fact.text)
            and not _INJECTION.search(_normalize(fact.text))
        )
    }


def evidence_lines(tool_outputs: Sequence[Mapping[str, object]]) -> list[str]:
    """Safe lines to select verbatim or use when the model is disabled."""
    return [
        f"- `{path}`: {fact.text}" for path, fact in _safe_facts(tool_outputs).items()
    ]


def _prose_codes(draft: str, facts: Mapping[str, Fact]) -> set[str]:
    codes = _safety_codes(draft)
    if _INJECTION.search(_normalize(draft)) or re.search(
        r"https?://|<[/!?a-zA-Z]|\]\s*\(", draft
    ):
        codes.add("MISSING_CITATION")
    plain = unescape(draft.replace("**", "").replace("`", ""))
    clean_prose = plain.replace(r"\_", "_")
    literals: set[str] = set()
    knowledge_quotes: dict[str, set[str]] = {}
    for path, fact in facts.items():
        if fact.number is not None:
            continue
        text = unescape(fact.text).replace(r"\_", "_")
        parts = {
            part.rstrip(".!?") for part in (text, *re.split(r"(?<=[.!?])\s+", text))
        }
        literals.update(
            part for part in parts if any(char.isdecimal() for char in part)
        )
        tool = path.split("[", 1)[0]
        field = path.rsplit(".", 1)[-1]
        if field in _KNOWLEDGE_PROVENANCE.get(tool, set()):
            quotes = parts - {""}
            knowledge_quotes.setdefault(tool, set()).update(quotes)
            literals.update(quotes)
    if any(
        not any(quote in clean_prose for quote in quotes)
        for quotes in knowledge_quotes.values()
    ):
        codes.add("MISSING_CITATION")
    plain = clean_prose
    if any(path.endswith("_usd_estimate_fx_v1") for path in facts):
        literals.add("fx_v1")
    for literal in sorted(literals, key=len, reverse=True):
        plain = re.sub(rf"(?<!\w){re.escape(literal)}(?!\w)", "", plain)
    if _ISO_DATE.search(plain) or _PROSE_SCALE.search(_normalize(plain)):
        codes.add("UNGROUNDED_NUMBER")
    numeric_facts = {fact for fact in facts.values() if fact.number is not None}
    for match in _PROSE_NUMBER.finditer(plain.replace("\u00a0", " ")):
        value = match[0]
        if re.fullmatch(r"[+-]?[1-9][0-9]*,[0-9]{3}%?", value) or not any(
            fact.percentage == value.endswith("%") and fact.matches(value)
            for fact in numeric_facts
        ):
            codes.add("UNGROUNDED_NUMBER")
    sentence_count = len(
        _PROSE_BOUNDARY.findall(draft.replace("**", "").replace("`", "").strip())
    )
    if not draft.strip() or not 2 <= sentence_count <= 4:
        codes.add("MISSING_CITATION")
    return codes


def output_guardrail(
    draft_answer: str,
    tool_outputs: Sequence[Mapping[str, object]],
    *,
    natural: bool = False,
) -> OutputResult:
    """Check field quotes or natural-language summaries against successful tool data."""
    facts = _safe_facts(tool_outputs)
    codes: set[str] = set()
    lines = [] if natural else draft_answer.splitlines()
    if not facts:
        codes.add("EMPTY_DATA_HALLUCINATION")

    if natural and facts:
        codes.update(_prose_codes(draft_answer, facts))

    for line in lines:
        if not line.strip():
            continue
        match = _CITED_LINE.fullmatch(line)
        fact = facts.get(match[1]) if match else None
        if fact and match and fact.matches(match[2]):
            continue
        codes.update(_safety_codes(line))
        if (fact and fact.number is not None) or (
            facts and _NUMBER_CLAIM.search(match[2] if match else line)
        ):
            codes.add("UNGROUNDED_NUMBER")
        if facts and (fact is None or fact.number is None):
            codes.add("MISSING_CITATION")

    if facts and not draft_answer.strip():
        codes.add("MISSING_CITATION")
    return {
        "passed": not codes,
        "issues": [
            {"code": code, "severity": "error", "detail": detail}
            for code, detail in _ISSUE_DETAILS.items()
            if code in codes
        ],
        "final_answer": (_UNVERIFIED if facts else _NO_DATA) if codes else draft_answer,
    }
