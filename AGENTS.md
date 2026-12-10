# AGENTS.md — Working Agreement for `buffet-pulse`

## 1. Current Stage: Discovery (No Architecture Locked)

This project is strictly in the **Discovery & Hypothesis Validation** stage.

- **Do NOT treat any single technical approach as settled.** We are still exploring the problem space (hotel/sanatorium buffet line efficiency, replenishment, and food waste reduction) and deciding what is actually worth building.
- **Avoid premature code and architecture anchoring.** Do not scaffold production pipelines, lock data schemas, or commit to specific frameworks/models until the user explicitly moves a hypothesis into an experiment or build phase.
- **Challenge assumptions constructively.** When discussing ideas, explicitly surface trade-offs, failure modes (physical, operational, economic), and simpler non-CV or low-tech alternatives.

## 2. Repository Map

```text
buffet-pulse/
├── AGENTS.md                            # Working agreement & discovery guardrails
├── README.md                            # Short project framing
├── .gitignore                           # Protects local media, notes, and secrets
└── docs/
    ├── research-market-and-tech.md      # Market landscape, competitors, ROI benchmarks, VLM/CV state
    ├── hypotheses-and-open-questions.md # Candidate approaches, risks, and validation questions
    └── pilot-capture-checklist.md       # Practical checklist for field observation / first test capture
```

## 3. Hard Guardrails

1. **Public repository privacy rule (CRITICAL):**
   - This repository is **public**.
   - NEVER commit real hotel videos/photos, client names, private contact details, commercial quotes, internal IP/RTSP URLs, or credentials.
   - Keep all local test media, client notes, and scratch experiments inside gitignored folders (`data/`, `runs/`, `clients/`, `scratch/`).

2. **Evidence over speculation:**
   - Clearly separate verified market/field facts from estimates and assumptions.
   - When evaluating technical ideas (e.g., VLM fill-level %, local CV, smart scales, PMS forecasting), anchor on real kitchen constraints: lids, steam, lighting, staff friction, turnover, and unit economics for the target hotel size.
