---
title: Hermes Agent — Voice Mode
created: 2026-12-04
updated: 2026-12-04
type: concept
tags: [agent, voice, hermes]
sources:
  - Raw/Youtube/Hermes Agent Voice Mode with Live Transcription.md
summary: Hermes voice mode — push-to-talk + live transcription, STT/TTS picks, Telegram/Discord reply modes, stop-word and wake-word rules.
---

# Hermes Agent — Voice Mode

**Source:** `Raw/Youtube/Hermes Agent Voice Mode with Live Transcription.md` — ActionableOps, 2026-10-07.

Hold a key, talk to Hermes, and it answers out loud — in the terminal, on Telegram, and in Discord (including joining a voice channel). Voice mode is **push-to-talk**, not always-on.

## Setup

- Install the voice extras (the command the video shows) — pulls in the audio pieces Hermes needs.
- **FFmpeg** must be available on the system.
- Start Hermes and enable voice mode: `/voice on`.

## Push-to-talk + voice activity detection

- Press **Ctrl+B** and talk. When you stop, **voice activity detection (VAD)** notices and sends it for you.
- Voice mode is push-to-talk — it is *not* listening all the time.

## Live transcription

- Flip streaming on in config (`stt.streaming: true`) and your words appear **while you're still talking**, with the transcript ready the moment you stop.
- Requires your own OpenAI, xAI, or ElevenLabs key.
- If the stream drops, Hermes **falls back** to the normal path — you won't lose what you said.

## Speech-to-text picks (who hears you)

- **faster-whisper** — runs locally, free, no API key; the model is ~150 MB. Good default.
- **Groq** — fast, free tier. Good if you'd rather not run it locally.
- **OpenAI Whisper** — best quality; paid.

## Text-to-speech picks (who talks back)

- **Tool Gateway** — the easy route; on a paid Portal subscription it handles speech server-side with no keys to set up.
- **Edge TTS** — free and sounds good; the pick without Portal.
- **ElevenLabs** — premium quality.
- **NeuTTS** — keeps it all on your machine.

## Telegram / Discord reply modes

You don't edit config on these — you just tell Hermes how to answer:

- `/voice` — turn spoken replies on/off
- `/voice tts` — speak every message
- `/voice off` — back to text

Hermes **remembers your pick across gateway restarts**. In a **Discord voice channel**, the bot joins, listens, and answers out loud.

## Gotchas

- **Stop-word rule:** saying "stop" ends a hands-free chat — but **only if "stop" is all you say**. Put it in a sentence and Hermes keeps listening.
- **Wake word is separate:** saying "Hey Hermes" to start a session is a distinct feature, not part of voice mode.

## Source

For current keys/commands, defer to the live Hermes docs (`features/voice-mode`) and the episode page — model and provider names and pricing may have drifted since recording. See [[ai-agent-config]] for the broader agent setup.