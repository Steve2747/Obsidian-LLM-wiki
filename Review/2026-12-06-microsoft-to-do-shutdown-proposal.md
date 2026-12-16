---
type: llm-wiki-review
status: applied
decision: approve
revision: 2
operation: create
target: concepts/microsoft-to-do-shutdown.md
sources:
  - Raw/Articles/Microsoft To Do Is Shutting Down Move Your Tasks to Google Tasks Without Re-typing.md
---

# Proposed Wiki change

## What will change
Create a short **context** page on the 2027 Microsoft To Do retirement and the case for gradual migration (vs. one-time export). Source: the author's migration guide (article). **No existing page covers this** — new coverage. It complements the `tasks-todo-sync` tool page (which is the "how"), providing the "why."

## Proposed content (outline)
```markdown
---
title: Microsoft To Do Is Shutting Down (2027) — Migrate to Google Tasks
created: 2026-12-06
updated: 2026-12-06
type: concept
tags: [microsoft, google-tasks, tasks, migration]
sources:
  - Raw/Articles/Microsoft To Do Is Shutting Down Move Your Tasks to Google Tasks Without Re-typing.md
summary: Microsoft To Do retires 2027 with no personal-account replacement; gradual two-way sync beats a one-time export (no cutover day, no drift).
---
```

Sections to draft:
- **The situation** — To Do retires 2027-06-30 (web/Win/Mac/iOS/Android, work + personal). Work/school → Planner; personal accounts → no replacement, no auto-migration; promised export is a snapshot, not a drop-in.
- **Why not wait / why not export-once** — deadline rush; export goes stale, sides drift, forced cutover day.
- **How gradual migration works** — continuous two-way sync (tasks, lists, subtasks, notes, due dates, completion, every ~10 min); lists move themselves; keep using To Do until it dies; verify the live copy any time; recurring tasks handled by each app's own engine; engine runs in your own Google account (Apps Script), free & open source, no third-party server.
- **After To Do** — Microsoft leg → **CalDAV** provider (Apple Reminders etc.), so the bridge keeps living on open ground.
- **Get started (per the guide)** — Windows installer + wizard, or one-command install on Mac/Linux; back to To Do as before.
- **Cross-link** to `tasks-todo-sync` for the tool itself; note the Windows-desktop question is being collected via GitHub Issues.

## Evidence and uncertainty
- All claims (dates, account-type guidance, the export-snapshot argument, CalDAV next step, get-started steps) are in the article.
- Uncertainty: the article is a promotional/persuasive piece from the tool's author (it promotes its own engine); treat the migration *argument* as informed opinion, and verify the 2027 date and Microsoft's current guidance against Microsoft's own notices before relying on the deadline. Post-To Do CalDAV plan is stated as planned, not yet shipped.

## Applied
Approved and created 2026-12-06. See concepts/ for the resulting page(s).

## Human feedback
Approved — applied.