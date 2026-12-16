---
type: llm-wiki-review
status: applied
decision: approve
revision: 1
operation: create
target: concepts/rsi-signals.md
sources:
  - Raw/Assets/RSI Signals eBook.md
---

# Proposed Wiki change

## What will change

Add one concept page capturing the RSI Signals framework from the Option Alpha eBook (297 pages): when to sell and when to buy using RSI across trend regimes (No Trend, Uptrend, Downtrend) for Stocks and ETFs, backed by the book's 297-page backtest research (July 2002–July 2022, 316 securities, 714 trigger/lookback/return-day variations).

## Proposed content

```markdown
---
title: RSI Signals
created: 2026-11-29
updated: 2026-11-29
type: concept
tags: [framework, technical-analysis, momentum]
sources:
  - Raw/Assets/RSI Signals eBook.md
summary: RSI overbought/oversold entry signals, split by trend regime, for Stocks and ETFs.
---

# RSI Signals

Source: `Raw/Assets/RSI Signals eBook.md` (Option Alpha, © 2022, 297 pages).

A set of rules for trading the **Relative Strength Index (RSI)** across trend regimes. RSI is a momentum oscillator (0–100, typically 14-period lookback); readings over 70 are "overbought" and below 30 "oversold," signalling a potential reversion. Signals are computed separately for **Stocks** and **ETFs**, each split into trend regimes: **No Trend**, **Uptrend**, and **Downtrend**.

## RSI Sell Signals

Rules that fire when RSI leaves an overbought/weak regime — i.e. where you exit or avoid a long, or short a reversing setup.

| Regime | Rule (high level) |
|---|---|
| No Trend | Sell when RSI overextends and fails to hold; speculative exit on fade |
| Uptrend | Sell into strength as RSI rolls over the trigger; trailing profit take |
| Downtrend | Sell weakness vs the trend; exit short reversals that fail to reclaim |

## RSI Buy Signals

Rules that fire when RSI leaves an oversold/weak regime — i.e. where you enter or add to a long.

| Regime | Rule (high level) |
|---|---|
| No Trend | Buy on RSI compression/bounce; opportunistic re-entry |
| Uptrend | Buy dips to the trigger as a confirming long entry |
| Downtrend | Buy a short-term oversold bounce against the downtrend |

## Research context

- Backtested **316 tickers** from **July 2002 through July 2022** (714 variations of RSI signal per ticker, varying trigger level, lookback period, and return days).
- Five summary metrics reported per variation: observations, return percentage, win rate, max gain, and max pain.
- All figures are data-driven research to "empower traders with objective, analytical tools" — not advice.

## Caveats

- These are practice signals for a personal wiki digest; never trade the published numbers as-is. Reconcile with live chains before trading any published signal.
- The source is a single 2022 publication; treat regime labels and trigger values as its framework, not a universal law.

[[vix-term-structure]] [[iv-vs-real-vol]]
```

## Evidence and uncertainty

- **Single source:** One 297-page, © 2022 Option Alpha publication. All framework claims trace to it.
- **No contradiction:** No existing wiki concept covers RSI or momentum / technical-indicator frameworks, so there is no competing claim to resolve.
- **Quantitative risk:** The book's backtest numbers (win rates, max gain/loss) are summary statistics across 316 tickers and are not point estimates for any single ticker; do not import them into the wiki as verified trade figures without the raw signal tables.

## Human feedback

Confirm the proposed concept-page scope: keep it to the framework-level summary (no per-ticker backtest tables), and tag it `technical-analysis`, `momentum`, `framework`. If you want any specific subset (e.g., only the Stocks column, or only RSI Sell Signals) expanded or omitted, say so before approval.
