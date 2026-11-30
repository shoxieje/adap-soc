"""Module 2B (no RAG): the AML rule catalog and the banking glossary the chatbot reads.

The tools are the contract's `list_aml_rules`, `get_aml_rule_detail` and
`lookup_banking_term` (`chatbot/tools_contract.json:1085-1329` on
`origin/chatbot/phase1-contracts` at a0c7ec3). The glossary's words are all in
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
- `CHECK_ERROR` is a flag, not a rule, but the contract's `role` enum has no flag value; its
  role is `alert_trigger` because T1 opens an alert for it (`engine.py:230-245`), and its
  `exact_logic` says it is a flag.
- `reviewer_guidance` is required and must be a string, and the repo has none: a code
  without an approved entry in `rule_texts.REVIEWER_GUIDANCE` answers `error`
  (`GUIDANCE_NOT_APPROVED`), never a placeholder.
- `auto_locks_account` is always false: nothing locks an account but a reviewer (D-008,
  `engine.py:234`).
"""

import time
import unicodedata
from dataclasses import dataclass
from functools import cache
from typing import Any, Final, Literal

from pydantic import BaseModel, ConfigDict

from app.aml_network import HUB, TOP_FEATURES
from app.chatbot import glossary_texts, rule_texts
from app.chatbot._common import (
    ToolInputError,
    ToolMeta,
    ToolResponse,
    check_choice,
    elapsed_ms,
    refusal,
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

Category = Literal["policy", "velocity", "drift", "network", "model_reason"]
Role = Literal[
    "alert_trigger",
    "feature_and_evidence",
    "monitoring_flag",
    "network_grouping",
    "shap_reason_code",
]
CATEGORIES: Final[tuple[str, ...]] = (
    "all",
    "policy",
    "velocity",
    "drift",
    "network",
    "model_reason",
)
# The reason codes `model_reason` leaves out: the velocity rules, listed under `velocity`.
MODEL_REASON_EXCLUDES: Final[frozenset[str]] = frozenset(RULES)
GUIDANCE_NOT_APPROVED: Final = "Nội dung hướng dẫn cho mã này chưa được duyệt"
SOURCE: Final = (
    "code:ekyc.policy.engine,ekyc/models.yaml,ekyc.risk.aml.rules,ekyc.risk.aml.labels,"
    "ekyc.risk.drift.psi,app.aml_network"
)


class RuleSummary(BaseModel):
    """One item of `list_aml_rules` (`tools_contract.json:1138-1174`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str
    name_vi: str
    category: Category
    role: Role
    threshold_summary: str


class RuleDetail(BaseModel):
    """The data of `get_aml_rule_detail` (`tools_contract.json:1214-1257`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str
    name_vi: str
    category: Category
    role: Role
    exact_logic: str
    parameters: dict[str, Any]
    source_code_ref: str
    reviewer_guidance: str
    auto_locks_account: Literal[False] = False


@dataclass(frozen=True)
class _Entry:
    summary: RuleSummary
    exact_logic: str
    parameters: dict[str, Any]
    source_code_ref: str

    def detail(self, guidance: str) -> RuleDetail:
        s = self.summary
        return RuleDetail(
            rule_id=s.rule_id,
            name_vi=s.name_vi,
            category=s.category,
            role=s.role,
            exact_logic=self.exact_logic,
            parameters=self.parameters,
            source_code_ref=self.source_code_ref,
            reviewer_guidance=guidance,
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
            "alert_trigger",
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


class LegalRefOut(BaseModel):
    """One cited legal text, with the article the term rests on ("" for the whole text)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    doc_number: str
    title: str
    article: str
    issued: str
    effective_from: str
    url: str
    status_note: str


class GlossaryEntry(BaseModel):
    """The data of `lookup_banking_term`: the contract's seven fields
    (`tools_contract.json:1291-1328`) and `legal_refs`, which the schema lets a tool add."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    term_id: str
    term_vi: str
    term_en: str
    definition_vi: str
    relevance_in_system: str
    related_rule_ids: list[str]
    standard_reference: str
    legal_refs: list[LegalRefOut]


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


def _legal_term(term: glossary_texts.LegalTerm) -> GlossaryTerm:
    extra = glossary_texts.GLOSSARY_B_EXTRA[term["term_id"]]
    refs = [
        LegalRefOut(article=article, **glossary_texts.LEGAL_REFS[doc])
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


def lookup_banking_term(term: object) -> dict[str, Any]:
    """A glossary term found by its name or an alias, ignoring case, diacritics and extra
    spaces; the whole name must match, never a part of it."""
    started = time.perf_counter()
    if not isinstance(term, str) or not term.strip():
        answer = refusal("error", "term không được để trống.", source=GLOSSARY_SOURCE)
    else:
        hit = _index().get(fold(term))
        if hit is None:
            answer = refusal(
                "not_found",
                f"Không có thuật ngữ {term.strip()!r} trong từ điển.",
                source=GLOSSARY_SOURCE,
                valid_values=[t.term_vi for t in glossary()],
            )
        else:
            answer = ToolResponse(
                status="ok",
                data=hit.answer().model_dump(),
                meta=ToolMeta(source=GLOSSARY_SOURCE),
            )
    return answer.with_latency(elapsed_ms(started)).as_dict()
