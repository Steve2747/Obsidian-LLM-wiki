---
title: Hedge Journal Entry Template
created: 2026-11-27
updated: 2026-11-27
type: template
tags: [hedge, vix, strategy, template]
summary: Reusable format for recording a VIX options hedge trade
---

# Hedge Journal — `[ticker / hedge name]` — `[date]`

> **Purpose**: `[reason, e.g., tail-risk hedge on $X of SPY exposure]`
> **Date**: `[YYYY-MM-DD]` | **Updated**: `[date]`

## 1. Trade details
| Field | Value |
|---|---|
| Underlying | e.g., SPY / VIX / RUT |
| Instrument | e.g., VIX put-spread, call-spread, risk reversal |
| Contract | `[expiry YYYY-MM-DD]`, `[strike]` |
| Size | `n` contracts × 1000 shares (or per contract spec) |
| Direction | Long / Short |
| Position delta | `+` / `−` ([value]) |
| Vega / vega target | `+` / `−` |
| Theta | (expected daily loss, if long) |
| Gamma | (sensitivity) |
| Implied vol at entry | `[%]` |

## 2. Price / vol context
- Cash VIX level: `[%]` | VIX term structure: `[contango/backwardation/flat]` | IV percentile: `[%]` (if known)
- Prior entry: `[same as above on prior date]`

## 3. The thesis
- Why you are hedging (tail risk, drawdown envelope, IV credibility)
- What would invalidate the hedge (threshold, event, vol path)

## 4. Delta/gamma/vega exposure added
- Net delta vs underlying exposure
- Net vega vs vol regime
- How this changes the portfolio's risk profile

## 5. P&L and lifecycle
- Entry P&L: `n/a` until close
- Mark-to-market (if monitored): `[date]`, `[Delta/theta/greeks]`
- Exit/roll decision: `[date, trigger, action]`

## 6. Review
- Did the hedge protect as intended? (e.g., drawdown containment)
- What would you reprice or do differently next time?

## Sources
- Option chain quote (provider, timestamp)
- VIX term structure snapshot
- Any counterparty / broker notes
