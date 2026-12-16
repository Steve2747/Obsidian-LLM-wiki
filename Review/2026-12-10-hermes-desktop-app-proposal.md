---
type: llm-wiki-review
status: applied
decision: approve
revision: 1
operation: create
target: concepts/hermes-desktop-app.md
sources:
  - Raw/Youtube/NEW Hermes Desktop App 🧠 Everything You Need to Know to Get Started.md
---

# Proposed Wiki change

## What will change

Create a new concept page, `concepts/hermes-desktop-app.md`, documenting Hermes Agent 1.0's redesigned desktop/web app: the terminology mapping from the old UI, the 3-layer model, global vs agent settings, the agent inbox, agent screens/takeover, cross-machine group chats, and the other 1.0 upgrades. It will be the wiki's first dedicated page for the 1.0 UI. No existing page is modified.

## Proposed content

```markdown
---
title: Hermes Desktop App 1.0
created: 2026-12-10
updated: 2026-12-10
type: concept
tags: [agent]
sources:
  - Raw/Youtube/NEW Hermes Desktop App 🧠 Everything You Need to Know to Get Started.md
summary: Hermes Agent 1.0's redesigned desktop/web app — terminology mapping, the 3-layer model, settings, the agent inbox, and multi-machine features.
---

# Hermes Desktop App 1.0

**Source:** a 19:39 walkthrough by Wanderloots (Callum), "NEW Hermes Desktop App? 🧠 Everything You Need to Know to Get Started" (YouTube `aJn5xVMKpGc`, published 2026-12-09). Hermes Agent 1.0 ("the Olympus release") ships a redesigned desktop and web app; the mobile app is still in beta.

## What changed, in one map

| Old term | 1.0 term | What it is |
| --- | --- | --- |
| Sessions | Chats | Conversations; each chat sits under the agent that ran it |
| Profiles / bots | Agents | A persistent agent with its own skills, tools, memories, and configuration |
| Cron jobs | Routines | Scheduled automations |
| Gateways | Machines | Devices/clients the agent runs on or connects to (desktop, Mac Studio, Halo, cloud) |
| Plugins + Skills | Hermes Market | Plugins are installable integrations; skills are per-agent workflows |
| Artifacts | Library | One place for everything the agent produces (files, research reports, code) |
| Capabilities / tools | Actions | Per-agent tool enablement (memory, code execution, browser automation, Kanban, etc.) |

The first launch shows a terminology-mapping notification; the old UI remains available as **classic mode** (Settings → search "interface", or Command/Cmd+Comma). The presenter recommends downloading the new installer for existing users rather than using the in-app update, citing a ~50x speed-up on future updates; an update still creates an automatic backup.

## The 3-layer model

1. **Foundation** — agents, models, memory, skills, tools, delegation rules, and the device they run on. This is what the work depends on and what stays constant across UI changes.
2. **Workflows** — how agents are orchestrated for a task (e.g. Kanban with an orchestrator, coder, and librarian). These can exist without any particular UI.
3. **Interface** — desktop, web, and mobile apps. This is the layer that changes most.

The design goal is "agent-first": build the foundation and workflows, and the UI can change underneath without breaking the system.

## Layout: agents → projects → chats

- Each agent has **projects**; each project has **chats**. Projects hold the context/workspace for a line of work (e.g. YouTube, Patreon, LLM Wiki).
- The sidebar is an **agent workspace**, not a single chat history: multiple agents and their chats can be visible at once, and switching chats highlights the active agent. This supports working with several agents as a team.
- The same layout drives the web and (beta) mobile apps through **web access** — the desktop machine acts as the server/gateway, so mobile browsers and the mobile app connect to the same underlying machine.

## Global vs agent settings

- **Global settings** apply to every agent: appearance (light/dark, color, compact/spacious, full themes/custom design tokens), system (restart the Hermes gateway, diagnostics, backup, run Hermes in the background at login), and remote gateway connections (Hermes Cloud, a remote machine, or a local machine). **Web access** turns the current machine into a server for mobile/browser access.
- **Agent settings** (per agent) cover model choice, memory provider (e.g. Hindsight), and **actions** (tools). Agent settings can be opened from the chat via the small settings bubble.
- Observed bug at capture: the agent settings panel couldn't navigate back internally; use the back control or Escape to return to the agent/home.

## Simplified UI

- Hide status indicators; open the **command palette** (Cmd/Cmd+K or right-click → command palette) and search "simple" to declutter.
- Condense/resize the sidebar; drag the chat panel to full screen; pop it back out by dragging again.
- Hide agents you rarely speak to directly (e.g. sub-agents) from the chat list.

## Agentic inbox

- Chats appear in an inbox with filters: updated, created, status, tokens, and "needs input"/"working".
- A chat needing permission/human input pops out under "needs input"; run it to resume, and it leaves the filter when complete.
- Routine/scheduled work also surfaces results in the inbox; replying brings the exchange into the normal chat.

## Agent screens, takeover, and group chats

- Open the sidebar to view the screen an agent is using; start its desktop to watch, then **take over** the mouse/keyboard when it needs you (e.g. a captcha or sign-in).
- **Cross-machine group chats**: add agents from different machines (e.g. a desktop agent and a local Halo agent) to one group chat; they can delegate between cloud and local. This works even when the desktop app is closed because it connects to the underlying machine.

## Other 1.0 upgrades

- Run Hermes in the background at login, so routines and phone connections work without opening the app (survives restarts).
- Let a remote/cloud agent work on your computer (computer use), e.g. run a local model on your Mac Studio for privacy while the cloud agent orchestrates.
- Prompt cache manages itself to improve context use and reduce token costs.
- Subagents now survive a crash and resume instead of restarting.

## Practical notes

- The creator linked a companion article (top comment) mapping previous videos/workflows to the new UI; settings search can locate a feature you can't find.
- Useful follow-ons: agentic context, sub agents vs agent teams, Kanban/orchestration, model routing, and upgrading Hermes.
- This page records UI/terminology as of 1.0; verify against current official docs before relying on specific labels.

## Sources & related

- Raw video transcript: `Raw/Youtube/NEW Hermes Desktop App 🧠 Everything You Need to Know to Get Started.md`
- [[ai-agent-config]] — agent configuration and workspace conventions
- [[hermes-model-config]] — model slots, routing, and aliases
- [[local-llm-config]] — local model/quantization/context configuration
- [[agentic-ai-memory]] — memory providers (e.g. Hindsight) and agent memory setup
```

## Evidence and uncertainty

- Single source: a 19:39 video transcript by Wanderloots/Callum (YouTube `aJn5xVMKpGc`, published 2026-12-09), promotional/demo in tone. No official Hermes docs or release notes are cited in the capture.
- Version-specific: UI labels and behavior describe 1.0 at capture time; later releases may differ. The mobile app is described as beta.
- Unverified specifics: the claimed ~50x speed-up for future updates via the new installer; auto-start-at-login; remote/cloud agent controlling a local machine; prompt-cache and subagent-crash behavior. These are the presenter's demonstrations/claims, not independently confirmed.
- No competing source in the vault contradicts these claims.

## Human feedback

None yet — awaiting reviewer decision.