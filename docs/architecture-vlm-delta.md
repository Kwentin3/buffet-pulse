# Architecture: Paired-VLM + Delta Engine

## 1. High-Level Pipeline

```text
[IP Camera / Timelapse Frames]
        │
        ▼ (low frequency: 1 frame / 30–60s, or local clean-frame trigger)
[ROI Cropper]  ── uses normalized [x1, y1, x2, y2] per tray
        │
        ▼ (paired input: ref_empty + ref_full + current_crop)
[VLM Observer] ── OpenAI-compatible Vision API (cloud or local Qwen-VL)
        │
        ▼ strict JSON: {status, fill_pct, confidence, note}
[Delta Engine] ── deterministic Python (rolling median + Δ+ / Δ- + service gaps)
        │
        ▼
[Post-Shift Report / Live Alerts] ── Markdown / Telegram / JSON
```

## 2. Paired-Image VLM Prompting

Why we pass reference images alongside the current tray crop:
- **Flat pans** (sliced cheese, sausages, pastries, baked dishes): empty pan bottom appears quickly; comparing to `ref_empty` + `ref_full` makes `0..100%` estimation straightforward.
- **Deep pans** (porridge, scrambled eggs, stews, soups): top surface stays covered even at 30% volume. Mounting the camera at a slight oblique angle (`30–50°`) lets the VLM compare **exposed inner pan wall height** against `ref_full` and `ref_empty`.

### Observation Contract (`FrameObservation`)

Every VLM response is parsed strictly into:

```json
{
  "status": "visible",
  "fill_pct": 45,
  "confidence": 0.88,
  "note": "About half full; inner metal wall visible down to midpoint"
}
```

Allowed `status` values:
- `visible` — food surface is clearly observable; `fill_pct` must be `0..100`.
- `covered` — chafing dish lid is closed; `fill_pct` is `null`.
- `occluded` — guest hand, utensil, or heavy steam blocks the tray; `fill_pct` is `null`.
- `uncertain` — lighting/blur prevents reliable estimate; `fill_pct` is `null`.

Non-`visible` frames and observations below `min_confidence` are filtered out before delta math.

## 3. Delta Math (Handling Both Pan Swaps and Top-Ups)

In real kitchens, staff either swap a tray completely or top it up (*подсыпка*) or bring a half-loaded tray near the end of service. Counting discrete "full pans" breaks on top-ups. Instead, `delta_engine.py` tracks **signed fill deltas** on a **rolling-median smoothed** series:

1. **Initial load:** first smoothed visible point `fill_0` → `initial_kg = (fill_0 / 100) * full_load_kg`.
2. **Step-to-step change** `delta = smoothed[i] - smoothed[i-1]`:
   - If `delta >= restock_jump_pct` (default `25%`): record a **restock event** with `added_kg = (delta / 100) * full_load_kg`.
   - If `delta < 0`: accumulate **consumed share** `consumed_kg += (-delta / 100) * full_load_kg`.
   - Small upward jitter (`0 < delta < restock_jump_pct`) is ignored as visual noise rather than counted as a fake restock.
3. **Closing residual (estimated waste):** last smoothed visible point `fill_last` →
   - `closing_residual_kg = (fill_last / 100) * full_load_kg`
   - `closing_residual_rub = closing_residual_kg * cost_per_kg_rub`
4. **Total served mass:** `initial_kg + restocked_kg`.

## 4. Anti-Noise & Alert Logic

To prevent kitchen **alert fatigue**:
- **Service gap (empty/low tray):** only recorded when smoothed `fill_pct <= low_threshold_pct` (default `20%`) continuously for at least `min_low_minutes` (default `8 min`).
- **Stop-cooking window:** during the final `stop_cook_window_minutes` (default `30 min`) before `end_time`, low trays trigger a **`stop_cook` (do not replenish)** recommendation instead of a `refill` alert.

## 5. Cost Profile (Phase 1 & Production)

- Example: 10 trays × 3 hours × 1 frame/minute = 1,800 crops/breakfast (or ~300–500 batched grid requests).
- Works with any OpenAI-compatible Vision endpoint: cheap cloud VLM APIs for Phase 1 testing, or a single local GPU running an open VLM (e.g. Qwen-VL via vLLM/Ollama) for zero per-call cost and full on-premise privacy.
