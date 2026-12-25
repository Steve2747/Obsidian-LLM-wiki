---
title: "Hermes Bot Mode: Setup Notes, Tools, Skills & Prompts"
source: "https://www.patreon.com/wanderloots/posts/hermes-bot-mode-168783639"
author:
published: 2026-09-06
created: 2026-12-20
description: "This is the quick-reference companion to my Hermes Bot Mode tutorial: the settings, capability choices, and prompts for a small research tea"
tags:
  - "clippings"
---
![](https://www.youtube.com/watch?v=3RoK0rrOHCA)

This is the quick-reference companion to my Hermes Bot Mode tutorial: the settings, capability choices, and prompts for a small research team. Watch the video for the walkthrough.

*Full Bot Mode Video:* [*https://youtu.be/3RoK0rrOHCA*](https://youtu.be/3RoK0rrOHCA)

[*Learn the trusted human-in-the-loop LLM Wiki review workflow*](https://www.patreon.com/wanderloots/posts/build-trusted-in-168046073?collection=2236573)

My team has three roles: *Orchestrator coordinates and reviews; Researcher investigates; Librarian proposes and organizes approved knowledge.* You can stop with a reviewed report if you haven't set up the Librarian yet.

For a deep dive into [how to upgrade any specialized agent on your team, check out this article here](https://www.patreon.com/wanderloots/posts/upgrade-your-bot-169270180).

## 1\. Give each Bot a clear job

In *Bots → New Bot*, choose a name, title, and description. Leave SOUL blank to use the generation flow shown in the video, then inspect and edit the result.

These descriptions are adapted from the tutorial, not exact profile exports. I have attached the full Soul.md for each specialist agent below (the [librarian is separate, and talked more about in this article here](https://www.patreon.com/wanderloots/posts/build-trusted-in-168046073?collection=2236573)).

**IMPORTANT NOTE:** these are just suggestions as a starting point. You will need to configure each bot to suit your own needs. I hope this helps you get your own started without wasting time on unnecessary tools & workflow connections like I did.

*Orchestrator*

> Clarify the outcome and acceptance criteria. Delegate research to the Researcher. Review the returned report for relevance, citations, uncertainty, and gaps. Request at most one focused revision. Ask me before handing accepted work to the Librarian. Do not repeat the Researcher's work or write Wiki content yourself.

*Researcher*

> Investigate bounded questions using current and original sources. Save a concise, cited Markdown report in \[RESEARCH FOLDER\]. Include uncertainty and counterevidence. Return the report and file path to the Orchestrator, not directly to the Librarian. Do not write to the Wiki.

The video used the *Wiki Skill profile*, with \`llm-wiki\` and \`llm-wiki-review\`—not the deterministic Agentic Librarian or Research Package system. “Librarian” describes its role here. Check its actual mention handle in the roster.

After editing SOUL, reload/restart the profile as shown in the video and ask: *“What changed about your responsibilities and handoffs?”*

## 2\. Tools and skills: my recommended starting point

SOUL defines the role; skills provide procedures; tools provide executable powers. Narrow tools first. Installed skills are progressively loaded, so an inherited skill library is not the same as loading every procedure into every request.

Important: these are the configuration report's lean recommendations, not a claim that every unused switch was off during recording. The successful run retained some optional capabilities.

![](https://c10.patreonusercontent.com/4/patreon-media/p/post/168783639/b070342bfb37492c8e739ed9d3849ace/eyJhIjoxLCJ3Ijo4MjB9/1.png?token-hash=QE2Jwcm2r-YDtWXP-0Lb_fOlnOg1DKtC2i6ni0ilMqw%3D&token-time=1799020800)

### Orchestrator

- *Keep:* File Operations, Skills, Clarifying Questions, Memory.
- *Optional:* Terminal & Processes for bounded checks such as \`wc -w\`; Session Search for prior work; Code Execution for a specific calculation or transformation.
- *Skills:* no dedicated Orchestrator companion skill was required; the customized SOUL carried its coordination instructions.

### Researcher

- *Keep:* Web Search & Scraping, File Operations, Terminal & Processes, Skills, Clarifying Questions.
- *Skill:* \`grounded-citations\`.
- *Optional:* Memory only for operating preferences; Browser Automation for sources ordinary web tools cannot inspect; Vision for figures/scans; Code Execution for defined analysis; Image Generation only for a requested visual.
- *Next video:* Consensus, Zotero, & enhanced research skills.

### Wiki Skill / Librarian

> *Keep:* File Operations, Terminal & Processes, Skills, Clarifying Questions.
> 
> *Skills:* \`llm-wiki\`, \`llm-wiki-review\`; a Docker workspace helper can help with mounted paths.
> 
> *Optional:* Memory for stable preferences; Session Search for a specific prior decision.

For this beginner workflow, leave *Task Delegation, Computer Use, A2A, unrelated services, and unneeded generation tools off*. Kanban, Cron, Todo, and Text to Speech are not prerequisites. Keep independent web research off for the Orchestrator and Librarian.

*Bot @mentions do not require Task Delegation.* That tool creates temporary subagents; messaging your persistent teammates is native Bot Mode communication.

## 3\. Settings worth checking

- *Warm Bot Backends: 5; Backend Idle Timeout: 10 minutes* were my recording settings. More warm backends use more RAM; adjust to your machine and active team.
- *Models:* start with a working model connection. Test cheaper/local specialists against the same task before assuming equal quality or savings.
- *Memory:* [Hindsight is optional.](https://www.patreon.com/wanderloots/posts/multi-agent-166791884?collection=2236573) The final learning demonstration used built-in memory. Store operating preferences there—not research claims or citations. More on an [intro to memory systems here](https://www.patreon.com/wanderloots/posts/giving-your-165977116?collection=2236573).
- *Files:* both Researcher and Orchestrator must access the report. Test this with a harmless file before researching.

*Workspace means starting directory, not a filesystem sandbox.* Docker mounts and permissions determine access. Local files read by a cloud model may leave your computer. Use a test folder or backed-up vault. More on [Docker Setup & Agentic AI Saftey here](https://www.patreon.com/wanderloots/posts/safer-agentic-ai-162751493?collection=2236573).

## 4\. Copyable test and research prompts

Create a fresh group room with all three Bots. First test communication:

> Everyone, say hi and give me your favourite colour. Then @orchestrator, tell me each Bot's favourite colour.

Check attribution and that the conversation settles. Then start a research thread:

> @orchestrator, research current best practices for multi-agent workflows, focusing on evidence relevant to 2026. Use at most ten sources and a report under 500 words with traceable citations. Delegate to the Researcher, review the result, and request at most one focused revision. Ask me before involving the Librarian.

If the automatic relay reaches its per-send cap, the room remains usable. Inspect the pending request and send another user message:

> @researcher, please continue with the focused revision requested by the Orchestrator.

Continuing is not approving the research.

## 5\. Keep the two approvals separate

Once you've reviewed the report:

> @orchestrator, I approve the handoff. Move this report to \[RAW INBOX PATH\] and ask \[LIBRARIAN HANDLE\] to run \`llm-wiki-review\`. Hold Wiki changes for my approval.

Inspect the proposed content and sources, then approve, revise, reject, or defer. After approval, verify the actual Wiki note and links—not just the graph animation. Skill-based review is instructional, not deterministic enforcement.

For the reasoning behind Raw → Review → Wiki, watch the *trusted LLM Wikis video linked above. For the separate deterministic tooling,* [*explore my Agentic Librarian member kit*](https://www.patreon.com/wanderloots/posts/llm-wiki-kit-v2-168100131). It isn't required for this Bot Mode workflow.

Finally, ask the relevant Bot:

> Save useful operating preferences from this session to built-in memory, not research claims. Tell me what changed.

*My takeaway:* keep the team small. Improve its instructions, capability choices, and handoffs through repeated tests before adding more Bots. One capable agent may still be the better choice for a quick question.

---

Attachments

[SOUL.md](https://www.patreon.com/file?h=168783639&m=740043585)

[

SOUL.md

](https://www.patreon.com/file?h=168783639&m=740043586)

Tags

In collection