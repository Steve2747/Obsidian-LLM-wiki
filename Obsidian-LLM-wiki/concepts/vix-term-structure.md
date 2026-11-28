---
title: VIX Term Structure
created: 2026-11-27
updated: 2026-11-27
type: concept
tags: [vix, volatility, framework]
summary: How to read the term structure of VIX futures and what it means
sources: []
---

# VIX Term Structure

The VIX term structure plots the **implied volatility** (VIX futures price) across contract expiries, analogous to interest-rate term structure. It is a forward-looking indicator of how the market expects future 30-day volatility to behave.

## Contango
- **Shape**: front-month VIX futures > later-month futures (returns down the curve)
- **Condition**: expected calm or mean-reverting vol
- **Implication**: market is not pricing a vol spike soon; rolling curves "costs" you roll yield
- **Common in**: steady markets, strong risk-on

## Backwardation
- **Shape**: front-month VIX > later-month (inverted)
- **Condition**: market pricing a near-term vol spike or fear
- **Implication**: near-term uncertainty elevated; a vol crash is arguably "priced in"
- **Common in**: selloffs, crisis, earnings or macro-spike windows

## Trading and hedging read
- **Contango + cash VIX falling** → complacency building (default risk rises silently)
- **Backwardsation + rising cash VIX** → fear overtly visible in the curve
- **Roll yield**: in contango, market-makers sell front-month, buy later-month → sell-risk; the "roll yield" drags on long VIX futures holders.

## Caveats
- VIX futures are a **listed derivative** on realized vol + skew; they can deviate from the cash VIX
- Single-period data is noisy; track the trend, not the level on one day
- Backwardation can also reflect **structural** supply/demand for near-term hedges, not just "fear"

## Sources
- CBOE VIX reference and term-structure reports
- Option market-implied vol surfaces
