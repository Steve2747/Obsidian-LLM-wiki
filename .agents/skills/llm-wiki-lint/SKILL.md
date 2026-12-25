---
name: llm-wiki-lint
description: Validate v2 LLM Wiki system health, frontmatter, provenance, links, source traceability, derived indexes, Review state, and receipts. Use when checking a vault after librarian work, before a commit or release, or when diagnosing knowledge-graph drift without bypassing the canonical librarian workflow.
---

# LLM Wiki Lint

1. Run the read-only contract and recovery check:

```bash
python3 scripts/librarian_tool.py doctor
```

Stop and report any interrupted transaction. Do not repair it by directly
editing operational files.

2. Run deterministic knowledge checks:

```bash
python3 scripts/wiki_tool.py build
python3 scripts/wiki_tool.py lint
python3 scripts/wiki_tool.py source-lint
```

3. Check `librarian preflight`. Treat `no_work` as success. If it requests
Review synchronization, use the canonical Review sync command instead of
editing case state.

4. Report issues by layer: Raw, Review, Wiki, derived state, and receipts. Fix
ordinary note-quality drift only through the
appropriate librarian proposal or human Review path. Never invent citations,
rewrite receipts, directly mutate generated projections, or infer successful
memory retention.

Use `Schema/lint-checklist.md` for the quality gates and
`Schema/command-reference.md` for exact commands.
