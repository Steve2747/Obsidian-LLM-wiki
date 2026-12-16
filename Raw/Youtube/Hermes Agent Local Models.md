---
title: "Hermes Agent: Local Models"
source: "https://www.youtube.com/watch?v=hSrmgj5vM88&list=PLG3nsLXx7imI&index=2"
author:
  - "[[ActionableOps]]"
published: 2026-11-01
created: 2026-12-04
description: "Run an open model entirely on your own computer with Hermes. Local Models is built into the desktop app and on by default: Hermes installs and manages llama.cpp, picks the build that fits your hardwar"
tags:
  - "clippings"
---
![](https://www.youtube.com/watch?v=hSrmgj5vM88)

Run an open model entirely on your own computer with Hermes. Local Models is built into the desktop app and on by default: Hermes installs and manages llama.cpp, picks the build that fits your hardware, and handles memory, so there is no account, no API key, and nothing to tune.  
  
\## Additional Resources  
  
\*\*Source articles\*\* (every command and setting shown is documented here)  
\- \[Local Models\](https://hermes-agent.nousresearch.com/docs/user-guide/local-models) · primary · desktop availability, the four-step setup, hermes model, how models are priced for your machine, memory management, finding more models, your own llama-server, and local\_runtime config  
  
\*\*Commands and settings shown in this video\*\* (copy-paste)  
\- Desktop: Settings, Providers, Local Models, then Install runtime, Download, Use  
\- Same setup from a terminal: \`hermes model\` then choose Local models (Ctrl+C pauses a download, choose the model again to resume)  
\- Probe an extra port for your own llama-server, in config.yaml: \`local\_runtime: { backend: auto, detect\_ports: \[8081\] }\` (the default probe is :8080)  
  
\*\*Related how-tos in the Hermes docs\*\* (further reading, not sources)  
\- \[Run Hermes Locally with Ollama\](https://hermes-agent.nousresearch.com/docs/guides/local-ollama-setup) · manual setup with Ollama  
\- \[Run Local LLMs on Mac\](https://hermes-agent.nousresearch.com/docs/guides/local-llm-on-mac) · manual setup on Apple Silicon  
  
\*\*Series episodes that build on this\*\*  
\- E82 · Local Ollama Setup  
\- E51 · Run Local LLMs on Mac  
\- E55 · Configuring Models  
  
\---  
  
You can now: run a model fully on your own machine from the Hermes desktop app or terminal, and know what fits before you download it.  
  
Based on the Hermes Agent docs by Nous Research. Built by ActionableOps.

## Transcript

**0:00** · From Actionable Ops, here's how to run a model entirely on your own computer with Hermes. No account, no API key, and nothing to tune.

**0:11** · Local models is built into the desktop app, and it's on by default on Mac, Windows, and Linux. Hermes downloads and manages the engine, llama.cpp, and picks the right build of each model for your hardware. It handles memory, too, so you never touch context sizes, GPU layers, or quantization. Once a model is downloaded, nothing leaves your machine.

**0:35** · Getting started takes four steps. Open settings, then providers, then local models. Click install runtime, and Hermes fetches the official build for your hardware and verifies it. Pick a model from the catalog, click download, then click use.

**0:52** · New chats now run locally, and going back to a cloud provider is one click in the model picker.

**0:58** · Prefer a terminal? Run Hermes model and choose local models. You get the same catalog priced for your machine with a star on the recommendation.

**1:08** · It installs the engine, downloads with live progress, starts the server, and makes the model your default. Control C pauses a download, and picking the model again resumes it.

**1:20** · Every model is checked against your machine before you download it. Green means it fits your GPU. Amber means it spills into system memory and runs slower. And red means it's too big.

**1:32** · Hermes picks the highest quality build that runs fully on your GPU, and it never goes below 4-bit. Its recommendation is the best model that fits and still hits a predicted 20 tokens a second or more.

**1:46** · There are no memory knobs to learn. A model starts with a context window, how much of the chat it can hold at once, sized to fit your GPU.

**1:55** · It grows as the conversation needs room.

**1:58** · So, a context window grown message in the status feed isn't an error. Every recommended model gets at least a 64K window, and an idle model unloads after 15 minutes, then reloads on your next message.

**2:12** · The catalog is a starting point, not a fence.

**2:15** · The find more models section searches all of Hugging Face with a fit check on every file, and the add model file button links a GGUF model file you already have without copying it.

**2:28** · If you already run your own llama server, Hermes detects it and uses it instead of starting its own.

**2:35** · That's local models built by Nous Research. And for more how-tos like this, that's actionableops.com.