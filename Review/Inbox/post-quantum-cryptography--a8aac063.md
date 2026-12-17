---
# llm-wiki:review-properties:start
review_action: "none"
review_feedback: null
review_rationale: null
decision_scope: "current"
memory_preference: "default"
contradiction_resolution: null
projection_version: "1.2.0"
projection_sha256: "a609ea195727b9c0b9ccd6273508f61f73947a3527a5ec1192e84f2f153fd16b"
case_id: "case_832505d896c1a8aac063"
case_revision: 1
case_etag: "9df85c3730899c434df545e009a88e3be03e78a6385c7e89718b4e35b94c5581"
review_domain: "wiki"
case_type: "proposal"
review_status: "awaiting_review"
priority: "normal"
target: "Wiki/Concepts/post-quantum-cryptography.md"
candidate_origin: "ai"
proposed_note_type: "concept"
proposed_operation: "create"
review_lane: "standard"
reason_codes:
  - "REVIEW_REQUIRED"
  - "SOURCE_NEW"
  - "UNCERTAINTY_REVIEW_REQUIRED"
proposal_id: "proposal_bdc7004c1a5240036e56a374"
proposal_sha256: "99c6a75d9e4793f1f628e8e8075284bfa20b4ff5f575fffcf90729f9b4718961"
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
  - "[[Raw/Articles/What Is Post-Quantum Cryptography]]"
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
> No one knows if or when a cryptographically relevant quantum computer will arrive; PQC standards are relatively new, and the source does not cover implementation details, side channels, performance, or hybrid migration.
>
> **Does this source-grounded concept belong in your Wiki?**
> **The librarian found a distinct, reusable concept**
> The source explains NIST's PQC standards and the migration challenge; a Concept page gives cryptography/security work a durable standards and risk overview.
> **Uncertainty:** No one knows if or when a cryptographically relevant quantum computer will arrive; PQC standards are relatively new, and the source does not cover implementation details, side channels, performance, or hybrid migration.
> Edit this proposed page directly if needed. Then use the review controls in Properties.
> Approval applies the exact page you reviewed after hashes and schema are checked again.

<details><summary>Advanced review details</summary>

- Case: `case_832505d896c1a8aac063`
- Revision: `1`
- Reason: `REVIEW_REQUIRED, SOURCE_NEW, UNCERTAINTY_REVIEW_REQUIRED`
- Target: `Wiki/Concepts/post-quantum-cryptography.md`

</details>
<!-- llm-wiki:review-ui:end -->
# Post-quantum cryptography

What post-quantum cryptography is, how it differs from quantum cryptography, the first NIST standards and algorithm families, and why migration is urgent despite uncertainty about when a cryptographically relevant quantum computer will arrive.

## Definition

Post-quantum cryptography (PQC) uses algorithms that protect confidential information against both conventional computers and quantum computers. Current public-key cryptography often relies on problems such as factoring large numbers, which a sufficiently powerful quantum computer could solve. PQC instead uses math problems that experts believe are hard for both classical and quantum computers, including structured lattices and hash functions. NIST announced the first algorithms based on these families and released the first three finalized PQC standards in 2024. Four initial algorithms were selected: three based on structured lattices and one using hash functions; more algorithms remain under consideration.

## Mechanism

A quantum computer could sift through potential prime factors simultaneously rather than one by one, solving factoring-type problems exponentially faster and breaking current public-key schemes. PQC uses different mathematics—lattice and hash problems—believed hard for quantum computers. It supports general encryption and digital signatures. Standards aim to provide solutions for different situations and more than one algorithm per application in case one proves vulnerable. NIST's process began in 2015-2016, assessed 82 algorithms from 25 countries, identified a top 15, received 69 candidates, ran evaluation rounds, released drafts in 2023, and finalized standards in 2024 through an open, public process. PQC is different from quantum cryptography: PQC is a mathematical defense and can use old techniques such as elliptic curves, while quantum cryptography is based fundamentally on quantum physics. Both are expected to resist quantum attacks, but in different ways.

## Why it matters

Even if current encryption is not cracked immediately, an adversary can capture encrypted data and hold it for a future quantum computer—“harvest now, decrypt later.” Migration can take 10 to 20 years because organizations must build new algorithms into products and services. The timing of a cryptographically relevant quantum computer is unknown, with estimates ranging from years to decades and some predictions of less than 10 years. Qubits are fragile, and the field remains in its infancy. NIST encourages organizations to begin transitioning immediately; technology managers can inventory systems that use encryption, alert departments and vendors, and follow NCCoE migration guidance.

The broader migration synthesis is [[Wiki/Concepts/quantum-safe-migration-threats-and-standards|Quantum-safe migration: threats and standards]].

## Limitations

No one knows if or when a cryptographically relevant quantum computer will exist. PQC algorithms are relatively new, and the source does not cover implementation details, side channels, performance, or hybrid migration. Standards are not a complete guarantee, and quantum computing remains in its infancy. The article is an explanatory overview, not an implementation or procurement guide.

## Related

- [[Wiki/Concepts/quantum-safe-migration-threats-and-standards]]

## Sources

- [[Raw/Articles/What Is Post-Quantum Cryptography]]
