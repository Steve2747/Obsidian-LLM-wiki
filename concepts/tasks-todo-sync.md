---
title: Tasks–To Do Sync (Google Tasks ↔ Microsoft To Do)
created: 2026-12-06
updated: 2026-12-10
type: concept
tags: [tasks, sync, google, microsoft, automation]
sources:
  - Raw/Papers/tasks-todo-syncREADME.md at main.md
  - Raw/Clippings/tasks-todo-syncdocsquick-start.md at main.md
  - Raw/Clippings/tasks-todo-syncdocsdeployment.md at main.md
  - Raw/Clippings/How can I get my Google cloud app to connect to Microsoft Outlook to read my to do data.md
summary: A private Apps Script bridge that two-way syncs Google Tasks and Microsoft To Do, for a gradual (no-cutover) migration ahead of To Do's 2027 retirement.
---

# Tasks–To Do Sync (Google Tasks ↔ Microsoft To Do)

**Sources:** the `tasks-todo-sync` README, quick-start, and deployment guide (simonchai-tw/tasks-todo-sync). The engine is a **private, self-hosted Google Apps Script bridge** that keeps Google Tasks and Microsoft To Do in continuous two-way sync — the gradual alternative to a one-time export ahead of Microsoft To Do's retirement. See [Microsoft To Do is shutting down](microsoft-to-do-shutdown.md) for the context.

## Why it exists

Your tasks rarely live in one app: Gemini/Gmail can drop a task into Google Tasks, and Copilot/Outlook can create one in To Do — but nothing connects the two ecosystems. Tasks–To Do Sync adds that connection **without routing your task data through a hosted sync service**. The engine, credentials, and state stay in your own Google Apps Script project — no subscription, hosted account, or task database.

A sync engine, not a chain of recipes: keeping two task systems aligned is a **state problem** (stable mappings across both services), not a "when X happens, do that" automation. It handles creation, edits, completion, reopening, due dates, lists, and guarded deletion together so one event can't start a loop or resurrect old work.

> **Microsoft To Do retires 2027-06-30.** Personal accounts get no official replacement and no automatic migration. This engine is a gradual way out: keep both sides synced, keep using To Do until the day it closes, and by then Google Tasks is already a complete, live copy. No export, no cutover day. (733 automated tests, GitHub CI, CodeQL, real-account validation.)

## How it works

1. **Capture in Google** — Gemini, Gmail, Android, etc. place work in Google Tasks.
2. **Sync through your own project** — a private Apps Script installation keeps Google Tasks and Microsoft To Do aligned in both directions.
3. **Continue in Microsoft** — use the tasks in To Do and the M365 experiences connected to it (if your Microsoft account is part of an Apple Reminders setup, that connection can keep Apple devices in the same workflow).

A private trigger runs **every 10 minutes**. Ordinary changes normally appear within **0–10 min**; some guarded operations may take an extra sync cycle to settle.

## What stays in sync

| Capability | Direction | Notes |
|---|---|---|
| Create / edit tasks | Google ↔ Microsoft | Either side |
| Complete / reopen | Google ↔ Microsoft | Completion follows the task |
| Notes | Google ↔ Microsoft | Plain-text projection |
| Due dates, times, reminders | Google ↔ Microsoft | MS reminder time ↔ Google `[TTS-TIME:HH:mm]` marker + a dedicated Google Calendar projection |
| Subtasks & checklists | Google ↔ Microsoft | Hierarchies/checklists aligned; on by default since v0.8.1 |
| Personal lists | Google ↔ Microsoft | Discovered and paired automatically |
| Delete tasks / lists | Google ↔ Microsoft | On by default, with confirmation and recovery records |
| Move between lists | Google ↔ Microsoft | On by default, durable move journal + live revalidation |

