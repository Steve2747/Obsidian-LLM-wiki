---
type: llm-wiki-review
status: applied
decision: approve
revision: 2
operation: create
target: concepts/agent-skills-socratic-tutoring.md
sources:
  - Raw/Youtube/agent_skills GitHub Explained How Plain-Text Rules Shape Socratic AI Tutoring.md
---

# Proposed Wiki change

## What will change
Create one concept page on Jane Street's `janestreet/agent_skills`: a Socratic tutoring protocol packaged as a plain-text Agent Skill (SKILL.md) that turns a general chat into a structured learning flow — intent check, diagnostic questions, a 0–5 skill map, one-question teaching turns, spaced review, and a final mixed assessment. Also covers the named cognitive-science ideas (active learning, retrieval practice, distributed review), the two usage paths (folder in a compatible coding agent, or paste the markdown into a chatbot), and session continuity via Save State. Source: Alex Hitt (2026-11-28). **No existing page covers agent skills / Socratic tutoring** — new coverage.

## Proposed content (outline)
```markdown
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
```

Sections: the "illusion of mastery" problem; what Agent Skills are (portable plain text, one SKILL.md in context); the protocol step by step; the two deployment paths; cognitive-science basis (active learning, retrieval practice, spaced review); Save State continuity; trade-offs (single included skill, manual continuity, host-model dependence, worked examples for some beginners, text-based layer limits). Point to the repo for source structure.

## Evidence and uncertainty
- The full protocol, timestamps, and the two deployment paths are in the transcript (0:00–5:44) and the summary block.
- Uncertainty: the repo's current file layout/SKILL.md naming and whether `agent_skills` is still maintained — defer to the live repo; treat the video's description as the source of record here. Repo may have evolved since recording.

## Applied
Approved and created 2026-12-04: `concepts/agent-skills-socratic-tutoring.md`.

## Human feedback
Approved — applied.