---
title: AI Agent Config
created: 2026-11-27
updated: 2026-12-04
type: concept
tags: [agent]
summary: Configuring an AI agent to work with a local LLM + the Obsidian wiki
sources: []
---

# AI Agent Config

A reference for configuring an AI agent to act on your local LLM and your Obsidian wiki.

## Architecture
```
User (you)  →  Obsidian vault (this wiki)  ↔  Agent process  ↔  Local LLM (Ollama/localhost:11434)
```

## The agent's workspace
- **Vault**: `/workspace/Obsidian-LLM-wiki` (on Windows, the same folder in Obsidian)
- **LLM endpoint**: `http://localhost:11434` (or WSL2 IP from Docker container)
- **Tools available**: wiki editing, file reads, web search/extract (for sources), shell commands

## What the agent should do
1. **Read** relevant pages before synthesizing
2. **Write** new pages and update `index.md` + `log.md` per wiki conventions
3. **Cite** sources with provenance markers (`^[raw/articles/...]` when 3+ sources)
4. **Query** the wiki before answering so answers sit on accumulated knowledge

## Configuration pitfalls
- **Don't do bulk updates** (10+ pages) without checking scope first
- **Always bump `updated`** dates on edits
- **Tags must come from the taxonomy** in SCHEMA.md
- **Raw sources are immutable** — corrections go in wiki pages, not raw/

## Agent types that suit this setup
- **Code-first agent** (Claude Code / OpenCode / Command) — good when you want the agent to edit the wiki directly
- **Browser-tunnel / HITL agent** — when actions need your confirmation
- **Query-only agent** — reads the wiki and synthesizes; always safer

## Use cases & specialized models
- **Private knowledge / second brain** — run a local model against your vault (e.g. Obsidian or this wiki) so notes never leave the machine. See [[ollama-setup]] for the endpoint and [[local-llm-config]] for agent-ready context variants.
- **Coding** — a local coding model (e.g. Qwen 3.6) can stand in for paid Claude Code/Codex for many tasks.
- **Specialized roles** — run separate small models for embedding (retrieval), vision, or tool routing alongside your main model.

## Sources
- Ollama docs (agents)
- Agent tool documentation (your chosen agent framework)
