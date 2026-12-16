---
type: llm-wiki-review
status: applied
decision: approve
revision: 1
operation: create
target: concepts/vxx-bearish-trade.md
sources:
  - Raw/Youtube/Strategic Trading During Volatile Markets VXX Bearish Trade.md
---

# Proposed Wiki change

## What will change

Create one concept page documenting the VXX bearish trade: when VIX is elevated and VXX has spiked up, sell the spike with short call spreads (or long put spreads) on VXX, using its structural downward drift (futures roll) as the thesis. The source is an Option Alpha (Kirk) trade walkthrough, 2025-03-06.

## Proposed content

```markdown
---
title: VXX bearish trade (short volatility spike)
created: 2026-12-03
updated: 2026-12-03
type: concept
tags: [vix, options, strategy, risk]
sources:
  - Raw/Youtube/Strategic Trading During Volatile Markets VXX Bearish Trade.md
summary: Selling VXX spikes with short call spreads (or long put spreads) when VIX is elevated, exploiting VXX's structural downward roll drift.
---

# VXX bearish trade (short volatility spike)

**Source:** `Raw/Youtube/Strategic Trading During Volatile Markets VXX Bearish Trade.md` — Option Alpha (Kirk), 2025-03-06.

A tactical trade that sells VXX after a volatility spike: when VIX is elevated and VXX has a large up-move, short the spike with **short call spreads** (or **long put spreads**), betting that VXX's structural downward drift (futures roll/contango) pulls it back and the spread expires out of the money.

## Why VXX drifts down

- VXX tracks VIX through rolling front-month futures; in contango it systematically loses value as it rolls, and it has undergone reverse splits.
- After a volatility spike, VXX tends to mean-revert down as the spike fades and roll drag accumulates.
- Implication: the short side has a structural tailwind, unlike a pure options expected-value trade.

## Entry condition

- VIX elevated (a spike) **and** VXX with a large up-move. This is not a routine monthly trade — the opportunity is intermittent.
- Avoid selling premium when volatility is too low; a volatility explosion against short premium is the fatal case (the position gets "run over").
- Example: VXX up ~9% on the day the trade was taken.

## Structure

- **Short call spread** (primary) or **long put spread** (alternative) on VXX.
- **Dte:** ~30 days preferred (monthlies ~45/42 days) — gives time for the spike to fade.
- **Strike:** at-the-money or near-the-money. Do not buy deep in-the-money hoping the market falls; keep the short near the money so the short leg does the work.
- **Laddering:** enter a position now and add a few days later if VXX keeps moving higher — scale rather than one-shot.
- **Width:** wider strike = more premium but disproportionately more risk (e.g. +$40 premium vs +$100+ risk). Compare the extra premium to the extra risk; a slightly narrower structure often wins.
- **Pricing:** work patient/smart prices toward a mid (example: mid ~118, filled at 118); leave exit orders off and let the spread run.

## Management / exit

- Preferred outcome: let the short call spread expire out of the money (keep the full credit).
- Set expiration notifications to flatten if needed.
- If VXX keeps trending up, ladder an additional position rather than doubling into one.

## Why it is different from a pure EV trade

- VXX's roll drag is a structural downward pull, so the position is more **directional** than a fair-options bet; EV/risk-reward metrics are noisy because of the roll.
- The edge is the volatility-spike fade plus VXX decay, not a single expiration's pricing.

## Risks / open questions

- Short premium when vol is too low → vol explosion runs the position. Size to the risk budget, not the premium.
- Single teaching source; strike/DTE/premium figures are that trade's specifics, not universal rules. Re-derive from the live VXX chain each time.
- The source does not specify position-sizing or account-fit guidance.

[[vix-hedge-strategy]] [[vix-portfolio-hedging-strategy]] [[vix-term-structure]] [[iv-vs-real-vol]]
```

## Evidence and uncertainty

- **Source:** `Raw/Youtube/Strategic Trading During Volatile Markets VXX Bearish Trade.md` — Option Alpha (Kirk), 2025-03-06.
- The ~9% daily move, 30-day preference, ATM/near-ATM guidance, $53/$58 example with mid ~118, and the "$40 premium for $100+ risk" width tradeoff are all stated in the transcript.
- All numeric examples are that specific trade; the page labels them as such.

## Human feedback

Approve, reject, or revise. Confirm a separate page (rather than folding into `vix-hedge-strategy`) is preferred, since this trades the VXX ETF rather than VIX options.