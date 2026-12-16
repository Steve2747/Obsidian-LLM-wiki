# Wiki Schema

## Domain
**Investment research & hedging** — corporate quarterly-reporting analysis for long-term equity investing, and CBOE VIX options hedging.
This wiki stores:
1. the analytical framework (how to read a 10-Q/10-K, how to structure a hedge),
2. templates for quarterly-report digests and hedge journal entries,
3. source material (SEC filings, transcripts, VIX quotes, option chain pages) — never modified,
4. dated, dated investment decisions with thesis states.

**Additional domains** (added over time):
- **AI agent setup & computer references** — local LLM configuration (Ollama, quantization, context), agent configuration, and hardware references.
- **Sailboat maintenance** — electronics, navigation software and manuals, power management systems and manuals, and boat DIY references, including periodic maintenance checklists and the boat maintenance log.
- **Digital Security and cryptography** — how cryptographic primitives and key exchange protect digital systems; weaknesses (e.g., Logjam / weak Diffie-Hellman) and the risk they pose to investing, bitcoin, and general computing.

## Conventions
- File names: lowercase, hyphens, no spaces (e.g., `apple-inc.md`, `fcf-conversion.md`)
- Every wiki page starts with YAML frontmatter (see below)
- Use `[[wikilinks]]` to link pages (minimum 2 outbound links per page)
- Bump the `updated` date on every change
- Add every new page to `index.md` under the correct section (alphabetical within section)
- Append every action to `log.md`
- Provenance markers: on pages synthesizing 3+ sources, append `^[raw/articles/source-file.md]`
  at the end of paragraphs whose claims trace to a specific source
- `raw/` is immutable. Corrections and refinement go in wiki pages, not in raw/
- Financial/contradictory content: never silently overwrite — note both positions with dates + sources (see Update Policy)

## Frontmatter
```yaml
---
title: Page Title
created: YYYY-MM-DD
updated: YYYY-MM-DD
type: entity | concept | comparison | query | template | framework
tags: [from taxonomy below]
sources: [raw/articles/source-name.md]   # present if this page cites source material
securities: [AAPL, MSFT]                 # ticker(s) this page is about (entity page) — optional
report: 2026-Q3                             # latest report covered (company/page) — optional
status: thesis | in-progress | closed | watchlist  # for entity/query/investment pages
strategy: call-spread | put-spread | collar | risk-reversal | protective-put | covered-call | synthetic  # options page
summary: One-line description of the page's purpose.              # required by schema
---
```
Optional quality signals (finance):
- `confidence: high | medium | low` — how well-supported claims are
- `contested: true` — unresolved contradictions
- `contradictions: [other-page-slug]` — pages this conflicts with

## Tag Taxonomy
Define 20 top-level tags below. Every tag on a page must appear here.

| Tag | Use |
|---|---|
| `framework` | Analytical methods / how-to patterns (e.g., how to read a cash flow statement) |
| `template` | Reusable note structures (quarterly digest, hedge journal) |
| `comparison` | Side-by-side analyses (e.g., covered-call vs protective-put) |
| `company` | A business entity with its own page |
| `ticker` | Market ticker (e.g., AAPL) — used to link reports to securities |
| `sector` | Industry grouping (e.g., Technology, Financials) |
| `report` | A specific filing / earnings period (e.g., 2026-Q3, 10-K-2025) |
| `earnings` | Quarterly earnings results and calls |
| `investment-thesis` | The user's thesis on a position (deals with facts, not advice) |
| `risk` | Risk factors, watch items, red flags |
| `security` | Digital security and cryptography: key exchange, protocol weaknesses, and the risk they pose |
| `forecast` | User's model-driven projections for a company |
| `catalyst` | Event that could move a stock (guidance change, product launch, EV/regulatory) |
| `watchlist` | Tickers being monitored, not necessarily held |
| `vix` | Anything about the CBOE Volatility Index |
| `options` | Options-related content (chains, strategies, pricing) |
| `greeks` | Delta, gamma, theta, vega analysis |
| `term-structure` | Term structure of volatility / implied vol across expiries |
| `spread` | Vertical/horizontal calendar spreads and similar |
| `strategy` | Named hedge/options strategy (collar, put-spread, call-spread, risk-reversal, covered-call) |
| hedge | Hedging content + trade journal entries |
| agent | AI agent setup, configuration, and tooling |
| gpu | Local LLM hardware / GPU references |
| model | AI model reference (SLM/LM for offline use) |
| electronics | Boat electronics and navigation hardware |
| power | Boat power management systems and distribution |
| nav | Navigation systems and software |
| maintenance | Periodic maintenance procedures |
| diy | Boat DIY and repair references |
| bitcoin | Bitcoin, the Lightning Network, and crypto payments |
| payments | Person-to-person payment and money-transfer apps |

## Page Thresholds
- Create a page when a company/report appears in 2+ sources OR is central to one source
- Add to an existing page when a source mentions something already covered
- **Create a query/page** for every quarterly digest, tax-grade analyst note, or hedge journal entry you actually file
- Split pages over ~200 lines (deep-dive sub-topics)
- Archive pages fully superseded — move to `_archive/`, remove from index
- **Never** encode buy/sell advice in the wiki — record facts, the user's thesis, and decisions only

## Entity Pages (company, ticker, sector)
One page per notable security/company. Include:
- Overview / what it is
- Key facts and dates (last-4 quarters on a one-line basis is enough)
- Latest-quarter snapshot table (data pulled from filings + the user's notes)
- Financial-summary highlights you extracted reliably
- Investment thesis (the user's view, dated, status, confidence)
- Risk list
- Sources (raw filings, transcripts)
- `report:` field pointing at the most recent report, and `securities: [ticker]`

## Concept Pages
One page per concept/topic. Include:
- Definition / explanation, non-trivial only
- Current state of knowledge
- Open questions or debates
- Related concepts
- For concepts like `fcf-conversion` or `vix-term-structure`, cite the underlying sources

## Comparison Pages
Side-by-side analyses. Dimensions in a table. Verdict or synthesis at the end. Sources.

## Query Pages (the work products)
Each quarterly digest, hedge journal entry, or model run is a **query page** in `queries/`.
Pulled from the compiled knowledge with a question; filed when it's a real analysis (not a trivial lookup).
Format: question → method → findings → caveats → next action.

## Update Policy
When new information conflicts with existing content:
1. Check dates — newer sources generally supersede older ones
2. Fundamentals: a 10-Q/10-K supersedes claims about prior-quarter figures
3. If genuinely contradictory, note both positions with dates and sources
4. Mark the contradiction in frontmatter: `contradictions: [page-name]`
5. Flag for user review in the lint report

## raw/ frontmatter (sources)
```yaml
---
source_url: https://example.com/article   # original URL, if applicable
ingested: YYYY-MM-DD
sha256: <hex digest of the raw body below, after the closing --->
---
```
The `sha256:` lets a future re-ingest skip processing when content is unchanged and flag drift.
Compute over the body only (after the closing `---`), not the frontmatter itself.

## index.md
Sectioned by type. Each entry is one line: wikilink + one-line summary. Keep alphabetical per section.

## log.md
Chronological, append-only. Format: `## [YYYY-MM-DD] action | subject`.
Actions: ingest, update, query, lint, create, archive, delete.
Rotate to `log-YYYY.md` when it exceeds 500 entries.
