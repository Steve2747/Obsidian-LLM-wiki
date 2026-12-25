# Agentic Librarian v2 Guide For Agents

> Give this file to an AI agent after downloading the Agentic Librarian kit. Human
> users should start from `LLM Wiki Home.md`; agents should start here and in
> `AGENTS.md`.

## What this kit is

This is the prebuilt v2 LLM Wiki with:

- Raw → Review → Wiki knowledge layers
- one Obsidian Home and one multi-view Library Base
- validated user Settings
- one bounded Librarian Profile plus tested member-owned templates
- one agent-neutral librarian skill
- deterministic preflight, proposal validation, transactions, receipts,
  recovery, indexes, and linting
- optional Git checkpoints when Git is available

Python 3 and Markdown are the only core runtime requirements. The core
Raw-to-Review-to-Wiki workflow has no pip dependencies. Obsidian CLI, Git,
Hermes, Ollama, the browser rail, and memory providers are optional. The
optional signed software-update checker declares its cross-platform packages
in `scripts/wanderloots_release_bridge/requirements.txt`.

For a visual orientation, open
`Canvases/v2/LLM Wiki v2 Visual Guide.md`. Use
`Schema/command-reference.md` as the canonical technical reference.

The defaults are complete. Members may later customize only Settings
(operations), Librarian Profile (editorial intent), and `_templates/`
(new-page presentation). Concept, Entity, Topic, Comparison, Project, and Guide each
have a matching template; deterministic safety remains kit-owned.

## First setup

For an existing v1 installation, do not follow this fresh setup or copy files
over the vault. Follow `docs/v2/upgrade-from-v1.md`; the same public ZIP
contains the preview-first updater.

1. Open the folder as an Obsidian vault.
2. Open and pin `LLM Wiki Home.md`.
3. Review `LLM Wiki Settings.md`; keep `inherit` values unless the user wants
   an explicit override.
4. Run the read-only checks:

   ```bash
   python3 scripts/librarian_tool.py doctor
   python3 scripts/librarian_tool.py preflight
   ```

`no_work` is success. It must not trigger a model or memory call.

## Authority

Read `AGENTS.md`, then use
`.agents/skills/llm-wiki-librarian/SKILL.md` for ingest or maintenance.
Compatibility ingest/maintain skills route to this one skill. Vendor or bundled
wiki skills do not override the repo-local workflow.

Agents may read Raw and prepare typed proposals. They must not directly write
compiled Wiki notes, Review state, receipts, logs, indexes, or policy. The
product-owned validator and transaction engine own those changes.

## Normal librarian loop

1. Run `python3 scripts/librarian_tool.py doctor`, then
   `python3 scripts/librarian_tool.py preflight --format json`.
2. On `no_work`, stop successfully.
3. If `sync_review` is requested, run
   `python3 scripts/librarian_tool.py review sync` and preflight again. Human
   Markdown decisions do not need a model.
4. If semantic work remains, run
   `python3 scripts/librarian_tool.py scan --format json`, orient from
   Schema/catalog/adjacent Wiki notes, and prepare one bounded proposal.
5. Run `python3 scripts/librarian_tool.py validate --proposal <file>`.
   Review-first or unsafe work is held automatically.
6. Run `python3 scripts/librarian_tool.py apply --proposal <file>` only for an
   eligible proposal.
7. Report Raw, Review, Wiki, reason codes, and receipt IDs.

Review-first is the safe default and holds every proposal. Explicit automatic
mode promotes only candidates that pass the checklist and policy. Both use the
same validation path.

For a `semantic_batch_plan`, inventory significant source-local concepts and
entities before cross-source synthesis. The active response schema requires a
bounded `knowledge_candidates` ledger and exact `source_coverage`; follow it
literally. Do not expose the candidate ledger or hashes as ordinary user-facing
notes. The resulting Concept, Entity, Topic, Comparison, Project, and Guide
proposals return through the same Review lifecycle.

For an Entity candidate, preserve the conservative entity kind, only
source-supported aliases, and any explicit attribution roles supplied by the
active contract. Deliberately account for meaningful named systems and people
or agents before synthesis; never infer legal identity or create a page for a
passing mention. Rail and Obsidian may filter the resulting canonical cases by
content type, operation, and Standard/Contextual/Exception Review lane.

The Profile may prioritize evidence-backed seeds that should start small and
compound. `seed`, `active`, and `archived` describe maturity, not trust. An
optional knowledge shape such as mental model, workflow, pattern, decision
framework, or taxonomy refines one of the six existing page types rather than
creating a new folder or validator family.

## Multi-source research reports

Research authoring happens outside Library Core. A person or compatible
research producer can deliver a readable report, claim-level evidence
manifest, and captured original sources using
Research Package 1.0.0. Library Core contains the consumer contract and
verification path, not the producer's authoring skills.

The Librarian treats the report as context, verifies each short exact excerpt
against its original source, and admits only verified claims into the ordinary
proposal → Review → receipt path. Read `docs/v2/research-packages.md` for the
portable contract. Ordinary Raw notes are unchanged.

## Obsidian Review

`Review/index.md` embeds the Review view from `LLM Wiki Library.base`.
For an ordinary proposal, the exact proposed Wiki page lives flat in
`Review/Inbox/`. The user sets `review_action` to `approve`, `reject`, or
`defer`. To revise it, they edit that same page, optionally add
`review_feedback`, and approve. The next preflight detects the action; Review
sync validates revision, ETag, hashes, schema, and the exact human edit before
doing anything. `Review/Working/` is reserved for coupled packets.

The browser Rail is optional. Its default Decision Studio shows one canonical
decision; Companion is the narrow quick-action view and Dashboard exposes
global health and the technical audit. Settings → AI
Boundaries explains the same access policy used by the core. The Rail reads
canonical or rebuildable records and owns no database.

## Optional Wiki gardening

When a person explicitly asks to maintain the managed Wiki, use
`.agents/skills/llm-wiki-garden/SKILL.md`. Its deterministic scan exits with
zero model calls when no bounded opportunity exists; otherwise it evaluates the
full eligible pool, bounds the selected work, and proposes independently
reviewable updates through ordinary Review. It never auto-deletes a note or
creates a separate human Digital Garden.

## Query workflow

1. Start at `Wiki/index.md`.
2. Search `Wiki/catalog.jsonl` with:

   ```bash
   python3 scripts/wiki_tool.py search-catalog --query "topic"
   ```

3. Open only relevant Wiki notes. Open Raw only when compiled notes are
   insufficient or source-level verification is requested.

## Useful prompts

```text
Read AGENTS.md and use this vault's llm-wiki-librarian skill. Run preflight,
process only its bounded work contract, and report receipt IDs.
```

```text
Use the llm-wiki-query skill. Answer from the compiled Wiki first and open Raw
only when more evidence is needed.
```

Existing v1 users must use the separate expansion and
`docs/v2/upgrade-from-v1.md`; they should not copy this kit over their vault.
