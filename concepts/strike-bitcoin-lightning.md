---
title: Strike — sending money anywhere via Bitcoin Lightning
created: 2026-12-03
updated: 2026-12-03
type: concept
tags: [bitcoin, payments]
sources:
  - Raw/Youtube/Strike - Send Payments To Anyone In The World For Free (Full Tutorial) 1.md
summary: Strike is a Bitcoin Lightning payments app — send/receive to anyone for free, instant settlement, with on-chain fallback for larger amounts.
---

# Strike — sending money anywhere via Bitcoin Lightning

**Source:** `Raw/Youtube/Strike - Send Payments To Anyone In The World For Free (Full Tutorial) 1.md` — BTC Sessions (Ben), 2021-06-21.

Strike is a payments app that lets you send money to anyone in the world for free. It uses the **Bitcoin Lightning Network** for instant, low-cost transfers, and works both between Strike users and with anyone who has a Bitcoin wallet (Lightning or on-chain).

> **Source caveat:** this is a 2021 promotional tutorial that includes affiliate/sponsor links. The UI and feature set have likely changed since recording — treat the flows as illustrative, not a current walkthrough.

## The core mechanic

- Strike holds a **local fiat balance** (e.g. US dollars), not bitcoin.
- When you receive bitcoin (from a Lightning invoice or an on-chain transaction), it is **instantly converted to your local fiat** the moment it arrives — you're holding dollars, not BTC.
- When you send to a bitcoin wallet, the reverse happens: dollars are converted to bitcoin and sent.
- This makes it a seamless BTC ⇄ fiat rail: you interact with people as if moving money, while bitcoin moves underneath.

## Setting up the app

- Sign up with **email** (texted a confirmation code), then **username, location, phone number, name, date of birth**, and ID if you have it.
- Some details **vary by jurisdiction**. At the time of recording, bank-account linking was available in the US (via **Plaid**); elsewhere it may not be.
- A bank account / debit card can be added under **Profile → Payment methods** to fund withdrawals/deposits (Plaid login).

## The app interface (three tabs)

| Tab | What it holds |
|---|---|
| **Home** | Your fiat balance; list of recent contacts; **Request** and **Pay** buttons |
| **Activity** (clock icon) | Transaction history — who paid/requested, notes, whether it was a Strike-to-Strike or external payment |
| **Profile** | Invite code, **Deposit / Withdraw** (bank-linked), settings and limits |

## Receiving money — three ways

1. **Request from a Strike user** — from Home, tap **Request**; search a contact (or type a username), set an amount, add an optional note, and send. They get a notification to approve; on approval you're notified and the funds land in your balance.
2. **Lightning invoice** — tap **Request**, tap the **Bitcoin "b"**, choose an amount (optionally a note), then tap the **QR code**. You get a Lightning invoice you can share as a QR code or copied string with anyone, via any app. The payer can use any Lightning wallet. On receipt it's **instantly converted to your fiat balance**.
3. **On-chain Bitcoin address** — same flow but for larger amounts: tap the Bitcoin "b", enter the amount, then switch to the **Bitcoin (on-chain) QR**. This gives a Bitcoin address a counterparty can pay from any wallet. It shows **pending** until confirmed on the Bitcoin network (can take ~10 minutes or more to become spendable), versus Lightning which is available instantly.

> Lightning is designed for **small** payments (cents/dollars); on-chain suits **larger** amounts where a fee and a confirmation wait are acceptable.

## Sending money — three ways

1. **Pay a Strike user** — from Home tap **Pay**, search a contact, set an amount, review, and confirm. The payment stays in **fiat** (no conversion); the recipient ends up with the same local-currency balance.
2. **Pay a Lightning invoice** — tap **Pay**, then the top-right **QR code**; either scan a code in person or **paste** a copied invoice. It shows the amount; confirm and it settles over Lightning (typically for a fraction of a penny in fees).
3. **Pay an on-chain Bitcoin address** — tap **Pay → QR**, paste/copy a Bitcoin address, enter the amount. This is a **main-chain transaction**: it carries a **miner fee** (e.g. ~$1.27 on a $25 send in the video) that goes to miners, **not to Strike**. Use this only when you need on-chain (larger amounts / non-Lightning counterparty); Lightning is cheaper and faster otherwise.

**Fee summary:** Lightning = near-free (fractions of a penny). On-chain = a Bitcoin miner fee, scaling with transaction size / network conditions, and not a Strike charge.

## Tipping — a public tip page

- Your **Profile** shows a URL like `strike.me/<your-username>` — your **tip page**, reachable on mobile or in a browser.
- Anyone with a Strike account can tip you via Lightning or directly, **without you requesting funds** — they enter an amount, tap **Tip**, and pay the resulting Lightning invoice.
- Useful for creators/anyone who wants to receive small voluntary payments by sharing one link.

## Buying and selling bitcoin

- **Buy:** with a bank account linked, fund Strike from your bank (you now hold dollars), then **send from Strike to any bitcoin wallet you own** — the dollars are instantly converted to bitcoin on the way out, so you're effectively buying bitcoin. Fees are effectively zero/very low.
- **Sell:** the reverse — send bitcoin to Strike, then **withdraw to your bank** via Profile. 
- In both cases the linked bank account is what enables funding/withdrawing; without it you're limited to balances and Lightning/on-chain inflows.

## Practical notes / caveats

- This recording is from **2021**; app layout, supported jurisdictions, and bank-linking availability may differ today. Re-check the current app before relying on any step.
- The video is **promotional** with affiliate/sponsor references (Ledn, Bitbuy, Keystone/Kobo Vault, BillFodl, Bitrefill) — product mentions are not independent endorsements.
- Key distinction to remember: **Lightning = fast/cheap/small amounts; on-chain = slower/pay-miner-fee/large amounts.**

## Related

[[iv-vs-real-vol]]