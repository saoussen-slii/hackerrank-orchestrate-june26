"""End-to-end pipeline tests using labeled sample CSV data."""

from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent.parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from config import DATASET_DIR, OUTPUT_COLUMNS  # noqa: E402
from data.loader import DataLoader  # noqa: E402
from decision.engine import DecisionEngine  # noqa: E402
from images.processor import ImageProcessor  # noqa: E402
from main import ClaimPipeline  # noqa: E402
from output.writer import OutputWriter  # noqa: E402
from vision.csv_mock import CsvMockVisionAnalyzer, load_labeled_rows  # noqa: E402

SAMPLE_CLAIMS_PATH = DATASET_DIR / "sample_claims.csv"

DECISION_COLUMNS = [
    "evidence_standard_met",
    "risk_flags",
    "issue_type",
    "object_part",
    "claim_status",
    "supporting_image_ids",
    "valid_image",
    "severity",
]


def _read_output_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _decision_slice(row: dict[str, str]) -> dict[str, str]:
    return {column: row[column] for column in DECISION_COLUMNS}


class PipelineIntegrationTest(unittest.TestCase):
    def test_pipeline_runs_end_to_end_with_csv_mock_vision(self) -> None:
        """Run the full pipeline with CSV-mocked vision I/O and validate decision fields."""
        dataset_dir = DATASET_DIR
        expected_rows = load_labeled_rows(SAMPLE_CLAIMS_PATH)

        pipeline = ClaimPipeline(
            data_loader=DataLoader(dataset_dir),
            image_processor=ImageProcessor(dataset_dir),
            vision_analyzer=CsvMockVisionAnalyzer(SAMPLE_CLAIMS_PATH),
            decision_engine=DecisionEngine(),
            output_writer=OutputWriter(),
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "pipeline_output.csv"
            outputs = pipeline.run(SAMPLE_CLAIMS_PATH, output_path)

            self.assertEqual(len(outputs), len(expected_rows))
            self.assertTrue(output_path.exists())

            written_rows = _read_output_csv(output_path)
            self.assertEqual(len(written_rows), len(expected_rows))

            for index, (actual, expected) in enumerate(
                zip(outputs, expected_rows, strict=True)
            ):
                actual_row = actual.as_row()
                expected_row = {column: expected[column] for column in OUTPUT_COLUMNS}

                for column in ("user_id", "image_paths", "user_claim", "claim_object"):
                    self.assertEqual(actual_row[column], expected_row[column])

                self.assertEqual(
                    _decision_slice(actual_row),
                    _decision_slice(expected_row),
                    msg=f"Decision mismatch for user_id={expected['user_id']} at row {index}",
                )
                self.assertTrue(actual_row["evidence_standard_met_reason"])
                self.assertTrue(actual_row["claim_status_justification"])
                self.assertEqual(
                    written_rows[index]["user_id"], expected_row["user_id"]
                )


if __name__ == "__main__":
    unittest.main()
