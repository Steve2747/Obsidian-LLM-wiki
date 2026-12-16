---
title: "Hermes How To: Configure Models In Hermes (Recut)"
source: "https://www.youtube.com/watch?v=iUICKE-N54g&list=PLG3nsLXx7imI&index=1"
author:
  - "[[ActionableOps]]"
published: 2026-10-06
created: 2026-12-04
description: "Hermes runs one main model for thinking and auxiliary task slots for side-jobs. Keep your good model on the main slot and push the busywork (titles, compression, vision, approvals) onto a cheap, fast"
tags:
  - "clippings"
---
![](https://www.youtube.com/watch?v=iUICKE-N54g)

Hermes runs one main model for thinking and auxiliary task slots for side-jobs. Keep your good model on the main slot and push the busywork (titles, compression, vision, approvals) onto a cheap, fast model. Covers the two slot types, the auto default, the overrides worth doing, the answer\_in\_reasoning opt-in for OpenAI-compatible servers, how to switch the main model, aliases, and when changes take effect.  
  
\## Additional Resources  
  
\*\*Source articles\*\* (every command shown is documented in one of these)  
\- \[Configuring Models\](https://hermes-agent.nousresearch.com/docs/user-guide/configuring-models) · primary · main vs auxiliary slots, the auto default, override patterns, answer\_in\_reasoning, hermes model, /model, aliases  
  
\*\*Commands shown in this video\*\* (copy-paste)  
\- Switch main: \`hermes model\` (interactive picker)  
\- In chat: \`/model gpt-5.4 --provider openrouter\` · add \`--global\` to persist  
\- Alias (\`~/.hermes/config.yaml\`): \`model\_aliases: { fav: { model: claude-sonnet-4.6, provider: anthropic } }\` · then \`/model fav\`  
\- Reasoning-field servers: \`answer\_in\_reasoning: true\` (per model, or \`capabilities: {answer\_in\_reasoning: true}\` per provider)  
  
\*\*Related how-tos in the Hermes docs\*\* (further reading, not sources)  
\- \[The Provider Landscape\](https://hermes-agent.nousresearch.com/docs/integrations/providers) · who serves the models you pick  
\- \[Fallback Providers\](https://hermes-agent.nousresearch.com/docs/user-guide/features/fallback-providers) · what happens when your main model fails  
\- \[Configuration\](https://hermes-agent.nousresearch.com/docs/user-guide/configuration) · the full config.yaml schema  
  
\*\*Series episodes that build on this\*\*  
\- E50 · The Provider Landscape · E56 · Security: Approvals & Allowlists  
\- E52 · Provider Routing · E53 · Fallback Providers  
  
\---  
  
You can now: keep your main model for thinking and push side-jobs onto cheap models.

## Transcript

**0:00** · From ActionableOps, here's how to put your expensive model on the thinking and a cheap model on the busy work.

**0:07** · Configuring models in Hermes.

**0:09** · Hermes has two kinds of model slots.

**0:11** · Your main model is what the agent actually thinks with every message, every tool call. Then there are auxiliary slots for side jobs the agent offloads, compressing context, reading images, summarizing web pages, scoring approvals, naming sessions.

**0:28** · Each one can run a different model.

**0:30** · Here's the lever. Every auxiliary slot defaults to auto, which just means it borrows your main model. So if you run Opus, you're paying Opus rates to write session titles.

**0:41** · Override those slots with a cheap, fast model and the side jobs cost a fraction with no change to the quality of the actual work.

**0:50** · Four overrides earn their keep. Title generation, almost always a flash model names sessions as well as Opus.

**0:57** · Compression and web extract, summarizing doesn't need reasoning.

**1:01** · Vision, when your main is a coding model with no eyes, point it at a flash model that can see. And approval in smart mode, let a cheap model score the low-risk commands.

**1:12** · One quirk worth knowing if you run an OpenAI compatible server that puts the final answer in the reasoning field.

**1:19** · Hermes does not show reasoning as the reply by default, so those answers look empty and it retries.

**1:25** · If your server really does answer that way, opt the model in with answer and underscore reasoning in config. You can set it for one model or for everything a provider serves with the capabilities block. It survives switching models on the same provider, works in the CLI, the TUI, and the gateway, and a fallback provider never inherits it.

**1:46** · To set the main model, the canonical way is Hermes model, an interactive picker for provider then model.

**1:53** · Inside a chat, /model switches just that session. Add global to also write it to your config. And on the dashboard, every model card has a use as button to assign it to any slot in one click.

**2:05** · Two things to finish. Define aliases for the models you reach for. So {slash} model fav beats typing the full slug every time. And know the timing. Config changes apply to new sessions only.

**2:18** · Your open chat keeps the model it started with. So you {slash} model inside it when you want a hot swap right now.

**2:25** · That's configuring models in Hermes, built by Nous Research. And for more how-tos like this, that's actionablops.com.