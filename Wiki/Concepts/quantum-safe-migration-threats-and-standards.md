---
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
verified:
  - by: "human:human"
    at: "2026-12-18T00:47:28Z"
    decision: "decision_6489dad9793795a26ed1ef1a"
---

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
