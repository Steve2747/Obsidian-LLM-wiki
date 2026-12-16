---
title: Protective Put vs Covered Call
created: 2026-11-27
updated: 2026-11-27
type: comparison
tags: [strategy, hedge, options, greeks]
summary: Side-by-side: downside protection vs income/cap
sources: []
---

# Protective Put vs Covered Call

## What each does
| | Protective put | Covered call |
|---|---|---|
| Construction | Own stock + long put | Own stock + short call |
| Downside | Floor at put strike | Unlimited (beyond call cap) |
| Upside | Uncapped | Capped at call strike |
| Net cost | Pay put premium | Receive call premium |
| Net delta | −1 → 0 | 0 → +1 |
| Best for | Tail hedge / drawdown limit | Income / beta reduction |

## Cost
- Protective put: premium is a **cost** you pay (funded) unless you're hedging an existing book.
- Covered call: premium is **income**; you must own the stock or be short it (a cash-secured put is the income version on a cash position).

## Theta
- Protective put: pays theta (loses daily) — a hedge is a cost of insurance.
- Covered call: collects theta (gains daily) — time decay is your income.

## When to use
- **Protective put**: before a known volatility spike, earnings, or when you're risk-averse about a specific name.
- **Covered call**: when you expect flat-to-up, want income, and can tolerate a cap.

## Sources
- Options exchange education (CBOE, OCC)
- Broker option chain data
