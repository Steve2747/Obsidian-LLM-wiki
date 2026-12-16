---
title: Agent Skills — Socratic Tutoring (janestreet/agent_skills)
created: 2026-12-04
updated: 2026-12-04
type: concept
tags: [agent, skills, education, socratic]
sources:
  - Raw/Youtube/agent_skills GitHub Explained How Plain-Text Rules Shape Socratic AI Tutoring.md
summary: A portable plain-text SKILL.md that runs a Socratic tutoring protocol — intent guard, 0–5 skill map, one-question turns, spaced review, Save State.
---

# Agent Skills — Socratic Tutoring (janestreet/agent_skills)

**Source:** `Raw/Youtube/agent_skills GitHub Explained How Plain-Text Rules Shape Socratic AI Tutoring.md` — Alex Hitt, 2026-11-28.

Jane Street's `janestreet/agent_skills` packages a **Socratic tutoring protocol as a plain-text Agent Skill** (a single `SKILL.md`). Instead of installing software or training a model, you load the markdown into an agent's context and it applies a strict behavioral filter — turning a general chat into a structured learning flow.

## The problem: the illusion of mastery

A standard chatbot answers immediately, dumping a long, well-formatted explanation. That *feels* productive and is what cognitive psychologists call the **illusion of mastery** — smooth, frictionless reading creates familiarity with the words but fails to build durable memory. Explanation ≠ learning.

## What an Agent Skill is

- A portable directory of **plain-text instructions**, loaded into the agent's context (a single `SKILL.md`).
- No executable install, no custom-trained model — just readable rules the agent follows.
- One file can encode an entire behavioral protocol (here: a tutor).

## The protocol, step by step

1. **Intent check / intent guard** — confirm the learner actually wants to learn this, and calibrate. Guards against a generic answer to a vague ask.
2. **Diagnostic questions** — probe current knowledge to place the learner.
3. **0–5 skill map** — a diagnostic baseline that locates the learner on a five-level skill scale.
4. **One-question teaching turns** — teach through a single question at a time, supporting **retrieval** and **active recall** rather than passive exposition.
5. **Spaced review** — revisit earlier material across sessions (distributed practice).
6. **Final mixed assessment** — a combined check to confirm retention and mastery.

## Why it works (the cognitive science)

- **Active learning** — the learner produces, rather than passively receives.
- **Retrieval practice** — recalling strengthens memory more than re-reading.
- **Distributed review / spaced repetition** — spacing reviews over time beats massed review.

These are the named ideas in the narration; the skill packages them as an operational procedure.

## Two deployment paths

1. **As a folder in a compatible coding agent** — drop the skill folder where the agent loads skills from.
2. **Paste the markdown into a chatbot** — copy the `SKILL.md` content into a chat to apply the protocol without any setup.

Both use the same portable text; only the delivery mechanism differs.

## Session continuity — Save State

Because it is text-based, continuity is **manual**: a **Save State** step captures where the learner is so a later session can resume rather than restart. This is the trade-off of having no built-in persistence.

## Trade-offs and limits

- **Single included skill** — the repo ships one skill (the tutor), not a general library.
- **Manual session continuity** — relies on the Save State habit.
- **Host-model dependence** — quality depends on the model reading and following the protocol.
- **Worked examples** — some beginners benefit more from worked examples than pure questioning; the protocol leans Socratic.
- **Text-based layer** — it shapes *behavior*, not the model's knowledge; it can't inject facts the model doesn't have.

## Source

Inspect the official repository (`janestreet/agent_skills`) for the source structure and the actual `SKILL.md`; the video is an overview, not the canonical spec.

[[agentic-ai-memory]] [[ai-agent-config]]