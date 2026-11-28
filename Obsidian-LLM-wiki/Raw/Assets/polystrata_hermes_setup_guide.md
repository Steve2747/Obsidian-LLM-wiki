# PolyStrata AI & Hermes Agent Setup Guide

## Hardware Profile
- **Device:** Steves91
- **Processor:** Intel Core Ultra 9 185H (2.30 GHz)
- **RAM:** 32.0 GB (31.6 GB usable)
- **GPU:** NVIDIA GeForce RTX 4060 Laptop GPU (8 GB VRAM) + Intel Arc Graphics (128 MB)
- **OS:** Windows (64-bit, x64)
- **Available Storage:** ~349 GB free (605 GB of 954 GB used)

---

## 1. What is PolyStrata AI?
**PolyStrata** (from Simplex AI) is an open-source local inference engine and installer designed to run large Mixture-of-Experts (MoE) AI models on consumer PCs using tiered GPU and CPU/system RAM memory.

- **Tiered GPU + CPU Execution:** Frequently used MoE experts stay in GPU VRAM while the CPU computes remaining experts from system RAM.
- **Two Engines:**
  - **Strata Engine:** Runs `Qwen3.8-Flash-Next` (requires 12 GB+ VRAM).
  - **PolyStrata Engine:** Runs 11 models—including `GLM 5.3 Flash`, `DeepSeek V4 Flash`, `LFM2.5`, `Qwen3.6`, `Ornith 1.5`, `Gemma 4`, `Tiel Coder`, and `MiniCPM-V`—with an 8 GB laptop GPU tier.
- **Local API & UI:** Launches a browser dashboard (`http://127.0.0.1:8080`) with OpenAI- and Anthropic-compatible localhost endpoints (`http://127.0.0.1:8080/v1`).

---

## 2. Best Models for an 8 GB RTX 4060 Laptop + 32 GB RAM

| Model | Best Use Case | 8 GB Laptop Speed (Write / Read) | Notes for Your Setup |
| :--- | :--- | :--- | :--- |
| **Qwen3.6-35B-A3B** | General chat, reasoning, & tool calling | **94–100 tok/s** / 1,690 tok/s | Primary pick for Hermes Agent; fastest overall on 8 GB VRAM |
| **Gemma 4 26B-A4B** | Fast general tasks & prompt reading | **92–93 tok/s** / 2,240 tok/s | Very quick prompt ingestion with low RAM overhead |
| **Tiel Coder 35B-A3B** | Coding agents & vision (reads images) | **83 tok/s** / 1,700 tok/s | Quantized for coding/terminal agents (14–23 GB file) |
| **LFM2.5-24B-A2B** | Lightweight speed & huge prompt reading | **70–73 tok/s** / 3,600 tok/s | Uses ~16–20 GB RAM; leaves plenty of headroom for Windows apps |
| **MiniCPM-V 4.7 35B** | Multimodal / reading images & screenshots | **64 tok/s** / 1,150 tok/s | Vision-focused 35B MoE (16–29 GB file) |

---

## 3. Windows Setup & Optimization Steps
1. **Target the NVIDIA GPU:** Ensure PolyStrata uses the RTX 4060 rather than the Intel Arc iGPU during setup (`nvidia-smi` can verify GPU visibility).
2. **Download & Run the Installer:**
   - Grab the release from the official PolyStrata GitHub repository (`https://github.com/simplexai-labs/PolyStrata`).
   - Extract it to your NVMe drive and run `START-HERE.bat` (or `START-HERE.bat --setup --family qwen36`).
3. **Manage System RAM Headroom:** Close memory-heavy browser tabs before starting a 35B model so Windows keeps the warm-tier experts locked in RAM without paging to disk.
4. **Reserve VRAM for Windows UI (If Needed):** Launch with `START-HERE.bat --vram-reserve-mib 1024` to leave 1 GB of VRAM free for Windows display tasks.
5. **Calibrate for Your Hardware:** Run `START-HERE.bat --calibrate` (~15–30 minutes) to benchmark and save the optimal CPU/GPU split for the Core Ultra 9 185H + RTX 4060.

---

## 4. Connecting PolyStrata to Hermes Agent

### Option A: Via CLI (`hermes model`)
1. Run `hermes model` in PowerShell or Windows Terminal.
2. Select **Custom OpenAI-Compatible Endpoint**.
3. Set **Base URL** to `http://127.0.0.1:8080/v1`.
4. Enter any dummy **API Key** (e.g., `local` or `polystrata`).
5. Set the **Model Name** to `qwen3.6-35b-a3b` (or `strata`) and set context length to `32768`.

### Option B: Via `config.yaml`
Edit `%LOCALAPPDATA%\hermes\config.yaml` (or `~/.hermes/config.yaml`):

```yaml
model:
  provider: custom
  default: qwen3.6-35b-a3b
  base_url: http://127.0.0.1:8080/v1
  api_key: local
  context_length: 32768
```

### Hermes-Specific Performance Tips
- **Context Size:** Keep context at **32,768 (32K)** (or **65,536** if quantized KV cache is enabled) to avoid RAM paging on 32 GB total system memory.
- **Offload Auxiliary Tasks:** Route background `auxiliary` tasks (session summaries, memory compression, background subagents/cron jobs) in `config.yaml` to a lightweight 2B–4B local model or free cloud endpoint so your 35B PolyStrata instance stays responsive for interactive chat.
- **Leave RAM Buffer for Docker/Tools:** If running Docker execution backends or headless browsers via Hermes, keep 6–8 GB of RAM free for Windows and containers.
