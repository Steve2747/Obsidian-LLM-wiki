---
title: "Hermes Agent: Voice Mode with Live Transcription"
source: "https://www.youtube.com/watch?v=fVAnKu_9ZuI&list=PLG3nsLXx7imI&index=5"
author:
  - "[[ActionableOps]]"
published: 2026-10-07
created: 2026-12-04
description: "Hermes Agent: Voice ModeHold a key, talk to Hermes, hear it talk back. Covers CLI push-to-talk (Ctrl+B, voice activity detection), the new live transcription (stt.streaming: true on OpenAI, xAI, or"
tags:
  - "clippings"
---
![](https://www.youtube.com/watch?v=fVAnKu_9ZuI)

Hermes Agent: Voice Mode  
  
Hold a key, talk to Hermes, hear it talk back. Covers CLI push-to-talk (Ctrl+B, voice activity detection), the new live transcription (stt.streaming: true on OpenAI, xAI, or ElevenLabs, with fallback so a dropped stream never loses a take), speech-to-text picks (faster-whisper local and free, Groq free tier, OpenAI paid), text-to-speech picks (Tool Gateway on a Portal subscription, ElevenLabs, Edge TTS, NeuTTS), Telegram and Discord reply modes (/voice, /voice tts, /voice off, persisted across gateway restarts), Discord voice channels, the stop-word rule, and the separate wake word feature.  
  
\## Commands shown  
\- Configure voice providers (installs missing extras): hermes tools  
\- Enable voice mode: /voice on  
\- Record: Ctrl+B  
\- Speak on every message: /voice tts  
\- Text only: /voice off  
\- Live transcription: stt.streaming: true  
  
\## Learn more  
\- Docs: https://hermes-agent.nousresearch.com/docs/user-guide/features/voice-mode  
\- Episode page: https://actionableops.com/hermes-howto/voice-mode  
  
Based on the Hermes Agent docs by Nous Research. Built by ActionableOps.

## Transcript

**0:00** · From Actionable Ops, here's how to talk to Hermes out loud with voice mode.

**0:06** · Typing isn't the only way in. Hold one key, say what you need, and Hermes answers out loud. That works in the terminal, on Telegram, and on Discord.

**0:17** · It'll even join a Discord voice channel and talk with you there.

**0:22** · First, install the voice extras. It's the command on screen, and it brings in the audio pieces Hermes needs. You'll also want FFmpeg on your system. Then start Hermes and run {slash} voice on.

**0:35** · Press control plus B and talk. When you stop, voice activity detection notices and sends it for you.

**0:44** · Here's the good part. Flip streaming on in your config, the line on screen. Now your words show up while you're still talking, and the transcript's ready the moment you stop. You'll need your own Open API, XAI, or 11Labs key for this.

**1:00** · And if the stream drops, Hermes falls back to the normal path. You won't lose what you said.

**1:07** · Now, which engine hears you? Start with faster Whisper. It runs on your own machine, it doesn't need an API key, and the model's about 150 megabytes. If you'd rather not run it locally, Groq is fast with a free tier. For the best quality, pay for Open API Whisper.

**1:27** · For the voice that talks back, the easy route is the tool gateway. On a paid News Portal subscription, it handles speech on the server side with no keys to set up. Without Portal, stick with Edge TTS. It's free and it sounds good.

**1:44** · Pick 11Labs for premium quality or NewTTS to keep it all on your machine.

**1:51** · Then there's Telegram and Discord. You don't touch a config file there. You just tell her how to answer. /voice turns spoken replies on and off. For every message spoken, you /voice TTS and /voice off takes you back to text.

**2:08** · Hermes remembers your pick even after the gateway restarts. In a Discord voice channel, the bot joins, listens, and answers out loud.

**2:18** · One thing trips people up. Saying stop ends a hands-free chat, but only if stop is all you say. Put it in a sentence and Hermes keeps listening. Also, voice mode is push-to-talk. It isn't always listening. If you want to say, "Hey Hermes." to start a session, that's a separate feature called wake word.

**2:39** · That's Hermes voice mode, built by News Research. And for more how-tos like this, that's actionableapps.com.