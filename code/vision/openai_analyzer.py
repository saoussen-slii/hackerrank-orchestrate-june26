"""OpenAI multimodal VLM backend for per-claim visual evidence extraction."""

from __future__ import annotations

import base64
import json
import logging
import os
import time
from pathlib import Path

from openai import OpenAI

from config import CLAIM_OBJECTS, ISSUE_TYPES, RISK_FLAGS, SEVERITY_LEVELS
from models.types import ClaimInput, ImageAnalysis, PreparedImage, VisionAnalysisResult

logger = logging.getLogger(__name__)

_MAX_IMAGE_DIMENSION = 1536
_ALLOWED_RISK_FLAGS = RISK_FLAGS - {"none"}
_SYSTEM_PROMPT = f"""You are a damage-claim evidence inspector. Analyze all submitted images together with the conversation transcript.

Return ONLY valid JSON matching this schema:
{{
  "claimed_part": "<object part the customer claims, or null>",
  "claimed_issue": "<issue type the customer claims, or null>",
  "image_analyses": [
    {{
      "image_id": "<must match provided image_id exactly>",
      "detected_object": "<one of: {", ".join(sorted(CLAIM_OBJECTS))}, unknown>",
      "detected_part": "<visible part or unknown>",
      "detected_issue": "<one of: {", ".join(sorted(ISSUE_TYPES))}>",
      "severity": "<one of: {", ".join(sorted(SEVERITY_LEVELS))}>",
      "is_usable": <true if fit for automated review>,
      "risk_flags": ["<zero or more of: {", ".join(sorted(_ALLOWED_RISK_FLAGS))}>"],
      "grounds_decision": <true if this image supports the final visual narrative>,
      "notes": "<brief observation>"
    }}
  ]
}}

Rules:
- Images are the primary source of truth; compare multiple images for identity consistency.
- Set risk_flags when images are blurry, wrong angle, wrong object/part, manipulated, etc.
- Use grounds_decision=true only for images that clearly show relevant damage or contradiction.
- Do NOT output claim_status or final adjudication — only visual observations.
- Use snake_case part names (e.g. rear_bumper, windshield, screen, seal, package_corner).
- If damage is not visible, set detected_issue to none or unknown and add damage_not_visible when appropriate.
"""


