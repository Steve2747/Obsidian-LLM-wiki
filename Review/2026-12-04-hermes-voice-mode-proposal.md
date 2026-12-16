---
type: llm-wiki-review
status: applied
decision: approve
revision: 2
operation: create
target: concepts/hermes-voice-mode.md
sources:
  - Raw/Youtube/Hermes Agent Voice Mode with Live Transcription.md
---

# Proposed Wiki change

## What will change
Create one concept page on Hermes Agent voice mode: push-to-talk (Ctrl+B) + voice-activity detection, live streaming transcription (stt.streaming), the STT engine picks, the TTS reply picks, Telegram/Discord reply modes (/voice, /voice tts, /voice off, persisted across gateway restarts), Discord voice channels, the stop-word rule, and the separate wake-word feature. Source: ActionableOps, "Hermes Agent: Voice Mode with Live Transcription" (2026-10-07). **No existing page covers voice/audio** — this is new coverage, not a duplicate.

## Proposed content (outline)
```markdown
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
```

Key sections to draft: setup (hermes tools, FFmpeg); push-to-talk Ctrl+B + VAD; live transcription + drop fallback; STT picks (faster-whisper local/free ~150 MB, Groq free, OpenAI paid); TTS picks (Tool Gateway/Portal, Edge TTS free, ElevenLabs, NeuTTS local); gateway reply modes + persistence; Discord voice channel; stop-word rule (only "stop" ends it); wake word is separate.

## Evidence and uncertainty
- All commands/flags and the engine picks are in the transcript (0:00–2:18) and the command list.
- The specific model/version names and pricing (Portal subscription tiers) may have drifted since recording — mark as "as of recording" and defer exact versions to current docs.
- Uncertainty: exact `hermes tools` subcommands and any renamed keys (stt.streaming) — verify against current Hermes docs before publishing specifics.

## Applied
Approved and created 2026-12-04: `concepts/hermes-voice-mode.md`.

## Human feedback
Approved — applied.