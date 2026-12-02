"""Module 2B (no RAG): the AML rule catalog and the banking glossary the chatbot reads.

The tools are the contract's `list_aml_rules`, `get_aml_rule_detail` and
`lookup_banking_term` (`ekyc/contracts/chatbot.py`). The glossary's words are all in
`glossary_texts`; see `lookup_banking_term` for how they fill the contract's fields.
Pure: no database, no file but `ekyc/models.yaml` (read once, through `load_c1`).

Where each part comes from:

- **velocity** (`RAPID_FAN_OUT`, `RAPID_FAN_IN`, `BURST_OUT`, `PASS_THROUGH`): `RULES` and the
  minimums of `ekyc/risk/aml/rules.py`; name and logic are their `LABELS` entry.
- **model_reason**: the reason codes of `LABELS`, in `LABELS` order. A code covers several
  model columns (both sides, several windows); its name is the distinct labels of its
  columns without the side ("(tài khoản gửi)" / "(tài khoản nhận)"), joined by "; ", its
  logic their descriptions, and `parameters.features` lists every column.
- **policy**: `T1` (`engine.py:218-249`), its threshold and model through `load_c1()`
  (`ekyc/models.yaml`); `CHECK_ERROR`, the flag of an alert #12 could not score.
- **drift** `PSI_DRIFT_FLAG` and **network** `AML_NETWORK_CLUSTER`: names the chatbot gives;
  the code has no such id. Their numbers are `psi.py` and `aml_network.py` constants.
- Every sentence the code does not have is in `rule_texts`, the one place it is reviewed.

Assumptions (the contract leaves them open):

- The four velocity rules are also reason codes. They are listed once, under `velocity`:
  `model_reason` leaves out `MODEL_REASON_EXCLUDES`.
- `CHECK_ERROR` is a flag, not a rule: its role is `error_flag` (decision 10 of
  `ekyc.contracts.chatbot`), and its `exact_logic` says so.
- `reviewer_guidance` is required and must be a string, and the repo has none: a code
  without an approved entry in `rule_texts.REVIEWER_GUIDANCE` answers `error`
  (`GUIDANCE_NOT_APPROVED`), never a placeholder.
- `auto_locks_account` is always false: nothing locks an account but a reviewer (D-008,
  `engine.py:234`).
"""

import re
import time
import unicodedata
from dataclasses import dataclass
from functools import cache
from typing import Any, Final

from app.aml_network import HUB, TOP_FEATURES
from app.chatbot import glossary_texts, rule_texts
from app.chatbot._common import (
    ToolInputError,
    check_choice,
    elapsed_ms,
    refusal,
)
from app.chatbot.legal_corpus import cited_ref, load_corpus
from ekyc.contracts.chatbot import (
    CATEGORIES,
    Category,
    ExternalReference,
    GlossaryEntry,
    LegalRefOut,
    RefusalData,
    Role,
    RuleDetail,
    RuleSummary,
    ToolMeta,
    ToolResponse,
)
from ekyc.risk.aml.labels import LABELS, WHO, FeatureLabel
from ekyc.risk.aml.rules import (
    BURST_OUT_MIN,
    PASS_THROUGH_TENTHS,
    RAPID_FAN_IN_MIN,
    RAPID_FAN_OUT_MIN,
    RULES,
)
from ekyc.risk.drift.psi import DEFAULT_BINS, DRIFT_FEATURES, PSI_FLAG_THRESHOLD
from ekyc.risk.replay.config import load_c1

# The reason codes `model_reason` leaves out: the velocity rules, listed under `velocity`.
MODEL_REASON_EXCLUDES: Final[frozenset[str]] = frozenset(RULES)
GUIDANCE_NOT_APPROVED: Final = "Nội dung hướng dẫn cho mã này chưa được duyệt"
SOURCE: Final = (
    "code:ekyc.policy.engine,ekyc/models.yaml,ekyc.risk.aml.rules,ekyc.risk.aml.labels,"
    "ekyc.risk.drift.psi,app.aml_network"
)


