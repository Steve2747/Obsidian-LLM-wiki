---
type: llm-wiki-review
status: applied
decision: approve
revision: 1
operation: update
target: concepts/point-and-figure-charting.md
sources:
  - Raw/Youtube/Point and Figure Charts Tutorial.md
---

# Proposed Wiki change

## What will change

Add a **TradingView configuration** section to the existing point-and-figure-charting concept page. The source is a TradingView-specific walkthrough of the PNF chart settings (box-size assignment method, reversal amount, and customization) that complements — rather than replaces — the Optuma CMT concept page. No new page; the concept is already covered.

## Proposed content

Add the following section after "Signals (high level)" and before "Reference":

```markdown
## TradingView configuration

Source: `Raw/Youtube/Point and Figure Charts Tutorial.md` — TradingView, 2024-07-10.

- **Box size assignment method** (double-click the chart → Chart settings): `Source` (close / high / low of the interval), `HL` (high-low), `ATR` (average true range with a length, e.g. 10–14 bars), `Traditional` (fixed points/dollars), or `Percentage LTP` (a percentage of price).
- **Reversal amount:** how many boxes must reverse before a new column posts. With a **$5 box and reversal 3**, a **$15** adverse move is needed to flip to O's. Changing reversal to 2 → $10; to 5 → $25.
- **Sensitivity examples:** a $10 box vs a $1 box visibly changes how much history renders; a $5 box with reversal 3 posts an X every $5 up and needs $15 down to reverse. A 1% box is tight, 5% moderate, and 10% so large the chart will not render all history — 2% is a common middle ground. Reversal 1 on a 2% box flips more often.
- **Customization:** color up (green) vs down (red) boxes; **projection bars** indicate the direction the next column is heading; build the chart to your trading style (breakout traders favor larger boxes / wider reversal to filter noise).
- The chart label reads **PNF** when point-and-figure is active; it is not time-based, so the time axis is compressed/irregular and columns alternate X/O — never like symbols in one column.
```

Update the frontmatter:

```yaml
updated: 2026-12-03
sources:
  - Raw/Youtube/Point-and-Figure Charting  Optuma CMT Level 1 Chapter 15.md
  - Raw/Youtube/Point and Figure Charts Tutorial.md
```

## Evidence and uncertainty

- **Source:** `Raw/Youtube/Point and Figure Charts Tutorial.md` — TradingView, 2024-07-10.
- Box-size methods (Source/HL/ATR/Traditional/Percentage LTP) and the reversal arithmetic ($5 × 3 = $15) are stated explicitly in the transcript.
- The $1/$5/$10 and 1%/2%/5%/10% examples are the tutorial's own illustrations, not universal recommendations; the page presents them as examples.

## Human feedback

Confirm the TradingView settings belong on the existing concept page rather than a separate page.