"""Canonical data models and YAML shift configuration loader."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

ObservationStatus = Literal["visible", "covered", "occluded", "uncertain"]
PanType = Literal["flat", "deep"]
AlertKind = Literal["refill", "stop_cook"]


def parse_hhmm_to_minutes(hhmm: str) -> float:
    """Convert 'HH:MM' to minutes since midnight."""
    parts = hhmm.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Expected HH:MM time format, got: {hhmm!r}")
    hours, minutes = int(parts[0]), int(parts[1])
    if not (0 <= hours <= 23 and 0 <= minutes <= 59):
        raise ValueError(f"Invalid HH:MM time: {hhmm!r}")
    return float(hours * 60 + minutes)


def format_minutes_to_hhmm(minutes: float) -> str:
    """Format minutes since midnight as 'HH:MM'."""
    total = int(round(minutes)) % (24 * 60)
    hours, mins = divmod(total, 60)
    return f"{hours:02d}:{mins:02d}"


@dataclass(frozen=True)
class AnalysisParams:
    smoothing_window: int = 3
    restock_jump_pct: float = 25.0
    low_threshold_pct: float = 20.0
    min_low_minutes: float = 8.0
    stop_cook_window_minutes: float = 30.0
    min_confidence: float = 0.55


@dataclass(frozen=True)
class TrayConfig:
    tray_id: str
    name: str
    pan_type: PanType
    full_load_kg: float
    cost_per_kg_rub: float
    roi: tuple[float, float, float, float]
    ref_empty_image: str | None = None
    ref_full_image: str | None = None


@dataclass(frozen=True)
class ShiftConfig:
    shift_id: str
    shift_name: str
    start_time: str
    end_time: str
    guest_count: int | None
    analysis: AnalysisParams
    trays: list[TrayConfig]

    @property
    def start_minutes(self) -> float:
        return parse_hhmm_to_minutes(self.start_time)

    @property
    def end_minutes(self) -> float:
        return parse_hhmm_to_minutes(self.end_time)


@dataclass(frozen=True)
class FrameObservation:
    timestamp_min: float
    status: ObservationStatus
    fill_pct: float | None
    confidence: float
    note: str = ""
    frame_id: str = ""


@dataclass(frozen=True)
class RestockEvent:
    timestamp_min: float
    before_pct: float
    after_pct: float
    added_kg: float


@dataclass(frozen=True)
class ServiceGap:
    start_min: float
    end_min: float
    duration_min: float
    min_fill_pct: float


@dataclass(frozen=True)
class AlertEvent:
    timestamp_min: float
    tray_id: str
    tray_name: str
    kind: AlertKind
    fill_pct: float
    message: str


@dataclass(frozen=True)
class TrayShiftMetrics:
    tray_id: str
    tray_name: str
    pan_type: PanType
    full_load_kg: float
    cost_per_kg_rub: float
    total_frames: int
    visible_frames: int
    skipped_frames: int
    initial_fill_pct: float | None
    closing_fill_pct: float | None
    initial_kg: float
    restocked_kg: float
    total_served_kg: float
    consumed_kg: float
    closing_residual_kg: float
    closing_residual_rub: float
    restock_events: list[RestockEvent] = field(default_factory=list)
    service_gaps: list[ServiceGap] = field(default_factory=list)
    alerts: list[AlertEvent] = field(default_factory=list)
    total_low_minutes: float = 0.0


@dataclass(frozen=True)
class ShiftReport:
    shift_id: str
    shift_name: str
    start_time: str
    end_time: str
    guest_count: int | None
    tray_metrics: list[TrayShiftMetrics]
    total_served_kg: float
    total_consumed_kg: float
    total_residual_kg: float
    total_residual_rub: float
    total_low_minutes: float


def validate_shift_config(config: ShiftConfig) -> list[str]:
    """Return a list of validation errors (empty if valid)."""
    errors: list[str] = []
    if not config.shift_id.strip():
        errors.append("shift_id must not be empty")
    try:
        start_m = config.start_minutes
        end_m = config.end_minutes
        if end_m <= start_m:
            errors.append(f"end_time ({config.end_time}) must be after start_time ({config.start_time})")
    except ValueError as exc:
        errors.append(str(exc))

    if config.guest_count is not None and config.guest_count < 0:
        errors.append("guest_count must be >= 0")

    ap = config.analysis
    if ap.smoothing_window < 1:
        errors.append("analysis.smoothing_window must be >= 1")
    if not (0.0 < ap.restock_jump_pct <= 100.0):
        errors.append("analysis.restock_jump_pct must be in (0, 100]")
    if not (0.0 <= ap.low_threshold_pct <= 100.0):
        errors.append("analysis.low_threshold_pct must be in [0, 100]")
    if ap.min_low_minutes < 0:
        errors.append("analysis.min_low_minutes must be >= 0")
    if ap.stop_cook_window_minutes < 0:
        errors.append("analysis.stop_cook_window_minutes must be >= 0")
    if not (0.0 <= ap.min_confidence <= 1.0):
        errors.append("analysis.min_confidence must be in [0, 1]")

    if not config.trays:
        errors.append("trays list must contain at least one tray")

    seen_ids: set[str] = set()
    for tray in config.trays:
        if not tray.tray_id.strip():
            errors.append("tray_id must not be empty")
        elif tray.tray_id in seen_ids:
            errors.append(f"duplicate tray_id: {tray.tray_id!r}")
        seen_ids.add(tray.tray_id)

        if tray.pan_type not in ("flat", "deep"):
            errors.append(f"tray {tray.tray_id!r}: pan_type must be 'flat' or 'deep'")
        if tray.full_load_kg <= 0:
            errors.append(f"tray {tray.tray_id!r}: full_load_kg must be > 0")
        if tray.cost_per_kg_rub < 0:
            errors.append(f"tray {tray.tray_id!r}: cost_per_kg_rub must be >= 0")

        if len(tray.roi) != 4:
            errors.append(f"tray {tray.tray_id!r}: roi must have 4 numbers [x1, y1, x2, y2]")
        else:
            x1, y1, x2, y2 = tray.roi
            if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
                errors.append(
                    f"tray {tray.tray_id!r}: roi {tray.roi} must satisfy 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1"
                )
    return errors


def load_shift_config(path: str | Path) -> ShiftConfig:
    """Load and validate a YAML shift configuration file."""
    cfg_path = Path(path)
    raw: dict[str, Any] = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}

    raw_analysis = raw.get("analysis") or {}
    analysis = AnalysisParams(
        smoothing_window=int(raw_analysis.get("smoothing_window", 3)),
        restock_jump_pct=float(raw_analysis.get("restock_jump_pct", 25.0)),
        low_threshold_pct=float(raw_analysis.get("low_threshold_pct", 20.0)),
        min_low_minutes=float(raw_analysis.get("min_low_minutes", 8.0)),
        stop_cook_window_minutes=float(raw_analysis.get("stop_cook_window_minutes", 30.0)),
        min_confidence=float(raw_analysis.get("min_confidence", 0.55)),
    )

    trays: list[TrayConfig] = []
    for item in raw.get("trays") or []:
        roi_vals = item.get("roi") or []
        roi_tuple = tuple(float(v) for v in roi_vals)
        trays.append(
            TrayConfig(
                tray_id=str(item["tray_id"]),
                name=str(item["name"]),
                pan_type=item.get("pan_type", "flat"),
                full_load_kg=float(item["full_load_kg"]),
                cost_per_kg_rub=float(item.get("cost_per_kg_rub", 0.0)),
                roi=roi_tuple,  # type: ignore[arg-type]
                ref_empty_image=item.get("ref_empty_image"),
                ref_full_image=item.get("ref_full_image"),
            )
        )

    config = ShiftConfig(
        shift_id=str(raw["shift_id"]),
        shift_name=str(raw.get("shift_name", raw["shift_id"])),
        start_time=str(raw["start_time"]),
        end_time=str(raw["end_time"]),
        guest_count=int(raw["guest_count"]) if raw.get("guest_count") is not None else None,
        analysis=analysis,
        trays=trays,
    )

    errors = validate_shift_config(config)
    if errors:
        joined = "\n - ".join(errors)
        raise ValueError(f"Invalid shift config {cfg_path}:\n - {joined}")
    return config
