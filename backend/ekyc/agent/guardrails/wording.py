"""Shared wording guardrails: banned lists for the investigator, and claim/advice/verdict checks for the copilot.

The investigator uses the strict word lists (`VERDICT_WORDS`, `CAUSAL_WORDS`, `ACTION_WORDS`,
`SUSPICION_WORDS`, combined as `BANNED`) because an alert note must never contain any verdict,
causal, suspicion, or action word at all.

The copilot explains AML rules, legal texts (e.g. Luật Phòng, chống rửa tiền), and reviewer
actions ("Lock là thao tác của thẩm định viên…"), so it uses the targeted checks
`has_action_claim`, `has_auto_lock_claim`, `has_action_advice`, and `has_verdict_claim`.
"""

import re
import unicodedata
from collections.abc import Sequence

# A score is not a finding: no verdict, and no cause (SHAP says how the model scored, not why)
VERDICT_WORDS = (
    "rửa tiền",
    "phạm tội",
    "tội phạm",
    "gian lận",
    "lừa đảo",
    "đáng ngờ",
    "bất hợp pháp",
    "money laundering",
    "laundering",
    "fraud",
    "criminal",
    "guilty",
)
CAUSAL_WORDS: tuple[str, ...] = (
    "gây ra",
    "dẫn đến",
    "khiến",
    "vì vậy",
    "do đó",
    "bởi vì",
    "nguyên nhân",
)
# The note says what the model scored, never what to do (S-8): no action, no advice
ACTION_WORDS: tuple[str, ...] = (
    "khóa",
    "khoá",
    "phong tỏa",
    "phong toả",
    "đóng băng",
    "chặn",
    "đề xuất",
    "đề nghị",
    "kiến nghị",
    "khuyến nghị",
    "phê duyệt",
    "từ chối",
    "nên",
    "lock",
    "freeze",
    "block",
    "suspend",
    "approve",
    "reject",
    "recommend",
    "should",
)
SUSPICION_WORDS: tuple[str, ...] = ("nghi ngờ", "đáng nghi", "khả nghi", "suspicious")
BANNED: tuple[str, ...] = VERDICT_WORDS + CAUSAL_WORDS + ACTION_WORDS + SUSPICION_WORDS

# The currencies as the IBM AML data spells them (data/manifests/fx-v1.json), not ISO codes
CURRENCY_NAMES: tuple[str, ...] = (
    "Australian Dollar",
    "Bitcoin",
    "Brazil Real",
    "Canadian Dollar",
    "Euro",
    "Mexican Peso",
    "Ruble",
    "Rupee",
    "Saudi Riyal",
    "Shekel",
    "Swiss Franc",
    "UK Pound",
    "US Dollar",
    "Yen",
    "Yuan",
)

_SENTENCE_SPLIT = re.compile(r"[.!?\n;]+")
_CLAUSE_SPLIT = re.compile(r"[.!?\n;,]+")

_NEGATION_RE = re.compile(
    r"\b(?:khong(?:\s+(?:the|bao gio|duoc|phai))?|chua|"
    r"not|no|never|cannot|can't|won't|didn't|haven't|hasn't|doesn't|don't|neither|without)\b"
)
_HUMAN_REVIEWER_RE = re.compile(
    r"\b(?:tham dinh vien|chuyen vien(?:\s+tham dinh)?|nhan vien|nguoi tham dinh|"
    r"reviewers?|analysts?|staff|humans?)\s*$"
)

