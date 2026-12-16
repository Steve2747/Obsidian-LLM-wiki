---
title: VIX Hedging Glossary
created: 2026-11-27
updated: 2026-11-27
type: concept
tags: [vix, options, hedge, greeks, glossary]
summary: Vocabulary for VIX options hedging and reporting
sources: []
---

# VIX Hedging Glossary

## Options basics
- **Call**: right to buy the underlying at a strike. Bullish / protective call.
- **Put**: right to sell the underlying at a strike. Bearish / protection.
- **Strike**: exercise price.
- **Expiry**: when the option closes (OPM).
- **ATM / OTM / ITM**: at-the-money, out-of-the-money, in-the-money.
- **Bid / ask / spread**: dealer pricing; wider spread = more uncertainty or lower liquidity.
- **Open interest (OI)**: # of contracts outstanding; rising OI + rising vol → trend building.

## Greeks
| Greek | Sensitivity | Use in hedging |
|---|---|---|
| Delta | price move of underlying | target net delta (e.g., 0 = market-neutral, −1 = full protection) |
| Gamma | delta change per price move | tail-protection; high gamma = price risk near current spot |
| Theta | time decay | long options lose theta fast; needed to offset vega lost in contango |
| Vega | vol move | long vega gains in rising vol, loses in falling vol |

## VIX / vol terms
- **VIX (CBOE Volatility Index)**: market's 30-day expected SPX 1-day vol, annualized, quoted as a % of spot.
- **Cash VIX**: spot VIX level on a given day.
- **VIX futures / term structure**: forward-implied volatility at expiry — contango (front > later) or backwardation (front < later).
- **Roll yield**: the drag (in contango) of selling front-month futures to keep a position.
- **IV percentile**: where current IV sits vs its historical distribution (e.g., 90th percentile = historically rich).
- **Skew**: volatility by expiry/strike; index options usually have a put skew (far OTM puts carry more vol).

## Common strategies
| Strategy | Structure | Net delta | Net vega | Best for |
|---|---|---|---|---|
| Protective put | Long put on stock | −1 to 0 | Long vol | Tail hedge on a held book |
| Covered call | Short call on owned stock | +1 to 0 | Short vol | Income; caps upside |
| Collar | Long put + short call | ~0 | ~0 | Capped upside, floor on downside, funded-to-zero |
| Put-spread | Long put ×2, short put ×1 | −1 | Long vol (weighted) | Defined-payoff downside protection |
| Call-spread | Long call ×2, short call ×1 | +1 | Long vol | Upside capture with defined risk |
| Risk reversal | Long OTM call / put + short ATM | skew-adjusted | skew-adjusted | Directional vol bet |
| Straddle / strangle | Long ATM/OTM calls + puts | ~0 | Long vol | Explosive-move event hedge |

## Cost of hedging
- **Premium**: what you pay for protection (vega + theta cost over time)
- **Roll yield** (futures): contango drag
- **Opportunity cost**: capped upside from a collar
- **Delta-hedging cost**: re-balancing gamma (if gamma-hedged)

## Rules of thumb
- A 100-delta put (ATM) prices at ~10% of spot underlying for 30 days of vol (rough)
- VIX ≈ realized vol × ~1.4 for SPX over 30 days (back-of-envelope)
- Contango + rising cash VIX = complacency + fear building; hedge candidate
- Backwardation + falling cash VIX = acute fear unwinding

## Getting data
- VIX term structure snap: CBOE, Yahoo Finance, Bloomberg, Refinitiv
- Option chain: broker platform, Yahoo, CBOE
- Greeks: broker platform, option price calculator
