---
title: Computer Hardware Reference
created: 2026-11-27
updated: 2026-11-27
type: concept
tags: [gpu]
summary: Your laptop's hardware configuration for reference
sources: []
---

# Computer Hardware Reference

Your laptop's documented configuration. Record any upgrades (RAM, SSD) here as they occur.

## Specs
| Component | Details |
|---|---|
| Processor | Intel Core Ultra 9 185H (2.30 GHz) |
| Installed RAM | 32.0 GB (31.6 GB usable) |
| Graphics card | NVIDIA GeForce RTX 4060 Laptop (8 GB) |
| Intel(R) Arc(TM) Graphics | Display-side reservation (128 MB label); I/O path only, not an LLM compute target |
| Storage | 601 GB of 954 GB used |
| System type | 64-bit OS, x64-based processor |
| Device | Steves91 (Device ID 805A59AA-3B05-4E97-A40F-27D7EEF82E4E) |

## Notes
- The Intel Arc "128 MB" entry is a display-plane reservation, not total GPU memory. Treat the RTX 4060 Laptop 8 GB as the only compute GPU.
- The terminal backend runs in a Docker container on WSL2; it has no GPU access (no `/dev/nvidia*`, no `nvidia-smi` in the container). The local LLM must be served from the laptop itself (WSL2-native Ollama), not from the container.

## Sources
- System reported data (dxdiag / Settings > System > About)