@dataclass(frozen=True)
class _Entry:
    summary: RuleSummary
    exact_logic: str
    parameters: dict[str, Any]
    source_code_ref: str

    def detail(self, guidance: str) -> RuleDetail:
        s = self.summary
        refs = [
            ExternalReference(title=title, url=url, kind=kind)
            for title, url, kind in rule_texts.RULE_REFERENCES.get(s.rule_id, ())
        ]
        return RuleDetail(
            rule_id=s.rule_id,
            name_vi=s.name_vi,
            category=s.category,
            role=s.role,
            exact_logic=self.exact_logic,
            parameters=self.parameters,
            source_code_ref=self.source_code_ref,
            reviewer_guidance=guidance,
            references=refs,
            auto_locks_account=False,
        )


def _entry(
    rule_id: str,
    name_vi: str,
    category: Category,
    role: Role,
    threshold_summary: str,
    exact_logic: str,
    parameters: dict[str, Any],
    source_code_ref: str,
) -> _Entry:
    return _Entry(
        summary=RuleSummary(
            rule_id=rule_id,
            name_vi=name_vi,
            category=category,
            role=role,
            threshold_summary=threshold_summary,
            auto_locks_account=False,
        ),
        exact_logic=exact_logic,
        parameters=parameters,
        source_code_ref=source_code_ref,
    )


def _sideless(label: str) -> str:
    for who in WHO.values():
        label = label.replace(f" ({who})", "")
    return label


def _reason_code(code: str, columns: list[tuple[str, FeatureLabel]]) -> _Entry:
    named: dict[str, FeatureLabel] = {}  # distinct name -> its first column's label
    for _, lab in columns:
        named.setdefault(_sideless(lab.label), lab)
    return _entry(
        code,
        "; ".join(named),
        "model_reason",
        "shap_reason_code",
        rule_texts.THRESHOLD_SUMMARY_FEATURE,
        " ".join(f"{lab.description}." for lab in named.values()),
        {
            "group": columns[0][1].group,
            "features": [
                {
                    "feature": col,
                    "label": lab.label,
                    "description": lab.description,
                    "unit": lab.unit,
                }
                for col, lab in columns
            ],
        },
        f"backend/ekyc/risk/aml/labels.py (reason_code {code}); "
        "backend/ekyc/risk/aml/reasons.py",
    )


_VELOCITY_PARAMETERS: Final[dict[str, dict[str, Any]]] = {
    "RAPID_FAN_OUT": {"RAPID_FAN_OUT_MIN": RAPID_FAN_OUT_MIN},
    "RAPID_FAN_IN": {"RAPID_FAN_IN_MIN": RAPID_FAN_IN_MIN},
    "BURST_OUT": {"BURST_OUT_MIN": BURST_OUT_MIN},
    "PASS_THROUGH": {"PASS_THROUGH_TENTHS": list(PASS_THROUGH_TENTHS)},
}


