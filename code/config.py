"""Shared configuration, paths, and allowed output values."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATASET_DIR = REPO_ROOT / "dataset"
DEFAULT_CLAIMS_PATH = DATASET_DIR / "claims.csv"
DEFAULT_OUTPUT_PATH = REPO_ROOT / "output.csv"
DEFAULT_USER_HISTORY_PATH = DATASET_DIR / "user_history.csv"
DEFAULT_EVIDENCE_REQUIREMENTS_PATH = DATASET_DIR / "evidence_requirements.csv"

IMAGE_PATH_SEPARATOR = ";"
LIST_FIELD_SEPARATOR = ";"

OUTPUT_COLUMNS = [
    "user_id",
    "image_paths",
    "user_claim",
    "claim_object",
    "evidence_standard_met",
    "evidence_standard_met_reason",
    "risk_flags",
    "issue_type",
    "object_part",
    "claim_status",
    "claim_status_justification",
    "supporting_image_ids",
    "valid_image",
    "severity",
]

CLAIM_OBJECTS = frozenset({"car", "laptop", "package"})

CLAIM_STATUSES = frozenset({"supported", "contradicted", "not_enough_information"})

ISSUE_TYPES = frozenset(
    {
        "dent",
        "scratch",
        "crack",
        "glass_shatter",
        "broken_part",
        "missing_part",
        "torn_packaging",
        "crushed_packaging",
        "water_damage",
        "stain",
        "none",
        "unknown",
    }
)

SEVERITY_LEVELS = frozenset({"none", "low", "medium", "high", "unknown"})

RISK_FLAGS = frozenset(
    {
        "none",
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
    }
)
