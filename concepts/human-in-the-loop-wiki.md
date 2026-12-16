---
title: Human-in-the-loop review for an LLM wiki
created: 2026-11-28
updated: 2026-12-06
type: concept
tags: [agent, framework]
sources:
  - Raw/Youtube/What Is An Agentic Librarian 🧠 Full Hermes & Obsidian Workflow (HITL).md
summary: The bronze→silver→gold review gate that stops a hallucinated note from chaining into a wiki.
---

# Human-in-the-loop review for an LLM wiki

**Source:** `Raw/Youtube/What Is An Agentic Librarian 🧠 Full Hermes & Obsidian Workflow (HITL).md` — the agentic-librarian workflow (built on the llm-wiki pattern, 2026-12-06 capture; folded from Raw/Clippings re-capture).

## The review model

- **Bronze (raw):** immutable source material — articles, clips, transcripts. Read, never modified.
- **Silver (review):** the human-in-the-loop gate. Proposals are staged here before they can become "gold".
- **Gold (wiki):** the compiled, approved, interlinked knowledge base.

## Three operating paths

| Path | Trust level | Rule |
|---|---|---|
| Built-in LLM wiki skill | Intelligence only | Raw → gold directly; no standing approval step. |
| LLM wiki review companion | Trust via approval gate | One review proposal per source is staged for a human decision before the built-in workflow applies it. |
| Agentic librarian | Trust + deterministic verification | Tools verify hashes, format, and replay safety in addition to the human approval gate. |

## The review gate

For each raw source, the reviewer creates one proposal and stops for a human decision. Choices:

- **Keep both** — approve this proposal.
- **Not a contradiction** — revise to preserve compatible or context-dependent claims without `contested`, then stop for approval again.
- **Decide later** — defer without changing compiled content.

When a **contradiction** appears, the competing claims are shown up front and preserved as contested rather than silently resolved.

## Why this matters

- Detects hallucinations and poison before they harden into wiki fact.
- Keeps the compiled artifact traceable to the exact sources behind it.
- Lets the human curate the vault rather than only the agent summarize it.

[[ollama-setup]] [[local-llm-config]] [[ai-agent-config]] [[computer-hardware-reference]] [[llm-wiki]]
