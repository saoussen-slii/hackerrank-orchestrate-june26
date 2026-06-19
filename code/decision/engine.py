"""Combine vision output, evidence rules, and user history into final decisions."""

from __future__ import annotations

from config import LIST_FIELD_SEPARATOR
from models.types import (
    ClaimDecision,
    ClaimInput,
    EvidenceRequirement,
    UserHistory,
    VisionAnalysisResult,
)


class DecisionEngine:
    """Maps structured vision analysis into the required output schema."""

    def decide(
        self,
        claim: ClaimInput,
        vision: VisionAnalysisResult,
        user_history: UserHistory | None,
        requirements: tuple[EvidenceRequirement, ...],
    ) -> ClaimDecision:
        if vision.has_complete_assessment:
            return self._decision_from_vision_assessment(vision)

        risk_flags = self._collect_risk_flags(vision, user_history)
        valid_image = self._is_valid_image_set(vision)
        evidence_standard_met, evidence_reason = self._evaluate_evidence_standard(
            vision,
            requirements,
        )
        claim_status, justification, supporting_ids = self._determine_claim_status(
            claim,
            vision,
            evidence_standard_met,
        )
        issue_type, object_part = self._resolve_issue_and_part(vision)
        severity = self._resolve_severity(vision)

        return ClaimDecision(
            evidence_standard_met=evidence_standard_met,
            evidence_standard_met_reason=evidence_reason,
            risk_flags=risk_flags,
            issue_type=issue_type,
            object_part=object_part,
            claim_status=claim_status,
            claim_status_justification=justification,
            supporting_image_ids=supporting_ids,
            valid_image=valid_image,
            severity=severity,
        )

    def _decision_from_vision_assessment(self, vision: VisionAnalysisResult) -> ClaimDecision:
        supporting_ids = (
            LIST_FIELD_SEPARATOR.join(vision.supporting_image_ids)
            if vision.supporting_image_ids
            else "none"
        )
        risk_flags = (
            LIST_FIELD_SEPARATOR.join(vision.risk_flags) if vision.risk_flags else "none"
        )
        return ClaimDecision(
            evidence_standard_met=bool(vision.evidence_standard_met),
            evidence_standard_met_reason=vision.evidence_standard_met_reason or "",
            risk_flags=risk_flags,
            issue_type=vision.claimed_issue or "unknown",
            object_part=vision.claimed_part or "unknown",
            claim_status=vision.claim_status or "not_enough_information",
            claim_status_justification=vision.claim_status_justification or "",
            supporting_image_ids=supporting_ids,
            valid_image=bool(vision.valid_image),
            severity=vision.severity or "unknown",
        )

    def _collect_risk_flags(
        self,
        vision: VisionAnalysisResult,
        user_history: UserHistory | None,
    ) -> str:
        flags: list[str] = []
        for analysis in vision.image_analyses:
            flags.extend(analysis.risk_flags)

        if user_history and user_history.history_flags:
            for flag in user_history.history_flags:
                if flag != "none" and flag not in flags:
                    flags.append(flag)

        if not flags:
            return "none"
        return LIST_FIELD_SEPARATOR.join(dict.fromkeys(flags))

    def _is_valid_image_set(self, vision: VisionAnalysisResult) -> bool:
        if not vision.image_analyses:
            return False
        return any(analysis.is_usable for analysis in vision.image_analyses)

    def _evaluate_evidence_standard(
        self,
        vision: VisionAnalysisResult,
        requirements: tuple[EvidenceRequirement, ...],
    ) -> tuple[bool, str]:
        if not vision.image_analyses:
            return False, "No images were submitted for review."

        usable_images = [analysis for analysis in vision.image_analyses if analysis.is_usable]
        if not usable_images:
            return False, "Submitted images are not usable for automated review."

        if requirements:
            requirement = requirements[0]
            return True, requirement.minimum_image_evidence

        return True, "At least one submitted image is usable for review."

    def _determine_claim_status(
        self,
        claim: ClaimInput,
        vision: VisionAnalysisResult,
        evidence_standard_met: bool,
    ) -> tuple[str, str, str]:
        if not evidence_standard_met:
            return (
                "not_enough_information",
                "The submitted images do not provide enough evidence to evaluate the claim.",
                "none",
            )

        supporting_ids = LIST_FIELD_SEPARATOR.join(
            analysis.image_id for analysis in vision.image_analyses if analysis.is_usable
        )
        if not supporting_ids:
            supporting_ids = "none"

        return (
            "not_enough_information",
            (
                "Decision logic is not yet implemented; defaulting to "
                "not_enough_information until vision analysis is wired in."
            ),
            supporting_ids,
        )

    def _resolve_issue_and_part(self, vision: VisionAnalysisResult) -> tuple[str, str]:
        issue_type = vision.claimed_issue or "unknown"
        object_part = vision.claimed_part or "unknown"
        return issue_type, object_part

    def _resolve_severity(self, vision: VisionAnalysisResult) -> str:
        severities = [analysis.severity for analysis in vision.image_analyses if analysis.severity]
        if not severities:
            return "unknown"
        return severities[0]
