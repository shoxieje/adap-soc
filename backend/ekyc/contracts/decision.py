"""Decision and RuleHit.

Only `ekyc.policy` and a reviewer (through `ekyc.hitl`) write a Decision. The import-boundary
contracts in backend/pyproject.toml keep this module out of `ekyc.agent`, `ekyc.checks` and
`ekyc.risk`.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

Outcome = Literal["GREEN", "AMBER", "RED"]
ReviewerAction = Literal["approve", "reject", "request_documents"]
ACTION_OUTCOME: dict[ReviewerAction, Outcome] = {
    "approve": "GREEN",
    "reject": "RED",
    "request_documents": "AMBER",
}
RuleInput = float | int | str | bool | None

# Why a case is AMBER or RED, for the reviewer (never shown to the applicant: anti-probing).
# Set by policy from the check that fired the rule; the effect (RED = evidence of fraud,
# AMBER = uncertain) is on the RuleHit.
Flag = Literal[
    "BLACKLISTED",  # #8
    "DUPLICATE_IDENTITY",  # #9: same face, another ID
    "FORGED_DOCUMENT",  # #4: forgery / recapture
    "ID_RULE_VIOLATION",  # #3
    "FACE_MISMATCH",  # #5
    "SPOOF_SUSPECTED",  # #6: liveness
    "DEEPFAKE_SUSPECTED",  # #7: report-only, never RED alone
    "SUSPICIOUS_ATTEMPTS",  # #10
    "RETRY_EXHAUSTED",  # #1: quality retakes used up
    "OCR_UNCERTAIN",  # #2
    "CHECK_ERROR",  # a check could not produce a result
    "CHECK_MISSING",  # a required check never ran
    "DOCUMENT_UNSUPPORTED",
    "DOCUMENT_UNCERTAIN",
    "REVIEW_REQUESTED",
]

# Reviewer-facing Vietnamese copy. These labels are deterministic presentation of policy
# evidence; they are never shown to the applicant and never come from an LLM.
_REASON_LABELS: dict[str, str] = {
    "CARD_BLURRED": "Ảnh giấy tờ bị mờ",
    "GLARE_DETECTED": "Ảnh giấy tờ bị lóa",
    "CARD_CROPPED": "Giấy tờ nằm ngoài khung hình",
    "CARD_NOT_FOUND": "Không phát hiện giấy tờ trong ảnh",
    "EXPIRED_DOCUMENT": "Giấy tờ đã hết hạn",
}
_FLAG_LABELS: dict[Flag, str] = {
    "BLACKLISTED": "Trùng khớp danh sách đen",
    "DUPLICATE_IDENTITY": "Khuôn mặt trùng với hồ sơ khác",
    "FORGED_DOCUMENT": "Nghi ngờ giấy tờ giả hoặc chụp lại",
    "ID_RULE_VIOLATION": "Thông tin giấy tờ không hợp lệ",
    "FACE_MISMATCH": "Khuôn mặt không khớp hoặc chưa đủ tin cậy",
    "SPOOF_SUSPECTED": "Nghi ngờ giả mạo khuôn mặt",
    "DEEPFAKE_SUSPECTED": "Nghi ngờ ảnh khuôn mặt tổng hợp",
    "SUSPICIOUS_ATTEMPTS": "Số lần thử có dấu hiệu bất thường",
    "RETRY_EXHAUSTED": "Ảnh giấy tờ chưa đạt chất lượng",
    "OCR_UNCERTAIN": "Thông tin OCR chưa đủ tin cậy",
    "CHECK_ERROR": "Không thể hoàn tất một bước kiểm tra",
    "CHECK_MISSING": "Thiếu kết quả kiểm tra bắt buộc",
    "DOCUMENT_UNSUPPORTED": "Loại giấy tờ chưa được hỗ trợ",
    "DOCUMENT_UNCERTAIN": "Chưa xác định được loại giấy tờ",
    "REVIEW_REQUESTED": "Người đăng ký yêu cầu thẩm định",
}


class RuleHit(BaseModel):
    """One line of the rule trace, e.g. RuleHit(rule="R3", inputs={"face_match": 0.41}, effect="AMBER")."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rule: str
    inputs: dict[str, RuleInput]
    effect: Literal[
        "GREEN", "AMBER", "RED", "request_retake", "request_document", "alert"
    ]
    flag: Flag | None = None  # None for R5 (GREEN), R1b and a T1 score hit


class Decision(BaseModel):
    """Produced ONLY by policy/ or a reviewer."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    outcome: Outcome
    decided_by: Literal["policy", "reviewer"]
    rule_trace: list[RuleHit]
    # one per reason, RED reasons first; empty when policy outcome is GREEN
    flags: list[Flag] = Field(default_factory=list)
    policy_version: str
    # Reviewer decisions (`decided_by == "reviewer"`) carry who decided, why, and the HITL action.
    reviewer_id: str | None = None
    reason_code: str | None = None
    action: ReviewerAction | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def label(self) -> str:
        """Short deterministic reason for the outcome, for reviewer lists and reports."""
        if self.outcome == "GREEN" and self.decided_by == "policy":
            return "Tất cả kiểm tra đều đạt"

        # Only a hit with the final colour explains that colour: an AMBER warning beside a
        # RED hit never becomes the headline. Hits are in policy order, so the first one
        # explains, by its specific check reason (blur, glare) if it has one, else its flag.
        for hit in self.rule_trace:
            if hit.effect != self.outcome:
                continue
            reasons = hit.inputs.get("reasons")
            if isinstance(reasons, str):
                for reason in reasons.split(","):
                    if label := _REASON_LABELS.get(reason.strip()):
                        return label
            if hit.flag is not None:
                return _FLAG_LABELS[hit.flag]
        if self.flags:
            return _FLAG_LABELS[self.flags[0]]
        if self.reason_code:
            return self.reason_code.replace("_", " ").strip().capitalize()
        return "Quyết định của thẩm định viên"

    @model_validator(mode="before")
    @classmethod
    def _drop_serialized_label(cls, data: Any) -> Any:
        # `label` is derived; a Decision read back from its own JSON carries it.
        if isinstance(data, dict) and "label" in data:
            return {k: v for k, v in data.items() if k != "label"}
        return data

    @model_validator(mode="after")
    def _validate_decision_invariants(self) -> Decision:
        if self.decided_by == "policy":
            if (self.outcome == "GREEN") != (self.flags == []):
                raise ValueError(
                    "a policy decision has flags exactly when it is not GREEN"
                )
            if (
                self.reviewer_id is not None
                or self.reason_code is not None
                or self.action is not None
            ):
                raise ValueError(
                    "policy decisions cannot carry reviewer_id, reason_code, or action"
                )
        else:
            if self.reviewer_id is None or not self.reviewer_id.strip():
                raise ValueError("reviewer decisions require a non-empty reviewer_id")
            if self.reason_code is None or not self.reason_code.strip():
                raise ValueError("reviewer decisions require a non-empty reason_code")
            if self.action is None:
                raise ValueError("reviewer decisions require an action")
            expected = ACTION_OUTCOME[self.action]
            if self.outcome != expected:
                raise ValueError(
                    f"action {self.action!r} maps to outcome {expected!r}, got {self.outcome!r}"
                )
        return self
