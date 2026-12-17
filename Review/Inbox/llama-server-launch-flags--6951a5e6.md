---
# llm-wiki:review-properties:start
review_action: "none"
review_feedback: null
review_rationale: null
decision_scope: "current"
memory_preference: "default"
contradiction_resolution: null
projection_version: "1.2.0"
projection_sha256: "7a948eaa4104ff26da041ca1e377bd368a62572f01d5f0b84e0cf13b5c5b20c3"
case_id: "case_05212ad711056951a5e6"
case_revision: 1
case_etag: "40fcbb2b35a324fa0ba003c6a05068134307ceeedb27dca2448c742ee454e600"
review_domain: "wiki"
case_type: "proposal"
review_status: "awaiting_review"
priority: "normal"
target: "Wiki/Concepts/llama-server-launch-flags.md"
candidate_origin: "ai"
proposed_note_type: "guide"
proposed_operation: "create"
review_lane: "standard"
reason_codes:
  - "REVIEW_REQUIRED"
  - "SOURCE_NEW"
  - "UNCERTAINTY_REVIEW_REQUIRED"
proposal_id: "proposal_3a5161c04760f98e7d2a4369"
proposal_sha256: "f5c3ca1052516837ef7c86840b800a09b7fa5d2173febefe141f91664508eff1"
# llm-wiki:review-properties:end
type: Guide
knowledge_shape: "workflow"
tags:
  - "guide"
topics:
  []
status: seed
created: "2026-12-17"
updated: "2026-12-17"
sources:
  - "[[Raw/28 llama.cpp Flags You Should Know 1]]"
source_count: 1
aliases:
  []
origin: ai
author: "ai:unknown"
generated:
  by: "unknown"
  at: "2026-12-17T23:27:46Z"
verified: []
---

<!-- llm-wiki:review-ui:start -->
> [!warning] Review before adding to the Wiki
> **Why paused: The librarian is uncertain**
> Flag names, defaults, and available options change between llama.cpp versions; check `llama-server --help` for the current build.
>
> **Does this source-grounded guide belong in your Wiki?**
> **The librarian found a distinct, reusable guide**
> The source is a practical walkthrough of 28 launch flags; a Guide page gives users a reusable configuration map instead of a transcript-style summary. It is independently useful for anyone running local models.
> **Uncertainty:** Flag names, defaults, and available options change between llama.cpp versions; check `llama-server --help` for the current build.
> Edit this proposed page directly if needed. Then use the review controls in Properties.
> Approval applies the exact page you reviewed after hashes and schema are checked again.

<details><summary>Advanced review details</summary>

- Case: `case_05212ad711056951a5e6`
- Revision: `1`
- Reason: `REVIEW_REQUIRED, SOURCE_NEW, UNCERTAINTY_REVIEW_REQUIRED`
- Target: `Wiki/Concepts/llama-server-launch-flags.md`

</details>
<!-- llm-wiki:review-ui:end -->
# llama-server launch flags

A practical guide to the main llama.cpp/llama-server launch flags, grouped by model loading, memory and GPU use, context and batching, networking, sampling, adapters, multimodal inputs, and multi-GPU placement.

## Outcome

Use this guide when you need to configure a local llama-server for inference. It covers the flags that most often affect model loading, memory, speed, and response behavior. Start with the current build's help output because defaults and available options can change.

## Process

1. Model and loading: `-m` points to the GGUF model file; `--mlock` tries to keep model data in physical RAM; `--no-mmap` disables memory-mapped loading; newer builds may expose some loading behavior through `--load-mode`. Check that RAM/VRAM is sufficient before locking or mapping large models.

2. GPU offload and server capacity: `-ngl` controls how many layers are offloaded to the GPU; a high value such as 999 (or `all` in newer builds) asks for all layers, and you lower it if VRAM is tight. `-np` sets the number of server slots for concurrent requests. `--host`, `--port`, and `--api-key` control network exposure and authentication; use an API key when the server is not localhost-only, and remember that an API key is not the only security layer for untrusted networks.

3. Context and KV cache: `-c` sets the context window. Larger contexts increase KV-cache memory. `-ctk` and `-ctv` choose the data type for the key and value portions of the KV cache; quantized formats such as q8_0 reduce memory at some precision cost.

4. Batching and threads: `-b` is the logical maximum batch size; `-ub` is the physical micro-batch size; `-t` controls CPU threads during token generation; `-tb` controls threads during prompt/batch processing. More threads do not automatically mean better performance; benchmark on the target hardware.

5. Sampling: `--temp` controls randomness; `--top-p` keeps the most likely tokens until their combined probability reaches the threshold; `--min-p` filters relative to the most probable token; `--top-k` keeps a fixed number of candidates; `--repeat-penalty` discourages recently used tokens; `--seed` sets a reproducible sampling starting point. These settings interact, and a matching seed does not guarantee identical output across versions, backends, or hardware.

6. Adapters and multimodal inputs: `--lora` loads a small adapter on top of the base model; `--mmproj` specifies the multimodal projector used by compatible vision/multimodal models. Text-only models normally do not need a projector.

7. Multi-GPU placement: `--split-mode` controls how model data is distributed across GPUs (for example, by layer); `--tensor-split` uses ratios rather than percentages to assign model data; `--main-gpu` selects the primary device for operations whose placement depends on the split mode. The main GPU's role depends on the split mode.

8. Illustrative command: `llama-server -m model.gguf -ngl 999 -c 32768 -b 2048 -ub 512 -t 6 -tb 12 --host 127.0.0.1 --port 8080 --temp 0.8 --top-p 0.95 --min-p 0.05 --top-k 40 --seed 42`. Replace the model path and tune values for the hardware; do not commit real API keys.

## Considerations

Larger contexts and more parallel slots increase memory use and can divide compute between requests. KV-cache quantization saves memory but reduces precision. Thread scaling has limits and depends on memory bandwidth and GPU work. Memory-mapped loading is generally useful; `--no-mmap` is mainly for specific environments or troubleshooting. LoRA changes behavior without replacing the base model. Multimodal loading requires a compatible projector. Multi-GPU split ratios are not percentages, and the main GPU is not simply the GPU holding most of the model. A fixed seed improves repeatability but not bitwise reproducibility across every environment.

## Verification

Run `llama-server --help` for the current build. Start with a modest configuration, then monitor VRAM/RAM, latency, and throughput. Test a representative prompt and the OpenAI-compatible endpoint, adjust one variable at a time, and check logs for offload, quantization, or loading messages. Re-check the help output after upgrades.

## Limitations

Flag names, defaults, and available options change between llama.cpp versions; check `llama-server --help` for the current build.

## Related

- [[Wiki/index]]

## Sources

- [[Raw/28 llama.cpp Flags You Should Know 1]]
