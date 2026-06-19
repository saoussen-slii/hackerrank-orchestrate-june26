"""Typed data structures passed between decoupled pipeline stages."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ClaimInput:
    user_id: str
    image_paths: tuple[str, ...]
    user_claim: str
    claim_object: str

    @property
    def image_paths_raw(self) -> str:
        from config import LIST_FIELD_SEPARATOR

        return LIST_FIELD_SEPARATOR.join(self.image_paths)


@dataclass(frozen=True)
class UserHistory:
    user_id: str
    past_claim_count: int
    accept_claim: int
    manual_review_claim: int
    rejected_claim: int
    last_90_days_claim_count: int
    history_flags: tuple[str, ...]
    history_summary: str

    @property
    def history_flags_raw(self) -> str:
        from config import LIST_FIELD_SEPARATOR

        if not self.history_flags or self.history_flags == ("none",):
            return "none"
        return LIST_FIELD_SEPARATOR.join(self.history_flags)


@dataclass(frozen=True)
class EvidenceRequirement:
    requirement_id: str
    claim_object: str
    applies_to: str
    minimum_image_evidence: str


@dataclass(frozen=True)
class PreparedImage:
    image_id: str
    relative_path: str
    absolute_path: str
    mime_type: str
    width: int | None = None
    height: int | None = None


@dataclass(frozen=True)
class ImageAnalysis:
    image_id: str
    is_usable: bool
    detected_object: str | None = None
    detected_part: str | None = None
    detected_issue: str | None = None
    severity: str = "unknown"
    risk_flags: tuple[str, ...] = ()
    grounds_decision: bool = False
    notes: str = ""


@dataclass(frozen=True)
class VisionAnalysisResult:
    image_analyses: tuple[ImageAnalysis, ...]
    conversation_summary: str = ""
    claimed_part: str | None = None
    claimed_issue: str | None = None
    raw_model_response: str | None = None
    evidence_standard_met: bool | None = None
    evidence_standard_met_reason: str | None = None
    risk_flags: tuple[str, ...] = ()
    claim_status: str | None = None
    claim_status_justification: str | None = None
    supporting_image_ids: tuple[str, ...] = ()
    valid_image: bool | None = None
    severity: str | None = None

    @property
    def has_complete_assessment(self) -> bool:
        return self.claim_status is not None


@dataclass(frozen=True)
class ClaimDecision:
    evidence_standard_met: bool
    evidence_standard_met_reason: str
    risk_flags: str
    issue_type: str
    object_part: str
    claim_status: str
    claim_status_justification: str
    supporting_image_ids: str
    valid_image: bool
    severity: str


@dataclass(frozen=True)
class ClaimOutput:
    claim: ClaimInput
    decision: ClaimDecision

    def as_row(self) -> dict[str, str]:
        decision = self.decision
        claim = self.claim
        return {
            "user_id": claim.user_id,
            "image_paths": claim.image_paths_raw,
            "user_claim": claim.user_claim,
            "claim_object": claim.claim_object,
            "evidence_standard_met": _bool_to_csv(decision.evidence_standard_met),
            "evidence_standard_met_reason": decision.evidence_standard_met_reason,
            "risk_flags": decision.risk_flags,
            "issue_type": decision.issue_type,
            "object_part": decision.object_part,
            "claim_status": decision.claim_status,
            "claim_status_justification": decision.claim_status_justification,
            "supporting_image_ids": decision.supporting_image_ids,
            "valid_image": _bool_to_csv(decision.valid_image),
            "severity": decision.severity,
        }


def _bool_to_csv(value: bool) -> str:
    return "true" if value else "false"
