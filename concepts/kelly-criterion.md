---
title: Kelly criterion (optimal bet sizing)
created: 2026-12-03
updated: 2026-12-03
type: concept
tags: [framework, risk]
sources:
  - Raw/Youtube/The Mathematics of Optimal Bet Sizing.md
summary: Kelly criterion — sizing a fixed bankroll fraction to maximize long-run growth, and why over-betting erodes it.
---

# Kelly criterion (optimal bet sizing)

**Source:** `Raw/Youtube/The Mathematics of Optimal Bet Sizing.md` — The Synthetic Mind, 2026-11-02.

The Kelly criterion sizes a bet as a **fixed fraction of current bankroll** that maximizes long-run growth (geometric compounding) rather than the expected return of a single bet.

## The core idea

- Wealth multiplies bet-to-bet, so growth depends on the product of outcomes, not their sum. Maximizing the arithmetic average can be ruinous.
- For an even-money bet with win probability p and loss probability q = 1 − p, the Kelly fraction is **f\* = p − q = 2p − 1**.
- General case with net odds b: **f\* = (bp − q) / b**; for even money (b = 1) this reduces to p − q.

## The 2016 coin experiment

- 61 people, $25 each, a coin said to land heads 60% of the time, even-money bets, 30 minutes, $250 cap.
- Every participant had the edge, yet **28% walked away with nothing** — what differed was stake size.
- **Kelly (20%):** a win multiplies bankroll ×1.2, a loss ×0.8. Over ~100 flips (≈60 W / 40 L): 1.2^60 × 0.8^40 ≈ 7.5×, i.e. $25 → ~$187.
- **40% bet:** ×1.4 / ×0.6 → ~$19 after the same flips, *less than the starting bankroll*. A loss hurts more than an equal win helps: after −40% you need +67% to break even.
- Plotting growth vs stake rises, peaks at exactly the Kelly fraction (20%), then falls through zero just short of 40%.

## Simulation vs reality

- 100,000 simulated players betting 20% over 300 flips: ~**94 in 100** reached the $250 cap, vs **21 in 100** of the real players — real behavior over-bet relative to Kelly.

## The edge-assumption problem

- Kelly assumes the true edge is known. If the coin is actually 55% (true Kelly = 10%) but you bet 20%, you are at **2× Kelly** — growth stalls (zero drift).
- **Half Kelly** is common in practice: give up roughly a quarter of the growth for much smaller swings and robustness to edge-estimation error.

## Practical read

- Size to the *estimated* edge, then discount it (fractional Kelly), because the true edge is uncertain and the formula breaks under estimation error.
- Never bet full Kelly when the edge is estimated rather than known.

[[fcf-conversion]] [[vix-hedge-strategy]] [[iv-vs-real-vol]]