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

# llama.cpp Server Flags

**Source:** `Raw/Youtube/28 llama.cpp Flags You Should Know.md` — Dainamo, 2026-08-30.

A practical reference to the `llama-server` / llama.cpp launch flags: what they do and how they fit together. Built up into a working command below.

> **Flags change between versions.** Defaults and available options move; always check your build's output: `llama-server --help`. Treat values here as "as of the recording," not current truth. Printable cheatsheet: DainamoLabs llama_cheatsheet.pdf.

## Model loading & offload

- `-m, --model <path>` — which GGUF model to load (e.g. `model.gguf`).
- `-ngl, --n-gpu-layers <N>` — how many layers to offload to the GPU. A very high value like **999** means "put every possible layer on the GPU." If VRAM is short, lower it and leave some layers on CPU. Newer builds also accept `all`.

## Context & batching

- `-c, --ctx-size <N>` — context window (e.g. 32,768 tokens). Larger = longer conversations/documents but more memory, mainly via the KV cache.
- `-b, --batch-size <N>` — logical max batch size: how many tokens llama.cpp groups while processing a prompt. Larger can improve prompt-processing throughput; optimum is hardware-dependent.
- `-ub, --ubatch-size <N>` — **micro** batch: how much of that batch is physically processed at once (e.g. `-b 2048 -ub 512` breaks 2048 into 512-token chunks) — balancing performance vs memory.

## Attention

- `--flash-attn` — force flash attention on. On supported hardware it makes attention more efficient and can reduce memory, especially at large context. Gain depends on model/back-end/GPU.

## CPU threads

- `-t, --threads <N>` — CPU threads used during **token generation** (e.g. `-t 6`). "Threads" = OS execution threads, not necessarily physical cores. More is not always better — too many can hurt depending on CPU memory bandwidth and GPU load; benchmark.
- `-tb, --threads-batch <N>` — CPU threads during **prompt/batch processing** (e.g. `-tb 12`). Separate from `-t`: 6 while generating, 12 while processing the prompt. Prompt processing is more parallel, so giving it more threads often helps.

## KV cache

- `-ctk, --cache-type-k <type>` — data type for the **key** portion of the KV cache (e.g. `q8_0` = 8-bit instead of fp16). Reduces KV memory, especially at long context; slight precision loss — mainly a memory optimization.
- `-ctv, --cache-type-v <type>` — same, for the **value** portion. `q8_0` for both key and value can significantly cut KV-cache memory versus higher precision, helping fit a larger context in limited VRAM/RAM.

## Server slots

- `-np, --parallel <N>` — number of server slots (e.g. `-np 4`). Each slot handles a concurrent request, so the server can serve multiple apps/users at once instead of one at a time. Most useful when several clients connect to the same server.

## Sampling

- `--temp <N>` — sampling temperature.
- `--top-p <N>` — nucleus sampling.
- `--min-p <N>` — min-p sampling.
- `--repeat-penalty <N>` — penalize repeated tokens.
- `--seed <N>` — seed for reproducible sampling.
- `--top-k <N>` — top-k sampling.

## Memory maps

- `--mlock` — lock the model in memory (prevents swapping; uses more pinned RAM).
- `--no-mmap` — disable memory-mapped model file loading.

## LoRA & multimodal

- `--lora <adapter>` — load a LoRA adapter.
- `--mmproj <path>` — multimodal projection file (for vision/multimodal models).

## Multi-GPU

- `--split-mode <mode>` — how layers split across GPUs.
- `--tensor-split <ratios>` — tensor-parallel split ratios across GPUs.
- `--main-gpu <id>` — which GPU is the main/primary device.

## Build up a command

A practical server command combines the above — model, offload, context, batching, threads, and a sampling preset:

```bash
llama-server \
  -m model.gguf \
  -ngl 999 \
  -c 32768 \
  -b 2048 -ub 512 \
  -t 6 -tb 12 \
  -ctk q8_0 -ctv q8_0 \
  --temp 0.7 --top-p 0.8 --min-p 0.0
```

Tune one knob at a time and benchmark on your own hardware — the "best" values depend on your GPU, VRAM, CPU, and model. See [[local-llm-config]] for the higher-level config decisions and [[ollama-setup]] for the Ollama wrapper.