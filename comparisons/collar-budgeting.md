---
title: Collar Budgeting
created: 2026-11-27
updated: 2026-11-27
type: comparison
tags: [strategy, hedge, options, framework]
summary: How to time and size a collar, and what to watch
sources: []
---

# Collar Budgeting

## What a collar does
A collar pairs a **long put** (downside floor) with a **short call** (upside cap) on the same underlying, same expiry. Net cost is typically small or zero, so you can secure protection without funding a put.

## When it makes sense
- You own an asset (or want to) and need **overdue/tail protection** (e.g., before a large macro event or VIX spike).
- Your horizon is defined and you can accept a **capped upside** in exchange for a floor.
- The call premium covers (or nearly covers) the put premium — "funded-to-zero".

## Sizing the strike
- **Put strike** ≈ below the floor you need (often the 1–2% lower tail per month; ATM-to-OTM puts dominate).
- **Call strike** ≈ your cap on upside (often 10–30% OTM).
- **Width tradeoff**: wider collar = cheaper (spread more IV) but more risk; tighter = more costly, more protected.

## Roll and timing
- Roll before the near expiry to keep the hedge live; the roll itself can cost or gain depending on term structure.
- Use the VIX term structure (see [[vix-term-structure]]): **contango** = cheap protection, expect roll drag; **backwardation** = expensive protection, cheap to enter.
- **Indicative levels**: cash VIX, implied vol percentile, and expected vol for the window.

## P&L drivers
- **Theta**: the short call decays, offsetting the long put's decay — often near breakeven on time decay.
- **Vega**: net ≈ 0 if strikes are symmetric; net risks vol changes.
- **Delta**: floor at the put strike; +1 until the spot is capped by the call strike.

## Rules of thumb
- A collar converts a long stock into a **range-bound, hedged position**: only downside is the floor, upside is capped.
- Fund-to-zero collars need the short call premium to exceed the long put premium — check the bid/ask and commissions.
- Re-price the collar before each roll; don't assume the cost today stays same tomorrow.

## Sources
- CBOE research, broker option chains, VIX term-structure data
