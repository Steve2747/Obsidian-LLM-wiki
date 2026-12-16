---
title: Synthetic Position
created: 2026-11-27
updated: 2026-11-27
type: comparison
tags: [strategy, options, greeks, synthetic]
summary: Reproduce or offset underlying exposure with options
sources: []
---

# Synthetic Position

## Constructions
| Synthetic | Construction | Payoff | Delta |
|---|---|---|---|
| Synthetic long | Long call − Short put (same strike/expiry) | Same as owning stock | +1 |
| Synthetic short | Short call + Long put (same strike/expiry) | Same as shorting stock | −1 |
| Synthetic long put | Long put + Short call | Same as owning put | −1 |
| Synthetic short put | Short put + Long call | Same as owning call | +1 |

(Delta-neutral rules require same strike and same expiry — e.g., a call spread / put spread can also be used, but exact delta-neutrality needs matching maturities.)

## Use in hedging
- **Create instantaneous option exposure** without trading the underlying (to avoid slippage / market impact).
- **Convert a cash position to synthetic exposure** to express a view without commitment to the underlying.
- **Arbitrage / mispricing**: if a synthetic diverges from the underlying's value, an arb can exploit it (usually after costs).
- **Hedge wind-down**: e.g., replacing a short physical position with synthetic shorts.

## Caveats
- **Transaction costs** (slippage, commission, bid/ask) break exact equivalence.
- **Early exercise** (exotic) vs European-style (index options are American-style but exercised only at expiry typically).
- **Assignment risk** (short calls) — brokers will close out fearured short calls.
- **Dividends**: a synthetic long is exposed to dividend timing if the underlying pays dividends and you are long the stock (the stock pays the dividend; the option does not). Adjust for treatment.

## Sources
- Options exchange education (CBOE, OCC)
- Intro to derivatives theory
