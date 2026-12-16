---
title: Implied vs Realized Volatility
created: 2026-11-27
updated: 2026-11-27
type: concept
tags: [vix, volatility, framework]
summary: Implied and realized volatility: definition, gap meaning, behavior
sources: []
---

# Implied vs Realized Volatility

## Implied volatility (IV)
IV is the **market's forward-looking** expectation of future price movement, priced into option premiums. It is **not** historical; it is what the option-implied probabilistic path suggests.

- **Reading**: higher IV → options cost more; lower IV → cheaper options
- **When IV is high**: market pricing fear or uncertainty (or rich demand for protection)
- **VIX is a proxy for SPX implied vol**

## Realized volatility (RV)
RV is the **backward-looking** actual price movement (standard deviation of returns over a lookback period).

- **Reading**: high RV reflects what already happened
- **RV falls** as markets digest and trend resumes ("vol tail")
- **RV rising** → new uncertainty is entering the system

## The IV–RV gap
| Situation | Meaning | Action perspective |
|---|---|---|
| IV > RV | Market pricing more fear than is in the tape | Options expensive; potential fade or hedge-sell |
| IV ≈ RV | Fairly priced fear | Neutral; reflect market consensus |
| IV < RV | Low pricing, elevated actual movement | Unexpected move = "buy vol" or add hedges |

## Behavior over a cycle
- **Risk-off**: IV spikes > RV → panic priced, cheapening protection
- **Risk-on / quiet**: IV mean-reverts below RV → premium hangover, new-monikers come at "reasonable" IV
- **Post-crash**: IV spikes, RV falls, spread compresses → "vol tail" sell

## Caveats
- IV is **skewed** (indices require put skew); a single VIX number doesn't show the full picture
- Intra-day gusts and gaps can make daily RV misleading
- Southern oscillation around mean-reversion is the norm; "cheap" and "expensive" are context-dependent

## Source
- Option quotes (bid/ask vols/vol surface), VIX historical data