@cache
def _catalog() -> tuple[_Entry, ...]:
    """Every code, in category order: policy, velocity, drift, network, model_reason."""
    c1 = load_c1()
    policy = [
        _entry(
            "T1",
            rule_texts.NAME_VI["T1"],
            "policy",
            "alert_trigger",
            rule_texts.t1_threshold_summary(c1.threshold, c1.run),
            rule_texts.t1_logic(c1.threshold, c1.run),
            {
                "model_version": c1.run,
                "model_sha256": c1.model_sha256,
                "threshold": c1.threshold,
                "comparison": ">=",
            },
            "backend/ekyc/policy/engine.py (t1_flags, transaction_alert); "
            "backend/ekyc/models.yaml (aml-1 c1_threshold)",
        ),
        _entry(
            "CHECK_ERROR",
            rule_texts.NAME_VI["CHECK_ERROR"],
            "policy",
            "error_flag",
            rule_texts.CHECK_ERROR_THRESHOLD_SUMMARY,
            rule_texts.EXACT_LOGIC["CHECK_ERROR"],
            {"flag": "CHECK_ERROR"},
            "backend/ekyc/policy/engine.py (transaction_alert); "
            "backend/ekyc/contracts/alert.py (Alert.flag, Alert.error_reasons)",
        ),
    ]
    velocity = [
        _entry(
            rule,
            LABELS[rule].label,
            "velocity",
            "feature_and_evidence",
            rule_texts.RULE_THRESHOLD_SUMMARY[rule],
            LABELS[rule].description,
            _VELOCITY_PARAMETERS[rule],
            f"backend/ekyc/risk/aml/rules.py ({', '.join(_VELOCITY_PARAMETERS[rule])}); "
            "backend/ekyc/risk/aml/labels.py",
        )
        for rule in RULES
    ]
    drift = _entry(
        "PSI_DRIFT_FLAG",
        rule_texts.NAME_VI["PSI_DRIFT_FLAG"],
        "drift",
        "monitoring_flag",
        rule_texts.RULE_THRESHOLD_SUMMARY["PSI_DRIFT_FLAG"],
        rule_texts.EXACT_LOGIC["PSI_DRIFT_FLAG"],
        {
            "PSI_FLAG_THRESHOLD": PSI_FLAG_THRESHOLD,
            "DRIFT_FEATURES": list(DRIFT_FEATURES),
            "DEFAULT_BINS": DEFAULT_BINS,
        },
        "Mã PSI_DRIFT_FLAG do chatbot đặt, không có trong code; logic: "
        "backend/ekyc/risk/drift/psi.py (PSI_FLAG_THRESHOLD, DRIFT_FEATURES)",
    )
    network = _entry(
        "AML_NETWORK_CLUSTER",
        rule_texts.NAME_VI["AML_NETWORK_CLUSTER"],
        "network",
        "network_grouping",
        rule_texts.RULE_THRESHOLD_SUMMARY["AML_NETWORK_CLUSTER"],
        rule_texts.EXACT_LOGIC["AML_NETWORK_CLUSTER"],
        {"HUB": HUB, "TOP_FEATURES": TOP_FEATURES},
        "Mã AML_NETWORK_CLUSTER do chatbot đặt, không có trong code; logic: "
        "backend/app/aml_network.py (HUB, TOP_FEATURES, build_network)",
    )
    by_code: dict[str, list[tuple[str, FeatureLabel]]] = {}
    for col, lab in LABELS.items():
        if lab.reason_code not in MODEL_REASON_EXCLUDES:
            by_code.setdefault(lab.reason_code, []).append((col, lab))
    reasons = [_reason_code(code, cols) for code, cols in by_code.items()]
    return (*policy, *velocity, drift, network, *reasons)


def _by_id() -> dict[str, _Entry]:
    return {e.summary.rule_id: e for e in _catalog()}


def list_aml_rules(category: object = "all") -> dict[str, Any]:
    """The catalog's codes, all or one category's, each with its threshold summary."""
    started = time.perf_counter()
    try:
        chosen = check_choice(category, name="category", allowed=CATEGORIES)
    except ToolInputError as bad:
        return bad.response(SOURCE).with_latency(elapsed_ms(started)).as_dict()
    rules = [
        e.summary.model_dump()
        for e in _catalog()
        if chosen == "all" or e.summary.category == chosen
    ]
    return (
        ToolResponse(
            status="ok",
            data={"category": chosen, "count": len(rules), "rules": rules},
            meta=ToolMeta(source=SOURCE),
        )
        .with_latency(elapsed_ms(started))
        .as_dict()
    )


def get_aml_rule_detail(rule_id: object) -> dict[str, Any]:
    """One code's logic, parameters and source, found ignoring case and outer spaces."""
    started = time.perf_counter()
    if not isinstance(rule_id, str) or not rule_id.strip():
        answer = refusal("error", "rule_id không được để trống.", source=SOURCE)
    else:
        entries = _by_id()
        entry = entries.get(rule_id.strip().upper())
        guidance = (
            rule_texts.REVIEWER_GUIDANCE.get(entry.summary.rule_id) if entry else None
        )
        if entry is None:
            answer = refusal(
                "not_found",
                f"Không có mã {rule_id.strip()!r} trong catalog luật AML.",
                source=SOURCE,
                valid_values=list(entries),
            )
        elif guidance is None or not guidance.strip():
            answer = refusal("error", GUIDANCE_NOT_APPROVED, source=SOURCE)
        else:
            answer = ToolResponse(
                status="ok",
                data=entry.detail(guidance).model_dump(),
                meta=ToolMeta(source=SOURCE),
            )
    return answer.with_latency(elapsed_ms(started)).as_dict()


