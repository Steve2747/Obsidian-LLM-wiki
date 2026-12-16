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

# Logjam — weak Diffie-Hellman and reused 1024-bit primes

**Sources:** `Raw/Articles/How is NSA breaking so much crypto - CITP Blog.md` (Nadia Heninger, CITP Blog explainer) and `Raw/Assets/imperfect-forward-secrecy.pdf` (Adrian, Bhargavan, Durumeric, Gaudry, Green, Halderman, Heninger, et al., *Imperfect Forward Secrecy: How Diffie-Hellman Fails in Practice*, CCS 2015). The article is an explainer of the paper's findings; the paper is the technical source.

## What Diffie-Hellman key exchange is

Diffie-Hellman (DH) key exchange lets two parties agree a shared secret over a public channel, without ever sending the secret itself. Its security rests on the assumed difficulty of the **discrete logarithm problem** in a particular prime group: given a generator and a result, it should be infeasible to recover the exponent. DH is the main key-exchange mechanism in **SSH** and **IPsec**, and a popular option in **TLS**.

## The core problem: standardized, reused primes

Security is only as strong as the specific prime group in use. When one fixed or standardized group is reused across millions of independent servers, an attacker can perform **one enormous precomputation** for that group and then break every individual connection that uses it very cheaply. A single one-time investment is amortized across a vast target set — which is what makes "a few hundred million dollars" a plausible state-level budget rather than a fantasy.

## Logjam: the 512-bit / export-grade case

TLS supported legacy **"export-grade"** DH using 512-bit primes — well within reach of number-field-sieve discrete-log cryptanalysis. The authors implemented the number field sieve and found that after roughly a **week-long precomputation** for a specified 512-bit group, they could compute arbitrary discrete logs in that group in about **a minute**. Findings:

- **82%** of vulnerable servers used a single 512-bit group, letting them compromise connections to **7% of the Alexa Top Million HTTPS sites**.
- Major browsers began changing to reject short groups in response.

## The 1024-bit case (the plausible nation-state one)

The paper extends to 768- and 1024-bit groups and concludes that even 1024-bit computations are **plausible given nation-state resources**. A small number of fixed or standardized groups are used by millions of servers; performing precomputation for a single 1024-bit group would allow passive eavesdropping on **18% of popular HTTPS sites**, and a second group would allow decryption of traffic to **66% of IPsec VPNs and 26% of SSH servers**. The hardware cost to perform the 1024-bit linear algebra in one year is plausibly on the order of **hundreds of millions of dollars** — against a FY2012 U.S. Consolidated Cryptologic Program budget of **$10.5 billion**, and a 2013 budget request that prioritized "groundbreaking cryptanalytic capabilities to defeat adversarial cryptography and exploit internet traffic" (with a notable $100M increase). A close reading of published NSA leaks is said to be consistent with the agency having achieved such a VPN break.

## The NSA framing (Bamford / Snowden / the paper)

Years of rumor preceded the paper: a 2012 Wired article quoting former NSA officials of a "computing breakthrough" that gave them the ability to crack current public encryption, and Snowden-document hints at infrastructure to intercept and decrypt VPN traffic and to decrypt some HTTPS/SSH on demand. The CCS 2015 paper is presented as the technical answer to the mystery. The authors argue the DH break fits the known technical details about large-scale decryption better than competing explanations (e.g., a break in AES), while cautioning they **cannot prove for certain** that NSA is doing this. Context: an NSA budget on the order of **$10 billion a year**, with over **$1 billion** to computer network exploitation, and suspicion that NSA pushed a flawed random-number generator (Dual_EC_DRBG) into standards. The paper also notes that the most widely supported NIST-specified ECDH curves are under scrutiny over NSA influence on their design, despite no known or suspected weaknesses.

## Why it matters across domains

This is a **risk item** that is not confined to one domain — it is a general property of how digital systems protect data in transit, and it shows up in each of the areas this wiki tracks:

- **Investing.** Financial institutions, exchanges, and market-data services depend on TLS/DH (and related public-key crypto) to protect transactions, quotes, and communications. A capability to passively decrypt large classes of VPN/HTTPS traffic is a systemic confidentiality risk for the financial sector, and the paper's cost estimates are the kind of figure that frames whether a state actor could plausibly target it.
- **Bitcoin.** Bitcoin's security rests on **elliptic-curve digital signatures (ECDSA over secp256k1)**, not on Diffie-Hellman key exchange, so Logjam does not directly break bitcoin. The relevant overlap is the broader theme: reliance on standardized, widely-shared elliptic-curve parameters, and the scrutiny of NIST-specified curves. (The dominant long-term cryptographic risk to bitcoin is quantum computing, a separate problem; the ECC-migration advice in the paper is context, not a bitcoin-specific fix.)
- **Computers.** More generally, the finding is about the fragility of **standardized, reused cryptographic parameters** across the installed base of internet protocols — SSH, IPsec, TLS — and the amortization that makes one precomputation attack mass-scale. It is a reference point for why crypto agility and avoidance of hardcoded/shared parameters matter for any computing system.

## Current state of knowledge / conclusion

The authors conclude that **moving to stronger key-exchange methods should be a priority for the Internet community**, and recommend transitioning to **elliptic curves** where possible — calling this the most effective long-term solution. NIST-specified ECDH curves remain under scrutiny; new curves such as **Curve25519** are being standardized by the IRTF for use in internet protocols. Browsers began rejecting short/export groups. No break of 2048-bit+ groups is claimed; the risk is concentrated in reused 512/1024-bit groups.

## Open questions and uncertainty

- **Attribution is inference.** The NSA link rests on a "close reading" of leaks and is described as *consistent with* such a break, not proven. The paper's own framing is that the DH break "fits the known technical details… better than any competing explanation."
- **The figures are dated.** The cost and scale estimates are 2015-era, order-of-magnitude numbers; hardware and cryptanalysis progress quickly, so the 1024-bit assessment should be re-read as a snapshot, not a current forecast.
- **Scope.** The attack targets DH key exchange in specific protocols and configurations; it is not a general break of all public-key cryptography, and it does not address symmetric ciphers like AES.

## Related concepts

[[strike-bitcoin-lightning]] · [[computer-hardware-reference]] · [[risk]] · [[investment-thesis]]

## Sources

- `Raw/Articles/How is NSA breaking so much crypto - CITP Blog.md` — explainer (Heninger).
- `Raw/Assets/imperfect-forward-secrecy.pdf` — primary paper (CCS 2015).
