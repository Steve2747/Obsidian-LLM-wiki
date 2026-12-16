---
type: llm-wiki-review
status: applied
decision: approve
revision: 2
operation: create
target: concepts/rsi.md
sources:
  - Raw/Youtube/Top 3 Technical Analysis Indicators - Technical Analysis - Options Trading for Beginners.md
---

# Proposed Wiki change

## What will change

Add one concept page documenting RSI (Relative Strength Index) from the Option Alpha tutorial: what it measures, the 0–100 scale, the 14-period lookback, and the >70 overbought / <30 oversold signals. This is the indicator-level page; the trading-signal framework lives separately in `[[rsi-signals]]`.

## Proposed content

```markdown
---
title: RSI (Relative Strength Index)
created: 2026-11-29
updated: 2026-11-29
type: concept
tags: [technical-analysis, indicator, momentum]
sources:
  - Raw/Youtube/Top 3 Technical Analysis Indicators - Technical Analysis - Options Trading for Beginners.md
summary: RSI — relative strength index momentum oscillator (0–100) and overbought/oversold signals.
---

# RSI (Relative Strength Index)

**Source:** `Raw/Youtube/Top 3 Technical Analysis Indicators - Technical Analysis - Options Trading for Beginners.md` — Option Alpha (Kirk), 2015.

RSI is a momentum oscillator on a 0–100 scale, typically with a 14-period lookback.

## How to read it

- **>70 = overbought**; **<30 = oversold**.
- Captures the rate and magnitude of price moves.

For the RSI-specific signal framework, see `[[rsi-signals]]`.

[[vix-term-structure]] [[iv-vs-real-vol]]
```

## Evidence and uncertainty

- **Source:** `Raw/Youtube/Top 3 Technical Analysis Indicators - Technical Analysis - Options Trading for Beginners.md` — Option Alpha (Kirk), 2015.
- RSI is described at a high level; thresholds (>70 overbought, <30 oversold) are standard and retained as-is.
- Not to be confused with `[[rsi-signals]]`, which documents the trading-signal framework from a separate source.

## Human feedback

Approve, reject, or revise. Confirm the page is split out as its own concept (`concepts/rsi.md`) rather than merged with `[[rsi-signals]]`.
