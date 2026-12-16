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

# Post-Quantum Cryptography (PQC)

**Source:** `Raw/Articles/What Is Post-Quantum Cryptography.md` — NIST, "What Is Post-Quantum Cryptography?" (created 2024-08-13, updated 2026-02-27). This is a program overview written for a general audience; see Open questions.

## What post-quantum encryption algorithms are

Encryption protects confidential electronic information — from email to medical records and financial statements — from unauthorized viewers. For decades those algorithms have been strong enough to resist attacks using conventional computers. A new class of device under development, the **quantum computer**, could break them, rendering our electronic secrets vulnerable to discovery.

**Post-quantum (PQ) encryption algorithms** are designed to stave off attacks by *both* the conventional computers we know today and the quantum computers of tomorrow. They are built on mathematical problems that experts believe will be hard to solve for quantum and classical computers alike.

## What quantum computing is, and the threat

A quantum computer draws on the quantum world's counterintuitive properties — enabling a bit of data to act as both 0 and 1 at once (a **qubit**) — to make calculations that would be difficult or impossible on a conventional computer. A sufficiently powerful quantum processor could sift through many potential solutions simultaneously and zero in on the correct answer very quickly.

Today's encryption often relies on the difficulty of **factoring large numbers** (multiplying two large primes is easy; reversing it is not — for large numbers a conventional computer is estimated to need billions of years). A capable quantum computer could sift through the potential prime factors simultaneously, solving the puzzle in **days or even hours** instead. Experts call such a machine a **"cryptographically relevant" quantum computer** — one that could put everything from state secrets to bank account information at risk.

Practical hurdles remain: qubits are **fragile** (the slightest disturbance can corrupt them and create errors before an operation completes), and machines with **many thousands of qubits** will be needed. When such a computer will appear is unknown — estimates range from a few years to a few decades, and some think it may be possible in less than 10 years. It is also an open question how formidable quantum computers can ultimately become.

## How PQC works — the math

To counter the threat, the worldwide community must retire current algorithms and adopt methods based on problems that are hard for *both* conventional and quantum computers. PQC algorithms serve the two main jobs encryption does: **general encryption** (protecting information such as passwords across a public network) and **digital signatures** (identity authentication).

Of the four algorithms NIST selected as initial standards, **three are based on structured lattices** and **the fourth uses hash functions**. Instead of factoring large numbers, these use other mathematics (lattice and hash problems) believed hard for both computer types. Additional algorithms are still under consideration for general encryption, and NIST provides more than one algorithm per kind of application in case one proves vulnerable. NIST has developed technical standards to put these into practice, aimed at different situations and deployable across devices from large computers and smartphones to smart cards, IoT appliances, and microchips.

## Why act now — "harvest now, decrypt later"

No one knows when or even if a cryptographically relevant quantum computer will appear, but the potential threat is great enough to prepare now — for two reasons:

1. **Migration is slow.** Historically it has taken **10 to 20 years** from when a new algorithm is standardized until it is fully integrated into information systems, because companies must build it into the products and services people use daily. Predictions for a quantum computer vary widely and some put it under 10 years — so the migration can outlast the threat arriving.
2. **"Harvest now, decrypt later."** Some secrets stay valuable for years. An adversary that cannot break today's encryption now may still capture encrypted data and keep it, hoping a quantum computer will break it later. This is a key reason to begin encrypting with post-quantum techniques as soon as possible.

## How NIST designed and selected the algorithms

NIST has developed encryption algorithms for 50 years through an open process bringing together industry, government, and academia, and develops guidance by involving the public. Its mission is standards that prove broadly useful — adopted by federal agencies and released for free public use, not for a single company or group.

- **2015:** NIST initiated selection and standardization of quantum-resistant algorithms.
- **2016:** the PQC project was kicked off; later that year NIST formally asked the world's experts for algorithms intractable to both classical and quantum computers. About a year later, dozens of countries had submitted **69 candidate algorithms** that cleared NIST's bar.
- NIST released the 69 candidates for public analysis and cracking; multiple rounds of evaluation by the world's best cryptographers — considering performance on everything from large machines and smartphones to power-limited devices — reduced the field.
- NIST assessed **82 algorithms from 25 countries**; the **top 15** were identified with global cryptographers' help, categorized into finalists and alternatives, with draft standards released in **2023**.
- **2024:** NIST released the **first three finalized PQC standards** incorporating the initial algorithms, and encouraged organizations to begin transitioning immediately so data remains secure in the quantum era. (Dustin Moody, who heads the PQC standardization project, is quoted encouraging immediate transition.)

To get ready, technology managers can **inventory their systems** for applications that use encryption (which will need replacing before a relevant quantum computer appears) and **alert their tech departments and vendors** about the upcoming change. Migration guidance and involvement opportunities are on NIST's National Cybersecurity Center of Excellence (NCCoE) project page.

## PQC vs. quantum cryptography

Though the names sound alike, they are very different:

- **Post-quantum cryptography (PQC)** is a defense against potential cyberattacks from quantum computers. Its algorithms are based on mathematical techniques that can be very old — elliptic curves, for instance, trace their history back to ancient Greek times.
- **Quantum cryptography** is based fundamentally on **quantum physics** (20th-century origins), using quantum mechanics' counterintuitive properties to create new forms of secure encryption. Like PQC, it is expected to resist quantum-computer attacks, but by a different mechanism.

## What to do now

- We already have post-quantum encryption algorithms ready for use; the first three finalized PQC standards were released in 2024.
- **Inventory** your systems for applications that use encryption, which will need replacement before a cryptographically relevant quantum computer appears.
- **Alert** your tech department and vendors about the upcoming change, and begin transition to the new standards.
- For migration guidance and to get involved in developing it, see NIST's NCCoE project page.

## Open questions and uncertainty

- **Timing is unknown.** No one knows when — or whether — a quantum computer powerful enough to threaten current encryption will appear. Estimates range from a few years to a few decades; some suggest less than 10 years. It is also unresolved how formidable quantum computers can ultimately become.
- **Not everything is finalized.** Additional algorithms are still under consideration; this page reflects the initial set and the 2024 standards.
- **Source scope.** This is a NIST program overview for a general audience. It does not provide algorithm parameters, security levels, or detailed migration timelines (beyond the 10–20 year historical figure); treat it as NIST's stated position on the program, not a cryptographic implementation guide.

## Related concepts

[[logjam-weak-diffie-hellman]] · [[risk]]

## Sources

- `Raw/Articles/What Is Post-Quantum Cryptography.md` — NIST, "What Is Post-Quantum Cryptography?" (created 2024-08-13, updated 2026-02-27).
