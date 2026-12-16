---
type: llm-wiki-review
status: applied
decision: approve
revision: 1
operation: create
target: concepts/polystrata-local-inference.md
sources:
  - Raw/Assets/polystrata_hermes_setup_guide.md
---

# Proposed Wiki change

## What will change

Add a new concept page describing how to run large Mixture-of-Experts models locally on an 8 GB laptop GPU with a tuned CPU/System-RAM tiered execution engine, plus how to wire it to the Hermes agent. This covers the PolyStrata stack (Strata Engine + PolyStrata Engine), the model tier table, and the Windows/Hermes connection steps. Connects the fresh setup guide to the existing agent & computer-reference pages.

## Proposed content

```markdown
---
title: PolyStrata local inference on a laptop
created: 2026-11-28
updated: 2026-11-28
type: concept
tags: [agent, gpu, model]
sources:
  - Raw/Assets/polystrata_hermes_setup_guide.md
summary: Tiered GPU + system-RAM MoE inference on an 8 GB RTX 4060 laptop.
---

# PolyStrata local inference on a laptop

**Sources:** `Raw/Assets/polystrata_hermes_setup_guide.md` (captured 2026-11-28)

Local inference on consumer hardware depends on tier placement: frequently used experts stay in GPU VRAM while the CPU computes the rest from system RAM, letting a modest 8 GB laptop GPU carry larger MoE models.

## The stack

- **Strata Engine** — runs `Qwen3.8-Flash-Next` (requires 12 GB+ VRAM).
- **PolyStrata Engine** — runs 11 models on an 8 GB laptop GPU tier, including `GLM 5.3 Flash`, `DeepSeek V4 Flash`, `LFM2.5`, `Qwen3.6`, `Ornith 1.5`, `Gemma 4`, `Tiel Coder`, and `MiniCPM-V`.

Both expose OpenAI- and Anthropic-compatible localhost endpoints at `http://127.0.0.1:8080/v1` behind a browser dashboard.

## Best-fit models for an 8 GB RTX 4060 + 32 GB RAM

| Model | Best use case | 8 GB laptop speed (w / r) | Note |
|---|---|---|---|
| `Qwen3.6-35B-A3B` | General chat, reasoning, tool calling | 94–100 / 1,690 tok/s | Primary pick for Hermes Agent |
| `Gemma 4 26B-A4B` | Fast general tasks | 92–93 / 2,240 tok/s | Low RAM overhead |
| `Tiel Coder 35B-A3B` | Coding & vision | 83 / 1,700 tok/s | Quantized; 14–23 GB file |
| `LFM2.5-24B-A2B` | Lightweight speed + prompt reading | 70–73 / 3,600 tok/s | ~16–20 GB RAM |
| `MiniCPM-V 4.7 35B` | Multimodal / reading images | 64 / 1,150 tok/s | Vision-focused 35B MoE |

## Windows setup steps

1. Verify the RTX 4060 is the target GPU (`nvidia-smi`); prevent the Intel Arc iGPU from taking over.
2. Download from the official PolyStrata repo, extract to NVMe, and run `START-HERE.bat` (or `START-HERE.bat --setup --family qwen36`).
3. Keep 6–8 GB RAM free for Windows and containers when running Docker/headless browsers.
4. Reserve VRAM for the UI if needed (`START-HERE.bat --vram-reserve-mib 1024`).
5. Run `START-HERE.bat --calibrate` (~15–30 min) to benchmark and save the optimal CPU/GPU split for the Core Ultra 9 185H + RTX 4060.

## Connecting to the Hermes agent

Via CLI (`hermes model` → Custom OpenAI-Compatible Endpoint):

- Base URL: `http://127.0.0.1:8080/v1`
- Dummy key: `local` / `polystrata`
- Model name: `qwen3.6-35b-a3b` (or `strata`), context length `32768`

Via `config.yaml`:

```yaml
model:
  provider: custom
  default: qwen3.6-35b-a3b
  base_url: http://127.0.0.1:8080/v1
  api_key: local
  context_length: 32768
```

## Tuning for this machine

- Keep context at **32,768** (or **65,536** with quantized KV cache) to avoid RAM paging on 32 GB total system memory.
- Route background auxiliary tasks (session summaries, memory compression, cron) to a lightweight 2B–4B local model or free cloud endpoint so the 35B instance stays responsive.

[[ollama-setup]] [[local-llm-config]] [[ai-agent-config]] [[computer-hardware-reference]]
```

## Evidence and uncertainty

- **Source:** `Raw/Assets/polystrata_hermes_setup_guide.md` — a raw setup guide captured by the user on 2026-11-28. It is the only source for the specific model tier table and the PolyStrata endpoint details, so the page contains **single-source claims**. It should not be marked `confidence: high`.
- **Cross-reference:** The guide is consistent with the existing agent & computer-reference pages (`[[ollama-setup]]`, `[[local-llm-config]]`, `[[ai-agent-config]]`, `[[computer-hardware-reference]]`); it does not conflict with any existing page.
- **Uncertainty:** The guide names a specific internal engine (PolyStrata / Simplex AI) rather than a widely documented stack, so external verification of the model tier figures is recommended before treating them as canonical.

## Human feedback

Review the proposed content for accuracy against your running setup. If the model tier table or VRAM figures are wrong for your machine, revise before approval — do not treat these as verified facts.
