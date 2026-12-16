---
type: llm-wiki-review
status: applied
decision: approve
revision: 2
operation: extend
target: concepts/ollama-setup.md (+ ai-agent-config.md)
sources:
  - Raw/Youtube/Run Your Own Agentic AI 🦙 Full Ollama Setup + Hermes Workflow.md
---

# Proposed Wiki change

## What will change
**Do NOT create a new page** — this video largely duplicates existing coverage (`ollama-setup`, `local-llm-config`, `polystrata-local-inference`, `ai-agent-config`). Instead, propose **extending existing pages** with the angles they currently miss. This is the one item where the right call is a judgment decision, so it's flagged explicitly.

Unique angles not yet covered well:
- **Agent-harness concept**: one local model can be harnessed by different agents (Hermes / Claude Code / Codex / OpenClaw) — "harness" framing.
- **Endpoint plumbing**: pointing an agent at the Ollama endpoint; the native `http://host:11434` vs OpenAI-compatible `.../v1` distinction; setting a custom endpoint in Hermes.
- **Context variants**: creating a 64K variant for agent use (and forcing 64K for all models) so the model is agent-ready.
- **Keep-alive / always-on**: preventing the model from unloading so a 24/7 agent stays warm.
- **Cross-machine**: running a bigger model on a desktop and reaching it from a laptop.
- **Privacy/use-case framing**: Obsidian / this LLM-wiki as a local-knowledge use case; specialized models (embedding, vision, coding, Qwen 3.6).

## Proposed content (extension, not new page)
- Add a short "Agent harness & endpoints" subsection to `ollama-setup.md` (harness framing + endpoint vs /v1 + custom endpoint in Hermes + keep-alive/24-7 + cross-machine).
- Add an "Agent-ready model variants" note to `local-llm-config.md` (context variants to 64K, why agents want it).
- Cross-link the Obsidian/LLM-wiki use case and specialized-model pointers from `ai-agent-config.md`.

## Evidence and uncertainty
- The harness/endpoint/64K-variant/keep-alive/cross-machine/Obsidian points are in the transcript (07:48–14:46).
- Uncertainty: specific commands for variants/keep-alive vary by Ollama version and platform (Desktop vs CLI) — verify current syntax before pasting exact flags; prefer describing the setting and linking to current Ollama docs over hard-coding version-specific flags.

## Decision needed
Approve the **extend-existing** approach above (recommended), or tell me to skip this file as redundant, or to create a thin standalone overview page instead.

## Applied
Approved as recommended (extend existing, 2026-12-04).
- `ollama-setup.md`: new **Agent harness & endpoints** section (harness framing, endpoint vs `/v1`, custom endpoint in Hermes, agent-ready variants, keep-alive/24-7, cross-machine).
- `local-llm-config.md`: new **Agent-ready model variants** section.
- `ai-agent-config.md`: new **Use cases & specialized models** section (vault/Obsidian, coding, specialized roles).

## Human feedback
Approved — applied.