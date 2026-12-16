---
type: llm-wiki-review
status: applied
decision: approve
revision: 2
operation: create
target: concepts/macd.md
sources:
  - Raw/Youtube/Top 3 Technical Analysis Indicators - Technical Analysis - Options Trading for Beginners.md
---

# Proposed Wiki change

## What will change

Add one concept page documenting MACD (Moving Average Convergence Divergence) from the Option Alpha tutorial: what it measures (convergence/divergence of fast vs slow moving averages), the settings used (fast raised to 15, slow to 30), and how a crossover gives a directional signal.

## Proposed content

```markdown
---
title: MACD (Moving Average Convergence Divergence)
created: 2026-11-29
updated: 2026-11-29
type: concept
tags: [technical-analysis, indicator, momentum]
sources:
  - Raw/Youtube/Top 3 Technical Analysis Indicators - Technical Analysis - Options Trading for Beginners.md
summary: MACD — moving-average convergence/divergence as a momentum and crossover signal.
---

# MACD (Moving Average Convergence Divergence)

**Source:** `Raw/Youtube/Top 3 Technical Analysis Indicators - Technical Analysis - Options Trading for Beginners.md` — Option Alpha (Kirk), 2015.

MACD plots two moving averages — a **fast** and a **slow** — and shows their **convergence and divergence**: is short-term momentum coming into the security, or expanding out of it?

## Settings

- Fast moving average: default 12, raised to **15**.
- Slow moving average: default 26, raised to **30**.
- A **crossover** of the two lines gives a directional signal; differing lengths tune sensitivity.

[[rsi-signals]] [[vix-term-structure]] [[iv-vs-real-vol]]
```

## Evidence and uncertainty

- **Source:** `Raw/Youtube/Top 3 Technical Analysis Indicators - Technical Analysis - Options Trading for Beginners.md` — Option Alpha (Kirk), 2015.
- Config values (fast 12→15, slow 26→30) are the tutorial's defaults; the page records them as that setup, not universal defaults.
- MACD is described at a high level; no further numeric thresholds restated.

## Human feedback

Approve, reject, or revise. Confirm the page is split out as its own concept (`concepts/macd.md`) rather than merged into a combined technical-analysis page.
