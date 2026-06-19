"""Entry point for the multi-modal evidence review pipeline."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from config import (  # noqa: E402
    DATASET_DIR,
    DEFAULT_CLAIMS_PATH,
    DEFAULT_EVIDENCE_REQUIREMENTS_PATH,
    DEFAULT_OUTPUT_PATH,
    DEFAULT_USER_HISTORY_PATH,
)
from data.loader import DataLoader  # noqa: E402
from decision.engine import DecisionEngine  # noqa: E402
from images.processor import ImageProcessor  # noqa: E402
from logging_config import configure_logging  # noqa: E402
from models.types import ClaimInput, ClaimOutput  # noqa: E402
from output.writer import OutputWriter  # noqa: E402
from vision.analyzer import VisionAnalyzer, VisionAnalyzerProtocol  # noqa: E402

logger = logging.getLogger(__name__)


class ClaimPipeline:
    """Orchestrates decoupled stages without embedding business rules."""

    def __init__(
        self,
        data_loader: DataLoader,
        image_processor: ImageProcessor,
        vision_analyzer: VisionAnalyzerProtocol,
        decision_engine: DecisionEngine,
        output_writer: OutputWriter,
    ) -> None:
        self.data_loader = data_loader
        self.image_processor = image_processor
        self.vision_analyzer = vision_analyzer
        self.decision_engine = decision_engine
        self.output_writer = output_writer

    def process_claim(self, claim: ClaimInput) -> ClaimOutput:
        logger.debug(
            "Processing claim for user_id=%s object=%s images=%d",
            claim.user_id,
            claim.claim_object,
            len(claim.image_paths),
        )
        images = self.image_processor.prepare_images(claim)
        user_history = self.data_loader.get_user_history(claim.user_id)
        if user_history is None:
            logger.warning("No user history found for user_id=%s", claim.user_id)
        requirements = self.data_loader.get_applicable_requirements(claim.claim_object)
        vision = self.vision_analyzer.analyze_claim(claim, images)
        decision = self.decision_engine.decide(
            claim, vision, user_history, requirements
        )
        logger.debug(
            "Decision for user_id=%s: status=%s",
            claim.user_id,
            decision.claim_status,
        )
        return ClaimOutput(claim=claim, decision=decision)

    def run(self, claims_path: Path, output_path: Path) -> list[ClaimOutput]:
        logger.info("Loading claims from %s", claims_path)
        claims = self.data_loader.load_claims(claims_path)
        self.data_loader.load_user_history()
        self.data_loader.load_evidence_requirements()

        logger.info("Processing %d claims", len(claims))
        outputs = [self.process_claim(claim) for claim in claims]
        self.output_writer.write(outputs, output_path)
        return outputs


def build_pipeline(dataset_dir: Path) -> ClaimPipeline:
    logger.warning(
        "Using stub VisionAnalyzer; connect a live VLM in vision/analyzer.py "
        "for production predictions"
    )
    return ClaimPipeline(
        data_loader=DataLoader(dataset_dir),
        image_processor=ImageProcessor(dataset_dir),
        vision_analyzer=VisionAnalyzer(),
        decision_engine=DecisionEngine(),
        output_writer=OutputWriter(),
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify damage claims from images and conversation transcripts.",
    )
    parser.add_argument(
        "--claims",
        type=Path,
        default=DEFAULT_CLAIMS_PATH,
        help="Path to input claims CSV.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="Path to write output CSV.",
    )
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=DATASET_DIR,
        help="Root dataset directory containing images and lookup tables.",
    )
    parser.add_argument(
        "--user-history",
        type=Path,
        default=DEFAULT_USER_HISTORY_PATH,
        help="Path to user history CSV.",
    )
    parser.add_argument(
        "--evidence-requirements",
        type=Path,
        default=DEFAULT_EVIDENCE_REQUIREMENTS_PATH,
        help="Path to evidence requirements CSV.",
    )
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        default="INFO",
        help="Logging verbosity (default: INFO).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    configure_logging(level=args.log_level)
    logger.info("Starting claim verification pipeline")

    pipeline = build_pipeline(args.dataset_dir)
    pipeline.data_loader.load_user_history(args.user_history)
    pipeline.data_loader.load_evidence_requirements(args.evidence_requirements)
    outputs = pipeline.run(args.claims, args.output)
    logger.info("Wrote %d rows to %s", len(outputs), args.output)


if __name__ == "__main__":
    main()