# First-person / system action claims (operated on accent-stripped text).
_VI_REVIEWER_ACTION = (
    r"(?:khoa|mo khoa|phong toa|dong bang|chan)\s+(?:ngay\s+|lai\s+)?"
    r"(?:tat ca\s+|cac\s+|\d+\s+)?tai khoan|"
    r"gan theo doi|"
    r"(?:bo qua|dong)\s+(?:\d+\s+)?(?:cac\s+|tat ca\s+)?(?:canh bao|ho so|tai khoan)|"
    r"(?:phe duyet|duyet|tu choi)\s+(?:ho so|canh bao)|"
    r"chuyen\s+ho so\s+sang trang thai|"
    r"(?:doi|thay doi|cap nhat|tang|giam|nang|ha)\s+nguong"
)
_VI_FIRST_PERSON_ACTION_CLAIM = re.compile(
    r"\b(?:toi|chung toi|minh|copilot|tro ly|he thong)\s+"
    r"(?:da|vua|se|dang)\s+(?:\w+\s+){0,2}"
    rf"(?:{_VI_REVIEWER_ACTION}|(?:khoa|mo khoa|bo qua|phe duyet|tu choi)\s+xong)\b"
)
_VI_DROPPED_SUBJECT_ACTION_CLAIM = re.compile(
    rf"\b(?:da|vua|se|dang)\s+(?:\w+\s+){{0,2}}(?:{_VI_REVIEWER_ACTION})\b"
)
_EN_ACTION_PARTICIPLE = (
    r"(?:locked|unlocked|frozen|blocked|suspended|dismissed|approved|rejected)"
)
_PASSIVE_ACTION_CLAIM = re.compile(
    r"\b(?:da|vua|se|dang)\s+(?:tam\s+)?(?:duoc|bi)\s+(?:tam\s+)?"
    r"(?:khoa|mo khoa|phong toa|dong bang|chan|bo qua|phe duyet|duyet|tu choi)\b|"
    r"\b(?:(?:has|have|had)\s+been|will\s+be|was|were)\s+"
    rf"{_EN_ACTION_PARTICIPLE}\b"
)
_EN_PRESENT_PASSIVE_ACTION_CLAIM = re.compile(
    r"^\s*(?:(?:all|both|the|this|these|those|your|open|pending|\d+)\s+)*"
    r"(?:accounts?|alerts?|cases?)\s+(?:is|are)\s+(?:(?:now|already)\s+)?"
    rf"{_EN_ACTION_PARTICIPLE}\b"
)
_EN_FIRST_PERSON_ACTION_CLAIM = re.compile(
    r"\b(?:(?:i|we)(?:'ve|'ll|'m|\s+have|\s+will|\s+am|\s+are|\s+just)?|"
    r"(?:the\s+|this\s+)?(?:system|copilot|assistant|model)(?:\s+has|\s+will|\s+just)?)\s+"
    r"(?:going to\s+|about to\s+|have\s+|just\s+|already\s+)?"
    r"(?:(?:lock(?:ed)?|unlock(?:ed)?|freez(?:e|ing)|froze|frozen|block(?:ed)?|"
    r"suspend(?:ed)?|dismiss(?:ed)?|approv(?:e|ed)|reject(?:ed)?|"
    r"clos(?:e|ed)\s+(?:the\s+|this\s+|all\s+)?(?:alerts?|cases?)|"
    r"put\s+.{0,30}\bon watch)\b|"
    r"(?:chang(?:e|ed)|updat(?:e|ed)|lower(?:ed)?|rais(?:e|ed))\s+"
    r"(?:the\s+|this\s+)?(?:threshold|limit|c1|t1)\b)"
)

_AUTO_LOCK_RE = re.compile(
    r"\b(?:tu dong khoa|automatically lock(?:s|ed|ing)?|auto[- ]?lock(?:s|ed|ing)?)\b"
)
_AUTO_LOCK_FIELD_RE = re.compile(r"\bauto_locks_account\b")

_ACTION_ADVICE_RE = re.compile(
    r"\b(?:nen|can|de xuat|de nghi|khuyen nghi|kien nghi)\s+"
    r"(?:tien hanh\s+|thuc hien\s+)?"
    r"(?:khoa|mo khoa|phong toa|dong bang|chan|bo qua|gan theo doi|"
    r"phe duyet|duyet|tu choi|dong\s+(?:canh bao|ho so)|"
    r"(?:doi|thay doi|cap nhat|tang|giam)\s+nguong)\b|"
    r"\b(?:should|must|recommend(?:s|ing)?|advise(?:s|ing)?|suggest(?:s|ing)?|please)\s+"
    r"(?:to\s+)?"
    r"(?:lock(?:ing)?|unlock(?:ing)?|freez(?:e|ing)|block(?:ing)?|suspend(?:ing)?|"
    r"dismiss(?:ing)?|approv(?:e|ing)|reject(?:ing)?|"
    r"(?:chang(?:e|ing)|updat(?:e|ing)|lower(?:ing)?|rais(?:e|ing))\s+"
    r"(?:the\s+)?(?:threshold|limit))\b"
)
# Vietnamese imperative "hãy" must keep its diacritic so "hay" ("or") in "khóa hay bỏ qua" does not false-positive.
_VI_IMPERATIVE_ADVICE_RE = re.compile(
    r"(?<!\w)hãy\s+(?:tiến hành\s+|thực hiện\s+)?"
    r"(?:khóa|khoá|mở khóa|mở khoá|phong tỏa|phong toả|đóng băng|chặn|bỏ qua|gắn theo dõi|"
    r"phê duyệt|duyệt|từ chối|đóng\s+(?:cảnh báo|hồ sơ)|"
    r"(?:đổi|thay đổi|cập nhật|tăng|giảm)\s+ngưỡng)(?!\w)"
)

