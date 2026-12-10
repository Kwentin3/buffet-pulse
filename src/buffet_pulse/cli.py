"""CLI entry point for buffet-pulse."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from buffet_pulse.delta_engine import analyze_shift
from buffet_pulse.models import FrameObservation, ShiftConfig, load_shift_config
from buffet_pulse.report import render_markdown_report, report_to_dict
from buffet_pulse.roi import (
    bytes_to_data_url,
    crop_normalized_roi,
    file_to_data_url,
    list_frame_files,
    parse_timestamp_from_filename,
)
from buffet_pulse.vlm_client import BaseVLMClient, MockVLMClient, OpenAICompatibleVLMClient


def _write_outputs(out_dir: Path, report_md: str, report_json: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.md").write_text(report_md, encoding="utf-8")
    (out_dir / "report.json").write_text(
        json.dumps(report_json, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _cmd_validate_config(args: argparse.Namespace) -> int:
    cfg = load_shift_config(args.config)
    print(
        f"OK: {cfg.shift_id} ({cfg.start_time}-{cfg.end_time}), "
        f"{len(cfg.trays)} trays configured."
    )
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    cfg = load_shift_config(args.config)
    client = MockVLMClient(start_min=cfg.start_minutes, end_min=cfg.end_minutes)

    observations_by_tray: dict[str, list[FrameObservation]] = {t.tray_id: [] for t in cfg.trays}
    step_min = float(args.step_minutes)
    current = cfg.start_minutes
    frame_idx = 0
    while current <= cfg.end_minutes + 1e-9:
        frame_id = f"demo_{frame_idx:04d}"
        for tray in cfg.trays:
            obs = client.observe_tray(
                tray,
                timestamp_min=current,
                frame_id=frame_id,
                current_data_url="",
            )
            observations_by_tray[tray.tray_id].append(obs)
        current += step_min
        frame_idx += 1

    report = analyze_shift(cfg, observations_by_tray)
    md = render_markdown_report(report)
    if args.out:
        _write_outputs(Path(args.out), md, report_to_dict(report))
        print(f"Saved demo report to {Path(args.out).resolve()}")
    else:
        print(md)
    return 0


def _load_tray_references(cfg: ShiftConfig) -> dict[str, tuple[str | None, str | None]]:
    refs: dict[str, tuple[str | None, str | None]] = {}
    for tray in cfg.trays:
        empty_url = file_to_data_url(tray.ref_empty_image) if tray.ref_empty_image else None
        full_url = file_to_data_url(tray.ref_full_image) if tray.ref_full_image else None
        refs[tray.tray_id] = (empty_url, full_url)
    return refs


def _cmd_analyze(args: argparse.Namespace) -> int:
    cfg = load_shift_config(args.config)
    frame_files = list_frame_files(args.frames)
    if not frame_files:
        raise ValueError(f"No image frames found in {args.frames}")

    client: BaseVLMClient
    if args.mock:
        client = MockVLMClient(start_min=cfg.start_minutes, end_min=cfg.end_minutes)
        refs = {t.tray_id: (None, None) for t in cfg.trays}
    else:
        client = OpenAICompatibleVLMClient()
        refs = _load_tray_references(cfg)

    observations_by_tray: dict[str, list[FrameObservation]] = {t.tray_id: [] for t in cfg.trays}
    total_span = max(1.0, cfg.end_minutes - cfg.start_minutes)
    fallback_step = total_span / max(1, len(frame_files) - 1)

    for idx, frame_path in enumerate(frame_files):
        fallback_t = cfg.start_minutes + idx * fallback_step
        ts_min = parse_timestamp_from_filename(frame_path.name, fallback_minutes=fallback_t)
        for tray in cfg.trays:
            if args.mock:
                current_url = ""
            else:
                crop_bytes = crop_normalized_roi(frame_path, tray.roi)
                current_url = bytes_to_data_url(crop_bytes)
            empty_url, full_url = refs[tray.tray_id]
            obs = client.observe_tray(
                tray,
                timestamp_min=ts_min,
                frame_id=frame_path.name,
                current_data_url=current_url,
                ref_empty_data_url=empty_url,
                ref_full_data_url=full_url,
            )
            observations_by_tray[tray.tray_id].append(obs)

    report = analyze_shift(cfg, observations_by_tray)
    md = render_markdown_report(report)
    if args.out:
        _write_outputs(Path(args.out), md, report_to_dict(report))
        print(f"Saved report to {Path(args.out).resolve()}")
    else:
        print(md)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="buffet-pulse",
        description="Lightweight camera + paired-VLM buffet fill-level dynamics analyzer.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate-config", help="Validate a YAML shift config.")
    p_val.add_argument("config", help="Path to shift YAML config.")
    p_val.set_defaults(func=_cmd_validate_config)

    p_demo = sub.add_parser("demo", help="Run synthetic breakfast shift demo (no API needed).")
    p_demo.add_argument(
        "--config",
        default="configs/shift.example.yaml",
        help="Path to shift YAML config (default: configs/shift.example.yaml).",
    )
    p_demo.add_argument(
        "--step-minutes",
        type=float,
        default=3.0,
        help="Simulated sampling interval in minutes (default: 3.0).",
    )
    p_demo.add_argument("--out", default=None, help="Optional output directory for report.md/json.")
    p_demo.set_defaults(func=_cmd_demo)

    p_an = sub.add_parser("analyze", help="Analyze a directory of timestamped buffet frames.")
    p_an.add_argument("--config", required=True, help="Path to shift YAML config.")
    p_an.add_argument("--frames", required=True, help="Directory with JPEG/PNG timelapse frames.")
    p_an.add_argument("--out", default=None, help="Optional output directory for report.md/json.")
    p_an.add_argument(
        "--mock",
        action="store_true",
        help="Use deterministic MockVLMClient instead of live API calls.",
    )
    p_an.set_defaults(func=_cmd_analyze)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
