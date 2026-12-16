---
title: Local LLM Config
created: 2026-11-27
updated: 2026-12-04
type: concept
tags: [agent, gpu, model]
summary: Quantization, context, and throughput decision rules for a local LLM
sources: []
---

# Local LLM Config

Decision rules for configuring a local LLM on your hardware. These apply to the AI-agent and computer-reference side of the wiki (not to finance, which uses a cloud-API-backed workflow).

## Quantization choice (VRAM budget)
| Format | Approx. VRAM/billion params | Typical use |
|---|---|---|
| Q2_K | ~0.3x | Extremely constrained (< 4 GB) |
| Q3_K | ~0.5x | Small laptops (4–6 GB) |
| Q4_K_M | ~0.6x | **Sweet spot on 8 GB** |
| Q5_K_M | ~0.75x | Quality-first, lighter VRAM |
| Q6_K_M | ~0.9x | Headroom-rich, slower |

Rule: leave 1–2 GB for KV-cache and context. Pick the highest quality that fits.

## Context window
- 32K–64K is comfortable on 8 GB with Q4_K_M models
- 128K+ requires smaller models or aggressive CPU offload (slower)

## Throughput expectation (RTX 4060 Laptop, 8 GB)
- 8B Q4_K_M: ~8–14 tokens/s for interactive chat
- 7B Q4_K_M: ~12–16 tokens/s
- Prefill-heavy workloads (long context) trade off generation speed

## Recommended configs by use case
| Use case | Model | Temp | Top-p | Min-p | Reasoning |
|---|---|---|---|---|---|
| General chat/agent | Qwen 3.6 35B-A3B / Llama 3.1 8B | 0.7 | 0.8 | 0.0 | Balanced |
| Fast/light | Llama 3.1 8B | 0.5 | 0.9 | 0.1 | Lower latency |
| Code-heavy | Qwen 3.6 35B-A3B | 0.6 | 0.85 | 0.05 | Strong coding |

## Agent-ready model variants
- Agents usually want more context than interactive chat. Create a **context variant** (e.g. 64K) so the model is agent-ready, and optionally **force 64K for all models** so every launch uses it.
- Keep the chat variant fast and the agent variant context-rich — same weights, different context/settings.

## Resources
- Ollama docs: https://ollama.com/docs
- Model hubs: Hugging Face, Ollama library
