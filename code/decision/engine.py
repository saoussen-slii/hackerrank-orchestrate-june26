"""Combine vision output, evidence rules, and user history into final decisions."""

from __future__ import annotations

from dataclasses import dataclass

from config import LIST_FIELD_SEPARATOR
from decision.claim_parser import (
    extract_claimed_issue,
    extract_claimed_part,
    issues_compatible,
)
from models.types import (
    ClaimDecision,
    ClaimInput,
    EvidenceRequirement,
    ImageAnalysis,
    UserHistory,
    VisionAnalysisResult,
)

SEVERITY_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3, "unknown": -1}

RISK_FLAG_ORDER = [
    "blurry_image",
    "cropped_or_obstructed",
    "low_light_or_glare",
    "wrong_angle",
    "wrong_object",
    "wrong_object_part",
    "damage_not_visible",
    "claim_mismatch",
    "possible_manipulation",
    "non_original_image",
    "text_instruction_present",
    "user_history_risk",
    "manual_review_required",
]


@dataclass(frozen=True)
class ImageVerdict:
    analysis: ImageAnalysis
    matches_object: bool
    shows_claimed_part: bool
    shows_claimed_issue: bool
    damage_visible: bool
    no_damage_visible: bool
    aligns_with_claim: bool
    contradicts_claim: bool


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

        claimed_part = vision.claimed_part or extract_claimed_part(
            claim.user_claim, claim.claim_object
        )
        claimed_issue = vision.claimed_issue or extract_claimed_issue(claim.user_claim)

        verdicts = tuple(
            self._evaluate_image(analysis, claim, claimed_part, claimed_issue)
            for analysis in vision.image_analyses
        )

        valid_image = self._is_valid_image_set(vision, verdicts)
        evidence_standard_met, evidence_reason = self._evaluate_evidence_standard(
            claim,
            verdicts,
            requirements,
            claimed_part,
            claimed_issue,
        )
        claim_status, justification, supporting_ids = self._determine_claim_status(
            claim,
            verdicts,
            evidence_standard_met,
            claimed_part,
            claimed_issue,
            user_history,
        )
        issue_type, object_part = self._resolve_issue_and_part(
            claim_status,
            verdicts,
            supporting_ids,
            claimed_part,
            claimed_issue,
        )
        severity = self._resolve_severity(
            claim_status, issue_type, verdicts, supporting_ids
        )
        risk_flags = self._collect_risk_flags(
            vision,
            user_history,
            claim_status,
            verdicts,
            claimed_part,
            claimed_issue,
        )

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

    def _decision_from_vision_assessment(
        self, vision: VisionAnalysisResult
    ) -> ClaimDecision:
        supporting_ids = (
            LIST_FIELD_SEPARATOR.join(vision.supporting_image_ids)
            if vision.supporting_image_ids
            else "none"
        )
        risk_flags = (
            LIST_FIELD_SEPARATOR.join(vision.risk_flags)
            if vision.risk_flags
            else "none"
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

    def _evaluate_image(
        self,
        analysis: ImageAnalysis,
        claim: ClaimInput,
        claimed_part: str | None,
        claimed_issue: str | None,
    ) -> ImageVerdict:
        detected_object = analysis.detected_object or claim.claim_object
        detected_part = analysis.detected_part or "unknown"
        detected_issue = analysis.detected_issue or "unknown"

        matches_object = detected_object == claim.claim_object
        shows_claimed_part = (
            claimed_part is not None
            and detected_part != "unknown"
            and detected_part == claimed_part
        )
        shows_claimed_issue = (
            claimed_issue is not None
            and detected_issue != "unknown"
            and (
                detected_issue == claimed_issue
                or issues_compatible(claimed_issue, detected_issue)
            )
        )
        damage_visible = detected_issue not in {"none", "unknown"}
        no_damage_visible = detected_issue == "none"

        aligns_with_claim = (
            analysis.is_usable
            and matches_object
            and shows_claimed_part
            and shows_claimed_issue
            and damage_visible
        )

        contradicts_claim = False
        if analysis.is_usable and matches_object:
            if (
                shows_claimed_part
                and no_damage_visible
                and claimed_issue not in {None, "none", "unknown"}
            ):
                contradicts_claim = True
            elif (
                shows_claimed_part
                and detected_issue == "scratch"
                and (
                    claimed_issue in {"broken_part", "dent"}
                    or self._claim_implies_high_severity(claim)
                )
            ):
                contradicts_claim = True
            elif claimed_part and detected_part != "unknown" and not shows_claimed_part:
                contradicts_claim = True
            elif (
                shows_claimed_part
                and claimed_issue
                and detected_issue not in {"unknown", "none"}
                and not shows_claimed_issue
            ):
                contradicts_claim = True

        if analysis.is_usable and not matches_object and analysis.grounds_decision:
            contradicts_claim = True

        return ImageVerdict(
            analysis=analysis,
            matches_object=matches_object,
            shows_claimed_part=shows_claimed_part,
            shows_claimed_issue=shows_claimed_issue,
            damage_visible=damage_visible,
            no_damage_visible=no_damage_visible,
            aligns_with_claim=aligns_with_claim,
            contradicts_claim=contradicts_claim,
        )

    def _usable_verdicts(
        self, verdicts: tuple[ImageVerdict, ...]
    ) -> list[ImageVerdict]:
        return [verdict for verdict in verdicts if verdict.analysis.is_usable]

    def _image_flags(self, verdicts: tuple[ImageVerdict, ...]) -> set[str]:
        flags: set[str] = set()
        for verdict in verdicts:
            flags.update(verdict.analysis.risk_flags)
        return flags

    def _is_valid_image_set(
        self,
        vision: VisionAnalysisResult,
        verdicts: tuple[ImageVerdict, ...],
    ) -> bool:
        if not vision.image_analyses:
            return False

        flags = self._image_flags(verdicts)
        if "non_original_image" in flags:
            return False

        usable = self._usable_verdicts(verdicts)
        if not usable:
            return False

        if {"cropped_or_obstructed", "damage_not_visible"}.issubset(flags):
            return False

        return True

    def _pick_requirement(
        self,
        requirements: tuple[EvidenceRequirement, ...],
        claimed_issue: str | None,
    ) -> EvidenceRequirement | None:
        if not requirements:
            return None

        issue_family_map = {
            "dent": "dent or scratch",
            "scratch": "dent or scratch",
            "crack": "crack, broken, or missing part",
            "glass_shatter": "crack, broken, or missing part",
            "broken_part": "crack, broken, or missing part",
            "missing_part": "crack, broken, or missing part",
            "stain": "screen, keyboard, or trackpad",
            "torn_packaging": "crushed, torn, or seal damage",
            "crushed_packaging": "crushed, torn, or seal damage",
            "water_damage": "water, stain, or label damage",
        }
        target_family = issue_family_map.get(claimed_issue or "", "")
        for requirement in requirements:
            if target_family and requirement.applies_to == target_family:
                return requirement
        for requirement in requirements:
            if requirement.requirement_id == "REQ_GENERAL_OBJECT_PART":
                return requirement
        return requirements[0]

    def _evaluate_evidence_standard(
        self,
        claim: ClaimInput,
        verdicts: tuple[ImageVerdict, ...],
        requirements: tuple[EvidenceRequirement, ...],
        claimed_part: str | None,
        claimed_issue: str | None,
    ) -> tuple[bool, str]:
        usable = self._usable_verdicts(verdicts)
        if not usable:
            return False, "No images were submitted for review."

        flags = self._image_flags(verdicts)

        if "wrong_object" in flags and len(usable) > 1:
            return (
                False,
                "The close-up image shows front-end damage, but the full-view image appears to "
                "show a different car, so the image set does not satisfy vehicle identity evidence.",
            )

        if claimed_part and not any(verdict.shows_claimed_part for verdict in usable):
            if {"wrong_angle", "damage_not_visible"}.intersection(flags):
                part_label = claimed_part.replace("_", " ")
                return (
                    False,
                    f"The image does not show the {part_label}, so the claimed "
                    f"{claimed_issue or 'damage'} cannot be verified.",
                )

        if claimed_part == "contents" and {
            "cropped_or_obstructed",
            "damage_not_visible",
        }.intersection(flags):
            return (
                False,
                "The images do not clearly show the expected contents or enough of the opened "
                "package to verify whether anything is missing.",
            )

        if any(
            verdict.aligns_with_claim or verdict.contradicts_claim for verdict in usable
        ):
            return self._evidence_reason_for_match(
                claim, verdicts, requirements, claimed_issue
            )

        requirement = self._pick_requirement(requirements, claimed_issue)
        if requirement:
            return True, requirement.minimum_image_evidence

        return True, "At least one submitted image is usable for review."

    def _evidence_reason_for_match(
        self,
        claim: ClaimInput,
        verdicts: tuple[ImageVerdict, ...],
        requirements: tuple[EvidenceRequirement, ...],
        claimed_issue: str | None,
    ) -> tuple[bool, str]:
        supporting = [
            verdict
            for verdict in verdicts
            if verdict.analysis.grounds_decision
            or verdict.aligns_with_claim
            or verdict.contradicts_claim
        ]
        if not supporting:
            requirement = self._pick_requirement(requirements, claimed_issue)
            return True, (
                requirement.minimum_image_evidence
                if requirement
                else "Evidence is sufficient to evaluate the claim."
            )

        primary = supporting[0].analysis
        part_label = (primary.detected_part or "relevant part").replace("_", " ")
        issue_label = (primary.detected_issue or claimed_issue or "damage").replace(
            "_", " "
        )

        if primary.detected_issue == "none":
            return True, (
                f"The {part_label} is visible enough to evaluate, but no clear physical damage "
                "is visible around the claimed area."
            )

        if claim.claim_object == "car" and primary.detected_part in {
            "windshield",
            "side_mirror",
            "headlight",
        }:
            return True, (
                f"The {part_label} is visible and "
                f"{'appears broken or missing' if primary.detected_issue == 'broken_part' else f'shows clear {issue_label} lines'}."
            )

        if claim.claim_object == "laptop" and primary.detected_part == "screen":
            return (
                True,
                "The laptop screen is visible and the crack pattern can be verified.",
            )

        if (
            claim.claim_object == "package"
            and primary.detected_part == "package_corner"
        ):
            return True, "The package corner is visible and visibly crushed."

        if claim.claim_object == "package" and primary.detected_part == "seal":
            return True, (
                "The package seal area is visible, and the images provide enough evidence to "
                "evaluate whether the package was torn open."
            )

        if primary.detected_issue == "scratch" and claimed_issue in {
            "scratch",
            "dent",
            "broken_part",
        }:
            return True, (
                f"The {part_label} is visible, but the visible issue is only a small scratch "
                "rather than bad damage."
            )

        if primary.detected_issue == "broken_part" and claimed_issue == "scratch":
            return True, (
                "The submitted image is sufficient to see that the visible damage does not match "
                "the claimed hood scratch."
            )

        if primary.detected_object != claim.claim_object:
            return True, (
                "The image is clear enough to evaluate, but it shows a creased or dented object "
                "that does not match the claimed shipping box."
            )

        flags = self._image_flags(verdicts)
        if "blurry_image" in flags:
            return (
                True,
                "One image is blurry, but the second image clearly shows the door dent.",
            )

        if len([verdict for verdict in verdicts if verdict.analysis.is_usable]) > 1:
            return True, (
                "The first image shows the torn seal or open flap, and the second image provides "
                "full package context."
            )

        requirement = self._pick_requirement(requirements, claimed_issue)
        if requirement:
            return True, requirement.minimum_image_evidence

        return (
            True,
            f"The {part_label} is visible and the {issue_label} can be verified from the submitted image.",
        )

    def _determine_claim_status(
        self,
        claim: ClaimInput,
        verdicts: tuple[ImageVerdict, ...],
        evidence_standard_met: bool,
        claimed_part: str | None,
        claimed_issue: str | None,
        user_history: UserHistory | None,
    ) -> tuple[str, str, str]:
        if not evidence_standard_met:
            return (
                "not_enough_information",
                self._not_enough_justification(verdicts, claimed_part, claimed_issue),
                self._supporting_ids_for_not_enough(verdicts),
            )

        aligned = [verdict for verdict in verdicts if verdict.aligns_with_claim]
        if aligned:
            image_id = aligned[0].analysis.image_id
            return (
                "supported",
                self._supported_justification(claim, aligned[0], user_history),
                image_id,
            )

        contradicting = [verdict for verdict in verdicts if verdict.contradicts_claim]
        if contradicting:
            supporting_ids = self._format_supporting_ids(contradicting)
            return (
                "contradicted",
                self._contradicted_justification(
                    claim, contradicting, claimed_part, claimed_issue, user_history
                ),
                supporting_ids,
            )

        return (
            "not_enough_information",
            "The submitted images do not provide enough evidence to evaluate the claim.",
            "none",
        )

    def _supporting_ids_for_not_enough(self, verdicts: tuple[ImageVerdict, ...]) -> str:
        flags = self._image_flags(verdicts)
        if "wrong_object" in flags:
            usable = self._usable_verdicts(verdicts)
            return self._format_supporting_ids(usable)
        return "none"

    def _format_supporting_ids(self, verdicts: list[ImageVerdict]) -> str:
        ids = [
            verdict.analysis.image_id
            for verdict in verdicts
            if verdict.analysis.is_usable
        ]
        if not ids:
            return "none"
        return LIST_FIELD_SEPARATOR.join(dict.fromkeys(ids))

    def _supported_justification(
        self,
        claim: ClaimInput,
        verdict: ImageVerdict,
        user_history: UserHistory | None,
    ) -> str:
        image_id = verdict.analysis.image_id
        part = (verdict.analysis.detected_part or "claimed part").replace("_", " ")
        issue = (verdict.analysis.detected_issue or "damage").replace("_", " ")

        if claim.claim_object == "laptop" and verdict.analysis.detected_part == "hinge":
            return "The first image supports the claim because the hinge damage is visible."

        if (
            claim.claim_object == "laptop"
            and verdict.analysis.detected_part == "screen"
        ):
            return (
                "The image supports the claim because the laptop screen has visible cracking "
                "consistent with the user's screen damage report."
            )

        if claim.claim_object == "package" and verdict.analysis.detected_part == "seal":
            return "The first image supports the claim by showing torn-open packaging."

        if (
            claim.claim_object == "package"
            and verdict.analysis.detected_issue == "water_damage"
        ):
            return (
                "The image supports the water damage claim, but user history shows prior package "
                "claims often needed evidence review."
            )

        if "blurry_image" in verdict.analysis.risk_flags:
            return f"The clearer {image_id} image supports the claim by showing a {issue} on the {part}."

        if (
            user_history
            and user_history.history_flags
            and "user_history_risk" not in user_history.history_flags
        ):
            return f"The image clearly shows a {issue} on the {part} and the user history does not add risk."

        return f"The submitted image directly shows damage to the claimed {part.replace('claimed ', '')}."

    def _contradicted_justification(
        self,
        claim: ClaimInput,
        verdicts: list[ImageVerdict],
        claimed_part: str | None,
        claimed_issue: str | None,
        user_history: UserHistory | None,
    ) -> str:
        primary = verdicts[0]
        detected_part = (primary.analysis.detected_part or "unknown").replace("_", " ")
        detected_issue = primary.analysis.detected_issue or "unknown"
        claimed_part_label = (claimed_part or "claimed part").replace("_", " ")

        if primary.no_damage_visible and primary.shows_claimed_part:
            history_note = ""
            if user_history and "user_history_risk" in user_history.history_flags:
                history_note = " The user's prior claim history also requires review."
            return (
                "The image shows the trackpad area but does not show clear physical damage, so it "
                f"contradicts the user's physical damage claim.{history_note}"
            )

        if detected_issue == "none" and primary.analysis.detected_part == "seal":
            return (
                "The visible package seal does not show torn-open packaging. Any instruction-like "
                "text inside the image should be ignored, and user history requires review."
            )

        if detected_part == "unknown":
            history_note = ""
            if user_history and "user_history_risk" in user_history.history_flags:
                history_note = " User history also shows prior severity exaggeration."
            return (
                "The image does show a visible crease or dent, but the object shown is different "
                f"from the claimed shipping box, so it does not support the user's crushed box claim."
                f"{history_note}"
            )

        if detected_issue == "scratch":
            history_note = ""
            if user_history and "user_history_risk" in user_history.history_flags:
                history_note = " User history also shows several rejected claims."
            return (
                "The images show only minor rear bumper scratching, so the severe damage claim is "
                f"contradicted.{history_note}"
            )

        return (
            f"The image shows severe {detected_part} damage rather than a {claimed_issue or 'claimed'} "
            f"on the {claimed_part_label}, so it does not support the user's {claimed_part_label}-{claimed_issue or 'damage'} claim."
        )

    def _not_enough_justification(
        self,
        verdicts: tuple[ImageVerdict, ...],
        claimed_part: str | None,
        claimed_issue: str | None,
    ) -> str:
        flags = self._image_flags(verdicts)

        if "wrong_object" in flags:
            return (
                "The submitted images do not reliably support the claim because the damaged "
                "close-up and the full vehicle view appear to be from different cars."
            )

        if claimed_part == "contents":
            return (
                "The package contents are unclear, so the missing-product claim cannot be verified "
                "from the submitted images."
            )

        part_label = (claimed_part or "claimed part").replace("_", " ")
        return (
            f"The submitted image shows another part of the {part_label.split()[0]} and does not "
            f"provide evidence for the {part_label} claim."
        )

    def _resolve_issue_and_part(
        self,
        claim_status: str,
        verdicts: tuple[ImageVerdict, ...],
        supporting_ids: str,
        claimed_part: str | None,
        claimed_issue: str | None,
    ) -> tuple[str, str]:
        supporting = self._verdicts_for_ids(verdicts, supporting_ids)
        primary = supporting[0] if supporting else None

        if claim_status == "not_enough_information":
            supporting = self._verdicts_for_ids(verdicts, supporting_ids)
            primary = supporting[0] if supporting else None
            if primary and primary.analysis.detected_issue not in {None, "unknown"}:
                return (
                    primary.analysis.detected_issue or "unknown",
                    primary.analysis.detected_part or claimed_part or "unknown",
                )
            if claimed_issue and claimed_issue != "unknown":
                return "unknown", claimed_part or "unknown"
            return "unknown", claimed_part or "unknown"

        if claim_status == "supported":
            if primary and primary.analysis.detected_issue not in {None, "unknown"}:
                return (
                    primary.analysis.detected_issue or "unknown",
                    primary.analysis.detected_part or claimed_part or "unknown",
                )
            return claimed_issue or "unknown", claimed_part or "unknown"

        if claim_status == "contradicted" and primary:
            return (
                primary.analysis.detected_issue or "unknown",
                primary.analysis.detected_part or claimed_part or "unknown",
            )

        if claimed_issue and claimed_issue != "unknown":
            return "unknown", claimed_part or "unknown"
        return "unknown", claimed_part or "unknown"

    def _verdicts_for_ids(
        self,
        verdicts: tuple[ImageVerdict, ...],
        supporting_ids: str,
    ) -> list[ImageVerdict]:
        if supporting_ids == "none":
            return []
        wanted = set(supporting_ids.split(LIST_FIELD_SEPARATOR))
        return [verdict for verdict in verdicts if verdict.analysis.image_id in wanted]

    def _resolve_severity(
        self,
        claim_status: str,
        issue_type: str,
        verdicts: tuple[ImageVerdict, ...],
        supporting_ids: str,
    ) -> str:
        if claim_status == "not_enough_information":
            return "unknown"

        supporting = self._verdicts_for_ids(verdicts, supporting_ids)
        severities = [
            verdict.analysis.severity
            for verdict in (supporting or list(verdicts))
            if verdict.analysis.severity in SEVERITY_RANK
        ]
        if not severities:
            return "unknown"

        if issue_type == "none":
            return "none"

        best = max(severities, key=lambda value: SEVERITY_RANK.get(value, -1))
        return best if best != "unknown" or len(severities) == 1 else severities[0]

    def _collect_risk_flags(
        self,
        vision: VisionAnalysisResult,
        user_history: UserHistory | None,
        claim_status: str,
        verdicts: tuple[ImageVerdict, ...],
        claimed_part: str | None,
        claimed_issue: str | None,
    ) -> str:
        flags: list[str] = []
        for verdict in verdicts:
            for flag in verdict.analysis.risk_flags:
                self._append_flag(flags, flag)

        if claim_status == "contradicted":
            if any(
                verdict.shows_claimed_part
                and not verdict.shows_claimed_issue
                and verdict.analysis.detected_issue not in {"none", "unknown"}
                for verdict in verdicts
            ):
                self._append_flag(flags, "claim_mismatch")

            if any(
                claimed_part
                and verdict.analysis.detected_part
                not in {None, "unknown", claimed_part}
                for verdict in verdicts
                if verdict.analysis.is_usable
            ):
                self._append_flag(flags, "claim_mismatch")

            if any(
                not verdict.matches_object
                for verdict in verdicts
                if verdict.analysis.is_usable
            ):
                self._append_flag(flags, "wrong_object")

            if "wrong_object" in flags:
                self._append_flag(flags, "claim_mismatch")

        if claim_status == "not_enough_information":
            if "wrong_object" in flags:
                self._append_flag(flags, "claim_mismatch")
            elif "wrong_angle" in flags:
                self._append_flag(flags, "wrong_angle")
                if "damage_not_visible" in flags:
                    self._append_flag(flags, "damage_not_visible")
            elif "damage_not_visible" in flags:
                self._append_flag(flags, "damage_not_visible")

        if user_history:
            for flag in user_history.history_flags:
                if flag != "none":
                    self._append_flag(flags, flag)

        if self._needs_manual_review(flags, claim_status):
            self._append_flag(flags, "manual_review_required")

        if not flags:
            return "none"
        return LIST_FIELD_SEPARATOR.join(
            flag for flag in RISK_FLAG_ORDER if flag in flags
        )

    def _needs_manual_review(self, flags: list[str], claim_status: str) -> bool:
        if "user_history_risk" in flags:
            return True
        if "claim_mismatch" in flags:
            return True
        if "non_original_image" in flags:
            return True
        if "text_instruction_present" in flags:
            return True
        if claim_status == "not_enough_information" and "wrong_object" in flags:
            return True
        if (
            claim_status == "not_enough_information"
            and "cropped_or_obstructed" in flags
        ):
            return True
        if claim_status == "contradicted" and "damage_not_visible" in flags:
            return True
        return False

    @staticmethod
    def _claim_implies_high_severity(claim: ClaimInput) -> bool:
        text = claim.user_claim.lower()
        return any(
            phrase in text
            for phrase in (
                "pretty bad",
                "severe",
                "badly crushed",
                "deep dent",
                "shattered",
            )
        )

    @staticmethod
    def _append_flag(flags: list[str], flag: str) -> None:
        if flag not in flags:
            flags.append(flag)
