---
type: llm-wiki-review
status: applied
decision: approve
revision: 2
operation: create
target: concepts/hermes-local-models.md
sources:
  - Raw/Youtube/Hermes Agent Local Models.md
---

# Proposed Wiki change

## What will change
Create one concept page on Hermes' built-in **Local Models** (desktop app, on by default): the four-step setup (Settings → Providers → Local Models → Install runtime → Download → Use), the `hermes model` terminal equivalent, hardware-priced model catalog with green/amber/red fit checks, the "never below 4-bit" and ≥20 tok/s recommendation logic, memory handling, probing your own llama-server port, and the related how-tos (local Ollama, Mac). Source: ActionableOps (2026-11-01). **Overlaps `ollama-setup`/`local-llm-config`/`ai-agent-config` at the level of "run a local model" but is Hermes-app-specific** — propose a new page that complements (not replaces) the manual-Ollama pages.

## Proposed content (outline)
```markdown
---
title: Hermes Agent — Local Models
created: 2026-12-04
updated: 2026-12-04
type: concept
tags: [agent, hermes, local-models, llama.cpp]
sources:
  - Raw/Youtube/Hermes Agent Local Models.md
summary: Hermes built-in Local Models — install/download/use, hardware-priced catalog, fit checks, probing a custom llama-server port.
---
```

Sections: what it is (no account/key, llama.cpp managed, nothing leaves the machine); four-step desktop setup; `hermes model` terminal flow (pause/resume with Ctrl+C); catalog pricing + fit colors (green on-GPU / amber spills / red too big) and the ≥20 tok/s / never-below-4-bit rules; using your own llama-server (`local_runtime.detect_ports`); related docs (local Ollama, Mac). Distinguish from manual Ollama/PolyStrata setup (linked, not duplicated).

## Evidence and uncertainty
- Four steps, `hermes model`, fit colors, ≥20 tok/s rule, and the `local_runtime.detect_ports` example are in the transcript and the command list.
- Uncertainty: UI labels and catalog model names change frequently; the exact `detect_ports` default (:8080) and current model IDs should be re-verified against current docs. Keep specifics hedged.

## Applied
Approved and created 2026-12-04: `concepts/hermes-local-models.md`.

## Human feedback
Approved — applied.