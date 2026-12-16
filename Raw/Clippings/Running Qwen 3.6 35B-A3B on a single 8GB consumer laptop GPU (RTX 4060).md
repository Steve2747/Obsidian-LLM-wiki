---
title: "Running Qwen 3.6 35B-A3B on a single 8GB consumer laptop GPU (RTX 4060)"
source: "https://huggingface.co/Qwen/Qwen3.6-35B-A3B/discussions/58"
author:
published: 2026-05-18
created: 2026-12-04
description: "Hi Qwen team,"
tags:
  - "clippings"
---
### Run this model with HF Jobs

Run `Qwen/Qwen3.6-35B-A3B` on Hugging Face's managed compute, monitor its progress, and retrieve the results when it's done.

Paste one of these prompts into your coding agent:

#### Fine-tune on my dataset

```
Use HF Jobs and TRL to fine-tune https://huggingface.co/Qwen/Qwen3.6-35B-A3B. Ask me which dataset to train on, then push the fine-tuned model to a new model repo. Run `hf jobs --help` first to learn the CLI.
```

#### Run batch inference

```
Use HF Jobs to run batch inference with https://huggingface.co/Qwen/Qwen3.6-35B-A3B on the inputs in a mounted HF Bucket. Ask me which Bucket to use, then write the outputs back to it and keep each input ID. Run `hf jobs --help` first to learn the CLI.
```

#### Evaluate on a benchmark

```
Use HF Jobs to evaluate https://huggingface.co/Qwen/Qwen3.6-35B-A3B. Ask me which benchmark to run, then save the scores and the per-example results to a new dataset repo. Run `hf jobs --help` first to learn the CLI.
```

#### Quantize for lower memory use

```
Use HF Jobs to create a 4-bit version of https://huggingface.co/Qwen/Qwen3.6-35B-A3B. Push it to a new model repo, then reload it from there and report its memory footprint. Run `hf jobs --help` first to learn the CLI.
```

#58

by [myeongjun77](https://huggingface.co/myeongjun77) - opened