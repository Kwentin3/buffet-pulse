"""OpenAI-compatible Vision API client + deterministic MockVLMClient for tests/demos."""

from __future__ import annotations

import json
import os
import urllib.request
from abc import ABC, abstractmethod
from typing import Any

from buffet_pulse.models import FrameObservation, TrayConfig
from buffet_pulse.prompts import build_paired_messages, parse_vlm_observation


class BaseVLMClient(ABC):
    @abstractmethod
    def observe_tray(
        self,
        tray: TrayConfig,
        *,
        timestamp_min: float,
        frame_id: str,
        current_data_url: str,
        ref_empty_data_url: str | None = None,
        ref_full_data_url: str | None = None,
    ) -> FrameObservation:
        """Evaluate a single tray crop and return a FrameObservation."""


class OpenAICompatibleVLMClient(BaseVLMClient):
    """Minimal stdlib client for any OpenAI-compatible Vision Chat Completions API."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self.base_url = (base_url or os.environ.get("VLM_BASE_URL", "")).rstrip("/")
        self.api_key = api_key or os.environ.get("VLM_API_KEY", "")
        self.model = model or os.environ.get("VLM_MODEL", "")
        self.timeout_seconds = timeout_seconds or float(
            os.environ.get("VLM_TIMEOUT_SECONDS", "45")
        )
        if not self.base_url or not self.model:
            raise ValueError(
                "VLM_BASE_URL and VLM_MODEL must be set (via env or constructor) for live inference."
            )

    def observe_tray(
        self,
        tray: TrayConfig,
        *,
        timestamp_min: float,
        frame_id: str,
        current_data_url: str,
        ref_empty_data_url: str | None = None,
        ref_full_data_url: str | None = None,
    ) -> FrameObservation:
        messages = build_paired_messages(
            tray=tray,
            current_data_url=current_data_url,
            ref_empty_data_url=ref_empty_data_url,
            ref_full_data_url=ref_full_data_url,
        )
        body = json.dumps(
            {
                "model": self.model,
                "temperature": 0.0,
                "max_tokens": 200,
                "messages": messages,
            }
        ).encode("utf-8")

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=body,
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
            payload: dict[str, Any] = json.loads(resp.read().decode("utf-8"))

        content = payload["choices"][0]["message"]["content"]
        if isinstance(content, list):
            text = "\n".join(part.get("text", "") for part in content if isinstance(part, dict))
        else:
            text = str(content)

        return parse_vlm_observation(text, timestamp_min=timestamp_min, frame_id=frame_id)


class MockVLMClient(BaseVLMClient):
    """Deterministic synthetic VLM client for offline pipeline checks and demos."""

    def __init__(self, start_min: float, end_min: float) -> None:
        self.start_min = start_min
        self.end_min = end_min
        self._call_index: dict[str, int] = {}

    def observe_tray(
        self,
        tray: TrayConfig,
        *,
        timestamp_min: float,
        frame_id: str,
        current_data_url: str,
        ref_empty_data_url: str | None = None,
        ref_full_data_url: str | None = None,
    ) -> FrameObservation:
        idx = self._call_index.get(tray.tray_id, 0)
        self._call_index[tray.tray_id] = idx + 1

        span = max(1.0, self.end_min - self.start_min)
        progress = max(0.0, min(1.0, (timestamp_min - self.start_min) / span))

        # Simulate realistic occasional occlusion / lid closure
        if idx % 11 == 5:
            status = "covered" if tray.pan_type == "deep" else "occluded"
            return FrameObservation(
                timestamp_min=timestamp_min,
                status=status,  # type: ignore[arg-type]
                fill_pct=None,
                confidence=0.92,
                note="Simulated transient lid/hand occlusion",
                frame_id=frame_id,
            )

        # Simulate distinct realistic buffet behaviors per tray_id
        if tray.tray_id == "scrambled_eggs":
            # Fast drain, restocked around 08:15, then over-restocked late at 09:20 -> big residual!
            if progress < 0.40:
                fill = 95.0 - progress * 210.0
            elif progress < 0.78:
                fill = 95.0 - (progress - 0.40) * 195.0
            else:
                fill = 90.0 - (progress - 0.78) * 140.0
        elif tray.tray_id == "sausages":
            # Runs empty in peak hour for ~15 min (service gap!), then refilled once
            if progress < 0.35:
                fill = 95.0 - progress * 250.0
            elif progress < 0.47:
                fill = 10.0
            else:
                fill = 92.0 - (progress - 0.47) * 155.0
        elif tray.tray_id == "cheese_platter":
            # Expensive cold tray that barely gets eaten in second half
            fill = 95.0 - progress * 50.0
        else:
            # Smooth depletion with one mid-shift top-up
            if progress < 0.55:
                fill = 95.0 - progress * 140.0
            else:
                fill = 78.0 - (progress - 0.55) * 130.0

        fill = max(0.0, min(100.0, round(fill, 1)))
        return FrameObservation(
            timestamp_min=timestamp_min,
            status="visible",
            fill_pct=fill,
            confidence=0.9,
            note="Mock paired estimate",
            frame_id=frame_id,
        )