See the [field compatibility matrix](https://github.com/simonchai-tw/tasks-todo-sync/blob/main/docs/field-compatibility.md) for verified vs. provider-specific/unverified fields.

## Personal setup (quick-start)

1. **Deploy** — run `npx tasks-todo-sync init`. It creates a private standalone Apps Script project, applies your IANA time zone (`--timezone <IANA>` to override), pushes the release, and prints the editor URL. (Needs Node.js 22+; Windows/macOS/Linux desktop. Chromebook Linux best-effort.)
2. **Run `initializeSafeDefaults`** in the editor, click **Run**, approve the Google consent screen ("Unverified app" → Advanced → Go to project → Allow).
3. **Deploy as a web app** — Deploy → New deployment → type **Web app** → Execute as **Me** → Who has access **Only myself** → open the URL.
4. **Connect Microsoft** — on the private setup page, click **Connect → Open Microsoft sign-in**. Device Code at `https://www.microsoft.com/link` (legacy devicelogin URLs also accepted). Enter the short code and consent. Only on an official Microsoft page — the tool never asks for your Microsoft password.
5. **Validate & schedule** — `setupStatus` (Run), `dryRunReport` (read-only), create a small test list and run `syncAll` twice, then `createTrigger` + `healthCheck` to confirm the 10-minute schedule.

The CLI never receives Microsoft credentials or OAuth tokens; access/refresh tokens stay in your Apps Script `UserProperties` and aren't shown by the setup page. The guided flow uses a shared public client ID with **Device Code Flow** — no Azure setup, no client secret. Existing single-file deployments must use the safe upgrade path (the CLI doesn't rewrite the old source dir in place); reauthorize personal mode once after updating (scope gains `MailboxSettings.Read`).

## Operating envelope & limits

- **Scale:** ~**300 synced task pairs** is the conservative recommendation; **~600** is an observed stress boundary, not a support promise. Rounds run every 10 min and must finish inside the Apps Script execution budget.
- **Accounts:** the guided flow is for **personal** Microsoft accounts (Device Code Flow). Work/school (organizational) accounts need the self-managed Azure/Entra route (longer setup).
- **What it touches:** Google — Tasks, a dedicated secondary calendar (`Tasks-ToDo-Sync`), and email for alerts. Microsoft — To Do tasks plus `MailboxSettings.Read` (for the account time zone).
- **Calendar projection is on by default:** timed tasks appear as silent 30-min events on that calendar (popup reminder off unless enabled via `SYNC_CALENDAR_PROJECTION_REMINDER`).
- **Subtasks/checklists, Time Bridge (due times/reminders), recurrence advancement, and notes merge are core capabilities** and always on. Calendar-backed due intake is on by default (`SYNC_CALENDAR_INTAKE=false` keeps it one-way).
- **Provider-only metadata** without a cross-platform equivalent may not transfer. Cross-list moves use destination-first replacement under a durable recovery journal before the old counterpart is retired.

## Alternatives / advanced

- **Windows installer (.exe)** bundles its own runtime; it only *checks* GitHub Releases for updates at startup and asks before downloading (turn off auto-check under Settings). The build is not code-signed, so SmartScreen may warn on first run.
- **macOS/Linux bootstrap:** `curl -fsSL https://raw.githubusercontent.com/simonchai-tw/tasks-todo-sync/main/bootstrap.sh | sh` provisions Node on demand.
- **Self-managed Azure/Entra OAuth:** manual `clasp` deployment for dedicated-tenant control.
- **Standalone Windows runtime:** reuses the OAuth credentials `clasp login` already stores in `~/.clasprc.json`; deleting it only costs the transport until the next `clasp login`.

## Developer/API route (alternative to the Apps Script bridge)

For a custom application rather than a personal no-code bridge, Microsoft Graph can read To Do data directly. Register an app in Microsoft Entra ID (client ID, tenant ID, and a client secret or certificate; redirect URI such as `http://localhost/` for local testing), grant Microsoft Graph To Do permissions — delegated permissions for user-context access, or application permissions for background/server access with admin consent — then complete OAuth 2.0 and call:

- `GET /me/todo/lists` — list task lists
- `GET /me/todo/lists/{todoTaskListId}/tasks` — read tasks in a list

on `https://graph.microsoft.com/v1.0/`. Keep client secrets in a secret manager, not in the wiki. No-code alternatives: the Gemini Enterprise Microsoft Outlook data store connector, or n8n's Google Cloud/Microsoft To Do integration.

The capture is a search/AI Mode result, not primary documentation; verify scopes and endpoints against Microsoft Learn before building.

## Sources & related

- Deployment guide, quick-start, and engineering audit (in `Raw/Clippings/` and `Raw/Papers/`).
- [Microsoft To Do is shutting down](microsoft-to-do-shutdown.md) — the "why."
- Field-compatibility matrix, engineering audit, and changelog link from the project README.