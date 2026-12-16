---
type: llm-wiki-review
status: applied
decision: approve
revision: 2
operation: create
target: concepts/human-in-the-loop-wiki.md
sources:
  - Raw/Youtube/What Is An Agentic Librarian 🧠 Full Hermes & Obsidian Workflow (HITL).md
---

# Proposed Wiki change

## What will change

Add a pure-reference concept page documenting the trust layer / human-in-the-loop review model for an LLM wiki: the "bronze → silver → gold" (raw → review → wiki) pipeline, the three operating paths, and the review-gate rule. This page is a factual reference describing the operating model; it introduces no contested claim and takes no side in any source contradiction.

## Proposed content

```markdown
---
title: Human-in-the-loop review for an LLM wiki
created: 2026-11-28
updated: 2026-11-28
type: concept
tags: [agent, framework]
sources:
  - Raw/Youtube/What Is An Agentic Librarian 🧠 Full Hermes & Obsidian Workflow (HITL).md
summary: The bronze→silver→gold review gate that stops a hallucinated note from chaining into a wiki.
---

# Human-in-the-loop review for an LLM wiki

**Source:** `Raw/Youtube/What Is An Agentic Librarian 🧠 Full Hermes & Obsidian Workflow (HITL).md` — the agentic-librarian workflow (built on the llm-wiki pattern, 2026-11-19 capture).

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
```

## Evidence and uncertainty

- **Sourced from:** `Raw/Youtube/What Is An Agentic Librarian 🧠 Full Hermes & Obsidian Workflow (HITL).md` — a YouTube transcript clip (2026-11-19 capture). This page is a pure reference entry describing the trust-layer operating model; it introduces no contested claim.
- **Note:** If a source contains a contradiction, that contradiction is handled in a separate comparison page, not in this reference entry. This page intentionally carries no `contested` frontmatter and introduces no contested claim.

## Human feedback

This is a pure-reference page with no contested claim, per your instruction. Please confirm the reference framing is acceptable and that no section should be removed or reworded to keep it strictly non-contested.
