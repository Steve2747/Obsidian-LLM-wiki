---
type: Concept
knowledge_shape: "mechanism"
tags:
  - "concept"
topics:
  []
status: seed
created: "2026-12-17"
updated: "2026-12-17"
sources:
  - "[[Raw/Articles/Portfolio Hedging Strategy with VIX Options Case Study]]"
source_count: 1
aliases:
  []
origin: ai
author: "ai:unknown"
generated:
  by: "unknown"
  at: "2026-12-17T23:27:46Z"
verified:
  - by: "human:human"
    at: "2026-12-18T00:47:42Z"
    decision: "decision_f6f41a10afd2ce68a53cdae8"
---

# The VIX index

What the CBOE VIX is, how it is derived from S&P 500 option prices, why it is called a fear index, and how spikes and extreme readings are used.

## Definition

The CBOE VIX is a benchmark index where expected future volatility is calculated from put and call option prices in the S&P 500 index (SPX options). It is a 30-day representation of volatility expectations for the S&P 500. Volatility refers to the magnitude of price movements up or down; higher VIX levels indicate potentially high levels of future price movement.

## Mechanism

The VIX is often called a fear index because investors may buy VIX futures as a hedge against long stock positions, causing the VIX to increase in times of uncertainty. High VIX levels typically correspond with declining equity prices. Spikes are particularly noteworthy and can indicate a need to hedge. From a contrarian perspective, extreme readings may indicate near-term or long-term bottoms in equity prices.

## Why it matters

The VIX is a market-wide gauge of expected volatility and investor anxiety. It is used to time hedges and to frame tail-risk awareness. Extreme readings can be contrarian signals, but the index is derived from option prices and expectations rather than a direct forecast of realized moves.

The hedging strategy built on the index is covered in [[Wiki/Concepts/vix-hedging-strategy|VIX hedging strategy]].

## Limitations

This is a brief explainer. It does not cover the full VIX calculation, the implied-volatility term structure, or the limitations of using VIX as a sentiment or forecast measure. VIX can behave unexpectedly, and it is not a direct measure of market direction.

## Related

- [[Wiki/Concepts/vix-hedging-strategy]]

## Sources

- [[Raw/Articles/Portfolio Hedging Strategy with VIX Options Case Study]]
