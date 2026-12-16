---
type: llm-wiki-review
status: pending
decision: approve
revision: 1
operation: create
target: concepts/business-analysis-framework.md
sources:
  - Raw/Assets/power-curve-business-plan.docx.md
summary: Framework for analysing an investment business plan: fundamental analysis (P/E, PEG, valuation), dividend metrics, profitability metrics, industry analysis (Porter's Five Forces), demographic, technical, and macro analysis.
---

# Review proposal — [target: concepts/business-analysis-framework.md]

## What will change

Create a new concept page `concepts/business-analysis-framework.md` that documents the structure and analytical framework of a written investment business plan. This page will focus on the **framework content** extracted from the source, not on a specific company: it maps the business-plan sections (fundamental analysis, industry analysis, demographic analysis, technical analysis, macroeconomic analysis) and explains what each section covers, what metrics to watch, and why each matters for investment research. This is a reference/framework page for the Finance & investing concept section.

## Proposed content

```markdown
---
title: Business analysis framework
created: 2026-11-29
updated: 2026-11-29
type: concept
tags: [framework, fundamental-analysis, investment-thesis]
sources:
  - Raw/Assets/power-curve-business-plan.docx.md
summary: Framework for structuring an investment business plan: fundamental, industry, demographic, technical, and macroeconomic analysis.
---

# Business analysis framework

**Source:** `Raw/Assets/power-curve-business-plan.docx.md` — _Power Curve business plan_ (captured 2026-11-29). A written business-plan template for equity investment research.

> This page is a reference on how to structure a business-plan analysis; it introduces no contested claim and encodes no buy/sell advice. It describes what each section covers and what metrics to watch.

## The business-plan structure

A written investment business plan is organised into five analytical sections, each answering a different question.

| Section | Question it answers | What to record |
|---|---|---|
| **Fundamental analysis** | How much does the company earn, and how much did you pay for those earnings? | P/E, PEG, price-to-sales, price-to-book, dividend metrics, profitability metrics (ROI, ROE, ROA, ROS), capital structure, leverage. |
| **Industry analysis** | Is the business in a segment with structural tailwinds or headwinds? | Porter's Five Forces: competition, new entrants, supplier power, customer power, substitutes; plus regulatory, demographic, and income trends. |
| **Demographic analysis** | Do long-term population/economic shifts favour the business? | Migration, urbanisation, household size, median income, age, psychographics, and the wider economic trends that move the sector. |
| **Technical analysis** | Does the price action confirm the thesis, or warn of reversal? | Trend lines, volume confirmation, moving averages, momentum; a new low with heavy volume can signal exhaustion, insiders selling is a caution flag. |
| **Macroeconomic analysis** | Where is the economy in the cycle, and what does that mean for the sector? | Recession forecast / timing, phase of the cycle, policy and interest-rate environment, and the "5% decision factor" for how certain the macro read is. |

## Fundamental analysis

- **Fundamental company analysis** is where the majority of investing research time should be dedicated: it is how much a company earns — and how much you paid for those earnings — that largely determines investing success.
- **Valuation** is the first screening layer. The three core valuation metrics are:
  - **Price earnings ratio (P/E):** what you pay per $1 of earnings. A historically low P/E against expanding earnings growth can mean superior gains over time.
  - **Price earnings growth ratio (PEG ratio):** the P/E divided by the expected earnings-per-share growth rate. A PEG below 1.0 is generally favourable — the company is cheap relative to its growth.
  - **Price to sales:** useful for retail companies; revenue is less easily manipulated than earnings.
  - **Price to book:** useful for financial companies; trading below book can be a compelling buy, whereas 1.5×–2.0×+ can head toward overvaluation.
- **Dividend-payment measurement** matters for income-oriented holdings:
  - **Number of years payment has increased** — a history of five or more consecutive years of heightened dividends is a good place to begin.
  - **Payout ratio** — a consistently low payout (below 60% of earnings for high-yielding stocks; below 40% for lower-yielding growth stocks) is a warning sign of earnings challenges.

## Profitability metrics

- **Return on equity (ROE):** earnings per share ÷ equity per share. Look for high and consistent ROE, preferably above 10%.
- **Return on assess (ROA) and return on sales (ROS):** measure how efficiently the company turns assets into profit and sales into profit respectively.
- **Capital structure soundness** — balance sheet strength:
  - The balance sheet summarises a company's assets, liabilities, and shareholders' equity.
  - **Current ratio** (current assets ÷ current liabilities): seek companies with ratios in the 1.5 to 2.0 range.
  - Too low a current ratio means the company may have challenges meeting short-term obligations; too high may mean assets are not deployed efficiently.
  - **Working capital ratio** (current assets − current liabilities): a higher number is preferable; it tells you how much buffer exists between assets and liabilities.

## Industry analysis

- **Porter's Five Forces** is the framework used to assess industry structure:
  1. **Competition within the industry:** how many competitors, how well financed they are, and how fragmented or concentrated the market is (e.g., auto is small-scale with few players; laundry is fragmented with hundreds).
  2. **Potential for new entrants:** high-capital industries (aviation) have high barriers; dot-coms and other low-capital businesses have low barriers.
  3. **Power of suppliers:** who sets the terms, and how concentrated is supply?
  4. **Power of customers:** how much negotiating power do buyers have, and how are switching costs?
  5. **Threat of substitute products:** technological change that makes a given offering or process obsolete is the core "substitution" threat.

## Demographic analysis

- Look at long-term trends in society and the economy at large to identify industries or companies that will benefit from broad shifts.
- Key variables to track: migration, urbanisation, the ratio between urban and suburban dwellers, household size, median income, age, and psychographics (lifestyle information, tastes, and buying habits).
- A company whose end-market is growing with these demographic tailsails can compound earnings even if management is mediocre.

## Technical analysis

- Used as a **timing** tool, not a company-value tool:
  - **10% decision factor** if the horizon is longer than 1 year; **10% to 20%** if trading.
  - Helps timing entry and exit points.
- A **new low with a larger-than-average volume** can be a positive sign that the selling has been exhausted and a bottom is being created.
- **Insider behaviour** is a caution flag: smart company directors and senior executives selling large blocks of stock near the tops and putting their own money to work during low points is a warning to watch.

## Macroeconomic analysis

- Assesses where the economy is in the cycle and what that means for the sector and the specific business.
- Key variables: the recession forecast / timing, the phase of the cycle, policy and interest-rate environment, and the "5% decision factor" for how certain the macro read is (easy to be wrong on timing).
- Technique: "predicted 9 or the last 5 recessions" — if a forecast has held through nine or five recessions, it has demonstrated predictive value; otherwise treat with scepticism.

## Related concepts

[[investment-thesis]] [[risk]] [[earnings-quality]] [[balance-sheet-strength]] [[working-capital-quality]]
```

## Evidence and uncertainty

- **Sourced from:** `Raw/Assets/power-curve-business-plan.docx.md` — _Power Curve business plan_ (captured 2026-11-29). 6,973 chars of markdown, 135 lines.
- **Note:** The source is a generic business-plan template, not a company-specific analysis. I have not inferred any company identity, ticker, or valuation claim from it. The page is framed as a **framework reference** (how to read and structure a business-plan analysis) rather than as advice on any particular business.
- The section headings in the source are spaced oddly (e.g., `1. # **Industry Analysis**`); I have preserved the section structure while normalising the whitespace for the wiki page.

## Human feedback

This is a framework reference page for the Finance & investing concept section. Please confirm:
1. That `concepts/business-analysis-framework.md` is the right target page name.
2. That the page belongs under the Finance & investing section (concepts).
3. That the "no buy/sell advice, pure framework reference" framing is acceptable.
4. That the five-section structure (fundamental, industry, demographic, technical, macroeconomic) and the key-metric lists are complete and correct.

This page makes no contested claim and introduces no side; it only records the framework. I will not apply this page until approved.

[CONTENT-COMPLETE — awaiting your review/approval]
