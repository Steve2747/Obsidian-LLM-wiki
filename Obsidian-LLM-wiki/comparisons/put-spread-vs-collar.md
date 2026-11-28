---
title: Put-Spread vs Collar
created: 2026-11-27
updated: 2026-11-27
type: comparison
tags: [strategy, hedge, options, greeks]
summary: Defined-payoff hedging vs zero-cost collaring
sources: []
---

# Put-Spread vs Collar

## Construction
| | Put-spread | Collar |
|---|---|---|
|Buy|Put (long), lower strike|Put (long, lower strike) |
|Sell|Put (short), higher strike|Call (short, higher strike) |
|Cost|Net debit (cost) | Net credit / zero-cost (or debit) |

## Payoff at expiry (per share)
| | Put-spread | Collar |
|---|---|---|
|Below lower strike|Fixed loss = (lower − strike bought) − net debit | Below lower strike = (lower − strike bought) − net debit |
|Between strikess|Loss to lower − upper | Loss to lower – upper |
|Above upper|Gain = (upper − lower) − net debit | Gain = (upper − lower) − net debit |

## Key differences
| Feature | Put-spread | Collar |
|---|---|---|
| Max loss | Defined (lower strike − bought put) | Defined (lower strike − bought put) |
| Max gain | Defined (upper − lower) | Defined (upper − lower) |
| Net cost | Usually a debit (paid) | Often credit / zero-cost |
| Upside capture | Full between strikes | Capped |
| Vega | Long-ish, sloped | ~0 overall |

## When to use
- **Put-spread**: when you want protection, accept a defined (but paid) cost, and want more protection than a single put — or when the premium structure makes a spread cheaper than a single long put.
- **Collar**: when you want protection **now** with limited cost, can tolerate capped upside, and are hedging an existing position (common on large holders, index funds positioning sleeves against VIX spikes).

## Net vega / theta
- Put-spread: long vega, pays theta → costs insurance; protects on a vol spike, decays as time passes.
- Collar: ~0 net vega if strikes are ATM-ish; net theta ≈ short call theta minus long put theta → roughly breakeven on time decay if strikes are the same distance from spot.

## Sources
- Options exchange education (CBOE, OCC)
- Broker option chain and exposure report
