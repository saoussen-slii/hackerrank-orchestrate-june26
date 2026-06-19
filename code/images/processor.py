"""Resolve claim image paths and prepare them for vision analysis."""

from __future__ import annotations

import mimetypes
from pathlib import Path

from models.types import ClaimInput, PreparedImage


class ImageProcessor:
    """Loads image metadata and absolute paths without coupling to a vision backend."""

    def __init__(self, dataset_dir: Path) -> None:
        self.dataset_dir = dataset_dir

    def prepare_images(self, claim: ClaimInput) -> tuple[PreparedImage, ...]:
        prepared: list[PreparedImage] = []
        for relative_path in claim.image_paths:
            prepared.append(self._prepare_single_image(relative_path))
        return tuple(prepared)

    def _prepare_single_image(self, relative_path: str) -> PreparedImage:
        absolute_path = self._resolve_image_path(relative_path)
        image_id = Path(relative_path).stem
        mime_type = (
            mimetypes.guess_type(absolute_path.name)[0] or "application/octet-stream"
        )
        width, height = self._read_dimensions(absolute_path)

        return PreparedImage(
            image_id=image_id,
            relative_path=relative_path,
            absolute_path=str(absolute_path),
            mime_type=mime_type,
            width=width,
            height=height,
        )

    def _resolve_image_path(self, relative_path: str) -> Path:
        normalized = relative_path.replace("\\", "/")
        if normalized.startswith("images/"):
            return self.dataset_dir / normalized
        return self.dataset_dir / "images" / normalized

    def _read_dimensions(self, image_path: Path) -> tuple[int | None, int | None]:
        try:
            from PIL import Image
        except ImportError:
            return None, None

        with Image.open(image_path) as image:
            return image.width, image.height
