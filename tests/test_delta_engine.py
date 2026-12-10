"""Unit tests for the deterministic delta engine."""

from buffet_pulse.delta_engine import analyze_shift, analyze_tray_series, rolling_median
from buffet_pulse.models import (
    AnalysisParams,
    FrameObservation,
    ShiftConfig,
    TrayConfig,
)


def _make_shift(
    *,
    smoothing_window: int = 1,
    restock_jump_pct: float = 25.0,
    low_threshold_pct: float = 20.0,
    min_low_minutes: float = 8.0,
    stop_cook_window_minutes: float = 30.0,
) -> ShiftConfig:
    return ShiftConfig(
        shift_id="test-shift",
        shift_name="Тестовый завтрак",
        start_time="07:00",
        end_time="10:00",
        guest_count=150,
        analysis=AnalysisParams(
            smoothing_window=smoothing_window,
            restock_jump_pct=restock_jump_pct,
            low_threshold_pct=low_threshold_pct,
            min_low_minutes=min_low_minutes,
            stop_cook_window_minutes=stop_cook_window_minutes,
            min_confidence=0.6,
        ),
        trays=[
            TrayConfig(
                tray_id="eggs",
                name="Яичница",
                pan_type="deep",
                full_load_kg=3.0,
                cost_per_kg_rub=400.0,
                roi=(0.0, 0.0, 0.5, 0.5),
            )
        ],
    )


def test_rolling_median_suppresses_single_frame_spike() -> None:
    smoothed = rolling_median([90.0, 10.0, 85.0, 80.0], window=3)
    assert smoothed == [90.0, 50.0, 85.0, 80.0]


def test_delta_engine_handles_topup_consumption_and_ignores_occlusions() -> None:
    shift = _make_shift(smoothing_window=1)
    tray = shift.trays[0]
    observations = [
        FrameObservation(420.0, "visible", 100.0, 0.95),  # 07:00 -> 3.0 kg initial
        FrameObservation(440.0, "covered", None, 0.95),   # ignored
        FrameObservation(450.0, "visible", 50.0, 0.90),   # -50% -> 1.5 kg consumed
        FrameObservation(455.0, "visible", 55.0, 0.90),   # +5% jitter -> ignored
        FrameObservation(460.0, "occluded", None, 0.90),  # ignored
        FrameObservation(470.0, "visible", 30.0, 0.90),   # -25% -> +0.75 kg consumed
        FrameObservation(480.0, "visible", 90.0, 0.90),   # +60% restock -> +1.8 kg added
        FrameObservation(540.0, "visible", 40.0, 0.90),   # -50% -> +1.5 kg consumed; closing 40%
        FrameObservation(550.0, "visible", 10.0, 0.30),   # low confidence -> ignored
    ]

    metrics = analyze_tray_series(tray, observations, shift)

    assert metrics.visible_frames == 6
    assert metrics.skipped_frames == 3
    assert metrics.initial_kg == 3.0
    assert len(metrics.restock_events) == 1
    assert metrics.restocked_kg == 1.8
    assert metrics.total_served_kg == 4.8
    assert metrics.consumed_kg == 3.75
    assert metrics.closing_fill_pct == 40.0
    assert metrics.closing_residual_kg == 1.2
    assert metrics.closing_residual_rub == 480.0


def test_service_gap_emits_refill_early_and_stop_cook_late() -> None:
    shift = _make_shift(
        smoothing_window=1,
        low_threshold_pct=20.0,
        min_low_minutes=10.0,
        stop_cook_window_minutes=30.0,  # stop-cook starts at 09:30 (570 min)
    )
    tray = shift.trays[0]
    observations = [
        FrameObservation(420.0, "visible", 90.0, 0.9),
        # Peak-hour service gap: 08:00 (480) to 08:15 (495) -> 15 min -> refill alert
        FrameObservation(480.0, "visible", 15.0, 0.9),
        FrameObservation(490.0, "visible", 10.0, 0.9),
        FrameObservation(495.0, "visible", 12.0, 0.9),
        # Restocked at 08:20 (500)
        FrameObservation(500.0, "visible", 85.0, 0.9),
        # Late-shift low tray: 09:35 (575) to 09:55 (595) -> 20 min -> stop_cook alert
        FrameObservation(575.0, "visible", 18.0, 0.9),
        FrameObservation(585.0, "visible", 10.0, 0.9),
        FrameObservation(595.0, "visible", 5.0, 0.9),
    ]

    report = analyze_shift(shift, {"eggs": observations})
    metrics = report.tray_metrics[0]

    assert len(metrics.service_gaps) == 2
    assert metrics.total_low_minutes == 35.0
    assert [a.kind for a in metrics.alerts] == ["refill", "stop_cook"]


def test_short_low_dip_does_not_trigger_alert() -> None:
    shift = _make_shift(smoothing_window=1, min_low_minutes=10.0)
    tray = shift.trays[0]
    observations = [
        FrameObservation(420.0, "visible", 80.0, 0.9),
        FrameObservation(450.0, "visible", 15.0, 0.9),
        FrameObservation(455.0, "visible", 15.0, 0.9),  # only 5 min low
        FrameObservation(460.0, "visible", 90.0, 0.9),
    ]

    metrics = analyze_tray_series(tray, observations, shift)
    assert metrics.service_gaps == []
    assert metrics.alerts == []
