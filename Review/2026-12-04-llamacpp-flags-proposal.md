---
type: llm-wiki-review
status: applied
decision: approve
revision: 2
operation: create
target: concepts/llamacpp-flags.md
sources:
  - Raw/Youtube/28 llama.cpp Flags You Should Know.md
---

# Proposed Wiki change

## What will change
Create one concept page: a practical reference to ~28 `llama-server`/llama.cpp launch flags — model loading (-m), GPU offload (-ngl), context (-c), batch/micro-batch (-b/-ub), flash-attn, CPU threads (-t/-tb), KV-cache dtypes (-ctk/-ctv), server slots (-np), sampling (--temp/--top-p/--min-p/--repeat-penalty/--seed/--top-k), memory (--mlock/--no-mmap), LoRAs (--lora), multimodal (--mmproj), and multi-GPU (--split-mode/--tensor-split/--main-gpu) — built up into a practical command. Source: Dainamo (2026-08-30). **Complements `local-llm-config`/`ollama-setup`** (which cover decisions/quantization and the Ollama wrapper) at the raw-llama.cpp level — propose a new page, flagged as adjacent to those.

## Proposed content (outline)
```markdown
---
title: llama.cpp Server Flags
created: 2026-12-04
updated: 2026-12-04
type: concept
tags: [llama.cpp, local-models, reference]
sources:
  - Raw/Youtube/28 llama.cpp Flags You Should Know.md
summary: A practical reference to ~28 llama-server flags — loading, offload, context, batching, KV cache, sampling, memory, LoRA, multimodal, multi-GPU.
---
```

Sections grouped by concern: model & offload; context & batching; attention (flash-attn); CPU threads; KV-cache quantization; server slots; sampling; memory maps; LoRA & multimodal; multi-GPU. Include a "build up a command" walkthrough. Note flags change between versions — always check `llama-server --help`.

## Evidence and uncertainty
- The flag list and explanations (including -ngl 999/all, -b 2048/-ub 512, -ctk/-ctv q8_0, -np slots) are in the transcript (0:00–13:10).
- Uncertainty: this is a fast-moving surface — exact defaults and newly added flags vary by build; mark as "as of the recording" and point to `llama-server --help` / the cheatsheet PDF rather than treating values as current.

## Applied
Approved and created 2026-12-04: `concepts/llamacpp-flags.md`.

## Human feedback
Approved — applied.