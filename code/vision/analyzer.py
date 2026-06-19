"""Vision model integration for per-image and per-claim visual understanding."""

from __future__ import annotations

import logging
from typing import Protocol

from models.types import ClaimInput, ImageAnalysis, PreparedImage, VisionAnalysisResult

logger = logging.getLogger(__name__)


class VisionAnalyzerProtocol(Protocol):
    """Contract for any vision backend (VLM API, local model, rules stub)."""

    def analyze_claim(
        self,
        claim: ClaimInput,
        images: tuple[PreparedImage, ...],
    ) -> VisionAnalysisResult: ...


class VisionAnalyzer:
    """Default vision analyzer placeholder.

    Replace the body of ``analyze_claim`` with a real VLM call while keeping
    the return type stable for the decision layer.
    """

    def analyze_claim(
        self,
        claim: ClaimInput,
        images: tuple[PreparedImage, ...],
    ) -> VisionAnalysisResult:
        logger.debug(
            "Returning placeholder vision analysis for user_id=%s",
            claim.user_id,
        )
        image_analyses = tuple(
            ImageAnalysis(
                image_id=image.image_id,
                is_usable=True,
                notes="Vision analysis not yet implemented.",
            )
            for image in images
        )
        return VisionAnalysisResult(
            image_analyses=image_analyses,
            conversation_summary=self._summarize_conversation(claim.user_claim),
            claimed_part=None,
            claimed_issue=None,
            raw_model_response=None,
        )

    def _summarize_conversation(self, user_claim: str) -> str:
        customer_lines = [
            segment.split(":", 1)[1].strip()
            for segment in user_claim.split("|")
            if segment.strip().lower().startswith("customer:")
        ]
        return " ".join(customer_lines[:3]).strip()
