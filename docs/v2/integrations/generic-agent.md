# Generic Agent Setup

Any agent that can read files, run Python commands, and return one small
semantic JSON object can use this vault. The agent supplies semantic judgment;
product-owned code owns proposal metadata, validation, and mutation.

Give the agent this instruction:

```text
Read AGENTS.md and use .agents/skills/llm-wiki-librarian/SKILL.md. Run
python3 scripts/librarian_tool.py preflight first. Synchronize ready Markdown
Review decisions before semantic work. Read only the assignment read_paths,
inspect its thin context_candidates, and open an expandable context or evidence
path only when a specific update, link, overlap, or contradiction requires it.
Return only paths actually opened as consulted context. Compile a multi-source
`semantic_batch_plan` as one cross-source plan rather than serial source jobs,
then use librarian submit with the bounded semantic result. Account for every
batch source through exact page evidence or a typed source_coverage
disposition and every required attributed entity through a proposed, covered,
or explicitly deferred candidate. Use the legacy
typed-proposal path only when the contract reports a blocker. Never edit Wiki
or the operational ledger directly. Report receipt IDs.
```

The agent should stop on `no_work` without model or memory calls. Review-first,
contradictions, stale targets, unsafe operations, and customized upgrade paths
remain in the same durable Review lifecycle.

The normal path is:

```bash
python3 scripts/librarian_tool.py preflight --format agent-json
python3 scripts/librarian_tool.py submit \
  --semantic-input path/to/semantic.json --format agent-json
```

The second command rechecks the preflight fingerprint, supplies proposal IDs,
timestamps, hashes, provenance and base revisions, then validates and either
promotes or queues the result. A normal Raw collection needs one preflight,
one bounded read phase, and one semantic submit—not one loop per source. A host
may pass the same JSON through standard
input with `submit --stdin`. Copy the assignment's
`submission.semantic_stub` identifiers and paths exactly, then fill it using
the inline `semantic_contract`, `page_stub`, and optional `batch_stubs`. The
complete response schema is stored at `diagnostic_schema_ref`; open it only to
resolve a validation diagnostic. This keeps normal agent context small without
weakening the contract or audit record. Existing-page section updates append
by default; replacing a section or whole page requires the explicit reasons
named by `page_contract.update_rule`. If
submit reports `repair.allowed: true`, the host may make exactly one
structure-only correction to the reported field and resubmit; a second failure
must stop. If stdin is
inconvenient, preflight creates the ignored reserved directory
`.wanderloots-llm-wiki/runtime/semantic-input/` for the temporary JSON. Do not
leave agent scratch files at the vault root.

After the person's exact Review decisions, finish with one deterministic call:

```bash
python3 scripts/librarian_tool.py complete --format agent-json
```

It synchronizes Review, runs Doctor and both lints, verifies receipt integrity,
and performs final preflight without a model or memory call.

`context_budget.status: split_required` and the accompanying
`CONTEXT_SPLIT_REQUIRED` blocker mean the mandatory evidence cannot fit beneath
the configured token limit and output reserve. Stop before model work. Do not
drop sources, raise the limit silently, or substitute summaries for the frozen
evidence.

A requested revision follows the same path. For a pending new page, preflight
binds the exact prior proposal as the immutable base. Return only requested
section updates; the deterministic core preserves everything else and returns
the replacement to the same Review case. At most one related, source-supported
new page may accompany that revision and receives its own normal Review case.
Never use a free-form full replacement or label an agent-authored replacement
as a human decision.

Optional invocation provenance:

```bash
export LLM_WIKI_INTEGRATION="your-host"
export LLM_WIKI_AGENT="your-agent"
export LLM_WIKI_MODEL="your-model"
```

For host-managed scheduling, keep the command outside Settings and pass it
explicitly to the shared gate:

```bash
python3 automation/run_if_needed.py \
  --root . \
  --automation-id my-schedule \
  -- your-agent-command
```

The wrapper starts the selected agent only when preflight reports work. The
default filesystem backend works in desktop folders, sandboxes, and Docker;
Obsidian CLI remains optional.

If Git checkpoints are enabled, a sandboxed host must allow scoped writes to
the vault's `.git` directory. Otherwise set `git_checkpoints: "disabled"` in
`LLM Wiki Settings.md` before the run. A denied checkpoint fails closed,
compensates the knowledge change, and returns `GIT_CHECKPOINT_FAILED`; the
librarian never silently falls back after a requested Git checkpoint fails.

When a person explicitly requests Managed Wiki Gardener work, load
`.agents/skills/llm-wiki-garden/SKILL.md` and return independently reviewable
ordinary proposals. Do not treat that request as blanket approval or an
autonomous background run.
