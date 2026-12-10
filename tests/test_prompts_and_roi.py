"""Unit tests for prompt building, VLM JSON parsing, ROI helpers, and reports."""

from pathlib import Path

from PIL import Image

from buffet_pulse.cli import main as cli_main
from buffet_pulse.models import TrayConfig, load_shift_config
from buffet_pulse.prompts import build_paired_messages, parse_vlm_observation
from buffet_pulse.roi import crop_normalized_roi, parse_timestamp_from_filename


def test_parse_vlm_observation_handles_fenced_json_and_clamping() -> None:
    raw = '```json\n{"status": "visible", "fill_pct": 115, "confidence": 0.91, "note": "overfull"}\n```'
    obs = parse_vlm_observation(raw, timestamp_min=450.0, frame_id="f1")
    assert obs.status == "visible"
    assert obs.fill_pct == 100.0
    assert obs.confidence == 0.91


def test_parse_vlm_observation_nulls_fill_when_covered() -> None:
    raw = '{"status": "covered", "fill_pct": 50, "confidence": 0.95, "note": "lid closed"}'
    obs = parse_vlm_observation(raw, timestamp_min=450.0)
    assert obs.status == "covered"
    assert obs.fill_pct is None


def test_parse_vlm_observation_degrades_gracefully_on_garbage() -> None:
    obs = parse_vlm_observation("not json at all", timestamp_min=450.0)
    assert obs.status == "uncertain"
    assert obs.fill_pct is None
    assert obs.confidence == 0.0


def test_build_paired_messages_includes_references_and_deep_pan_hint() -> None:
    tray = TrayConfig(
        tray_id="eggs",
        name="Яичница",
        pan_type="deep",
        full_load_kg=3.0,
        cost_per_kg_rub=420.0,
        roi=(0.0, 0.0, 0.5, 0.5),
    )
    msgs = build_paired_messages(
        tray=tray,
        current_data_url="data:image/jpeg;base64,CURR",
        ref_empty_data_url="data:image/jpeg;base64,EMPTY",
        ref_full_data_url="data:image/jpeg;base64,FULL",
    )
    user_parts = msgs[1]["content"]
    assert "DEEP pan" in user_parts[0]["text"]
    image_urls = [p["image_url"]["url"] for p in user_parts if p["type"] == "image_url"]
    assert image_urls == [
        "data:image/jpeg;base64,EMPTY",
        "data:image/jpeg;base64,FULL",
        "data:image/jpeg;base64,CURR",
    ]


def test_timestamp_parsing_and_roi_crop(tmp_path: Path) -> None:
    assert parse_timestamp_from_filename("2026-12-10_08-15-30.jpg", fallback_minutes=0.0) == 495.5
    assert parse_timestamp_from_filename("07_30_00.png", fallback_minutes=0.0) == 450.0
    assert parse_timestamp_from_filename("frame_001.jpg", fallback_minutes=425.0) == 425.0

    img_path = tmp_path / "07-00-00.jpg"
    Image.new("RGB", (400, 200), color=(180, 120, 60)).save(img_path, format="JPEG")
    cropped_bytes = crop_normalized_roi(img_path, (0.25, 0.0, 0.75, 1.0))
    assert len(cropped_bytes) > 100


def test_example_config_and_cli_demo_end_to_end(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    cfg_path = repo_root / "configs" / "shift.example.yaml"
    cfg = load_shift_config(cfg_path)
    assert len(cfg.trays) == 4

    out_dir = tmp_path / "demo_out"
    rc = cli_main(["demo", "--config", str(cfg_path), "--out", str(out_dir)])
    assert rc == 0
    report_md = (out_dir / "report.md").read_text(encoding="utf-8")
    assert "Отчёт по смене" in report_md
    assert "Яичница-скрэмбл" in report_md
    assert (out_dir / "report.json").exists()
