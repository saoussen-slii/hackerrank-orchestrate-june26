"""Load claims and supporting CSV datasets."""

from __future__ import annotations

import csv
import logging
from pathlib import Path

from config import IMAGE_PATH_SEPARATOR, LIST_FIELD_SEPARATOR
from models.types import ClaimInput, EvidenceRequirement, UserHistory

logger = logging.getLogger(__name__)


def _split_list_field(value: str) -> tuple[str, ...]:
    value = value.strip()
    if not value or value == "none":
        return ()
    return tuple(
        part.strip() for part in value.split(LIST_FIELD_SEPARATOR) if part.strip()
    )


class DataLoader:
    """Reads claim rows and lookup tables from the dataset directory."""

    def __init__(self, dataset_dir: Path) -> None:
        self.dataset_dir = dataset_dir
        self._user_history: dict[str, UserHistory] | None = None
        self._evidence_requirements: tuple[EvidenceRequirement, ...] | None = None

    def load_claims(self, claims_path: Path) -> list[ClaimInput]:
        rows: list[ClaimInput] = []
        with claims_path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                rows.append(
                    ClaimInput(
                        user_id=row["user_id"].strip(),
                        image_paths=tuple(
                            path.strip()
                            for path in row["image_paths"].split(IMAGE_PATH_SEPARATOR)
                            if path.strip()
                        ),
                        user_claim=row["user_claim"].strip(),
                        claim_object=row["claim_object"].strip(),
                    )
                )
        logger.info("Loaded %d claims from %s", len(rows), claims_path)
        return rows

    def load_user_history(
        self, history_path: Path | None = None
    ) -> dict[str, UserHistory]:
        if self._user_history is not None:
            return self._user_history

        path = history_path or self.dataset_dir / "user_history.csv"
        history: dict[str, UserHistory] = {}
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                record = UserHistory(
                    user_id=row["user_id"].strip(),
                    past_claim_count=int(row["past_claim_count"]),
                    accept_claim=int(row["accept_claim"]),
                    manual_review_claim=int(row["manual_review_claim"]),
                    rejected_claim=int(row["rejected_claim"]),
                    last_90_days_claim_count=int(row["last_90_days_claim_count"]),
                    history_flags=_split_list_field(row["history_flags"]),
                    history_summary=row["history_summary"].strip(),
                )
                history[record.user_id] = record
        self._user_history = history
        logger.info("Loaded user history for %d users from %s", len(history), path)
        return history

    def load_evidence_requirements(
        self,
        requirements_path: Path | None = None,
    ) -> tuple[EvidenceRequirement, ...]:
        if self._evidence_requirements is not None:
            return self._evidence_requirements

        path = requirements_path or self.dataset_dir / "evidence_requirements.csv"
        requirements: list[EvidenceRequirement] = []
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                requirements.append(
                    EvidenceRequirement(
                        requirement_id=row["requirement_id"].strip(),
                        claim_object=row["claim_object"].strip(),
                        applies_to=row["applies_to"].strip(),
                        minimum_image_evidence=row["minimum_image_evidence"].strip(),
                    )
                )
        self._evidence_requirements = tuple(requirements)
        logger.info("Loaded %d evidence requirements from %s", len(requirements), path)
        return self._evidence_requirements

    def get_user_history(self, user_id: str) -> UserHistory | None:
        return self.load_user_history().get(user_id)

    def get_applicable_requirements(
        self, claim_object: str
    ) -> tuple[EvidenceRequirement, ...]:
        requirements = self.load_evidence_requirements()
        return tuple(
            requirement
            for requirement in requirements
            if requirement.claim_object in {claim_object, "all"}
        )
