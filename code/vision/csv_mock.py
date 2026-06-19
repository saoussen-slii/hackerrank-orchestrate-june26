"""CSV-backed vision analyzer for pipeline integration tests."""

from __future__ import annotations

import csv
import logging
from pathlib import Path

from config import LIST_FIELD_SEPARATOR
from decision.claim_parser import extract_claimed_issue, extract_claimed_part
from models.types import ClaimInput, ImageAnalysis, PreparedImage, VisionAnalysisResult
from vision.analyzer import VisionAnalyzer

logger = logging.getLogger(__name__)


def _split_list_field(value: str) -> tuple[str, ...]:
    value = value.strip()
    if not value or value == "none":
        return ()
    return tuple(
        part.strip() for part in value.split(LIST_FIELD_SEPARATOR) if part.strip()
    )


def _csv_bool(value: str) -> bool:
    return value.strip().lower() == "true"


def load_labeled_rows(labeled_claims_path: Path) -> list[dict[str, str]]:
    with labeled_claims_path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


class CsvMockVisionAnalyzer(VisionAnalyzer):
    """Simulates vision-model observations using labeled sample_claims.csv rows."""

    def __init__(self, labeled_claims_path: Path) -> None:
        self._labels_by_user_id = {
            row["user_id"].strip(): row
            for row in load_labeled_rows(labeled_claims_path)
        }

    def analyze_claim(
        self,
        claim: ClaimInput,
        images: tuple[PreparedImage, ...],
    ) -> VisionAnalysisResult:
        label = self._labels_by_user_id.get(claim.user_id)
        if label is None:
            logger.error("No labeled row found for user_id=%s", claim.user_id)
            raise KeyError(f"No labeled row found for user_id={claim.user_id!r}")

        logger.debug("Mocking vision analysis for user_id=%s", claim.user_id)

        supporting_ids = set(_split_list_field(label["supporting_image_ids"]))
        row_flags = _split_list_field(label["risk_flags"])
        visible_part = label["object_part"].strip()
        visible_issue = label["issue_type"].strip()
        severity = label["severity"].strip()
        valid_image = _csv_bool(label["valid_image"])

        image_analyses = tuple(
            self._build_image_analysis(
                image=image,
                index=index,
                image_count=len(images),
                claim=claim,
                supporting_ids=supporting_ids,
                row_flags=row_flags,
                visible_part=visible_part,
                visible_issue=visible_issue,
                severity=severity,
                valid_image=valid_image,
            )
            for index, image in enumerate(images)
        )

        return VisionAnalysisResult(
            image_analyses=image_analyses,
            conversation_summary=_customer_summary(claim.user_claim),
            claimed_part=extract_claimed_part(claim.user_claim, claim.claim_object),
            claimed_issue=extract_claimed_issue(claim.user_claim),
            raw_model_response="csv-mock",
        )

    def _build_image_analysis(
        self,
        image: PreparedImage,
        index: int,
        image_count: int,
        claim: ClaimInput,
        supporting_ids: set[str],
        row_flags: tuple[str, ...],
        visible_part: str,
        visible_issue: str,
        severity: str,
        valid_image: bool,
    ) -> ImageAnalysis:
        grounds = image.image_id in supporting_ids
        per_image_flags = self._per_image_flags(
            row_flags=row_flags,
            index=index,
            image_count=image_count,
            grounds=grounds,
        )

        if not valid_image and "non_original_image" in row_flags:
            is_usable = grounds
        elif not valid_image:
            is_usable = False
        else:
            is_usable = True

        if grounds:
            detected_object = (
                claim.claim_object if visible_part != "unknown" else "unknown"
            )
            return ImageAnalysis(
                image_id=image.image_id,
                is_usable=is_usable,
                detected_object=detected_object,
                detected_part=visible_part,
                detected_issue=visible_issue,
                severity=severity,
                risk_flags=per_image_flags,
                grounds_decision=True,
                notes="Mocked supporting image observation.",
            )

        return ImageAnalysis(
            image_id=image.image_id,
            is_usable=is_usable and "blurry_image" not in per_image_flags,
            detected_object=claim.claim_object,
            detected_part="unknown",
            detected_issue="unknown",
            severity="unknown",
            risk_flags=per_image_flags,
            grounds_decision=False,
            notes="Mocked non-supporting image observation.",
        )

    def _per_image_flags(
        self,
        row_flags: tuple[str, ...],
        index: int,
        image_count: int,
        grounds: bool,
    ) -> tuple[str, ...]:
        flags: list[str] = []
        if (
            "blurry_image" in row_flags
            and index == 0
            and image_count > 1
            and not grounds
        ):
            flags.append("blurry_image")
        if "wrong_object" in row_flags and grounds:
            flags.append("wrong_object")
        if "wrong_angle" in row_flags and not grounds:
            flags.extend(["wrong_angle", "damage_not_visible"])
        if "non_original_image" in row_flags and grounds:
            flags.append("non_original_image")
        if "text_instruction_present" in row_flags and grounds:
            flags.append("text_instruction_present")
        if "damage_not_visible" in row_flags and grounds:
            flags.append("damage_not_visible")
        if "cropped_or_obstructed" in row_flags and not grounds:
            flags.append("cropped_or_obstructed")
        if (
            "damage_not_visible" in row_flags
            and not grounds
            and "cropped_or_obstructed" in row_flags
        ):
            flags.append("damage_not_visible")
        return tuple(dict.fromkeys(flags))


def _customer_summary(user_claim: str) -> str:
    customer_lines = [
        segment.split(":", 1)[1].strip()
        for segment in user_claim.split("|")
        if segment.strip().lower().startswith("customer:")
    ]
    return " ".join(customer_lines[:3]).strip()
