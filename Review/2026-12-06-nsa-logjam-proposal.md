---
type: llm-wiki-review
status: applied
decision: approve
revision: 1
operation: create
target: concepts/logjam-weak-diffie-hellman.md
sources:
  - Raw/Articles/How is NSA breaking so much crypto - CITP Blog.md
  - Raw/Assets/imperfect-forward-secrecy.pdf
summary: The Logjam attack and why reused 1024-bit Diffie-Hellman primes are a state-level risk, and why elliptic curves are the fix.
---

# Proposed Wiki change

## What will change

Create one new **concept** page on the Logjam attack / weak Diffie-Hellman (DH) problem, synthesized from two sources on the same topic:

1. A CITP Blog explainer by Nadia Heninger ("How is NSA breaking so much crypto?") — the plain-language framing and the NSA-budget/backdoor context.
2. The primary research paper, *Imperfect Forward Secrecy: How Diffie-Hellman Fails in Practice* (Adrian, Bhargavan, Durumeric, Gaudry, Green, Halderman, Heninger, et al., CCS 2015) — the technical source of the attack, the concrete numbers, and the recommendations.

One page per topic (not per file): the article is essentially an explainer of the same paper, so a single concept page sourced from both is the right unit. **This is off the wiki's current domains** (finance, bitcoin/payments, AI-agent setup, sailboat, markets). It is a computer-security reference, so the proposal below recommends a small new **Security & cryptography** section (and a `security` tag) rather than forcing it into an unrelated section — see the note at the end. If you'd rather fold it into an existing section or skip it, say so and I'll adjust before applying.

## Proposed content

Frontmatter (exact):

```yaml
---
title: Logjam — weak Diffie-Hellman and reused 1024-bit primes
created: 2026-12-06
updated: 2026-12-06
type: concept
tags: [security, research]
sources:
  - Raw/Articles/How is NSA breaking so much crypto - CITP Blog.md
  - Raw/Assets/imperfect-forward-secrecy.pdf
summary: The Logjam attack and why reused 1024-bit Diffie-Hellman primes are a state-level risk, and why elliptic curves are the fix.
---
```

Sections to draft:

- **What DH key exchange is** — how two parties agree a shared secret over a public channel; the mechanism it powers (SSH, IPsec, and a popular option in TLS); why "discrete log is hard" is the security assumption.
- **The core problem: standardized, reused primes.** Security rests on the difficulty of discrete logs in a *specific* prime group. When one fixed/standardized group is reused across millions of servers, a single one-time precomputation breaks every server that uses it — the attacker amortizes an enormous one-off cost across a huge target set.
- **Logjam (the 512-bit / export-grade case).** TLS "export-grade" DH used 512-bit primes, well within reach of number-field-sieve discrete-log cryptanalysis. After ~a week-long precomputation for a chosen 512-bit group, arbitrary discrete logs in that group take ~a minute. Findings: 82% of vulnerable servers used a single 512-bit group, letting the authors compromise connections to 7% of the Alexa Top Million HTTPS sites; browsers began rejecting short groups.
- **The 1024-bit case (the plausible nation-state one).** Even at 1024 bits the computations are judged plausible for state-level resources. A small number of fixed/standardized groups are used by millions of servers; precomputation for one 1024-bit group would allow passive eavesdropping on 18% of popular HTTPS sites, and a second group would allow decryption of traffic to 66% of IPsec VPNs and 26% of SSH servers. Hardware cost for the 1024-bit linear algebra is on the order of hundreds of millions of dollars per year — against a FY2012 U.S. Consolidated Cryptologic Program budget of $10.5B, and a 2013 request that prioritized "groundbreaking cryptanalytic capabilities" (with a notable $100M increase). A close reading of NSA leaks is said to be consistent with having achieved such a VPN break.
- **The article's framing (Bamford / Snowden / the paper).** Years of rumor (2012 Bamford piece quoting former NSA officials of a "computing breakthrough"), Snowden-document hints at VPN interception and on-demand HTTPS/SSH decryption; the CCS 2015 paper is presented as the technical answer to the mystery. The authors argue the DH break fits the known technical details better than competing explanations (e.g., a break in AES), while cautioning they cannot *prove* NSA is doing it. Context: NSA budget on the order of $10B/year with >$1B to computer network exploitation; suspicion that NSA pushed a flawed random-number generator (Dual_EC_DRBG) into standards.
- **Why it matters / the defense.** Reused standardized primes convert a huge one-time attack into mass decryption; the problem is indiscriminate (hits everyone). Remedies: move to elliptic-curve DH/ECDH (and Curve25519, being standardized by the IRTF) where possible — the authors call this the most effective long-term fix; reject short/export groups; avoid reused parameters. Note NIST-specified ECDH curves are themselves under scrutiny over NSA influence, though no known weakness.
- **Open questions / uncertainty.**
  - The NSA-attribution is inference ("consistent with," "fits better than"), not proof.
  - The cost/scale figures are 2015 estimates and date quickly; they are order-of-magnitude, not precise.
  - No claimed break of 2048-bit+ groups; the risk is concentrated in reused 1024/512-bit standardized groups.
- **Cross-links:** note that few natural in-vault targets exist for this topic (it sits outside current domains). See the domain note below.

## Evidence and uncertainty

- All concrete figures (82% / 7%, 18% / 66% / 26%, ~1 week → ~1 minute, hundreds of millions of dollars, $10.5B / $10B / $1B / $100M) are drawn directly from the paper; the article echoes and contextualizes them.
- Uncertainty: NSA attribution is inferential; 2015 cost/scale estimates are dated; the article is a security-research explainer (author is a coauthor of the paper), so treat its framing as informed by the primary source rather than independent.
- The paper is the authoritative technical source; the article adds the policy/budget/narrative layer. No direct conflict between them.

## Domain / tag note (your call)

- The page is outside the wiki's existing domains. Recommendation: create a **Security & cryptography** section in `index.md` and a `security` tag (added to the SCHEMA.md taxonomy), keeping this as the first page there.
- Cross-linking: the schema's "minimum 2 outbound links" is awkward for a standalone security reference with few natural in-vault neighbors. Options: (a) new domain + accept a near-standalone page (flag the link rule), or (b) fold it under "AI agent & computer" as a computer-security reference. I'll follow your choice on apply.

## Applied
Approved and created 2026-12-06: concepts/logjam-weak-diffie-hellman.md (new 'Digital Security and cryptography' index section). PDF captured to Raw/Assets/imperfect-forward-secrecy.pdf.

## Human feedback
Approved — applied, with new section and cross-domain risk note as requested.
