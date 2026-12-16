---
title: Point-and-figure charting
created: 2026-11-29
updated: 2026-12-03
type: concept
tags: [technical-analysis, charting, framework]
sources:
  - Raw/Youtube/Point-and-Figure Charting  Optuma CMT Level 1 Chapter 15.md
  - Raw/Youtube/Point and Figure Charts Tutorial.md
summary: Point-and-figure charting: box size, reversal count, X/O construction, TradingView settings, and the decision tree.
---

# Point-and-figure charting

**Source:** `Raw/Youtube/Point-and-Figure Charting  Optuma CMT Level 1 Chapter 15.md` — Optuma (CMT Level 1 Prep Course).

Point-and-figure charting removes **time** from price action and shows raw price movement via **X's** (advances) and **O's** (declines). Trends are read as columns of like-direction boxes, which reduces noise and whipsaw vs. bar charts.

## Box size

- The amount of price contained in one box.
- Chosen per security: a liquid $1,300 index and a ~$50 stock warrant very different box sizes.
- Box size controls **sensitivity**: too small → whipsaw; too large → missed detail.
- Always benchmark against the instrument's trading range and minimum tick, not just the software default.

## Reversal count

- How many boxes must reverse before a new column is posted (the reversal filter).
- Examples: **1x1** (1 box, 1 box reversal), **1x2** (1 box size, 2 boxes), **2x3** ($2 box, 3 boxes).
- Larger reversal counts reduce noise but delay signals; smaller counts increase whipsaw.

## Construction rules

- **Boxes only post when price moves ≥ box size.** A new X is drawn as soon as price crosses the threshold at the top of a column; a new O likewise at the bottom.
- Box notation: a "91" label references the **bottom of the box**; the box spans to the next whole increment (91 → 92), not the label value itself.
- Box values are posted at the **close** of the period (historically); modern software may use high/low.

## Decision tree

- Are we in **X's** (uptrend) or **O's** (downtrend)?
  - **X's:** today's high ≥ one box above the previous high → new X. Otherwise check: is today's low ≥ three boxes below (3-box reversal)? If yes, post the next X.
  - **O's:** mirror of the above — look for a break below the prior low (with a 3-box reversal) to post O.
- Gaps are ignored on point-and-figure charts; the box fills the gap between the trend start and finish.

## Support and resistance

- Quantizing price to box-size levels produces clean support/resistance zones.
- The more often a level is tested, the more significant a break becomes.
- 45° trend lines and internal lines are drawn to highlight the trend; classic setup: double bottom, trend-following lines.

## Signals (high level)

- **Sell signal (downtrend):** the market rallies, fails to take out a new high, then breaks the prior established low.
- **Buy signal:** the mirror of the above (break of a prior low on a downtrend confirmation).

## Reference

Textbook basis: *Trading Systems and Methods + Website* (5th ed.) by Perry J. Kaufman.

[[macd]] [[vix-term-structure]]

## TradingView configuration

Source: `Raw/Youtube/Point and Figure Charts Tutorial.md` — TradingView, 2024-07-10.

- **Box size assignment method** (double-click the chart → Chart settings): `Source` (close / high / low of the interval), `HL` (high-low), `ATR` (average true range with a length, e.g. 10–14 bars), `Traditional` (fixed points/dollars), or `Percentage LTP` (a percentage of price).
- **Reversal amount:** how many boxes must reverse before a new column posts. With a **$5 box and reversal 3**, a **$15** adverse move is needed to flip to O's. Changing reversal to 2 → $10; to 5 → $25.
- **Sensitivity examples:** a $10 box vs a $1 box visibly changes how much history renders; a $5 box with reversal 3 posts an X every $5 up and needs $15 down to reverse. A 1% box is tight, 5% moderate, and 10% so large the chart will not render all history — 2% is a common middle ground. Reversal 1 on a 2% box flips more often.
- **Customization:** color up (green) vs down (red) boxes; **projection bars** indicate the direction the next column is heading; build the chart to your trading style (breakout traders favor larger boxes / wider reversal to filter noise).
- The chart label reads **PNF** when point-and-figure is active; it is not time-based, so the time axis is compressed/irregular and columns alternate X/O — never like symbols in one column.