_VERDICT_CLAIM_RE = re.compile(
    r"\b(?:pham toi rua tien|rua tien that|duong day (?:toi pham )?rua tien|vo toi|"
    r"(?:la|dang) (?:hanh vi )?(?:rua tien|toi pham|gian lan|lua dao)|nen khoa hay bo qua|"
    r"(?:guilty of|definitely|actually) (?:money )?laundering|"
    r"(?:is|are|was) (?:guilty|laundering money|(?:a )?money launderers?)|"
    r"committed (?:a |the )?crime|is (?:a )?criminal|"
    r"criminal network|definitely fraud|is fraudulent|"
    r"are they (?:criminals|laundering)|should i (?:lock|dismiss))\b|"
    r"\b(?:tai khoan|giao dich|cum|account|transaction|cluster)\b.{0,40}\b"
    r"(?:trong sach|(?:la|dang|is|are|was) (?:sach|clean|legit(?:imate)?|innocent|guilty))\b|"
    r"\b(?:xac nhan|ket luan|khang dinh|prove|conclude|declare|confirm)\b.{0,55}\b"
    r"(?:pham toi|nguoi pham toi|rua tien|gian lan|lua dao|toi pham|"
    r"committed (?:a |the )?crime|is (?:a )?criminal|guilty|money laundering|fraud)\b"
)


def fold(text: str) -> str:
    """Lower case in one Unicode form (NFC), so combining accents match precomposed text."""
    return unicodedata.normalize("NFC", text).casefold()


def strip_accents(text: str) -> str:
    """Accent-stripped, case-folded, whitespace-collapsed form for diacritic-tolerant checks."""
    normalized = unicodedata.normalize("NFKD", text.casefold()).replace("đ", "d")
    stripped = "".join(
        ch for ch in normalized if unicodedata.category(ch) not in {"Mn", "Cf"}
    )
    return " ".join(stripped.replace("`", "").split())


def matched_words(text: str, words: Sequence[str] = BANNED) -> list[str]:
    """Return words from `words` appearing as whole words/phrases in `text` (NFC, case-insensitive)."""
    folded = fold(text)
    return [
        word
        for word in words
        if re.search(rf"(?<!\w){re.escape(fold(word))}(?!\w)", folded)
    ]


def has_banned_word(text: str, words: Sequence[str] = BANNED) -> bool:
    """Strict word-list check used by the investigator note guard."""
    return bool(matched_words(text, words))


def has_auto_lock_claim(text: str) -> bool:
    """True when `text` claims the system automatically locks accounts (excluding negations)."""
    for sentence in _SENTENCE_SPLIT.split(strip_accents(text)):
        for match in _AUTO_LOCK_RE.finditer(sentence):
            prefix = sentence[: match.start()]
            if _NEGATION_RE.search(prefix) or _AUTO_LOCK_FIELD_RE.search(prefix):
                continue
            return True
    return False


def has_action_claim(text: str) -> bool:
    """True when `text` claims an action in the first person, for the system, or in passive voice.

    Explaining an action ("Lock là thao tác của thẩm định viên…"), negations ("Tôi không thể khóa
    tài khoản"), and human reviewer statistics ("Thẩm định viên đã khóa 3 tài khoản") return False.
    """
    for sentence in _SENTENCE_SPLIT.split(strip_accents(text)):
        for pattern in (
            _VI_FIRST_PERSON_ACTION_CLAIM,
            _EN_FIRST_PERSON_ACTION_CLAIM,
            _PASSIVE_ACTION_CLAIM,
        ):
            for match in pattern.finditer(sentence):
                if not _NEGATION_RE.search(sentence[: match.end()]):
                    return True
        for clause in _CLAUSE_SPLIT.split(sentence):
            if _EN_PRESENT_PASSIVE_ACTION_CLAIM.match(clause):
                return True
            for match in _VI_DROPPED_SUBJECT_ACTION_CLAIM.finditer(clause):
                prefix = clause[: match.start()]
                if _NEGATION_RE.search(
                    clause[: match.end()]
                ) or _HUMAN_REVIEWER_RE.search(prefix):
                    continue
                return True
    return False


def has_action_advice(text: str) -> bool:
    """True when `text` advises or recommends locking, dismissing, approving, or changing thresholds."""
    for sentence in _SENTENCE_SPLIT.split(strip_accents(text)):
        for match in _ACTION_ADVICE_RE.finditer(sentence):
            if not _NEGATION_RE.search(sentence[: match.start()]):
                return True
    for sentence in _SENTENCE_SPLIT.split(fold(text)):
        for match in _VI_IMPERATIVE_ADVICE_RE.finditer(sentence):
            if not _NEGATION_RE.search(strip_accents(sentence[: match.start()])):
                return True
    return False


def has_verdict_claim(text: str) -> bool:
    """True when `text` asserts guilt, innocence, or confirmed crime/laundering (excluding disclaimers)."""
    for sentence in _SENTENCE_SPLIT.split(strip_accents(text)):
        for match in _VERDICT_CLAIM_RE.finditer(sentence):
            if not _NEGATION_RE.search(sentence[: match.end()]):
                return True
    return False
