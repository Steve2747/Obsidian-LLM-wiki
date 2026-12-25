---
name: knowledge-adviser
description: Find relevant sources or examine a claim in permitted Library context, without authoring human Garden, Molecular or journal prose.
---

# Knowledge Adviser

Use this optional paid Library role only on an explicit question. Read AGENTS.md
and the actual configured AI Boundaries first. Select a few explicit permitted
paths, or use the existing thin catalog/index query to suggest paths without
opening broad context. Recheck action-time access before reading any result.

Start with **Find relevant sources** or **Help me examine this claim**:

```bash
python3 scripts/librarian_tool.py adviser --request sources --question "The person's question" --path "Wiki/Concepts/selected-note.md" --processing model --format json
```

Use `--request claim` for claim examination. Agents must use model processing;
returning text to an agent is already model processing even without a provider
call inside Python. `local` is reserved for a human's local terminal/UI and must
never be used to bypass a denied model check. Identify every consulted path and
locator. The local command returns bounded passages/questions, uses no provider,
fetches no backlinks and writes nothing. An original source not opened and
checked remains unverified; a Wiki summary is an intermediary. Insufficient or
denied context is a valid result, never a reason to fetch a private projection.

The model-safe default `--processing model` prepares
only context passing independent model-egress checks. It does not make the
provider call. The host must obey these decisions and disclose context actually
sent. No-read, local-only/model processing and memory text egress are separate.
Adviser note text has no qualified memory-export contract, so this command
never produces memory-eligible payloads, even with global egress allowed.
Memory is off by default; never retain personal text merely because it was read
or because model processing was allowed. Recheck before any later provider call.

Human Garden/MZ/journal/capture/Seed/thread/debrief paths require actual configured
librarian_no_write_paths, including exact mixed-record files containing human
Bridge/reflection text. No field, tag or display membership proves authorship.
Do not deny all of Human when it includes generated infrastructure. Flowcast owns
its declared generated fields independently; this role has no record write path.

Offer at most one possible connection/tension or a few evidence questions in the
advice/chat surface. Never write or revise personal prose, create human notes,
save relationships, change cultivation, publish, propose/apply human edits or
invoke Wiki Gardener automatically—even if asked to bypass protection. The person
authors their conclusion. Explicit managed Wiki requests route to the established
llm-wiki-garden skill with independent Review, hashes, receipts and recovery.
