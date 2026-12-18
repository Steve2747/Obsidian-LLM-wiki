---
# llm-wiki:review-properties:start
review_action: "none"
review_feedback: null
review_rationale: null
decision_scope: "current"
memory_preference: "default"
contradiction_resolution: null
projection_version: "1.2.0"
projection_sha256: "7824113e04b5564c908964eec17d3d2d03e6bb1b3d3f73f5a7a1f78e2cc22b1d"
case_id: "case_fefdf9c1a73f99ba4b64"
case_revision: 1
case_etag: "f0e5f1858f18d5db06444d822da90d83cdf39b40834b6c820b55c00364c042a3"
review_domain: "wiki"
case_type: "proposal"
review_status: "awaiting_review"
priority: "normal"
target: "Wiki/Concepts/vix-hedging-strategy.md"
candidate_origin: "ai"
proposed_note_type: "guide"
proposed_operation: "create"
review_lane: "standard"
reason_codes:
  - "REVIEW_REQUIRED"
  - "SOURCE_NEW"
  - "UNCERTAINTY_REVIEW_REQUIRED"
proposal_id: "proposal_17c9ecccf00384eb337b7850"
proposal_sha256: "28a2e6c9781010ef4a62a794341de83d56acf1771c37448843b5a66d4cdb34bc"
# llm-wiki:review-properties:end
type: Guide
knowledge_shape: "playbook"
tags:
  - "guide"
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
> The case study is retrospective and includes discretionary exits; current VIX pricing makes the example less practical, and the strategy is not suitable for every portfolio or market outlook.
>
> **Does this source-grounded guide belong in your Wiki?**
> **The librarian found a distinct, reusable guide**
> The source is a detailed case study/playbook for a two-component VIX hedge; a Guide page captures the setup, risk logic, management rules, and historical outcome for portfolio-risk decisions.
> **Uncertainty:** The case study is retrospective and includes discretionary exits; current VIX pricing makes the example less practical, and the strategy is not suitable for every portfolio or market outlook.
> Edit this proposed page directly if needed. Then use the review controls in Properties.
> Approval applies the exact page you reviewed after hashes and schema are checked again.

<details><summary>Advanced review details</summary>

- Case: `case_fefdf9c1a73f99ba4b64`
- Revision: `1`
- Reason: `REVIEW_REQUIRED, SOURCE_NEW, UNCERTAINTY_REVIEW_REQUIRED`
- Target: `Wiki/Concepts/vix-hedging-strategy.md`

</details>
<!-- llm-wiki:review-ui:end -->
# VIX hedging strategy

A two-component VIX hedge—a short call ladder plus 0.10-delta Doomsday calls—its risk/allocation logic, the 2019-2020 Pandemic Crash case study, and why post-pandemic pricing makes it less practical.

## Outcome

Protect a portfolio from short-term volatility spikes and extreme tail-risk events. The hedge has two trades: a VIX short call ladder and a long 0.10-delta VIX “Doomsday” call position. The ladder is ideally costless or defined-risk; the Doomsday calls are cheap tail insurance. This is one of many hedging approaches, not a cure-all.

It builds on the index definition in [[Wiki/Concepts/the-vix-index|The VIX index]].

## Process

1. Short call ladder: sell an at-the-money VIX call and use the credit to buy two out-of-the-money VIX calls with the same expiration. Ideally the extra calls sit inside the long leg of the first spread for earlier protection. Target expiration is about 120 days. Enter for a small credit or break-even, making it a costless hedge with defined risk. Initial risk is the difference between the short call and the closest long call times the number of spreads. Example: sell an $18 strike, buy a $28 inside call and a $30 call; net cost $0.00; the $10 spread width is the risk before any credit.

2. Doomsday Hedge: buy 0.10-delta VIX call options with about 120 days to expiration. They profit from a Black Swan-type tail event; if volatility rises by multiple standard deviations, profit potential is theoretically unlimited. They are meant for extreme events, so the likelihood of profit is low and no profit targets are set.

3. Management: remove hedges in parts when volatility spikes, just as they were added in two components. Set 1.5x profit-taking GTC orders on the inside long call of the short call ladder. Do not set profit targets for the Doomsday calls. The worst case is a slight VIX rise that settles near or between the long strikes—the “valley of death”—because volatility increased but not enough or not early enough to realize a profit. If volatility declines, the ladder can expire worthless for breakeven or a small credit; if volatility spikes early, the long calls can rise faster than the short loses.

4. Risk and allocation: maximum ladder risk is the spread width between the short and closest long call minus any credit; maximum Doomsday risk is the premium paid; combined maximum risk is the sum. A small allocation target could start around 0.25% per month, with recurring laddered monthly entries building roughly 1% overall allocation. The case study used entries on November 19, December 19, and January 24, 2020, with ladder risk of $555, $720, and $735 respectively and Doomsday purchases at $40/$45 and $40/$35 strikes. During the February-March 2020 sell-off, some inside legs were sold for profit, some Doomsday contracts were closed, and the final May Doomsday layer was sold for a large multiple of its cost. The total hedge was around 0.75% of capital before the crash; some legs were sold early, and some Doomsday contracts remained.

5. Post-pandemic: today's pricing makes the ladder wider and higher-risk and the Doomsday calls much more expensive ($80 strikes versus $35/$40 in the case study). The strategy may become practical again; watch pricing and P&L, look for cheaper entries, and consider other hedging approaches.

## Considerations

Hedging trades off risk and profitability: protecting a 10% drop is more expensive than protecting a 20% drop. There is no perfect hedge, and insurance costs money. Correlations tend to break down during volatility events, so diversification alone may not protect a portfolio. Risk-defined positions, a low overall allocation, and a VIX hedge performed well in the case study, but management is discretionary and some legs were sold early. The strategy is specific to VIX options and current market conditions; it is not investment advice, and the retrospective case study includes hindsight.

## Verification

Use payoff diagrams and explicit risk calculations. Track GTC orders and fills, review hedge allocation against portfolio capital, and test scenarios: VIX unchanged, a slight rise, an early sharp spike, and a prolonged high-volatility period. Compare post-pandemic pricing with the case study, and maintain the hedge before spikes rather than after.

## Limitations

The case study is retrospective and includes discretionary exits; current VIX pricing makes the example less practical, and the strategy is not suitable for every portfolio or market outlook.

## Related

- [[Wiki/Concepts/the-vix-index]]

## Sources

- [[Raw/Articles/Portfolio Hedging Strategy with VIX Options Case Study]]
