"""Write claim decisions to the required CSV schema."""

from __future__ import annotations

import csv
from pathlib import Path

from config import OUTPUT_COLUMNS
from models.types import ClaimOutput


class OutputWriter:
    """Serializes pipeline results without knowledge of upstream processing."""

    def write(self, outputs: list[ClaimOutput], output_path: Path) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle, fieldnames=OUTPUT_COLUMNS, quoting=csv.QUOTE_ALL
            )
            writer.writeheader()
            for result in outputs:
                writer.writerow(result.as_row())
