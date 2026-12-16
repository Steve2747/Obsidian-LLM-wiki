---
type: llm-wiki-review
status: applied
decision: approve
revision: 2
operation: create
target: concepts/investment-thesis.md
sources:

---

# Proposed Wiki change

## What will change
Create one concept page defining an **investment thesis** — the user's own, dated view on a position (facts, not advice) — and the structure for recording one: a claim, why now, what must be true, what would falsify it, status, and confidence. This is the conceptual framework; it complements the per-position recording. Source: SCHEMA.md taxonomy + page-structure guidance (and the `business-analysis-framework` "Related concepts" pattern). **No existing page covers the thesis as a concept** — new coverage.

Note: this is deliberately *not* a buy/sell-advice page — per SCHEMA the wiki "never encodes buy/sell advice; record facts, the user's thesis, and decisions only."

## Proposed content (outline)
```markdown
---
title: Investment Thesis
created: 2026-12-06
updated: 2026-12-06
type: concept
tags: [framework, fundamental-analysis, investment-thesis]
summary: How to record an investment thesis — the user's dated, factual view on a position, with status and confidence; not advice.
---
```

Sections to draft:
- **What it is** — a thesis is the user's reasoned, dated position on a name; it records *why* the user believes something and *what would prove them wrong*, kept as facts/claims, not a recommendation.
- **Core elements** — (1) the claim/position, (2) date recorded, (3) status (e.g. forming / active / closed / reviewed), (4) confidence (high/med/low or a scale), (5) the reasons / what must be true, (6) the evidence supporting it (linking to the analysis pages: fundamentals, valuation, balance sheet, etc.), (7) falsifiers / what would change the mind, (8) the decision taken (if any).
- **Keeping it honest** — timestamp and revise; distinguish conviction from hope; log what was wrong and why; link to the `risk` page for the downside.
- **Status/confidence conventions** — suggested vocabulary and how they interact.
- **Related concepts** — link to `business-analysis-framework`, `balance-sheet-strength`, `working-capital-quality`, `earnings-quality`, `fcf-conversion`, and `risk`.

## Evidence and uncertainty
- Structure is derived from SCHEMA.md (entity-page "Investment thesis: the user's view, dated, status, confidence") and the "never encode buy/sell advice" rule.
- Uncertainty: exact status/confidence vocabularies are a suggestion, not a fixed standard — flag as suggested conventions to align with the user's preference.

## Applied
Approved and created 2026-12-06: see concepts/ for the resulting page.

## Human feedback
Approved — applied.