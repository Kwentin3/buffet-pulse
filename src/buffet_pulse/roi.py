"""ROI cropping, base64 encoding, and frame filename timestamp parsing."""

from __future__ import annotations

import base64
import io
import re
from pathlib import Path

from PIL import Image

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

_TIME_PATTERNS = (
    # Matches YYYY-MM-DD_HH-MM-SS or YYYYMMDD_HHMMSS
    re.compile(r"(?:^|[^\d])(\d{2})[-_:](\d{2})(?:[-_:](\d{2}))?(?:\.\w+)?$"),
    re.compile(r"_(\d{2})(\d{2})(\d{2})(?:\.\w+)?$"),
)


def parse_timestamp_from_filename(filename: str, fallback_minutes: float) -> float:
    """Extract time-of-day in minutes from a frame filename, or use fallback."""
    stem = Path(filename).name
    for pattern in _TIME_PATTERNS:
        match = pattern.search(stem)
        if match:
            hours = int(match.group(1))
            minutes = int(match.group(2))
            seconds = int(match.group(3)) if match.group(3) else 0
            if 0 <= hours <= 23 and 0 <= minutes <= 59 and 0 <= seconds <= 59:
                return hours * 60.0 + minutes + seconds / 60.0
    return fallback_minutes


def list_frame_files(frames_dir: str | Path) -> list[Path]:
    """Return sorted image files in frames_dir."""
    directory = Path(frames_dir)
    if not directory.is_dir():
        raise FileNotFoundError(f"Frames directory not found: {directory}")
    files = [
        p for p in sorted(directory.iterdir())
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    ]
    return files


def crop_normalized_roi(
    image_path: str | Path,
    roi: tuple[float, float, float, float],
    max_edge_px: int = 512,
) -> bytes:
    """Crop a normalized ROI [x1, y1, x2, y2] from image_path and return JPEG bytes."""
    x1, y1, x2, y2 = roi
    with Image.open(image_path) as img:
        rgb = img.convert("RGB")
        w, h = rgb.size
        box = (
            max(0, int(round(x1 * w))),
            max(0, int(round(y1 * h))),
            min(w, int(round(x2 * w))),
            min(h, int(round(y2 * h))),
        )
        crop = rgb.crop(box)
        crop.thumbnail((max_edge_px, max_edge_px))
        buf = io.BytesIO()
        crop.save(buf, format="JPEG", quality=85)
        return buf.getvalue()


def bytes_to_data_url(image_bytes: bytes, mime_type: str = "image/jpeg") -> str:
    """Encode raw image bytes as a data URL for multimodal OpenAI-compatible APIs."""
    b64 = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime_type};base64,{b64}"


def file_to_data_url(image_path: str | Path, max_edge_px: int = 512) -> str:
    """Load an image file, resize to max_edge_px, and return a JPEG data URL."""
    with Image.open(image_path) as img:
        rgb = img.convert("RGB")
        rgb.thumbnail((max_edge_px, max_edge_px))
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=85)
        return bytes_to_data_url(buf.getvalue())