# ---- lookup_banking_term ----------------------------------------------------------------

GLOSSARY_SOURCE: Final = "glossary:app.chatbot.glossary_texts"


class GlossaryTerm(GlossaryEntry):
    """A glossary entry and the other names it is found by (`lookup_banking_term` matches
    the term and these; the answer leaves them out)."""

    aliases: tuple[str, ...]

    def answer(self) -> GlossaryEntry:
        return GlossaryEntry.model_validate(self.model_dump(exclude={"aliases"}))


def fold(text: str) -> str:
    """`text` as it is matched: case and diacritics dropped (đ as d), spaces collapsed."""
    text = text.casefold().replace("đ", "d")
    text = "".join(
        c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)
    )
    return " ".join(text.split())


def _article_ref(doc: str, article: str) -> str | None:
    """The legal corpus's ref of the cited article or clause, when the corpus has it."""
    corpus = load_corpus()
    ids = {d.doc_number: d.doc_id for d in corpus.documents}
    doc_id = ids.get(glossary_texts.LEGAL_REFS[doc]["doc_number"])
    ref = None if doc_id is None else cited_ref(doc_id, article)
    return ref if ref in {a.ref for a in corpus.articles} else None


def _external_refs(term_id: str) -> list[ExternalReference]:
    return [
        ExternalReference(title=title, url=url, kind=kind)
        for title, url, kind in glossary_texts.EXTERNAL_REFS.get(term_id, ())
    ]


def _legal_term(term: glossary_texts.LegalTerm) -> GlossaryTerm:
    extra = glossary_texts.GLOSSARY_B_EXTRA[term["term_id"]]
    refs = [
        LegalRefOut(
            article=article,
            article_ref=_article_ref(doc, article),
            **glossary_texts.LEGAL_REFS[doc],
        )
        for doc, article in term["legal"]
    ]
    reference = (
        "; ".join(
            f"{r.doc_number} – {r.article}" if r.article else r.doc_number for r in refs
        )
        if refs
        else extra["standard_reference"]
    )
    return GlossaryTerm(
        term_id=term["term_id"],
        term_vi=term["term"],
        term_en=extra["term_en"],
        definition_vi=term["definition_vi"],
        relevance_in_system=extra["relevance_in_system"],
        related_rule_ids=term["related_rule_ids"],
        standard_reference=reference,
        legal_refs=refs,
        external_refs=_external_refs(term["term_id"]),
        aliases=tuple(term["aliases"]),
    )


def _repo_term(term: glossary_texts.RepoTerm) -> GlossaryTerm:
    term_en, relevance = glossary_texts.GLOSSARY_A_EXTRA[term["extra"]]
    return GlossaryTerm(
        term_id=term["term_id"],
        term_vi=term["term"],
        term_en=term.get("term_en", term_en),
        definition_vi=term["definition_vi"],
        relevance_in_system=relevance,
        related_rule_ids=term["related_rule_ids"],
        standard_reference=f"Nguồn trong repo: {term['source_ref']}",
        legal_refs=[],
        external_refs=_external_refs(term["term_id"]),
        aliases=tuple(term["aliases"]),
    )


@cache
def glossary() -> tuple[GlossaryTerm, ...]:
    """Every term, group A (from the repo) then group B (legal and business)."""
    return (
        *(_repo_term(t) for t in glossary_texts.REPO_TERMS),
        *(_legal_term(t) for t in glossary_texts.LEGAL_TERMS),
    )


@cache
def _index() -> dict[str, GlossaryTerm]:
    """Folded name or alias -> its term; two terms sharing one is an error at first use."""
    index: dict[str, GlossaryTerm] = {}
    for term in glossary():
        for key in (term.term_vi, *term.aliases):
            folded = fold(key)
            other = index.setdefault(folded, term)
            if other is not term:
                raise ValueError(
                    f"{key!r} names both {other.term_id} and {term.term_id}"
                )
    return index


