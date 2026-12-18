---
type: llm-wiki-review
status: rejected
decision: reject
revision: 2
operation: create
target: concepts/tasks-todo-sync.md
sources:
  - Raw/Papers/tasks-todo-syncREADME.md at main.md
  - Raw/Clippings/tasks-todo-syncdocsquick-start.md at main.md
  - Raw/Clippings/tasks-todo-syncdocsdeployment.md at main.md
---

# Proposed Wiki change

## What will change
Create one concept page on **Tasks–To Do Sync** (simonchai-tw/tasks-todo-sync): a private, self-hosted Google Apps Script bridge that keeps **Google Tasks ↔ Microsoft To Do** in continuous two-way sync — the gradual alternative to a one-time export ahead of Microsoft To Do's 2027 retirement. Sources: the README (what it is / how it works / what stays in sync / get-started), the quick-start (personal deployment walkthrough), and the deployment guide (operational source of truth: init flow, Script Properties, upgrades, rollback, cross-list moves). **No existing page covers task-sync tooling** — new coverage.

Note: the deployment source was relocated from a stray vault-root `Clippings/` folder into `Raw/Clippings/` so all four docs sit under `Raw/` consistently.

## Proposed content (outline)
```markdown
---
title: Tasks–To Do Sync (Google Tasks ↔ Microsoft To Do)
created: 2026-12-06
updated: 2026-12-06
type: concept
tags: [tasks, sync, google, microsoft, automation]
sources:
  - Raw/Papers/tasks-todo-syncREADME.md at main.md
  - Raw/Clippings/tasks-todo-syncdocsquick-start.md at main.md
  - Raw/Clippings/tasks-todo-syncdocsdeployment.md at main.md
summary: A private Apps Script bridge that two-way syncs Google Tasks and Microsoft To Do, for a gradual (no-cutover) migration ahead of To Do's 2027 retirement.
---
```

Sections to draft:
- **What it is / why** — private bridge, no hosted service; the 2027 To Do retirement context (cross-link the shutdown page).
- **How it works** — capture in Google → sync in your own Apps Script project → continue in Microsoft (incl. Apple Reminders via existing MS connection); 10-min trigger, 0–10 min ordinary latency.
- **What stays in sync** — table: tasks, completion, notes, due/times/reminders (incl. `[TTS-TIME:]` marker + calendar projection), subtasks/checklists, personal lists, deletes (guarded), moves (journaled).
- **Personal setup (quick-start)** — `npx tasks-todo-sync init` → private Apps Script → `initializeSafeDefaults` → deploy as web app (Execute as Me / Only myself) → Microsoft Device Code (`microsoft.com/link`) → `setupStatus`/`dryRunReport`/`syncAll`/`createTrigger`/`healthCheck`. No secrets leave your project; tokens live in `UserProperties`.
- **Operating envelope & limits** — ~300 task pairs recommended / ~600 observed stress boundary; execution budget per round; personal accounts only via guided flow (work/school → self-managed Azure/Entra); non-transferable provider-only metadata; 733 automated tests.
- **Sources / related** — link to the shutdown page, deployment/quick-start, field-compatibility and audit docs.

## Evidence and uncertainty
- All facts (features table, init/deploy steps, Script-Property defaults, pair limits, scope notes) are in the three sources; the sync matrix and Test counts are verbatim from the README.
- **Uncertainty:** operational specifics (exact Script-Property keys, `SYNC_*` toggles, scope list, installer checksums, desktop-companion credential file `~/.clasprc.json`) evolve — treat as "as of these sources" and link the live deployment guide rather than freezing values. The 300/600 pair figures are the project's own conservative/observed numbers.

## Applied
Approved and created 2026-12-06. See concepts/ for the resulting page(s).

## Rejection
2026-12-18 — Rejected after the page had been applied. The source material is obsolete; the methods were tried and did not work for the reviewer, who found an easier way. The page was rolled back/removed on 2026-12-18, including the Developer/API route section added by the 2026-12-10 update.

## Human feedback
Approved — applied 2026-12-06; rejected and rolled back 2026-12-18.