---
title: Local LLM Setup (Ollama)
created: 2026-11-27
updated: 2026-12-04
type: concept
tags: [agent, gpu, model]
summary: Practical Ollama configuration for an 8 GB VRAM laptop
sources: []
---

# Local LLM Setup (Ollama)

A working reference for running a capable local LLM on an 8 GB VRAM laptop (NVIDIA RTX 4060 Laptop, via Ollama — Windows-native or WSL2).

## Why Ollama
- Single command to serve a model; great for chat and agents
- Handles quantization, CPU offload, and context window automatically
- Windows-native app avoids Docker/WSL overhead for day-to-day use

## Hardware reality check (8 GB VRAM)
| Component | Role in inference |
|---|---|
| VRAM (8 GB) | Weights + KV cache; the binding constraint |
| RAM (32 GB) | KV-cache overflow and CPU-offload, if needed |
| CPU / core count | Offload and prefill speed |

## Model guidance for 8 GB VRAM
- **Beginning config**: Qwen 3.6 35B-A3B (MoE) at Q4/KQ-insane — strong quality/VRAM ratio, good for agents
- **Lighter option**: Llama 3.1 8B or Qwen 2.5 7B at Q4_K_M / Q5_K_M — faster, more headroom for long context
- **Do not chase 13B+** at full quantization on 8 GB unless you cap context or use heavy RAM offload

## Ollama run template
```bash
ollama run --port 11434 --model qwen3.6:35b-a3b-q4_0
# OR, for a 32K-context agent:
ollama run --model llama3.1:8b --temp 0.7 --keep 32768
```

## Ollama + WSL2 (Docker backend)
- Enable the GPU in WSL2: `wsl --shutdown`, then set WSL2 GPU enablement in `wsl.conf` or via Settings > Resources > GPU
- Install NVIDIA GPU driver and WSL2 extension; verify with `nvidia-smi` inside WSL2
- Ollama exposes `localhost:11434` inside WSL2, reachable from the Docker container

## Agents
- Point your agent at `http://localhost:11434` (or the WSL2 IP) as an LLM endpoint
- Keep context modest for 8 GB VRAM; prefer 64–128K max unless weights allow 256K
- Use the wiki above for setup notes, and track model choices as you iterate

## Agent harness & endpoints
One local model can be **harnessed by different agents** — Hermes, Claude Code, Codex, OpenClaw, etc. The model is the engine; the agent is the client that drives it. This is why the same Ollama setup plugs into many tools.

**Endpoint plumbing**
- The **native** Ollama endpoint is `http://host:11434`. Append `/v1` (e.g. `http://host:11434/v1`) to make it **OpenAI-compatible**, which many platforms expect.
- In Hermes, connect it as a **custom endpoint**: Models → custom endpoint → set up → paste the address → connect. The local model then appears as a selectable model.

**Agent-ready model variants**
- Agents often want more context than chat. Create a context variant (e.g. 64K) so the model is agent-ready, and optionally force 64K for all models so every launch uses it.
- Exact variant/keep-alive commands vary by Ollama version and platform (Desktop vs CLI) — prefer the setting in current Ollama docs over hard-coded flags.

**Keep-alive / always-on**
- By default Ollama unloads the model after a timeout, so a 24/7 agent pays a cold-start each time. Raise keep-alive so the model stays loaded and warm.

**Cross-machine**
- Run a bigger model on a desktop with more RAM/GPU, then reach it from a laptop over the network — leverage the bigger machine's power while working from the smaller one.

## Sources
- Ollama docs: https://ollama.com
- NVIDIA WSL2 GPU / CUDA setup docs
