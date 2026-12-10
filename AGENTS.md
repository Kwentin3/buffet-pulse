# AGENTS.md — Working Agreement for `buffet-pulse`

This file is the canonical entry point for AI coding agents and contributors working in this repository.

## 1. Project Mission & Core Hypothesis

**`buffet-pulse`** is a lightweight computer-vision + VLM analytics pipeline for hotel and sanatorium buffet lines (*шведская линия*).

**Core thesis:**
Instead of expensive industrial smart-scales and per-dish dataset retraining, mount ordinary IP cameras over the buffet line and estimate **fill-level dynamics (`0..100%`)** of each gastro tray (GN pan) using a **paired-image VLM** (`empty ref` + `full ref` + `current crop`). Multiplying relative fill changes (`Δ+` restocks, `Δ-` consumption, closing residual `%`) by each tray's configured **standard load norm (kg)** yields actionable kitchen metrics with **zero staff friction**.

**What we deliberately optimize for right now:**
- Management accuracy (`±10–15%`) over accounting-grade gram precision.
- Zero manual clicks/weighing by kitchen staff.
- Fast deployment on 1–2 standard cameras (or a single recorded breakfast timelapse for Phase 1 validation).

**What is explicitly out of scope for MVP:**
- Exact accounting/ERP write-off acts (`1С` / `StoreHouse` / `iiko` write-backs).
- Thermal / HACCP temperature compliance hardware.
- Training custom per-hotel ResNet/YOLO dish classifiers from scratch.

## 2. Repository Map

```text
buffet-pulse/
├── AGENTS.md                        # You are here — agent guide & invariants
├── README.md                        # Human overview & quickstart
├── pyproject.toml                   # Package metadata, dependencies, pytest config
├── .env.example                     # Environment variable template (never commit .env)
├── configs/
│   └── shift.example.yaml           # Example shift + tray ROI/norm configuration
├── docs/
│   ├── research-market-and-tech.md  # Market landscape (Winnow, Orbisk, Fotokassa) & VLM research
│   ├── architecture-vlm-delta.md    # Pipeline architecture, paired prompting, delta math
│   └── pilot-capture-checklist.md   # Field checklist for shooting the first test breakfast
├── src/buffet_pulse/
│   ├── models.py                    # Canonical dataclasses & schema validation
│   ├── roi.py                       # Normalized ROI cropping & image encoding
│   ├── prompts.py                   # Paired-image VLM prompt builder & strict JSON parser
│   ├── vlm_client.py                # OpenAI-compatible Vision API client + MockVLMClient
│   ├── delta_engine.py              # Deterministic smoothing, restock/consumption/waste math
│   ├── report.py                    # Markdown / Telegram-ready post-shift summary generator
│   └── cli.py                       # CLI: demo, validate-config, analyze
├── tests/                           # Fast deterministic unit tests (no network/GPU required)
├── data/                            # IGNORED BY GIT — local raw videos, frames, refs
└── runs/                            # IGNORED BY GIT — local run outputs & reports
```

## 3. Hard Invariants & Contracts

1. **Public repository privacy rule (CRITICAL):**
   - This repository is **public**.
   - NEVER commit real hotel videos, tray photos, client names/contacts, pricing quotes, internal IP/RTSP URLs, or `.env` files.
   - All local media belongs in `data/` and all experiment artifacts in `runs/` (both gitignored).

2. **Normalized ROI coordinates:**
   - Every tray ROI in config uses normalized `[x1, y1, x2, y2]` coordinates in `[0.0, 1.0]` (`x1 < x2`, `y1 < y2`). Never hardcode pixel coordinates so configs survive camera resolution changes.

3. **Strict VLM observation contract:**
   - VLM calls MUST return structured JSON matching `FrameObservation`:
     - `status`: `"visible" | "covered" | "occluded" | "uncertain"`
     - `fill_pct`: integer `0..100` when `status == "visible"`, else `null`
     - `confidence`: float `0.0..1.0`
     - `note`: short reason string
   - Non-`visible` frames (`covered`, `occluded`, `uncertain`) MUST be ignored by the fill-delta math rather than treated as `0%`.

4. **Delta math & anti-noise discipline:**
   - All business calculations live in `src/buffet_pulse/delta_engine.py` as pure, deterministic functions operating on `list[FrameObservation]`.
   - Use **temporal smoothing** (rolling median) before computing `Δ+` / `Δ-` and require `min_empty_streak` / `min_empty_minutes` before emitting a service-gap / low-tray alert (prevents alert fatigue).
   - A restock event is detected when smoothed fill jumps upward by at least `restock_jump_pct` (handles both full pan swaps and top-ups / *подсыпка*).

5. **Model-agnostic Vision API:**
   - Keep `vlm_client.py` compatible with any OpenAI-style multimodal endpoint (Gemini OpenAI-compat, OpenRouter, local vLLM / Ollama running Qwen-VL, etc.) via `VLM_BASE_URL`, `VLM_API_KEY`, `VLM_MODEL`.

## 4. Standard Verification Commands

Run from repo root:

```bash
# Install editable with dev dependencies (optional; core demo works with stdlib + pyyaml/pillow)
pip install -e ".[dev]"

# Run unit tests
pytest

# Validate a shift config
python -m buffet_pulse validate-config configs/shift.example.yaml

# Run end-to-end synthetic breakfast demo (zero API calls needed)
python -m buffet_pulse demo

# Run analysis on a real frame directory (with --mock or live OpenAI-compatible VLM)
python -m buffet_pulse analyze --config configs/shift.example.yaml --frames data/breakfast_01 --out runs/breakfast_01
```

## 5. Current Phase & Roadmap

- [x] **Phase 0 (Current):** Repo structure, research base, field capture checklist, deterministic delta engine, paired-VLM client & CLI demo.
- [ ] **Phase 1 (Next):** Capture one real 2–3 hour breakfast timelapse (4–6 open trays), calibrate paired VLM prompt accuracy against manual ground truth, measure `MAE` on flat vs deep pans.
- [ ] **Phase 2:** Lightweight local pre-filter (motion / lid-open / no-hand frame selector via OpenCV/YOLO) + RTSP capture loop.
- [ ] **Phase 3:** Live Telegram/KDS kitchen alerts (replenish vs stop-cooking before shift end) + PMS guest occupancy correlation.
