---
type: llm-wiki-review
status: applied
decision: approve
revision: 2
operation: create
target: concepts/vix-hedge-strategy.md
sources:
  - Raw/Clippings/VIX Hedge Strategy Review.md
---

# Proposed Wiki change

## What will change

Add (or overwrite) a concept page documenting the VIX hedge strategy presented in the Option Alpha clip: the costless bear call ladder (short 80-delta call + long OTM calls + long puts to re-tilt to long volatility) plus the long-tail doomsday hedge (10-delta 120-day calls). Incorporates your re-statement of the 80-delta anchor and the 1.5x profit-take rule for the current market regime.

## Proposed content

```markdown
---
title: VIX hedge strategy (bear ladder + doomsday hedge)
created: 2026-11-28
updated: 2026-11-28
type: concept
tags: [vix, hedge, options, strategy]
sources:
  - Raw/Clippings/VIX Hedge Strategy Review.md
summary: Costless short-term volatility spike hedge + long-tail doomsday hedge.
---

# VIX hedge strategy (bear ladder + doomsday hedge)

**Source:** `Raw/Clippings/VIX Hedge Strategy Review.md` — Option Alpha (Kirk), "VIX Hedge Strategy" (transcript, 2019-12-10, clip created 2026-11-28).

A two-component VIX hedge designed to capture short volatility spikes while keeping a backstop against tail events. It is a hedge, not a profit centre.

## Component 1: costless bear call ladder

**Goal:** net-long volatility exposure that is also costless (or nets a small credit), with minimal drag in calm markets.

1. Sell a short call around **80 delta** (out of the money for VIX, since VIX pricing differs from single equity calls). This is the financing leg.
2. Buy an out-of-the-money call to create a **bear call spread** (net credit).
3. Use the credit to buy a **long put at a lower strike**, re-tilting the payoff toward long volatility.

**Position sizing rule:** start close (17–19 strikes) and stair-step outward until the spread nets a **credit** (target ~0). Wider spreads increase risk; narrower ones may leave you fully debit.

**Risk math:** risk per contract = wide strike spread − credit collected, rounded up to the nearest contract increment. This clip's example: 17 short call vs 23 long call = $6 wide; less a $10 credit → ~$0.59 risk per contract (on a $1 cost basis).

**Max loss bucket:** the position pins where the vix closes between the long strike range. The vix must land between the short and long strikes at expiration for a full loss on the ladder leg; the long put mitigates it below.

**Profit take (restated for current regime):** take profit when the middle long call reaches **1.5× the entry premium** (equivalently, entry premium × 2.5), expressed on the *current* cycle's middle strike rather than the clip's. Set as a GTC order keyed to the 120-day expiry cycle. Example from the clip, shown for reference only: middle strike bought at $1.85 → take-profit $4.62. Do not carry the $185/$462 figures over verbatim — re-derive them from the live chain each cycle.

## Component 2: doomsday hedge

- Long calls (as the flip side of the ladder) on **10-delta, 120-day-to-expiration** vix options.
- Held to expiry; no profit-taking. Provides extreme-tail protection (vix > 50) for a small notional.
- Pure positional tail insurance; kept even after the ladder leg is removed.

## Regime restatement (2026-11-28, per your feedback)

- **80-delta anchor:** retain as the entry anchor, but treat delta as regime-variable. In the Nov-2026 vol regime, re-map delta → strike from the live 120-day vix chain before entry; the 17/23 examples were specific to the clip's regime and should not be carried over verbatim.
- **1.5x profit-take:** restated as entry-premium × 2.5, applied to the current cycle's middle long call; re-confirm the entry price and the GTC exit price against live chains each month.

## Allocation

- **Monthly risk budget:** ~25 basis points (0.25%) of account per month, ~1% over the rolling four-month ladder.
- **Position-size discipline:** always size to the actual risk number of the ladder leg (e.g., $590 risk per contract in the clip's example), using the leftover budget for the doomsday wings. Over-allocation is the most common failure mode.
- Small accounts (< ~$50k) generally cannot run the costless ladder leg and should use only the doomsday hedge.

## Why it works

- Below the short call strike, the hedge is **costless**; in low-vix regimes (e.g., all of 2017 where vix < 15) it drags little to nothing.
- It monetizes the asymmetry of volatility spikes: capturing a short-term vix bounce while paying a small, bounded drag for the tail backstop.

## Open questions

- The clip is a single teaching source with concrete numbers (80-delta anchor, 17/23 examples, 25 bp, 1.5x). It should be reconciled with live chains before the figures are treated as current.
- Whether the 80-delta anchor and the 1.5x profit-take rule hold across different vols/expiries is not established by this source alone.

[[vix-term-structure]] [[iv-vs-real-vol]] [[protective-put-vs-covered-call]] [[put-spread-vs-collar]]
```

## Evidence and uncertainty

- **Source:** `Raw/Clippings/VIX Hedge Strategy Review.md` — a video transcript clipped 2026-11-28, published 2019-12-10. It is the only source for the strategy details; the figures come from one talker's live walkthrough and may not hold in other market regimes.
- **Cross-reference:** The strategy builds on the hedged-positioned and term-structure concepts in the wiki (`[[vix-term-structure]]`, `[[iv-vs-real-vol]]`); it does not contradict them but is the concrete implementation.
- **Uncertainty:** Practitioner description, not an audited case study. The restatement above recalibrates the 80-delta anchor and 1.5x rule to the current Nov-2026 regime but still requires live-chain confirmation before a specific strike or price is treated as settled. Page should be `confidence: medium` with single-source status.

## Human feedback

Restated the two rules per your feedback. Please re-review this revision and confirm:

1. Whether the 80-delta anchor should stay as the entry rule for your current regime, and the re-mapping step (delta → strike from the live chain) is acceptable.
2. Whether the "entry premium × 2.5" profit-take restatement matches your intended rule, and what specific current-cycle middle strike / GTC exit price you want recorded.
