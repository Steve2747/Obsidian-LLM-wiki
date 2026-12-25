---
title: "Hermes Agent Mobile App Is Out Of Beta ✨ Setup Guide & Workflow Tips"
source: "https://www.patreon.com/wanderloots/posts/hermes-agent-app-177953661"
author:
published: 2026-12-16
created: 2026-12-16
description: "The missing piece of using Hermes is finally released: the mobile app. With the new mobile app, you can work seamlessly between your phone a"
tags:
  - "clippings"
---
![](https://www.youtube.com/watch?v=StqeCi879GQ)

The missing piece of using Hermes is finally released: the mobile app. With the new mobile app, you can work seamlessly between your phone and desktop, starting a chat in one place and switching to the other.

The mobile app makes it incredibly easy to keep working on the go, including specialized inputs like voice memos and device integrations that make it not only extend your workflow to another device, but optimize it.

Let's take a look!

> If these free guides help you, please consider becoming a paid member or checking out my Agentic Librarian LLM Wiki kit. Your support gives me more time to test these workflows and share what I learn. Thank you 🫡

Official Link: [https://hermesagent.com/mobile](https://hermesagent.com/mobile)

Nous Portal Discount Code: [https://portal.nousresearch.com/r/wanderloots](https://portal.nousresearch.com/r/wanderloots) (if you want to host in Hermes Cloud)

## Before you start: setup and configuration

If you followed my [web app tutorial](https://youtu.be/6oRKoHsyxnE), you can already open a Hermes chat on your phone.

![](https://c10.patreonusercontent.com/4/patreon-media/p/post/177953661/d84d8cf386434276b22c25bac9e61e88/eyJhIjoxLCJ3Ijo4MjB9/1.gif?token-hash=vF74MqyZXClWvaheApjK8DrGKZFNS0Y804zqNv689rk%3D&token-time=1798675200)

- **To connect your phone:** [My Web App setup guide](https://www.patreon.com/wanderloots/posts/how-to-use-on-177197386) for Mac and Windows covers the private server address and Hermes login. If that setup already works in your phone’s browser, choose the self-hosted option in the app and reuse both. Your computer needs to stay awake.
- If you use Hermes Cloud instead, sign in through Nous Portal and skip the self-hosted setup. You [can use my link to get $15 off your first paid month](https://portal.nousresearch.com/r/wanderloots).
- **To configure your agents:** [My Hermes Desktop guide](https://www.patreon.com/wanderloots/posts/hermes-is-out-of-177744791) shows where to change an agent’s model, skills, and Actions. I prefer doing that on a larger screen. When I connect to the same server from my phone, those agents are already there.

## Choose how to talk to your agent

**Type or dictate** when you know what you want to ask. Keyboard dictation gives you text you can edit before sending. I’d use that for a short instruction where a project name or a particular word matters.

**Send a voice memo** when you want to finish a thought before the agent replies. Open the chat you want the recording to belong to, tap **+**, choose the voice message option, and record. You can pause to think or change your mind halfway through. Hermes gets the recording when you send it. In the video, the audio also appeared in the same chat on my desktop, so I could go back to what I actually said, not just the agent’s summary.

I use voice memos a lot for ideas that aren’t structured yet. One way to try it: talk through a few ideas for a project, then ask, **“Which of these did I decide to do, and which was I just considering? List them separately.”** That’s more useful to me than turning every passing thought into a task.

If you want to keep the original in **Voice Memos**, record there first. Open the recording, tap **More → Share → Save to Files**, then attach the exported.m4a to your Hermes chat.\[1\] That gives you two copies with different jobs: one in your own audio library and one in the project where you want to use it.

**Use Live Mode** when you want a conversation. Open the chat’s **⋯** menu and turn on **Live Mode**. You can interrupt an answer or ask a follow-up out loud. I like this for working through something I don’t understand. If the agent jumps in before you’ve finished thinking, look under the agent’s **Voice** settings to adjust the pace.

**Use the camera, document scanner, or drawing tool** when something is easier to show. For example, open a project chat from your phone and scan a page of handwritten notes into it. The page is there when you return to the desktop chat, without having to AirDrop the scan to yourself.

## Pick up work you already started

Tap an **agent’s name** for its ongoing chat. I use that for general check-ins. For a dedicated task, choose **New Chat** and select the project you want it filed under. In the video I started a chat on my phone in my Tutorials project and showed where it appeared on my Mac. To continue earlier work, open the existing chat rather than starting another one.

For a team, use a group chat to talk to several agents together, or check your Kanban work to see which tasks are still in progress. If you have agents on more than one computer, you can add those servers to the mobile app, too.

## Let your agent notify you when it needs input

Signing in lets you check on your agent. Pairing notifications lets your self-hosted server reach you when you’re not looking at the chat.\[2\]

1. Open **Settings → Notifications** in the mobile app and select the server that runs your agent.
2. Tap **Enable**, allow notifications on the phone, and choose the alerts you want. If the app restarts the Hermes gateway during setup, wait for it to reconnect.
3. Tap **Send Test** and check that the alert arrives on your phone. If you use another server, pair that one separately.

In the walkthrough, my Researcher wanted permission to run a script. Desktop showed **Needs input**. I could read the request on my phone and allow it for that session. I also turn on **tool calls** in the chat settings so I can see what the agent has already tried before I decide.

## Optional: connect an agent to your phone’s apps

Notifications don’t grant access to your phone’s data. For that, open the specific agent’s **Profile → Connections → Device Access**. On the iPhone I showed, the options included:\[2\]

- **Calendar and Reminders:** check upcoming events or create a reminder.
- **Contacts and Location:** look up a contact or request the phone’s location while the app is open.
- **Alarms and timers:** set an alarm or start a timer.
- **Health:** request a summary of health data you’ve chosen to share.

I left Device Access off in the video. If you want to try it, I’d start with Reminders for one agent and leave the rest off. Device results go into the conversation, so if your agent uses a cloud model, that provider can receive them even though you host Hermes yourself.\[2\]

## Thoughts?

What do you think of the new mobile app? I'd love to hear your thoughts here or in the comments of the video 😊

To see a [map of my other videos and how you can continue enhancing your Hermes agent, check out this article here](https://www.patreon.com/wanderloots/posts/hermes-is-out-of-177744791).

## Sources

Official Download Links: [https://hermesagent.com/mobile](https://hermesagent.com/mobile)

\[1\] [https://support.apple.com/en-ca/guide/iphone/iph831c37815/27/ios/27](https://support.apple.com/en-ca/guide/iphone/iph831c37815/27/ios/27) (Apple: Export a Voice Memos recording to Files on iPhone)

\[2\] [https://hermesagent.com/marketplace/hermes-mobile-app-connector](https://hermesagent.com/marketplace/hermes-mobile-app-connector) (Nous Research: Hermes Mobile App Connector)

Tags

In collection