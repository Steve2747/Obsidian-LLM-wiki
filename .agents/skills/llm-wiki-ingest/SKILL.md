---
name: llm-wiki-ingest
description: Compatibility alias for requests to ingest Raw material into this LLM Wiki. Route all mutation work to the repo-local llm-wiki-librarian skill and its deterministic proposal path.
---

# LLM Wiki Ingest Compatibility Alias

Read and follow `../llm-wiki-librarian/SKILL.md`. Do not use the retired
direct-write ingest sequence. All Wiki mutations must pass through the typed
proposal, validator, transaction, receipt, and Review lifecycle owned by the
main librarian skill.