class OpenAIVisionAnalyzer:
    """One multimodal OpenAI call per claim (Strategy A)."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        max_retries: int = 3,
    ) -> None:
        resolved_key = api_key or os.environ.get("OPENAI_API_KEY")
        if not resolved_key:
            raise ValueError("OPENAI_API_KEY is required for OpenAIVisionAnalyzer")
        self._client = OpenAI(api_key=resolved_key)
        self._model = model or os.environ.get("OPENAI_VLM_MODEL", "gpt-4o")
        self._max_retries = max_retries

    def analyze_claim(
        self,
        claim: ClaimInput,
        images: tuple[PreparedImage, ...],
    ) -> VisionAnalysisResult:
        user_content: list[dict[str, object]] = [
            {
                "type": "text",
                "text": self._build_user_prompt(claim, images),
            }
        ]
        for image in images:
            encoded = _encode_image(image)
            if encoded is None:
                logger.warning("Skipping missing image: %s", image.absolute_path)
                continue
            user_content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": encoded, "detail": "high"},
                }
            )

        try:
            raw_response = self._call_with_retries(user_content)
        except Exception as exc:
            logger.error(
                "OpenAI VLM unavailable for user_id=%s: %s",
                claim.user_id,
                exc,
            )
            return _fallback_result(
                claim,
                images,
                raw_response=f"VLM error: {exc}",
            )

        logger.info(
            "Raw model response for user_id=%s: %s",
            claim.user_id,
            raw_response,
        )
        return self._parse_response(raw_response, claim, images)

    def _build_user_prompt(
        self,
        claim: ClaimInput,
        images: tuple[PreparedImage, ...],
    ) -> str:
        image_ids = ", ".join(image.image_id for image in images)
        return (
            f"claim_object: {claim.claim_object}\n"
            f"image_ids (in order): {image_ids}\n"
            f"conversation:\n{claim.user_claim}\n\n"
            "Inspect every image. Return JSON for all image_ids listed above."
        )

    def _call_with_retries(self, user_content: list[dict[str, object]]) -> str:
        last_error: Exception | None = None
        for attempt in range(self._max_retries):
            try:
                response = self._client.chat.completions.create(
                    model=self._model,
                    response_format={"type": "json_object"},
                    messages=[
                        {"role": "system", "content": _SYSTEM_PROMPT},
                        {"role": "user", "content": user_content},
                    ],
                    temperature=0,
                    max_tokens=1200,
                )
                content = response.choices[0].message.content
                if not content:
                    raise ValueError("Empty model response")
                time.sleep(0.5)
                return content
            except Exception as exc:
                last_error = exc
                if _is_non_retryable(exc):
                    raise
                wait = 2**attempt
                logger.warning(
                    "OpenAI call failed (attempt %d/%d): %s",
                    attempt + 1,
                    self._max_retries,
                    exc,
                )
                if attempt + 1 < self._max_retries:
                    time.sleep(wait)
        raise RuntimeError("OpenAI VLM call failed after retries") from last_error

    def _parse_response(
        self,
        raw_response: str,
        claim: ClaimInput,
        images: tuple[PreparedImage, ...],
    ) -> VisionAnalysisResult:
        try:
            payload = json.loads(raw_response)
        except json.JSONDecodeError as exc:
            logger.error("Invalid JSON from model for user_id=%s", claim.user_id)
            return _fallback_result(claim, images, raw_response)

        by_id = {
            str(item.get("image_id", "")).strip(): item
            for item in payload.get("image_analyses", [])
            if isinstance(item, dict)
        }
        image_analyses = tuple(
            _parse_image_analysis(image, by_id.get(image.image_id, {}))
            for image in images
        )
        claimed_part = _normalize_optional_str(payload.get("claimed_part"))
        claimed_issue = _normalize_issue(payload.get("claimed_issue"))

        return VisionAnalysisResult(
            image_analyses=image_analyses,
            conversation_summary=_customer_summary(claim.user_claim),
            claimed_part=claimed_part,
            claimed_issue=claimed_issue,
            raw_model_response=raw_response,
        )


def _encode_image(image: PreparedImage) -> str | None:
    path = Path(image.absolute_path)
    if not path.exists():
        return None

    mime_type = image.mime_type
    if mime_type == "application/octet-stream":
        mime_type = mimetypes_guess(path)

    data = path.read_bytes()
    try:
        from PIL import Image

        with Image.open(path) as pil_image:
            pil_image = pil_image.convert("RGB")
            width, height = pil_image.size
            scale = min(
                1.0,
                _MAX_IMAGE_DIMENSION / max(width, 1),
                _MAX_IMAGE_DIMENSION / max(height, 1),
            )
            if scale < 1.0:
                new_size = (int(width * scale), int(height * scale))
                pil_image = pil_image.resize(new_size)
            from io import BytesIO

            buffer = BytesIO()
            pil_image.save(buffer, format="JPEG", quality=85)
            data = buffer.getvalue()
            mime_type = "image/jpeg"
    except ImportError:
        logger.debug("Pillow unavailable; sending original bytes for %s", path.name)
    except OSError as exc:
        logger.warning("Could not process image %s: %s", path, exc)

    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def mimetypes_guess(path: Path) -> str:
    import mimetypes

    return mimetypes.guess_type(path.name)[0] or "image/jpeg"


def _parse_image_analysis(image: PreparedImage, item: dict[str, object]) -> ImageAnalysis:
    if not item:
        return ImageAnalysis(
            image_id=image.image_id,
            is_usable=False,
            notes="No model output for this image.",
        )

    risk_flags = _normalize_risk_flags(item.get("risk_flags"))
    detected_issue = _normalize_issue(item.get("detected_issue")) or "unknown"
    severity = _normalize_severity(item.get("severity"))
    detected_object = _normalize_optional_str(item.get("detected_object")) or "unknown"
    detected_part = _normalize_optional_str(item.get("detected_part")) or "unknown"

    return ImageAnalysis(
        image_id=image.image_id,
        is_usable=_to_bool(item.get("is_usable"), default=True),
        detected_object=detected_object,
        detected_part=detected_part,
        detected_issue=detected_issue,
        severity=severity,
        risk_flags=risk_flags,
        grounds_decision=_to_bool(item.get("grounds_decision"), default=False),
        notes=str(item.get("notes") or "").strip(),
    )


def _fallback_result(
    claim: ClaimInput,
    images: tuple[PreparedImage, ...],
    raw_response: str | None,
) -> VisionAnalysisResult:
    return VisionAnalysisResult(
        image_analyses=tuple(
            ImageAnalysis(
                image_id=image.image_id,
                is_usable=False,
                notes="Model response could not be parsed.",
            )
            for image in images
        ),
        conversation_summary=_customer_summary(claim.user_claim),
        raw_model_response=raw_response,
    )


def _normalize_optional_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"null", "none", "unknown"}:
        return None
    return text.replace(" ", "_").lower()


def _normalize_issue(value: object) -> str | None:
    text = _normalize_optional_str(value)
    if text is None:
        return None
    return text if text in ISSUE_TYPES else "unknown"


def _normalize_severity(value: object) -> str:
    text = _normalize_optional_str(value) or "unknown"
    return text if text in SEVERITY_LEVELS else "unknown"


def _normalize_risk_flags(value: object) -> tuple[str, ...]:
    if not value:
        return ()
    if isinstance(value, str):
        parts = [part.strip() for part in value.replace(",", ";").split(";")]
    elif isinstance(value, list):
        parts = [str(part).strip() for part in value]
    else:
        return ()
    normalized = [
        part.replace(" ", "_").lower()
        for part in parts
        if part and part.lower() != "none"
    ]
    return tuple(flag for flag in normalized if flag in _ALLOWED_RISK_FLAGS)


def _to_bool(value: object, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
    if isinstance(value, (int, float)):
        return bool(value)
    return default


def _customer_summary(user_claim: str) -> str:
    customer_lines = [
        segment.split(":", 1)[1].strip()
        for segment in user_claim.split("|")
        if segment.strip().lower().startswith("customer:")
    ]
    return " ".join(customer_lines[:3]).strip()


def _is_non_retryable(exc: Exception) -> bool:
    message = str(exc).lower()
    if "insufficient_quota" in message:
        return True
    if "invalid_api_key" in message or "incorrect api key" in message:
        return True
    if "authentication" in message:
        return True
    return False
