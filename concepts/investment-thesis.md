---
title: Investment Thesis
created: 2026-12-06
updated: 2026-12-06
type: concept
tags: [framework, fundamental-analysis, investment-thesis]
summary: How to record an investment thesis — the user's dated, factual view on a position, with status and confidence; not advice.
---

# Investment Thesis

**Source:** `SCHEMA.md` (taxonomy: `investment-thesis` = "the user's thesis on a position (deals with facts, not advice)"; entity-page structure requires "the user's view, dated, status, confidence"). This is the conceptual framework; the actual record lives on the per-position (entity) page.

> **Not advice.** Per the SCHEMA the wiki "never encodes buy/sell advice — record facts, the user's thesis, and decisions only." A thesis documents what the user believes and why, and what would prove them wrong. It does not recommend a trade.

## What it is

An investment thesis is the user's reasoned, **dated** position on a name: why they believe something about it, what must be true for that belief to hold, and what would prove them wrong. It is a claim under evaluation, kept current — not a static opinion and not a recommendation.

## Core elements

A usable thesis records:

1. **The claim / position** — one or two sentences: what the user thinks is true about the business or the valuation, and what they expect to happen.
2. **Date recorded** — when the thesis was written/last revised (a thesis without a date can't be checked against outcomes).
3. **Status** — e.g. `forming` / `active` / `closed` / `reviewed`.
4. **Confidence** — a stated level (e.g. high / medium / low, or a scale) so conviction isn't conflated with hope.
5. **Reasons / what must be true** — the specific, checkable drivers the belief depends on (tie each to an analysis page below).
6. **Evidence** — the facts supporting it (fundamentals, valuation, balance sheet, industry), cited to sources.
7. **Falsifiers** — what would prove the thesis wrong; the explicit conditions that would force a rethink or exit.
8. **Decision taken** — whether/how the user acted (if anything), kept as a fact of what happened.

## Keeping it honest

- **Timestamp and revise.** A thesis is a living record; log what changed and why.
- **Separate conviction from hope** — confidence should reflect evidence, not recency or desire.
- **Record misses.** Note where the thesis was wrong and why; that's the highest-value part of the log.
- **Pair with the downside** — link the thesis to the [`risk`](risk.md) page so the falsifiers and exposure are explicit.
- **Facts, not forecasts-as-truth** — distinguish observable data from expectation.

## Status / confidence conventions (suggested)

- **Status:** `forming` (gathering) → `active` (held under review) → `reviewed` (recently re-checked) → `closed` (thesis retired, position changed/closed).
- **Confidence:** high / medium / low (or a numeric scale), stated relative to the evidence available.

These are *suggested* vocabularies, not a fixed standard — align to the user's preference.

## Related concepts

- [Business analysis framework](business-analysis-framework.md) — the analytical structure a thesis draws on
- [Balance sheet strength](balance-sheet-strength.md) — solvency/liquidity inputs
- [Working capital quality](working-capital-quality.md) — operating-fundamentals inputs
- [Earnings quality](earnings-quality.md) — accounting/revenue-quality inputs
- [Free cash flow conversion](fcf-conversion.md) — cash-generation inputs
- [Risk](risk.md) — the downside / falsifiers side of the same position