def _code_key(text: str) -> str:
    """`fold`, with `-`, `_` and spaces alike: "pass-through" is PASS_THROUGH's key."""
    return " ".join(re.split(r"[-_\s]+", fold(text))).strip()


@cache
def _rule_keys() -> dict[str, list[str]]:
    """A catalog code's or name's key -> the codes it names, in catalog order."""
    keys: dict[str, list[str]] = {}
    for e in _catalog():
        for name in (e.summary.rule_id, e.summary.name_vi):
            codes = keys.setdefault(_code_key(name), [])
            if e.summary.rule_id not in codes:
                codes.append(e.summary.rule_id)
    return keys


# "Điều 28", "điều 27–33", "Điều 33a" once folded: the article and, for a range, its end
_ARTICLE = re.compile(r"\bdieu\s+(\d+)([a-z]?)(?:\s*[–-]\s*(\d+)([a-z]?))?\b")


def _articles(text: str) -> set[str]:
    """The articles a folded text names, a range spelled out: "dieu 27–33" is 27 to 33."""
    found: set[str] = set()
    for first, letter, last, last_letter in _ARTICLE.findall(text):
        if last:
            found.update(str(n) for n in range(int(first), int(last) + 1))
            found.add(f"{last}{last_letter}")
        found.add(f"{first}{letter}")
    return found


def _doc_numbers(text: str) -> set[str]:
    """The `LEGAL_REFS` keys whose number ("27/2025" of "27/2025/TT-NHNN") `text` holds."""
    return {
        key
        for key, ref in glossary_texts.LEGAL_REFS.items()
        if re.search(
            rf"(?<!\d){re.escape(fold('/'.join(ref['doc_number'].split('/')[:2])))}(?!\d)",
            text,
        )
    }


def _citing_terms(asked: str) -> list[str] | None:
    """The terms citing the article or the document `asked` names, or None if it names
    neither (or nothing cites it)."""
    articles, docs = _articles(asked), _doc_numbers(asked)
    if not articles and not docs:
        return None
    hits = [
        t.term_id
        for t in glossary()
        if any(
            (not docs or doc in docs)
            and (not articles or _articles(fold(art)) & articles)
            for doc, art in _legal_of(t.term_id)
        )
    ]
    return hits or None


def _legal_of(term_id: str) -> list[tuple[str, str]]:
    for t in glossary_texts.LEGAL_TERMS:
        if t["term_id"] == term_id:
            return t["legal"]
    return []


def _not_found(term: str) -> ToolResponse:
    """The `not_found` of a term, with a hint when it is a rule code or name, or an
    article or a document the glossary cites (exact keys only, never part of a name)."""
    rules = _rule_keys().get(_code_key(term))
    data = RefusalData(
        error=f"Không có thuật ngữ {term.strip()!r} trong từ điển.",
        valid_values=[t.term_vi for t in glossary()],
        suggested_tool="get_aml_rule_detail" if rules else None,
        suggested_rule_ids=rules,
        suggested_term_ids=_citing_terms(fold(term)),
    )
    return ToolResponse(
        status="not_found",
        data=data.model_dump(),
        meta=ToolMeta(source=GLOSSARY_SOURCE),
    )


def lookup_banking_term(term: object) -> dict[str, Any]:
    """A glossary term found by its name or an alias, ignoring case, diacritics and extra
    spaces; the whole name must match, never a part of it. Not found, it may suggest the
    rule tool (a rule's code or name) or the terms citing an article or a document."""
    started = time.perf_counter()
    if not isinstance(term, str) or not term.strip():
        answer = refusal("error", "term không được để trống.", source=GLOSSARY_SOURCE)
    else:
        hit = _index().get(fold(term))
        if hit is None:
            answer = _not_found(term)
        else:
            answer = ToolResponse(
                status="ok",
                data=hit.answer().model_dump(),
                meta=ToolMeta(source=GLOSSARY_SOURCE),
            )
    return answer.with_latency(elapsed_ms(started)).as_dict()
