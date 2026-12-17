---
# llm-wiki:review-properties:start
review_action: "none"
review_feedback: null
review_rationale: null
decision_scope: "current"
memory_preference: "default"
contradiction_resolution: null
projection_version: "1.2.0"
projection_sha256: "f6b0bde0bbd8ff4a3f9ba68838cda12efca5ee4e091a7aab36dda5d002bc777d"
case_id: "case_6418011c7cb02de7e2fe"
case_revision: 1
case_etag: "2ea0d70ac0f716a4a87b6361b8a0672a9008f147be2ec540925a2d06e3d96706"
review_domain: "wiki"
case_type: "proposal"
review_status: "awaiting_review"
priority: "normal"
target: "Wiki/Concepts/the-vix-index.md"
candidate_origin: "ai"
proposed_note_type: "concept"
proposed_operation: "create"
review_lane: "standard"
reason_codes:
  - "REVIEW_REQUIRED"
  - "SOURCE_NEW"
  - "UNCERTAINTY_REVIEW_REQUIRED"
proposal_id: "proposal_ea25ca9d03911d09dc871383"
proposal_sha256: "70b21dcba68f4dafd67a876971e6cc36caedb4c2c633f109f03eb2db249ce8f0"
# llm-wiki:review-properties:end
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
verified: []
---

<!-- llm-wiki:review-ui:start -->
> [!warning] Review before adding to the Wiki
> **Why paused: The librarian is uncertain**
> The source is a brief explainer; it does not cover the full VIX calculation, the implied-volatility term structure, or the limitations of using VIX as a sentiment or forecast measure.
>
> **Does this source-grounded concept belong in your Wiki?**
> **The librarian found a distinct, reusable concept**
> The VIX is the foundational concept behind the hedging case study; a Concept page gives the index a durable definition and interpretation before the strategy guide builds on it.
> **Uncertainty:** The source is a brief explainer; it does not cover the full VIX calculation, the implied-volatility term structure, or the limitations of using VIX as a sentiment or forecast measure.
> Edit this proposed page directly if needed. Then use the review controls in Properties.
> Approval applies the exact page you reviewed after hashes and schema are checked again.

<details><summary>Advanced review details</summary>

- Case: `case_6418011c7cb02de7e2fe`
- Revision: `1`
- Reason: `REVIEW_REQUIRED, SOURCE_NEW, UNCERTAINTY_REVIEW_REQUIRED`
- Target: `Wiki/Concepts/the-vix-index.md`

</details>
<!-- llm-wiki:review-ui:end -->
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
