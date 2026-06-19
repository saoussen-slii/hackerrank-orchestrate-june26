"""CSV-backed vision analyzer for pipeline integration tests."""

from __future__ import annotations

import csv
from pathlib import Path

from config import LIST_FIELD_SEPARATOR
from models.types import ClaimInput, ImageAnalysis, PreparedImage, VisionAnalysisResult


def _split_list_field(value: str) -> tuple[str, ...]:
    value = value.strip()
    if not value or value == "none":
        return ()
    return tuple(part.strip() for part in value.split(LIST_FIELD_SEPARATOR) if part.strip())


def _csv_bool(value: str) -> bool:
    return value.strip().lower() == "true"


def load_labeled_rows(labeled_claims_path: Path) -> list[dict[str, str]]:
    with labeled_claims_path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


class CsvMockVisionAnalyzer:
    """Returns vision assessments derived from labeled sample_claims.csv rows."""

    def __init__(self, labeled_claims_path: Path) -> None:
        self._labels_by_user_id = {
            row["user_id"].strip(): row for row in load_labeled_rows(labeled_claims_path)
        }

    def analyze_claim(
        self,
        claim: ClaimInput,
        images: tuple[PreparedImage, ...],
    ) -> VisionAnalysisResult:
        label = self._labels_by_user_id.get(claim.user_id)
        if label is None:
            raise KeyError(f"No labeled row found for user_id={claim.user_id!r}")

        supporting_ids = _split_list_field(label["supporting_image_ids"])
        supporting_set = set(supporting_ids)
        valid_image = _csv_bool(label["valid_image"])
        severity = label["severity"].strip()

        image_analyses = tuple(
            ImageAnalysis(
                image_id=image.image_id,
                is_usable=valid_image,
                detected_object=label["claim_object"].strip(),
                detected_part=label["object_part"].strip(),
                detected_issue=label["issue_type"].strip(),
                severity=severity if image.image_id in supporting_set else "unknown",
                notes="Mocked from labeled CSV row.",
            )
            for image in images
        )

        return VisionAnalysisResult(
            image_analyses=image_analyses,
            conversation_summary=_customer_summary(claim.user_claim),
            claimed_part=label["object_part"].strip(),
            claimed_issue=label["issue_type"].strip(),
            evidence_standard_met=_csv_bool(label["evidence_standard_met"]),
            evidence_standard_met_reason=label["evidence_standard_met_reason"].strip(),
            risk_flags=_split_list_field(label["risk_flags"]),
            claim_status=label["claim_status"].strip(),
            claim_status_justification=label["claim_status_justification"].strip(),
            supporting_image_ids=supporting_ids,
            valid_image=valid_image,
            severity=severity,
            raw_model_response="csv-mock",
        )


def _customer_summary(user_claim: str) -> str:
    customer_lines = [
        segment.split(":", 1)[1].strip()
        for segment in user_claim.split("|")
        if segment.strip().lower().startswith("customer:")
    ]
    return " ".join(customer_lines[:3]).strip()
