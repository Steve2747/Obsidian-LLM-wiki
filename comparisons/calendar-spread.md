---
title: Calendar Spread
created: 2026-11-27
updated: 2026-11-27
type: comparison
tags: [strategy, options, spreads]
summary: Time-based spread: carry vs directional
sources: []
---

# Calendar Spread

## Construction
- **Long calendar**: buy a longer-dated option, sell a shorter-dated option at the same strike (same underlying, same direction).
- **Short calendar**: the reverse.

## What it captures
- **Theta**: time decay is faster for the near expiry, so a long calendar collects theta (booking decay) on the near option — the "carry".
- **Vega**: the long-dated option carries more vega, so you gain if vol rises (and lose if it falls).
- **Delta**: the near option's delta is closer to spot; the long-dated option's delta is closer to the long-term spot. Flexes delta over time.

## Risk
- **Pin risk / expiry gap**: the near series can gap if the spot moves sharply at expiry.
- **Rollover/liquidity risk**: the short (near) series may have low liquidity.
- **Vega decay**: if vol falls, the long-dated option loses value faster than the near one gains — vega is the key risk.

## When to use
- **Long calendar**: neutral-to-up with a vol tail; "carry" with defined upside into an event. Common pre-earnings on index futures/ETF options.
- **Short calendar**: when you expect flat vol and small moves (book vega).

## Calendar vs Horizontal Spread
- Same concept; "horizontal" for same expiry (same month, different strikes), "calendar" for different expiries at same strike. The table here compares them by structure.

## Sources
- Options exchange education (CBOE, OCC)
- Broker option chain
