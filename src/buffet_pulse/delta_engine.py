"""Deterministic delta math, smoothing, service-gap detection, and alert engine."""

from __future__ import annotations

from statistics import median

from buffet_pulse.models import (
    AlertEvent,
    FrameObservation,
    RestockEvent,
    ServiceGap,
    ShiftConfig,
    ShiftReport,
    TrayConfig,
    TrayShiftMetrics,
    format_minutes_to_hhmm,
)


def rolling_median(values: list[float], window: int) -> list[float]:
    """Compute causal rolling median with window >= 1."""
    if window <= 1 or len(values) <= 1:
        return list(values)
    result: list[float] = []
    for idx in range(len(values)):
        start = max(0, idx - window + 1)
        result.append(float(median(values[start : idx + 1])))
    return result


def analyze_tray_series(
    tray: TrayConfig,
    observations: list[FrameObservation],
    shift: ShiftConfig,
) -> TrayShiftMetrics:
    """Compute fill dynamics, restocks, service gaps, alerts, and waste for a single tray."""
    params = shift.analysis
    ordered = sorted(observations, key=lambda o: o.timestamp_min)
    total_frames = len(ordered)

    usable = [
        obs
        for obs in ordered
        if obs.status == "visible"
        and obs.fill_pct is not None
        and obs.confidence >= params.min_confidence
    ]
    visible_frames = len(usable)
    skipped_frames = total_frames - visible_frames

    if not usable:
        return TrayShiftMetrics(
            tray_id=tray.tray_id,
            tray_name=tray.name,
            pan_type=tray.pan_type,
            full_load_kg=tray.full_load_kg,
            cost_per_kg_rub=tray.cost_per_kg_rub,
            total_frames=total_frames,
            visible_frames=0,
            skipped_frames=skipped_frames,
            initial_fill_pct=None,
            closing_fill_pct=None,
            initial_kg=0.0,
            restocked_kg=0.0,
            total_served_kg=0.0,
            consumed_kg=0.0,
            closing_residual_kg=0.0,
            closing_residual_rub=0.0,
        )

    raw_fills = [float(obs.fill_pct) for obs in usable]  # type: ignore[arg-type]
    smoothed = rolling_median(raw_fills, params.smoothing_window)
    times = [obs.timestamp_min for obs in usable]

    initial_fill_pct = smoothed[0]
    closing_fill_pct = smoothed[-1]

    initial_kg = (initial_fill_pct / 100.0) * tray.full_load_kg
    restocked_kg = 0.0
    consumed_kg = 0.0
    restock_events: list[RestockEvent] = []

    for i in range(1, len(smoothed)):
        delta = smoothed[i] - smoothed[i - 1]
        if delta >= params.restock_jump_pct:
            added_kg = (delta / 100.0) * tray.full_load_kg
            restocked_kg += added_kg
            restock_events.append(
                RestockEvent(
                    timestamp_min=times[i],
                    before_pct=round(smoothed[i - 1], 1),
                    after_pct=round(smoothed[i], 1),
                    added_kg=round(added_kg, 3),
                )
            )
        elif delta < 0:
            consumed_kg += (-delta / 100.0) * tray.full_load_kg

    total_served_kg = initial_kg + restocked_kg
    closing_residual_kg = (closing_fill_pct / 100.0) * tray.full_load_kg
    closing_residual_rub = closing_residual_kg * tray.cost_per_kg_rub

    # Detect sustained low-tray service gaps and emit alerts (refill vs stop_cook)
    service_gaps: list[ServiceGap] = []
    alerts: list[AlertEvent] = []
    stop_cook_start_min = shift.end_minutes - params.stop_cook_window_minutes

    low_start_idx: int | None = None
    low_min_fill = 100.0

    def _finalize_gap(start_idx: int, end_idx: int, min_fill: float) -> None:
        start_t = times[start_idx]
        end_t = times[end_idx]
        duration = max(0.0, end_t - start_t)
        if duration < params.min_low_minutes:
            return
        service_gaps.append(
            ServiceGap(
                start_min=start_t,
                end_min=end_t,
                duration_min=round(duration, 1),
                min_fill_pct=round(min_fill, 1),
            )
        )
        alert_time = start_t + params.min_low_minutes
        hhmm = format_minutes_to_hhmm(alert_time)
        if alert_time >= stop_cook_start_min:
            alerts.append(
                AlertEvent(
                    timestamp_min=alert_time,
                    tray_id=tray.tray_id,
                    tray_name=tray.name,
                    kind="stop_cook",
                    fill_pct=round(min_fill, 1),
                    message=(
                        f"[{hhmm}] {tray.name}: осталось ~{min_fill:.0f}%, до конца смены "
                        f"меньше {params.stop_cook_window_minutes:.0f} мин — новую партию НЕ готовить."
                    ),
                )
            )
        else:
            alerts.append(
                AlertEvent(
                    timestamp_min=alert_time,
                    tray_id=tray.tray_id,
                    tray_name=tray.name,
                    kind="refill",
                    fill_pct=round(min_fill, 1),
                    message=(
                        f"[{hhmm}] {tray.name}: заполненность ~{min_fill:.0f}% уже "
                        f"{params.min_low_minutes:.0f}+ мин — требуется докладка."
                    ),
                )
            )

    for i, fill in enumerate(smoothed):
        if fill <= params.low_threshold_pct:
            if low_start_idx is None:
                low_start_idx = i
                low_min_fill = fill
            else:
                low_min_fill = min(low_min_fill, fill)
        else:
            if low_start_idx is not None:
                _finalize_gap(low_start_idx, i - 1, low_min_fill)
                low_start_idx = None
                low_min_fill = 100.0

    if low_start_idx is not None:
        _finalize_gap(low_start_idx, len(smoothed) - 1, low_min_fill)

    total_low_minutes = sum(g.duration_min for g in service_gaps)

    return TrayShiftMetrics(
        tray_id=tray.tray_id,
        tray_name=tray.name,
        pan_type=tray.pan_type,
        full_load_kg=tray.full_load_kg,
        cost_per_kg_rub=tray.cost_per_kg_rub,
        total_frames=total_frames,
        visible_frames=visible_frames,
        skipped_frames=skipped_frames,
        initial_fill_pct=round(initial_fill_pct, 1),
        closing_fill_pct=round(closing_fill_pct, 1),
        initial_kg=round(initial_kg, 3),
        restocked_kg=round(restocked_kg, 3),
        total_served_kg=round(total_served_kg, 3),
        consumed_kg=round(consumed_kg, 3),
        closing_residual_kg=round(closing_residual_kg, 3),
        closing_residual_rub=round(closing_residual_rub, 2),
        restock_events=restock_events,
        service_gaps=service_gaps,
        alerts=alerts,
        total_low_minutes=round(total_low_minutes, 1),
    )


def analyze_shift(
    shift: ShiftConfig,
    observations_by_tray: dict[str, list[FrameObservation]],
) -> ShiftReport:
    """Analyze all trays in a shift and aggregate totals."""
    metrics = [
        analyze_tray_series(tray, observations_by_tray.get(tray.tray_id, []), shift)
        for tray in shift.trays
    ]
    return ShiftReport(
        shift_id=shift.shift_id,
        shift_name=shift.shift_name,
        start_time=shift.start_time,
        end_time=shift.end_time,
        guest_count=shift.guest_count,
        tray_metrics=metrics,
        total_served_kg=round(sum(m.total_served_kg for m in metrics), 3),
        total_consumed_kg=round(sum(m.consumed_kg for m in metrics), 3),
        total_residual_kg=round(sum(m.closing_residual_kg for m in metrics), 3),
        total_residual_rub=round(sum(m.closing_residual_rub for m in metrics), 2),
        total_low_minutes=round(sum(m.total_low_minutes for m in metrics), 1),
    )
