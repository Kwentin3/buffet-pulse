"""Paired-image VLM prompt construction and strict JSON observation parsing."""

from __future__ import annotations

import json
import re
from typing import Any

from buffet_pulse.models import FrameObservation, ObservationStatus, TrayConfig

VALID_STATUSES: set[str] = {"visible", "covered", "occluded", "uncertain"}

SYSTEM_PROMPT = """You are a precise hotel buffet computer-vision observer.
Your job is to inspect a cropped image of a single buffet gastro tray (GN pan)
and estimate its current fill level as a percentage from 0 to 100.

Rules:
1. If the tray lid is closed, return status="covered" and fill_pct=null.
2. If a guest's hand, ladle/tongs, or dense steam blocks >40% of the food surface,
   return status="occluded" and fill_pct=null.
3. If the image is too blurry or dark to judge, return status="uncertain" and fill_pct=null.
4. Otherwise return status="visible" and an integer fill_pct from 0 (completely empty) to 100 (full standard load).
5. Return ONLY a single valid JSON object with keys: status, fill_pct, confidence, note.
   No markdown fences, no extra prose."""


def build_paired_messages(
    tray: TrayConfig,
    current_data_url: str,
    ref_empty_data_url: str | None = None,
    ref_full_data_url: str | None = None,
) -> list[dict[str, Any]]:
    """Build OpenAI-compatible multimodal chat messages using paired reference frames."""
    pan_hint = (
        "This is a DEEP pan: estimate volume by comparing the exposed inner metal wall height "
        "above the food surface against the full/empty references, not just bottom visibility."
        if tray.pan_type == "deep"
        else "This is a FLAT tray: estimate fill by comparing visible food coverage and pile height "
        "against the full/empty references."
    )

    user_content: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                f"Dish: {tray.name} (tray_id={tray.tray_id}, full_load_kg={tray.full_load_kg}).\n"
                f"{pan_hint}\n"
                "Compare the CURRENT tray image against any provided reference images and respond "
                'strictly with JSON: {"status": "...", "fill_pct": 0..100 or null, '
                '"confidence": 0.0..1.0, "note": "short reason"}.'
            ),
        }
    ]

    if ref_empty_data_url:
        user_content.append({"type": "text", "text": "Reference 0% (EMPTY tray):"})
        user_content.append({"type": "image_url", "image_url": {"url": ref_empty_data_url}})

    if ref_full_data_url:
        user_content.append({"type": "text", "text": "Reference 100% (FULL standard load):"})
        user_content.append({"type": "image_url", "image_url": {"url": ref_full_data_url}})

    user_content.append({"type": "text", "text": "CURRENT tray image to evaluate:"})
    user_content.append({"type": "image_url", "image_url": {"url": current_data_url}})

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


def _extract_json_blob(text: str) -> str:
    stripped = text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, flags=re.DOTALL)
    if fence_match:
        return fence_match.group(1)
    brace_match = re.search(r"\{.*\}", stripped, flags=re.DOTALL)
    if brace_match:
        return brace_match.group(0)
    return stripped


def parse_vlm_observation(
    raw_text: str,
    *,
    timestamp_min: float,
    frame_id: str = "",
) -> FrameObservation:
    """Parse raw VLM text into a validated FrameObservation."""
    blob = _extract_json_blob(raw_text)
    try:
        payload = json.loads(blob)
    except json.JSONDecodeError as exc:
        return FrameObservation(
            timestamp_min=timestamp_min,
            status="uncertain",
            fill_pct=None,
            confidence=0.0,
            note=f"JSON parse error: {exc}",
            frame_id=frame_id,
        )

    raw_status = str(payload.get("status", "uncertain")).strip().lower()
    status: ObservationStatus = raw_status if raw_status in VALID_STATUSES else "uncertain"  # type: ignore[assignment]

    try:
        confidence = float(payload.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = max(0.0, min(1.0, confidence))

    note = str(payload.get("note", "")).strip()

    if status != "visible":
        return FrameObservation(
            timestamp_min=timestamp_min,
            status=status,
            fill_pct=None,
            confidence=confidence,
            note=note,
            frame_id=frame_id,
        )

    raw_fill = payload.get("fill_pct")
    if raw_fill is None:
        return FrameObservation(
            timestamp_min=timestamp_min,
            status="uncertain",
            fill_pct=None,
            confidence=0.0,
            note="Missing fill_pct for visible status",
            frame_id=frame_id,
        )

    try:
        fill_pct = float(raw_fill)
    except (TypeError, ValueError):
        return FrameObservation(
            timestamp_min=timestamp_min,
            status="uncertain",
            fill_pct=None,
            confidence=0.0,
            note=f"Invalid fill_pct: {raw_fill!r}",
            frame_id=frame_id,
        )

    fill_pct = max(0.0, min(100.0, fill_pct))
    return FrameObservation(
        timestamp_min=timestamp_min,
        status="visible",
        fill_pct=fill_pct,
        confidence=confidence,
        note=note,
        frame_id=frame_id,
    )
