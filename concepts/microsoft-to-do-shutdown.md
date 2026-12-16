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

# Microsoft To Do Is Shutting Down (2027) — Migrate to Google Tasks

**Source:** the project's migration guide. This is the "why"; see [Tasks–To Do Sync](tasks-todo-sync.md) for the tool.

## The situation

Microsoft is retiring **Microsoft To Do on June 30, 2027** — web, Windows, Mac, iPhone, and Android, for work *and* personal accounts. Work/school accounts are pointed to **Planner**; **personal accounts (including paid M365 Personal/Family) get no replacement at all**. Microsoft says pick another app yourself — your tasks and lists will not be moved for you. An export tool is promised for later, but an export file is a snapshot, not something another app can simply pick up and run with.

So the real question isn't *whether* to move — it's *how, and when*.

## Why not wait, and why not just export once and jump

Waiting means everyone moves in the same few weeks, checking years of lists under time pressure. The quieter problem is the export itself:

- **An export is a snapshot.** The moment you save it, it goes stale. Import it and keep using To Do out of habit (most of us will — our lists, reminders, and routines live there), and the two sides drift. Every post-export change is manual, or you export again and start over.
- **A one-time move forces a cutover day** — one morning you stop the app you know and start trusting a copy you made once.

## How gradual migration works

**Tasks–To Do Sync** keeps To Do and Google Tasks in a continuous two-way sync. Install once; from then on the two sides stay identical — tasks, lists, subtasks, notes, due dates, completion — updated automatically every ~10 minutes, in both directions. That changes the shape of the move:

- **Your lists move themselves.** Add, edit, or finish a task in To Do and it appears in Google Tasks — nothing to re-type or re-export.
- **Keep using To Do as long as it lives.** No cutover day, no leap of faith. Google Tasks becomes a complete, live copy while your routine stays put.
- **Check the copy any time** — open Google Tasks in Gmail, Calendar, or the phone app and compare. By the deadline you'll have months of proof everything is there.
- **On June 30, 2027, nothing dramatic happens** — you just stop opening To Do. Your lists are already home.

Recurring tasks work the way they should: each app's own engine keeps generating its series, and the sync keeps the tasks in step without disturbing either side's schedule.

The engine runs inside **your own Google account**, in a Google Apps Script project that belongs to you — no third-party server ever sees your task lists, and the tool is free and open source.

## After To Do is gone

Moving to Google Tasks isn't the end of the road. The sync engine is built so either side can be swapped: the planned next step is for the Microsoft leg to give way to **CalDAV**, the open standard Apple Reminders and many other apps speak natively — keeping a living bridge between Apple Reminders and Google Tasks long after To Do is gone. You'd be moving onto open ground, with a plan for what comes next. *(Stated as planned, not yet shipped.)*

## Get started

1. Download the Windows installer from the project site and run it.
2. Follow the setup wizard — it walks through connecting your Microsoft and Google accounts, step by step, no terminal or code.
3. Open the sync panel to watch the first sync and check status/settings.
4. Go back to using To Do exactly as before — your lists are already on their way.

On Mac or Linux, the same site walks you through a one-command install that ends in the same place.

> One thing is still open, and it shapes the plan: once To Do is gone, what do you want on your Windows desktop — an existing app your tasks flow into, a small dedicated window into Google Tasks, or something else? The project is collecting answers via GitHub Issues while there's time to build the right thing.

Microsoft gave To Do users a deadline; it didn't give personal accounts a destination. Google Tasks already sits in the Gmail and Calendar you use daily — and with gradual sync you can be fully moved well before the deadline, with no cutover day.

*This article is from the tool's author and is persuasive by design; treat the migration argument as informed opinion and verify the 2027 date and Microsoft's current guidance against Microsoft's own notices.*