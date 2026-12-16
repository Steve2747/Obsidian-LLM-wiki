---
type: llm-wiki-review
status: applied
decision: approve
revision: 1
operation: create
target: concepts/post-quantum-cryptography.md
sources:
  - Raw/Articles/What Is Post-Quantum Cryptography.md
summary: NIST's plain-language guide to post-quantum cryptography — why quantum computers threaten current encryption, the four initial algorithms, "harvest now, decrypt later," and why migration starts now.
---

# Proposed Wiki change

## What will change

Create one new **concept** page, `concepts/post-quantum-cryptography.md`, synthesizing a single source: NIST's FAQ **"What Is Post-Quantum Cryptography?"** (nist.gov, created 2024-08-13, updated 2026-02-27). It is the authoritative plain-language overview of PQC: the threat (quantum computers breaking current factorization-based encryption), the initial algorithm set, why migration begins before a cryptographically relevant quantum computer exists, and the PQC-vs-quantum-cryptography distinction.

This is a distinct topic from `logjam-weak-diffie-hellman.md` (that page is about a specific weakness in Diffie-Hellman key exchange; this one is about the broader quantum-threat response and algorithm standardization). The new page will cross-link to the Logjam page, and both live in the existing **Digital Security and cryptography** index section — no schema or index-section change is needed.

## Proposed content

Frontmatter (exact):

```yaml
---
title: Post-Quantum Cryptography (PQC)
created: 2026-12-06
updated: 2026-12-06
type: concept
tags: [security]
sources:
  - Raw/Articles/What Is Post-Quantum Cryptography.md
summary: NIST's plain-language guide to post-quantum cryptography — why quantum computers threaten current encryption, the four initial algorithms, "harvest now, decrypt later," and why migration starts now.
---
```

Sections to draft (all from the source):

- **What post-quantum encryption algorithms are.** Encryption protects confidential data (email, medical, financial) from unauthorized viewers; today's algorithms resist conventional computers, but a sufficiently powerful quantum computer could break them. PQC algorithms are designed to resist *both* classical and quantum attacks.
- **What quantum computing is / the threat.** Quantum computers exploit quantum superposition (a bit as 0 and 1 at once) to sift many solutions at once, solving certain problems exponentially faster. A "cryptographically relevant" quantum computer could factor large numbers in days/hours instead of billions of years, exposing state secrets and bank data. Qubits are fragile (disturbances cause errors), and machines need many thousands; timing is unknown (years to decades; some suggest <10 years).
- **Why PQC works — the math.** Today's reliance on factoring large primes; PQC instead uses problems hard for both classical and quantum computers — **structured lattices** (3 of the 4 initial algorithms) and **hash functions** (the 4th). NIST has **4 initial algorithms** selected; more are under consideration, and there are multiple algorithms per use case so one failure isn't fatal. Two tasks: general encryption and digital signatures.
- **Why act now — "harvest now, decrypt later."** Adversaries can capture and store encrypted data today, decrypting it later with a quantum computer. Plus migration from standardization to full deployment historically takes **10–20 years** (building into products/services), which can exceed the time until a relevant quantum computer appears.
- **How NIST selected the algorithms.** 2015 initiative; 2016 project kickoff and public call; **69 candidates** submitted; assessed **82 algorithms from 25 countries**, top 15 identified; draft standards 2023; first **three finalized PQC standards released 2024**; organizations encouraged to transition immediately. NIST emphasizes open, public process and broad (not single-company) utility; standards released for free public use and adopted by federal agencies.
- **PQC vs. quantum cryptography.** Distinguish: PQC = mathematical defense (can use very old math, e.g. elliptic curves); quantum cryptography = physics-based (quantum mechanics), also expected quantum-resistant but by a different mechanism.
- **What to do now.** Inventory systems/applications that use encryption; alert tech departments and vendors; begin transition to the finalized standards; learn migration guidance via NIST NCCoE.
- **Open questions / uncertainty.** Exact timing of a cryptographically relevant quantum computer is unknown (could be never, or <10 years); not all algorithms are finalized; the article is a NIST program overview (authoritative on NIST's process/standards, but not a cryptographic tutorial).
- **Cross-links:** [[logjam-weak-diffie-hellman]] (adjacent key-exchange/crypto-security topic).

## Evidence and uncertainty

- All factual claims (4 algorithms, 3 lattice + 1 hash, 69 candidates, 82 algorithms/25 countries, top 15, 2024 standards, 10–20 year migration, harvest-now-decrypt-later) are drawn directly from the NIST article.
- Uncertainty: the article is a program overview written for a general audience — it does not give algorithm parameters, security levels, or migration timelines beyond the 10–20 year historical figure. Timing of a relevant quantum computer is explicitly unknown.
- Single-source page: the article is the sole source, so no synthesis conflicts; treat as NIST's stated position.

## Applied
Approved and created 2026-12-06: concepts/post-quantum-cryptography.md, filed under the existing 'Digital Security and cryptography' section as requested.

## Human feedback
Approved — applied under the Digital Security and cryptography topic.
