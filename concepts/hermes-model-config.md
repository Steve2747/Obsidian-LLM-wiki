---
title: Hermes Agent — Model Config (slots & routing)
created: 2026-12-04
updated: 2026-12-04
type: concept
tags: [agent, hermes, models, config]
sources:
  - Raw/Youtube/Hermes How To Configure Models In Hermes (Recut).md
summary: Hermes main vs auxiliary model slots, auto default, overrides, answer_in_reasoning, switching models, aliases.
---

# Hermes Agent — Model Config (slots & routing)

**Source:** `Raw/Youtube/Hermes How To Configure Models In Hermes (Recut).md` — ActionableOps, 2026-10-06.

Hermes runs **one main model** for thinking and **auxiliary slots** for side-jobs. Keep your good model on the main slot and push the busywork onto a cheap, fast model.

> Note: this source is a **recut** (re-recorded) video. Version-specific keys may differ from the original — verify exact key names against current docs. See [[ai-agent-config]] for the broader agent setup.

## The two slot types

- **Main model** — what the agent actually *thinks* with: every message and every tool call.
- **Auxiliary slots** — side jobs the agent offloads:
  - context compression
  - reading images / vision
  - scoring approvals
  - naming sessions

Each slot can run a **different model**.

## The auto default (and its cost)

Every auxiliary slot **defaults to `auto`** — it just borrows your **main model**. So if you run a strong/expensive main model, you're paying those rates for side jobs like session titles. Overriding the aux slots to a cheap model is the win.

## Overrides worth doing

- Set cheap, fast models on the auxiliary slots (titles, compression, approvals) rather than letting them inherit the main model.
- Keep the main model on your best thinker.

## `answer_in_reasoning` (OpenAI-compatible servers)

Some reasoning-oriented servers don't return a reasoning field in the standard way. Opt in with `answer_in_reasoning: true` — either per model, or per provider via `capabilities: { answer_in_reasoning: true }`.

## Switching the main model

- `hermes model` — interactive picker.
- In chat: `/model <name> --provider <p>`; add `--global` to persist.
- e.g. `/model gpt-5.4 --provider openrouter` (add `--global` to keep it as the default).

## Aliases

Define an alias in `~/.hermes/config.yaml`:

```yaml
model_aliases:
  fav:
    model: claude-sonnet-4.6
    provider: anthropic
```

Then use `/model fav` instead of the full pair.

## When changes take effect

Switching the main model / aliases generally takes effect for the next request/session rather than mid-conversation; re-check your setup after changes to confirm the active model and provider.

## Source

For exact current keys, the `capabilities` schema, and whether `--global` is still the persistence flag, check the live Hermes docs (`configuring-models`) — this overview is the source of record for the workflow, not the schema.