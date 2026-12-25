---
title: "Upgrade Your Hermes Researcher Agent (Bot): Three Free Skills & Research Examples"
source: "https://www.patreon.com/wanderloots/posts/upgrade-your-bot-169270180"
author:
published: 2026-09-11
created: 2026-12-20
description: "1. A better-equipped specialist, not another Bot The goal of this upgrade is to make one Researcher more useful to the rest of the team. Its"
tags:
  - "clippings"
---
![](https://www.youtube.com/watch?v=MT73AqiDI94)

## 1\. A better-equipped specialist, not another Bot

The goal of this upgrade is to make one Researcher more useful to the rest of the team. Its identity stays the same; what changes is how it investigates a question and which sources it can access.

Note that this process also applies to *ANY specialist bot*, not just the Researcher. Understanding how skills, prompts, and MCP tools can upgrade an individual bot is essential for building a cohesive & efficient team.

Let's start with the skills, each one serves a different purpose:

- *LLM Wiki Research* provides a reusable research method.
- *Zotero* brings in research you’ve already collected.
- *Consensus* helps discover academic papers.

Together, they give the Researcher more to work with and give you more visibility into how it reached its conclusions.

This article is a companion to the [video on how to level up your specialist agents](https://www.youtube.com/watch?v=MT73AqiDI94), explaining what the skills contribute and how to get them set up in more detail. For the original Bot/team setup, [see this article here on an intro to Hermes Bot mode and why I'm excited for it](https://www.patreon.com/wanderloots/posts/hermes-bot-mode-168783639).

*Download the three free skills below, the research report, and the llm-wiki entry that was derived from the report.*

## 2\. What’s inside the three skills?

A skill is an operating manual: instructions the agent can load when relevant. Some skills also include scripts that perform specific actions or checks. Those instructions and scripts still depend on the tools and permissions available to the agent.

> *IMPORTANT*: always read the skills and scripts first before installing them. It's best practice to be wary of anything that comes from the Internet. Getting them from me is different than a general skill library, since you know the source, but just something to keep in mind.

### LLM Wiki Research: choose how to investigate

This skill supplies instructions for framing a question, selecting sources, looking for counter-evidence, and producing a readable report with a source handoff. It reuses Hermes' built-in \`grounded-citations\`skill for citation handling.

Its four lenses help you choose an approach:

- *Balanced:* primary evidence plus useful secondary context.
- *Current reality:* what direct sources and official documentation say is happening now.
- *Academic:* what papers, reviews, standards, and technical literature contribute.
- *Combined:* investigate current reality and academic evidence separately, then compare them.

The benefit is a repeatable procedure, not automatic verification. The Researcher still needs to distinguish evidence from inference and explain what remains uncertain.

Despite the name, you can use the resulting report without adding anything to a Wiki, I've just structured it to be complimentary to the LLM Wiki concept.

> Load llm-wiki-research skill. Which research lens would best answer \[QUESTION\], and why? Wait for me before starting.

If you want to use my full LLM Wiki Agentic Librarian set up, [check out this members-only article & kit here](https://www.patreon.com/wanderloots/posts/llm-wiki-kit-v2-168100131).

### Zotero: put your existing research to work

The Zotero skill combines instructions with scripts for connecting to your local library, retrieving relevant records, saving captured results in a research workspace, and validating those captures.

Your research doesn’t have to begin with an empty search box. Your library may already contain useful papers and sources worth revisiting. If you haven't already started a Zotero reference library, I highly recommend it. It's one of the best ways to track high quality sources over time and connect to other tools (and its free).

The intended connection is *read-only toward Zotero*. Saving a separate research output is different from modifying your reference library. Likewise, validating captured data does not establish that a paper’s conclusions are true.

Keep Zotero Desktop open and enable *Allow other applications on this computer to communicate with Zotero* in its settings. The scripts need terminal access; a Docker-backed Researcher also needs a working route to Zotero on the host.

> Use the Zotero read-only skill to find \[KNOWN PAPER TITLE\]. Tell me which record you found and what content you actually inspected. Do not change Zotero.

Compare the result with your library. A narrow title search can miss related work, so refine the query before concluding that nothing relevant exists. You may need to give more instruction, such as "look for anything that can harm a memory system", rather than "search for poison".

### Consensus: discover papers, then inspect the evidence

The Consensus skill provides research instructions for bounded academic discovery: define the search, apply inclusion criteria, retain paper metadata, record limitations, and inspect original sources before making claims.

You can try [the Consensus MCP for free using this link here](https://get.consensus.app/wanderloots26). Using this link to sign up supports my channel and helps me to continue making free videos & resources, so I really appreciate it 😊

*The skill provides the method; MCP provides the connection.*

Add \`https://mcp.consensus.app/mcp\` in the Researcher’s MCP settings and complete authentication as shown in the video, using oauth as the authentication method. Note that if you create an account, you get the top 10 papers provided to you with each MCP query, rather than 3 without an account.

Then, test it:

> Use the Consensus skill for one search on \[QUESTION\]. Return relevant candidate papers and their links. Distinguish discovery summaries from original evidence you have inspected.

A returned paper is a candidate, not automatic support for an argument. This workflow does not automatically file discoveries into Zotero or your Wiki. Features available on the Consensus website also shouldn’t be assumed to exist through MCP, the MCP enables searching, the web app enables many more features.

## 3\. Bring the skills together

Install each complete skill folder from the zip file in your *Researcher profile’s skills directory*, preserving their supporting files. Enable them, ensure you have \`grounded-citations\`enabled, and confirm the Researcher can load each skill. Start with the small tests above before combining them.

Then adapt this prompt:

> Research \[QUESTION\] using llm-wiki-research in Combined mode. Run separate current-reality and academic passes. Check up to five relevant Zotero records read-only and use at most one Consensus search. Inspect original sources before relying on them. Save a concise report at \[REPORT PATH\], including citations, agreement, disagreement, counterevidence, and unresolved questions. Do not change Zotero, memory, or the Wiki.

*Combined compares current practice with academic evidence, not Zotero with Consensus.* Both tools may contribute to the academic side.

Use this directly with the Researcher, or ask your Orchestrator to delegate it and review the returned report. Choose a report location both Bots can access.

*Privacy:* read-only protects against changes, not disclosure. Material retrieved from your local library may enter the context sent to your model provider.

## 4\. A useful report isn’t automatically trusted knowledge

The Researcher produces a synthesis. The Orchestrator reviews its relevance, sources, uncertainty, and gaps. You decide whether it is ready to move forward.

The Librarian then proposes how that research should connect to your existing knowledge. *Approving the handoff is separate from approving the proposed Wiki changes.* You can approve, revise, reject, or defer the proposal.

*Example report is attached below.*

In the demonstration, I proceeded despite requested provenance clarifications. Treat the example as a workflow output, not independently verified research. Keep the original evidence traceable rather than treating the generated report as a primary source.

## 5\. Where this goes next

The next upgrade will focus on the Orchestrator: making assignments, handoffs, and review more consistent through structured coordination. I'll also go more into structured workflows involving loops, graphs, and the built-in Kanban feature.

Let me know what you think & if you have any questions!

## Helpful Links:

[Zotero](https://www.zotero.org/), free to sign up & open source

[**Consensus**](https://get.consensus.app/wanderloots26)**,** free to sign up & use, more features with Pro

[**Full Consensus Workflow Video**](https://youtu.be/KL-MkJ9oFaY)

[**LLM Wiki Agentic Librarian Kit**](https://www.patreon.com/wanderloots/posts/llm-wiki-kit-v2-168100131)**,** my complete kit for members

## Disclaimer

These skills are provided as is. I have done my best to make them as efficient & effective as possible, but LLMs evolve and so does their use. I hope these serve as a good starting point.

Note, you may modify the skills as much as you want, please just don't distribute and pretend they are yours. I would greatly appreciate if you direct people to the video & this article if they would like a copy of the skills themselves. I make 99% of everything I do free, so I appreciate being able to provide extra value to those who support me 😊 Thanks!

---

Attachments

[Researcher-Upgrade-3-Skills.zip](https://www.patreon.com/file?h=169270180&m=743300021)

[

wanderloots-agentic-ai-safety-research-report.md

](https://www.patreon.com/file?h=169270180&m=743300995)[

wanderloots-wiki-entry-agentic-memory-poisoning.md

](https://www.patreon.com/file?h=169270180&m=743300997)

Tags

In collection