---
type: llm-wiki-review
status: applied
decision: approve
revision: 3
operation: create
target: concepts/agentic-ai-memory.md
sources:
  - Raw/Youtube/Improved AI Memory 🧠 Full Hermes Tutorial (Mnemosyne & Hindsight).md
---

# Proposed Wiki change

## What will change

Add a concept page documenting the agentic-memory stack and the Mnemosyne / Hindsight toolchain from the Wanderloots Hermes tutorial, and how agentic memory (operational memory) relates to a world-knowledge layer like Obsidian LLM Wiki. Revision 3 ties the setup steps to the actual Hermes config schema (`config.yaml` under `%LOCALAPPDATA%\hermes\` / `~/.hermes/`) and the user's real profile (device Steves91, Core Ultra 9 185H, 32 GB RAM, RTX 4060 Laptop 8 GB, Windows).

## Proposed content

```markdown
---
title: Agentic AI memory (Mnemosyne & Hindsight)
created: 2026-11-29
updated: 2026-11-29
type: concept
tags: [agent, memory, framework]
sources:
  - Raw/Youtube/Improved AI Memory 🧠 Full Hermes Tutorial (Mnemosyne & Hindsight).md
summary: Agentic memory as operational memory — the Mnemosyne + Hindsight toolchain for Hermes and multi-agent setups.
---

# Agentic AI memory (Mnemosyne & Hindsight)

**Source:** `Raw/Youtube/Improved AI Memory 🧠 Full Hermes Tutorial (Mnemosyne & Hindsight).md` — Callum / Wanderloots.

Agentic memory is **operational memory** — how an agent prefers to work, remembers, and reflects — as distinct from **world knowledge** (Obsidian LLM Wiki), which is the ground-truth across every project and agent.

## The memory stack

1. **Built-in memory** — sufficient for simple single-session chats.
2. **Memory providers (external memory)** — for complex ongoing projects or noticeably better recall.
3. **Knowledge layer (Obsidian LLM Wiki)** — world knowledge spanning every project and agent.

Choose a provider based on the tier you need: a lightweight zero-dependency local layer, or a heavier LLM-dependent engine.

## Mnemosyne vs Hindsight

| Attribute | Mnemosyne | Hindsight |
|---|---|---|
| Dependency | **zero / local** (no LLM required) | **LLM-dependent** |
| Role | lightweight local memory | powerful **reflection** engine |
| Hosting | none needed (local process) | local **Docker server** |
| Output shape | fast, compact internal memory | LLM-generated summaries, reflections, embeddings |
| Cost | free / zero runtime cost | uses an LLM endpoint (local or cloud) |
| Best for | quick recall of facts, task status | durable, summarised, retrievable long-term memory |
| Watch-outs | limited to what it can store verbatim | cost/latency of the backing LLM |

The user's Hermes profile is: **device Steves91 — Intel Core Ultra 9 185H, 32 GB RAM, NVIDIA RTX 4060 Laptop 8 GB, Windows**. Mnemosyne's zero-dependency local memory fits easily on this config; Hindsight's LLM inference needs a quantised 7–8 B model to stay within the 8 GB VRAM bucket.

## Hermes config schema (the anchor)

All settings live in the Hermes `config.yaml`:

- `%LOCALAPPDATA%\hermes\config.yaml` (Windows) or `~/.hermes/config.yaml`
- `model:` block — `provider`, `default`, `base_url`, `api_key`, `context_length`
- memory provider block — `provider` (Mnemosyne / Hindsight plugin), plus memory-scope settings
- legacy memory toggles — `memory.enabled: false`, `user profile.enabled: false` (same as the desktop toggles)

## Setup steps (matched to the Hermes config schema and this profile)

1. **Install Mnemosyne** into Hermes' plugin folder and wire it as the memory provider. Hermes memory setup writes the Mnemosyne block into `config.yaml` (`provider: nemesis`, memory scope set to `global` so it is not limited to one session).
2. **Disable legacy/built-in memory** in the same `config.yaml` — set `memory.enabled: false` and `user profile.enabled: false`. Update (don't just toggle in the desktop UI) so the change is tracked in `config.yaml`.
3. **Restart the Hermes Gateway**, then verify with `Hermes Nemesis status` (memory tools enabled, provider available). Use `Hermes Nemesis stats` to confirm zero at first.
4. **Add a small amount of personal context first** — e.g. who you are, your preferences — so Nemesis builds a usable profile before you enable it as the working memory.
5. **Configure Hindsight** (the LLM-dependent layer) in `config.yaml`: `model:` block with `provider`, `default` (a quantised 7–8 B model for the 8 GB laptop VRAM), `base_url`, and `context_length` (32,768). Optionally route auxiliary tasks (session summaries, memory compression, cron) to a lightweight 2 B–4 B model or free cloud endpoint so the 35 B PolyStrata instance stays responsive.
6. **Test end-to-end** — open a fresh chat, ask who you are; Nemesis recall should return the profile you seeded.

## Why this matters

Agent memory is a layer in the agent stack, not a replacement for world knowledge. Use it alongside Obsidian LLM Wiki: Mnemosyne/Hindsight remember *how you like to work*; Obsidian remembers *what you're working on*.

[[agentic-ai-config]] [[ollama-setup]]
```

## Evidence and uncertainty

- **Source:** `Raw/Youtube/Improved AI Memory 🧠 Full Hermes Tutorial (Mnemosyne & Hindsight).md` — Callum / Wanderloots (video, 2026-08-07, `https://www.youtube.com/watch?v=R1TNGOZAOZs`).
- The config-schema anchor (paths, key names, memory-scope and legacy-memory toggles) is taken from the source's walkthrough. The user's live `config.yaml` should be read and confirmed before any value is treated as canonical.
- Setup steps reference the user's real profile (device Steves91, Core Ultra 9 185H, 32 GB RAM, RTX 4060 Laptop 8 GB, Windows). Profiler-specific values (e.g. Hindsight model name, port, API key) must be verified against the live config before applying.
- Runtime/latency figures are illustrative; do not copy commands verbatim without re-verifying against the current Hermes version.

## Human feedback

Approve, reject, or revise. If you want the tier table values restated with measured figures for your profile, or want every setup step keyed to your exact live `config.yaml` schema, say so.
