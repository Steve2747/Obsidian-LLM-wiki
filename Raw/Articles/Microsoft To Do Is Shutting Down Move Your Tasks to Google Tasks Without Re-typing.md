---
title: "Microsoft To Do Is Shutting Down: Move Your Tasks to Google Tasks Without Re-typing"
source: "https://simonchai-tw.github.io/tasks-todo-sync/migration-guide.html"
author:
published: 2027-06-29
created: 2026-12-06
description: "Microsoft is retiring Microsoft To Do on June 30, 2027, and personal accounts get no replacement. Move your tasks and lists to Google Tasks gradually with continuous two-way sync, and keep using To Do until the day it shuts down."
tags:
  - "clippings"
---
Microsoft is retiring Microsoft To Do on June 30, 2027. The app goes away on the web, Windows, Mac, iPhone, and Android, for work and personal accounts alike. If you use a work or school account, Microsoft points you to Planner. If you use a personal account, including a paid Microsoft 365 Personal or Family subscription, there is no replacement at all. Microsoft's guidance is to pick another task app yourself, and your tasks and lists will not be moved for you. An export tool has been promised for later, but an export file is not something another app can simply pick up and run with.

So the question is not whether to move. It is how, and when.

## Why not wait, and why not just export once and jump?

Waiting has an obvious cost: everyone will be moving in the same few weeks, and you will be checking years of lists under time pressure. But the quieter problem is the export itself.

An export is a snapshot. The moment you save it, it starts going stale. If you import it into a new app and keep using To Do out of habit, and most of us will, because our lists, reminders, and routines live there, the two sides drift apart. Every change you make in To Do after the export has to be carried over by hand, or you export again and start over. A one-time move forces a cutover day: one morning you stop using the app you know and start trusting a copy you made once.

There is a calmer way to do this. Move gradually, while you keep working.

## How gradual migration works

Tasks-To Do Sync keeps Microsoft To Do and Google Tasks in a continuous two-way sync. You install it once, and from then on the two sides stay identical: tasks, lists, subtasks, notes, due dates, and completion status, updated automatically every 10 minutes, in both directions.

That changes the shape of the move completely:

- **Your lists move themselves.** Add, edit, or finish a task in To Do, and it appears in Google Tasks. Nothing to re-type, nothing to re-export.
- **You keep using To Do for as long as it lives.** There is no cutover day and no leap of faith. Google Tasks quietly becomes a complete, live copy while your daily routine stays exactly where it is.
- **You can check the copy any time.** Open Google Tasks in Gmail, in Google Calendar, or in the app on your phone, and compare. By the time the shutdown gets close, you will have months of proof that everything is there.
- **On June 30, 2027, nothing dramatic happens.** You simply stop opening To Do. Your lists are already home.

Recurring tasks are handled the way they should be: each app's own engine keeps generating its series, and the sync keeps the tasks themselves in step, without disturbing either side's schedule.

The sync engine runs inside your own Google account, in a Google Apps Script project that belongs to you. No third-party server ever sees your task lists, and the tool is free and open source.

## What happens after To Do is gone?

The move to Google Tasks is not the end of the road. The sync engine is built so that either side can be swapped, and the next step is already planned: after To Do retires, the Microsoft side of the bridge gives way to CalDAV, the open standard that Apple Reminders and many other apps speak natively. That keeps a living bridge between Apple Reminders and Google Tasks, long after To Do is gone. You are not moving into another walled garden. You are moving onto open ground, with a plan for what comes next.

## Tell us what you want on Windows

One thing is still open, and your answer shapes the plan: once To Do is gone, what do you want on your Windows desktop? An existing app your tasks should flow into, a small dedicated window into Google Tasks, or something else? We are collecting answers now, while there is still time to build the right thing. Tell us in the project's GitHub Issues: [https://github.com/simonchai-tw/tasks-todo-sync/issues](https://github.com/simonchai-tw/tasks-todo-sync/issues)

## Get started

1. Download the Windows installer from the project website and run it.
2. Follow the setup wizard. It walks you through connecting your Microsoft account and your Google account, step by step, with no terminal and no code.
3. Open the sync panel to watch the first sync and check your status and settings.
4. Go back to using To Do exactly as before. Your lists are already on their way.

On a Mac or Linux, the same website walks you through a one-command install that ends in the same place.

Microsoft gave To Do users a deadline. It did not give personal accounts a destination. Google Tasks is already sitting inside the Gmail and Calendar you use every day, and with a gradual sync you can be fully moved long before the deadline, without a single cutover day.