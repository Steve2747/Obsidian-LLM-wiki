---
type: llm-wiki-review
status: applied
decision: approve
revision: 2
operation: create
target: concepts/hermes-model-config.md
sources:
  - Raw/Youtube/Hermes How To Configure Models In Hermes (Recut).md
---

# Proposed Wiki change

## What will change
Create one concept page on Hermes model configuration: main vs auxiliary model slots (context compression, vision, approvals, naming), the auto default (aux borrows main), the overrides worth doing, the `answer_in_reasong` opt-in for OpenAI-compatible servers, switching the main model (`hermes model`, `/model --provider`, `--global`), aliases (`model_aliases`), and when changes take effect. Source: ActionableOps, "Hermes How To: Configure Models In Hermes (Recut)" (2026-10-06). **Note: this is a "recut" (re-recorded) video, and `ai-agent-config.md` already covers agent configuration generally** — propose a new page scoped to model slots/routing, or fold a "model slots" section into `ai-agent-config.md`. I recommend a new narrow page; flagging the overlap.

## Proposed content (outline)
```markdown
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
```

Sections: the two slot types and what each offloads; auto default and its cost; worthwhile overrides; `answer_in_reasoning` (per-model / per-provider capabilities); switching the main model (`hermes model`, `/model --provider openrouter`, `--global` to persist); aliases via `model_aliases` and `/model fav`; when changes take effect. Link to `ai-agent-config` for the broader agent setup.

## Evidence and uncertainty
- Slot definitions, auto default, the auxiliary examples (titles/compression/vision/approvals), the `answer_in_reasoning` opt-in, `/model`/`hermes model`/`--global`, and the `model_aliases` example are all in the transcript/command list.
- Uncertainty: **recut** = re-recorded, so some version-specific keys may differ from the original; and `ai-agent-config` may already cover adjacent ground. Verify exact key names (`answer_in_reasoning`, `model_aliases`) and whether `--global` is still the right persistence flag against current docs.

## Applied
Approved and created 2026-12-04: `concepts/hermes-model-config.md`.

## Human feedback
Approved — applied.