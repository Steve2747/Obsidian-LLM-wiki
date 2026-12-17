---
# llm-wiki:review-properties:start
review_action: "none"
review_feedback: null
review_rationale: null
decision_scope: "current"
memory_preference: "default"
contradiction_resolution: null
projection_version: "1.2.0"
projection_sha256: "aba3bd5e64f659bbe347f79d44f7a442f5300f410845c8bf4fe5f0084c72b10c"
case_id: "case_847150ff88cf027137a9"
case_revision: 1
case_etag: "f255d6d0af661b6e2359350943691f8a8d1ec90572b09a02c3ffd67318498543"
review_domain: "wiki"
case_type: "proposal"
review_status: "awaiting_review"
priority: "normal"
target: "Wiki/Concepts/weak-diffie-hellman-and-state-level-decryption.md"
candidate_origin: "ai"
proposed_note_type: "concept"
proposed_operation: "create"
review_lane: "standard"
reason_codes:
  - "REVIEW_REQUIRED"
  - "SOURCE_NEW"
  - "UNCERTAINTY_REVIEW_REQUIRED"
proposal_id: "proposal_7438b36625a4d2aeef7e47eb"
proposal_sha256: "282c3620615091f76386a4486142b6a2ef65f0872f11365092aadb9c45769d1a"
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
  - "[[Raw/Articles/How is NSA breaking so much crypto - CITP Blog]]"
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
> The NSA attack is a hypothesis, not proof; the estimates are conservative and the source does not demonstrate that the agency is performing this attack.
>
> **Does this source-grounded concept belong in your Wiki?**
> **The librarian found a distinct, reusable concept**
> The source explains a concrete cryptanalytic weakness and its state-level implications; a Concept page captures the mechanism and caveats for cryptography/security work.
> **Uncertainty:** The NSA attack is a hypothesis, not proof; the estimates are conservative and the source does not demonstrate that the agency is performing this attack.
> Edit this proposed page directly if needed. Then use the review controls in Properties.
> Approval applies the exact page you reviewed after hashes and schema are checked again.

<details><summary>Advanced review details</summary>

- Case: `case_847150ff88cf027137a9`
- Revision: `1`
- Reason: `REVIEW_REQUIRED, SOURCE_NEW, UNCERTAINTY_REVIEW_REQUIRED`
- Target: `Wiki/Concepts/weak-diffie-hellman-and-state-level-decryption.md`

</details>
<!-- llm-wiki:review-ui:end -->
# Weak Diffie-Hellman and state-level decryption

How reused Diffie-Hellman primes can let an adversary crack one prime once and then decrypt many connections, plus the evidence and limits of the NSA hypothesis.

## Definition

Diffie-Hellman key exchange lets a client and server agree on a shared secret using a large prime number with a particular form. Many applications use standardized or hard-coded primes. The weakness is that an adversary can perform a single enormous computation to crack a particular prime, then easily break any individual connection that uses that prime.

## Mechanism

For the most common 1024-bit Diffie-Hellman strength, a special-purpose machine costing a few hundred million dollars could crack one prime per year, according to conservative estimates. Because a handful of primes are widely reused, a one-time investment could pay off across many connections. Breaking a single common 1024-bit prime could allow passive decryption of connections to two-thirds of VPNs and a quarter of all SSH servers globally; a second prime could allow eavesdropping on nearly 20% of the top million HTTPS websites. The leaked 2013 NSA Black Budget request, with a budget on the order of $10 billion a year and over $1 billion for computer network exploitation, makes such an investment plausible. Snowden documents describe VPN decryption infrastructure that intercepts connections and passes data to supercomputers; the design collects data needed for a Diffie-Hellman attack but not for an AES/symmetric break. The authors cannot prove NSA is doing this, but the proposed break fits known technical details better than competing explanations. Other large governments could implement similar attacks. A defensive response is to transition to elliptic curve cryptography, which is not known to suffer from this loophole; however, such recommendations tend to go unheeded, and the security community is wary of taking NSA recommendations at face value after apparent efforts to backdoor cryptographic standards such as Dual_EC_DRBG.

## Why it matters

Weak Diffie-Hellman use is widespread in standards and implementations, and it will take many years to fix. The vulnerability is indiscriminate: it affects everyone's security, including citizens and companies. It illustrates the tension between intelligence collection and defending computer security, and it shows how a one-time massive computation can protect against many later connections.

The broader cross-source migration synthesis is [[Wiki/Concepts/quantum-safe-migration-threats-and-standards|Quantum-safe migration: threats and standards]].

## Limitations

The NSA explanation is a hypothesis, not proof; the estimates are conservative; specific targets may use software, hardware, or software implants; and the attack targets Diffie-Hellman, not AES or other symmetric cryptography. The source is a research blog post summarizing a paper, not a formal proof. The evidence is inferential, and the authors explicitly say they cannot prove NSA is performing the attack.

## Related

- [[Wiki/Concepts/quantum-safe-migration-threats-and-standards]]

## Sources

- [[Raw/Articles/How is NSA breaking so much crypto - CITP Blog]]
