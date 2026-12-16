---
title: VIX portfolio hedging strategy
created: 2026-11-29
updated: 2026-11-29
type: concept
tags: [vix, hedge, options, strategy]
sources:
  - Raw/Articles/Portfolio Hedging Strategy with VIX Options Case Study.md
summary: Two-component VIX hedge: costless short call ladder + long doomsday call, with case-study setup and risk math.
---

# VIX portfolio hedging strategy

**Source:** `Raw/Articles/Portfolio Hedging Strategy with VIX Options Case Study.md` — Option Alpha (Kirk Du Plessis & Ryan Hysmith), "Portfolio Hedging Strategy with VIX Options [Case Study]".

A two-component VIX hedge designed to protect a portfolio from both short-term volatility spikes and extreme tail-risk (Black Swan) events.

## The setup

1. **Short call ladder (costless):** sell an at-the-money (ATM) VIX call (e.g., ~$18 strike) and use the credit to buy two out-of-the-money (OTM) VIX calls with the same expiration (e.g., ~$28 and ~$30). Target expiration **120 days**.
2. **Doomsday hedge:** go long **0.10-delta VIX calls** at ~120 DTE.

The position enters for a small credit or break-even (costless, defined risk). Maximum ladder risk = spread width (short vs. closest long strike) minus any credit collected.

## How it works

- **VIX falls or ranges:** the short ladder expires out of the money and is worth ~$0; the portfolio keeps the credit or breaks even — a costless hedge that worked.
- **VIX rises:** the long calls gain faster than the short call loses value, monetizing the spike.
- **The "valley of death":** the worst case — VIX rises only modestly and settles near the long strikes. Volatility is higher but not enough, and not early enough, to profit on either leg.

## Management

Remove the hedge in parts as it was added in two components — trim the ladder and/or let the doomsday leg roll as vol regimes evolve.

## Risk math

- **Ladder risk:** spread width between the short call and the closest long call (e.g., $18→$28 = $10 = $1,000 per spread), minus credit collected. Use the inside leg ($28) for risk so the hedge kicks in sooner as vol spikes.
- **Doomsday risk:** cost of the long 0.10-delta call (e.g., 4 contracts × $0.40 = $1.60/contract = $160).

## Case study

The strategy is demonstrated across an actual pandemic-crash volatility regime, showing how both components perform in a real high-vol event and how the hedge is reduced in stages.

## Open questions

- Regime-dependent: this case study covers the 2020 pandemic crash. Equilibrium/performance figures should not be imported without reconciling against live vol chains.
- The 120-day ladder and 0.10-delta doomsday parameters are the standard setup; tune them to the current vol regime if appropriate.

[[vix-term-structure]] [[vix-hedge-strategy]] [[protective-put-vs-covered-call]]
