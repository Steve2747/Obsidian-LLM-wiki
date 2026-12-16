# PolyStrata GitHub Explained: Tiered Memory for Local AI Beyond VRAM

**Source:** [https://www.youtube.com/watch?v=APpPpYIXwlw&t=7s](https://www.youtube.com/watch?v=APpPpYIXwlw&t=7s)

**Summary:** PolyStrata is an experimental local inference engine using a tiered memory model (GPU VRAM, System RAM, NVMe SSD) and Mixture-of-Experts (MoE) sparsity to bypass VRAM limits for running large local LLMs. It leverages speculative decoding and local APIs to provide a localized, private inference backend compatible with OpenAI/Anthropic endpoints.

**Key Concepts:**
*   **Tiered Memory:**
    *   **Hot Tier (GPU VRAM):** Holds frequently accessed experts for high-speed processing.
    *   **Warm Tier (System RAM):** Holds experts that don't fit in VRAM, processed by the CPU.
    *   **Cold Tier (NVMe SSD):** Stores the massive underlying model files for in-place execution.
*   **Mixture-of-Experts (MoE) Sparsity:** Distributes computational load across experts, meaning only a small fraction of the model is active per token, reducing VRAM requirements.
*   **Speculative Decoding:** Uses a small draft block to guess token sequences, which the main model verifies in a single pass, accelerating generation speed (1.2x to 1.3x).
*   **Hardware Constraints:** Performance is highly dependent on hardware topology (e.g., Windows memory pinning limits, NVMe speed).
*   **API & Security:** Provides local OpenAI/Anthropic-compatible APIs, ensuring all data remains physically localized on the host machine.

**Caveats:**
*   **Experimental:** The engine is experimental; deployment success is not guaranteed across all systems.
*   **Instability:** Initialization faults and runtime fragility exist, especially with multimodal quantization and reloading chat logs.
*   **Licensing:** Specific model weights may have legal constraints (e.g., revenue caps for commercial deployment).
*   **OS Bottlenecks:** Windows memory policies can limit performance gains due to GPU/RAM locking restrictions.

**For details and deployment scripts, consult the official GitHub repository.**