---
# llm-wiki:review-properties:start
review_action: "none"
review_feedback: null
review_rationale: null
decision_scope: "current"
memory_preference: "default"
contradiction_resolution: null
projection_version: "1.2.0"
projection_sha256: "d04b0144e0c862076aa29362c802650357c357639aeb75541ae0bfc8aee2d5aa"
case_id: "case_a29c01d216d195b9cf42"
case_revision: 1
case_etag: "cd3bc19942cde7adcb6deff13387fc76667482d671de5924f9666b2e1b193dab"
review_domain: "wiki"
case_type: "proposal"
review_status: "awaiting_review"
priority: "normal"
target: "Wiki/Concepts/quantum-safe-migration-threats-and-standards.md"
candidate_origin: "ai"
proposed_note_type: "guide"
proposed_operation: "create"
review_lane: "contextual"
reason_codes:
  - "REVIEW_REQUIRED"
  - "SOURCE_NEW"
  - "UNCERTAINTY_REVIEW_REQUIRED"
proposal_id: "proposal_0f621772e462761f8ec03555"
proposal_sha256: "44ef421e3729a748a77f6584819e6996fa0d54ac68160483b0b3bb9e3f0a12de"
# llm-wiki:review-properties:end
type: Guide
knowledge_shape: "decision_framework"
tags:
  - "guide"
topics:
  []
status: seed
created: "2026-12-17"
updated: "2026-12-17"
sources:
  - "[[Raw/Articles/How is NSA breaking so much crypto - CITP Blog]]"
  - "[[Raw/Articles/What Is Post-Quantum Cryptography]]"
source_count: 2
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
> The synthesis combines a hypothesis (NSA weak-DH use) with standards guidance; it should not be read as proof that NSA is performing the attack or that PQC migration is complete.
>
> **Does this source-grounded guide belong in your Wiki?**
> **The librarian found a distinct, reusable guide**
> The two cryptography sources share a quantum/state-level threat theme; a synthesis Guide connects the weak-DH vulnerability, the NSA hypothesis, the PQC standards, and the long migration timeline without replacing the focused Concept pages.
> **Uncertainty:** The synthesis combines a hypothesis (NSA weak-DH use) with standards guidance; it should not be read as proof that NSA is performing the attack or that PQC migration is complete.
> Edit this proposed page directly if needed. Then use the review controls in Properties.
> Approval applies the exact page you reviewed after hashes and schema are checked again.

<details><summary>Advanced review details</summary>

- Case: `case_a29c01d216d195b9cf42`
- Revision: `1`
- Reason: `REVIEW_REQUIRED, SOURCE_NEW, UNCERTAINTY_REVIEW_REQUIRED`
- Target: `Wiki/Concepts/quantum-safe-migration-threats-and-standards.md`

</details>
<!-- llm-wiki:review-ui:end -->
# Quantum-safe migration: threats and standards

A synthesis of why weak Diffie-Hellman and future quantum computers threaten current cryptography, how NIST's PQC standards respond, and how organizations should think about migration timing and priorities.

## Outcome

Connect the two cryptography sources: weak Diffie-Hellman is a concrete, widespread implementation vulnerability that state-level attackers could exploit, while [[Wiki/Concepts/post-quantum-cryptography|post-quantum cryptography]] is the standards-based response to a future cryptographically relevant quantum computer. Migration is a long-term, risk-prioritized effort, not a single switch.

## Process

1. Assess exposure: inventory encrypted data and systems, especially long-lived secrets and VPN/SSH/HTTPS paths; identify where Diffie-Hellman, RSA, or ECC is used; prioritize data with long confidentiality lifetimes because of harvest-now-decrypt-later.

2. Understand the threat: weak DH primes can be cracked once and then break many connections; a cryptographically relevant quantum computer could break current public-key algorithms. The NSA source describes a hypothesized state-level capability and Black Budget context; PQC standards from NIST (2024) provide lattice- and hash-based algorithms for encryption and signatures.

3. Choose a migration path: use crypto-agility, hybrid/PQC transitions where appropriate, inventory and alert vendors, and follow NIST/NCCoE guidance. Design for algorithm agility and fallback options; do not rely on a single algorithm; plan for 10-20 year integration.

4. Manage uncertainty: CRQC timing is unknown, PQC standards are relatively new, and the NSA hypothesis is unproven. Specific targets may use other methods. Phase migration, monitor guidance, and revisit assumptions.

## Considerations

The two sources have different scopes and confidence. Weak DH is a real-world implementation vulnerability with a plausible state-level attack; PQC standards are finalized but deployment is hard. The NSA source is a hypothesis, not proof; PQC migration is broad and costly. Consider correlation with other cryptographic risks, the tension between intelligence collection and defense, and the complicated trust around NSA recommendations (for example, Dual_EC_DRBG). Use multiple algorithms or hybrid approaches where possible, and avoid overstating certainty.

## Verification

Track NIST/NCCoE guidance and algorithm updates, inventory migration progress, test crypto-agility, and monitor CRQC estimates. Compare weak-DH remediation (avoiding shared/standardized primes and using ECC/modern curves) with the PQC transition, and audit long-lived data. Review assumptions as new standards or estimates appear.

## Limitations

The synthesis combines a hypothesis (NSA weak-DH use) with standards guidance; it should not be read as proof that NSA is performing the attack or that PQC migration is complete.

## Related

- [[Wiki/Concepts/weak-diffie-hellman-and-state-level-decryption]]
- [[Wiki/Concepts/post-quantum-cryptography]]

## Sources

- [[Raw/Articles/How is NSA breaking so much crypto - CITP Blog]]
- [[Raw/Articles/What Is Post-Quantum Cryptography]]
