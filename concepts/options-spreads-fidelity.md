---
title: Options Spreads on Fidelity Active Trader Pro
created: 2026-11-29
updated: 2026-11-29
type: concept
tags: [options, spreads, iron condor, butterfly, trading-platform]
sources:
  - Raw/Youtube/How to Trade Options Spreads on Fidelity Active Trader Pro.md
summary: Trading options spreads on the Fidelity Active Trader Pro platform (vertical spreads, iron condors, butterfly spreads).
---

# Options Spreads on Fidelity Active Trader Pro

**Source:** `Raw/Youtube/How to Trade Options Spreads on Fidelity Active Trader Pro.md` — shortthestrike, 2022-04-24.

## Option Trader Layout

- The pre-made **Option Trader layout** is accessible via the **Layouts** tab in the upper-right corner.
- The layout shows, from left to right:
  1. An **option chain** panel
  2. A **chart** of the stock
  3. **Basic option statistics** for today
- You can customize the layout by selecting "New layout" and adding your own tools.

## Option Chain Explained

- The top line of the option chain shows the stock, last trade price, daily change ($, %), volume, historical volatility, implied volatility, and call-to-put ratio.
- **Call-to-put ratio** = how many calls were traded vs. puts traded. Hovering reveals volume and open interest separately.
- **Filters** at the top let you toggle calls/puts, 20 strikes, volume & open interest, and more.
- **Expirations** are listed as a dropdown. Weekly options show a **W** next to the date; a blue **E** in a square indicates an earnings announcement between two expiration dates.
- The **strike price column** lists all available strikes. In-the-money options have a **light gray** background; out-of-the-money are black.
- The center column shows the selected expiration's strikes, with calls on the left and puts on the right.

## Long Vertical Spreads

- A **vertical spread** involves buying and selling the same expiration, differing by one or more strike prices (e.g., a debit spread buying a lower strike call and selling a higher strike call).
- The spread's value moves with the underlying; the max profit is capped but the risk is defined.

## Short Vertical Spreads

- Selling a vertical spread (credit spread) receives a premium upfront; the spread's value decays over time.
- This is a **defined-risk, defined-profit** strategy: the buyer is betting the spread widens against you, and the seller profits if it does not.

## Iron Condors

- An **iron condor** combines a short put spread and a short call spread on the same expiration, allowing the underlying to move in a range without either side being breached.
- Profit is the net credit received; loss occurs if the underlying closes beyond either short leg's strike.

## Butterfly Spread

- A **butterfly spread** uses four strikes across two expirations to create a payoff concentrated around a target price.
- Profit is maximized if the underlying finishes near the center strike at expiration.

## Trading Platform Usage Notes

- The tutorial uses **TraderLog** (journaling), **TradingView** (charts), **Tastyworks** (options trading), and **Webull** (free stocks promo) as supporting tools.
- The platform's **option chain** and **option trader layout** are the primary interfaces for entering and monitoring these strategies.

[[selling-puts-wheel-strategy]] [[rsi-signals]] [[macd]] [[cci]]
