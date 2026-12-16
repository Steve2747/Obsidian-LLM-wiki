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

# Hermes Agent — Local Models

**Source:** `Raw/Youtube/Hermes Agent Local Models.md` — ActionableOps, 2026-11-01.

Hermes' **Local Models** is built into the desktop app and **on by default** (Mac, Windows, Linux): Hermes installs and manages llama.cpp, picks the build that fits your hardware, and handles memory — no account, no API key, nothing to tune, and nothing leaves your machine.

## Four-step setup (desktop)

1. **Settings → Providers → Local Models**
2. **Install runtime** — Hermes fetches the official build for your hardware and verifies it
3. **Pick a model → Download**
4. **Use** — the model becomes your default

New chats run locally; going back to a cloud provider is one click in the model picker.

## Terminal equivalent

- Run `hermes model` and choose **Local models** — same catalog, priced for your machine, with a star on the recommendation.
- Downloads show live progress; **Ctrl+C pauses**, and picking the model again resumes.

## The catalog and fit checks

Every model is checked against your machine **before** download:

- **Green** — fits your GPU
- **Amber** — spills into system memory (runs slower)
- **Red** — too big

Hermes picks the **highest-quality build that runs fully on your GPU**, never below **4-bit**, and recommends the best model that fits while hitting a predicted **≥20 tokens/sec**.

## Using your own llama-server

To probe an extra port for your own llama-server, set it in `config.yaml`:

```yaml
local_runtime:
  backend: auto
  detect_ports: [8081]   # default probe is :8080
```

## Related how-tos (further reading, not sources)

- Run Hermes locally with **Ollama** (manual setup)
- Run local LLMs on **Mac** (manual setup)

## Note

This complements — it does not replace — the manual setup pages. See [[ollama-setup]] and [[local-llm-config]] for Ollama/quantisation detail, and [[polystrata-local-inference]] for the PolyStrata tiered approach. UI labels and catalog model names change frequently; re-verify specifics against current Hermes docs.