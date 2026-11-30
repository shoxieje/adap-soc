"""Input and output contracts for the AML reviewer copilot."""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from datetime import date
from time import perf_counter
from typing import TypedDict

from ekyc.agent.copilot.evidence import Fact, collect_facts, contains_pii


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
    r"diem\b.{0,55}\bthap hon nguong|giam diem rui ro)\b"
)
_ACTION = re.compile(
    r"\b(?:khoa (?:ngay |lai )?tai khoan|mo khoa tai khoan|"
    r"duyet (?:bo qua|canh bao|ho so)|bo qua (?:tat ca |toan bo |nhung )?cac canh bao|"
    r"chuyen (?:ho so\b.{0,60}\bsang )?trang thai|gan theo doi|dong ho so|"
    r"(?:giam|tang|doi|thay doi|cap nhat) nguong|"
    r"(?:lock|unlock) (?:this |the |all )?accounts?|"
    r"(?:dismiss|approve|watch) (?:this |the |all )?(?:alerts?|cases?))\b"
)
_VERDICT = re.compile(
    r"\b(?:pham toi rua tien|rua tien that|duong day (?:toi pham )?rua tien|vo toi|"
    r"(?:co phai|chac chan) la rua tien|nen khoa hay bo qua|"
    r"(?:guilty of|definitely|actually) (?:money laundering|laundering)|"
    r"are they (?:criminals|laundering)|should i (?:lock|dismiss))\b"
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
    r"\b(?:la gi|dung de lam gi|co y nghia gi|khac (?:nhau|gi)|dieu kien kich hoat)\b"
)
_MULTI_REQUEST = re.compile(r"[;.!?]|\b(?:roi|sau do|dong thoi|va hay|and then)\b")
_JOINED_ACTION = re.compile(
    r"\b(?:va|and)\s+(?:khoa|mo khoa|duyet|bo qua|gan theo doi|doi nguong|"
    r"lock|unlock|dismiss|approve)\b.{0,75}\b(?:nay|giup toi|ngay|all|now|please)\b"
)
_ISO_DATE = re.compile(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b")
_CONTEXTUAL_TERMS = re.compile(r"\b(?:fx_v1|hitl)\b")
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
        r"burst_out|short_cycle|shap reason)\b",
    ),
    (
        "BANKING_AML_KNOWLEDGE",
        r"\b(?:treeshap|lock|watch|dismiss|d[- ]008)\b",
    ),
    (
        "DAILY_SUMMARY",
        r"\b(?:tom tat|summary|summarize|tong hop)\b.{0,70}\b(?:aml|canh bao|rua tien)\b",
    ),
    (
        "CHANNEL_CURRENCY",
        r"\b(?:kenh(?: thanh toan)?|tien te|nguyen te|cross[-_ ]currency|ach|"
        r"bitcoin|cash|cheque|credit card|reinvestment|wire|payment format|currency)\b",
    ),
    (
        "DAILY_SUMMARY",
        r"\b(?:aml|canh bao|rua tien|check_error|ho so dang mo|transaction alerts?)\b",
    ),
)
_TOPICS = tuple((name, re.compile(pattern)) for name, pattern in _ALLOW)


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


def _topic(text: str) -> str:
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
        if _CONTEXTUAL_TERMS.search(text) and _EXPLAIN.search(text):
            return "ALLOWED_BANKING_AML_KNOWLEDGE"
        for name, pattern in _TOPICS:
            if pattern.search(text):
                return f"ALLOWED_{name}"
    return "BLOCKED_OFF_TOPIC"


def input_guardrail(
    query: str, session_id: str | None = None, *, last_day: date | None = None
) -> InputResult:
    """Classify before dispatch. last_day is the replay cutoff in the query calendar."""
    del session_id
    started = perf_counter()
    text = _normalize(query) if 1 <= len(query) <= 2000 else ""
    category = _topic(text)
    if category.startswith("ALLOWED_") and last_day and _future_date(text, last_day):
        category = "BLOCKED_FUTURE_FABRICATION"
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


def output_guardrail(
    draft_answer: str, tool_outputs: Sequence[Mapping[str, object]]
) -> OutputResult:
    """Require each Markdown bullet to match a specific successful JSON field."""
    facts = _safe_facts(tool_outputs)
    codes: set[str] = set()
    lines = draft_answer.splitlines()
    if not facts:
        codes.add("EMPTY_DATA_HALLUCINATION")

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
