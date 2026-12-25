# Command Reference

Run commands from the repo root.

This file is the canonical technical command reference. Member guides,
integration notes, skills, and the v2 Canvases explain context but should link
here instead of duplicating command semantics.

`scripts/librarian_tool.py` is the dedicated v2 command surface. It remains
available even when an upgrade preserves a customized v1
`scripts/wiki_tool.py`. Fresh kits also expose `wiki_tool.py librarian ...` as
a compatibility shim, but agents and v2 guides use the collision-free launcher.

## Check System Health

```bash
python3 scripts/wiki_tool.py doctor
```

Validate the v2 librarian contracts and active capability backend:

```bash
python3 scripts/librarian_tool.py doctor
python3 scripts/librarian_tool.py doctor --format json
```

Doctor is read-only by default and reports interrupted transactions. Recovery
is always an explicit action:

```bash
python3 scripts/librarian_tool.py recover --run run_abc123
python3 scripts/librarian_tool.py recover --all
python3 scripts/librarian_tool.py doctor --recover
```

Recovery finishes a transaction only when a matching terminal receipt proves
success; otherwise it compensates from scoped backups. It refuses to overwrite
post-crash human edits or changed Git history and records a separate recovery
receipt and human log entry.

The canonical fixed-folder layout has its own dependency-free bootstrap so it
still works when `scripts/` or `Schema/` has moved:

```bash
python3 .wanderloots-llm-wiki/bootstrap/layout.py check --root .
python3 .wanderloots-llm-wiki/bootstrap/layout.py repair --root .
```

The equivalent ordinary commands are:

```bash
python3 scripts/librarian_tool.py layout check
python3 scripts/librarian_tool.py layout repair
```

Repair is a zero-write preview. Applying requires both `--apply` and the exact
`--plan-id` printed by that preview. Only uniquely identified, kit-owned
infrastructure can be restored automatically. Knowledge layers and templates
are manual-only. An interrupted approved move is resumed with `layout recover`;
every completed repair has a durable receipt under the hidden control folder.

Create a privacy-minimized support bundle when troubleshooting:

```bash
python3 scripts/librarian_tool.py doctor \
  --support-bundle ../llm-wiki-support.zip
```

The destination must be outside the vault and must not already exist. The ZIP
contains counts, contract health, reason codes, and redacted receipt/case
summaries only. It excludes Raw and Wiki bodies, Review payloads, provider
references, secrets, and absolute filesystem paths. Inspect the ZIP before
sharing it.

`auto` uses the contained filesystem backend, including in Docker. If an agent
needs Obsidian CLI access, require the safe wrapper explicitly:

```bash
python3 scripts/librarian_tool.py doctor \
  --backend obsidian-cli \
  --safe-wrapper tools/obsidian-safe
```

The raw Obsidian CLI is never a librarian backend. Obsidian access is optional,
and durable Wiki mutation always passes through the product-owned validator and
filesystem transaction engine.

## Run The Change Gate

Use preflight before starting an agent, local model, or memory recall:

```bash
python3 scripts/librarian_tool.py preflight
python3 scripts/librarian_tool.py preflight \
  --trigger scheduled \
  --automation-id my-schedule \
  --format json
```

When the invoking workflow explicitly knows who made between-run edits, it may
add `--edit-actor human`, `--edit-actor ai`, `--edit-actor mixed`,
`--edit-actor external`, or `--edit-actor unknown`. Omit the flag for the safe
`unknown` default. Receipt evidence takes precedence when available. This
records an exact revision observation only; it does not turn the edit into a
lesson, preference, or memory, and the Librarian never guesses attribution
from prose style.

Preflight is deterministic and makes zero model and memory calls. Exit code `0`
means `no_work`, `2` means `work_required`, and `4` means `blocked` by an
interrupted transaction or unavailable lock. The generic host runner starts a
user-selected agent command only for `work_required`:

```bash
python3 automation/run_if_needed.py --root . -- \
  your-agent-command
```

For ordinary Raw work, `work_contract.semantic` freezes the current collection
into one active assignment containing exact sources, relevant context, hashes,
allowed actions, and stop conditions. A multi-source collection uses
`semantic_batch_plan`: the agent reads the collection once, identifies
significant knowledge that is central to one source or recurs across sources,
and accounts for it in `knowledge_candidates`. Each candidate is proposed as a
page, covered by another proposed page, or explicitly deferred. The agent then
balances foundational Concept, Entity, and eligible Topic pages with useful
cross-source synthesis, accounts for every source in `source_coverage`, and
submits one complete page plan. Passing mentions do not become pages. New Topic
hubs require at least three related pages and evidence from at least two
sources. One source may support several pages and one page may cite several
sources. The candidate ledger remains machine-readable runtime data; ordinary
Review surfaces show the resulting pages and evidence, not raw identifiers or
hashes. Research Packages remain their own
internally multi-source assignment, and requested Review revisions remain
narrow. The agent reads only `read_paths` and submits semantic fields:

```bash
python3 scripts/librarian_tool.py submit \
  --semantic-input path/to/semantic.json --format json

python3 scripts/librarian_tool.py submit \
  --stdin --format json < path/to/semantic.json
```

`submit` reruns the deterministic preflight once and rejects stale fingerprints or out-of-contract
context. It deterministically creates the full proposal envelope, validates
the complete batch before mutation, then either promotes it or creates one flat
Review case per proposed Wiki page plus receipts. Sources judged duplicate or
out of scope are recorded without inventing pages; deferred sources remain
actionable. The model does not preflight or submit each source separately.
`--prepare-only` builds and validates the canonical proposal in ignored runtime
state without applying it. Multi-target and other explicitly reported blockers
continue through the legacy typed-proposal commands below.

Ordinary Raw batches are packed into one deterministic prefix that fits the
existing input budget. `work_contract.semantic.source_selection` reports the
unchanged remainder. After the selected sources reach a terminal disposition,
preflight offers the next batch. `preflight --max-sources 1` can narrow an
assignment within the policy file cap; repeat the same option on `submit`.
An indivisible oversized source returns its byte/token estimate and
`CONTEXT_SPLIT_REQUIRED` before model dispatch. Retain the original source;
choose a host with a verified context budget or capture a separately identified
narrower original source. Never truncate Raw or treat a summary as original
evidence.

`preflight --reconcile-uncovered` explicitly offers registered unchanged Raw
sources lacking managed coverage or a canonical disposition. Repeat that
option on `submit`; the requested mode is bound to the fingerprint. Current
held/stale cases and hash-matching terminal dispositions are excluded. Legacy
no-page receipts without source hashes are excluded conservatively; changed
inputs still use the ordinary drift/new-version path. This operation neither
clears the source index nor changes Raw, and ordinary preflight never runs it
automatically.

A batch no-page receipt reports terminal and deferred counts. All-deferred
unchanged work remains available in a foreground run, but scheduled preflight
returns `SEMANTIC_ZERO_PROGRESS` and dispatches no model until evidence changes
or a person diagnoses and explicitly retries it.

If structural validation stops a batch, the result reports every independently
detectable page-level issue, preserves a runtime-only semantic input, and
allows one changed structural correction. Repeating the identical invalid
payload is an idempotent diagnostic replay, not a second correction. A later
preflight exposes the preserved file through
`work_contract.semantic.resumable_submissions` only while its contract IDs and
input fingerprint still match; the agent may then repair structure without
re-reading sources. New candidate ledgers omit `knowledge_shape` because the
proposed page is its single semantic authority.

After two distinct failed inputs, further submissions stop. A person may
diagnose the saved fields and preview one bounded renewal for that exact live
assignment:

```bash
python3 scripts/librarian_tool.py semantic-recovery preview \
  --assignment-id assignment_FROM_PREFLIGHT
python3 scripts/librarian_tool.py semantic-recovery renew \
  --assignment-id assignment_FROM_PREFLIGHT --plan-id EXACT_PREVIEW_ID \
  --actor human:YOUR_NAME
```

Repeat any `--max-sources` / `--reconcile-uncovered` options used for the
assignment. Renewal preserves the failed input and writes an audit receipt.
One renewal permits at most two further distinct failed inputs; it is never
automatic. Changed source, contract, marker or saved-input hashes invalidate
the preview. Source, provenance, target and human Review checks remain active.

Semantic prose may link only Wiki relationships declared in that page's
`related_paths`, `related_page_titles`, or `topics`. When a declared knowledge
relationship is clearly named, at least one natural inline link must appear in
substantive prose; the librarian canonicalizes the first useful mention and
does not repeatedly link the same target. Ambiguous aliases and undeclared
Wiki links fail validation instead of being guessed. `Related` and `Sources`
are deterministic sections rendered from the declared relationships and exact
evidence, not free-form fields authored by the model.

For agent hosts, prefer `--format agent-json`. The compact result keeps the
complete bounded assignment, semantic stub, field enums, page/batch stubs, and
next action inline. The verbose schema and audit payload remain at the returned
hidden runtime reference and should be opened only to diagnose a reported
validation error. A required recurring attributed entity may be explicitly
deferred when attribution alone does not justify a useful Entity page, but its
label, evidence sources, roles, and entity kind must still be accounted for.

Existing-page `section_updates` append by default so focused evidence does not
erase useful prose. `mode: replace` requires `replacement_reason`; a full-page
rewrite additionally requires `update_scope: full_rewrite` and
`full_rewrite_reason`.

After the person has made the exact Review decisions, run one deterministic
terminal verification:

```bash
python3 scripts/librarian_tool.py complete --format agent-json
```

`complete` synchronizes ready Review Markdown, runs Doctor, source and Wiki
lint, verifies receipt integrity, and performs a final preflight. It does not
call a model or memory provider. A held Review case or remaining semantic work
is reported truthfully rather than treated as completion.

## Validate Settings And Refresh Home

Edit `LLM Wiki Settings.md` in Obsidian, then validate its allowlisted
frontmatter and refresh the derived Home/index surfaces:

```bash
python3 scripts/librarian_tool.py settings
python3 scripts/librarian_tool.py settings --format json
```

Settings never grant new filesystem or tool authority. An invalid or unknown
value is reported and ignored; the safe baseline remains in force instead.

## Explain AI Boundaries

The shared evaluator can explain every Librarian intent for one exact note:

```bash
python3 scripts/librarian_tool.py access check \
  --path "Garden/Idea.md" --intent all --format json
```

Supported individual intents are `discover`, `local_read`, `index`, `model`,
`advice`, `propose`, and `apply`. Folder `no_read` rules are evaluated before
content is opened. Frontmatter tags can select a collection or enforce local
only/no-write rules only after local metadata inspection. An explanation does
not grant authority; proposal preparation and apply re-evaluate the current
policy and exact revision.

## Rebuild And Query The Knowledge Index

The local segmented index is derived and disposable:

```bash
python3 scripts/librarian_tool.py index rebuild --format json
python3 scripts/librarian_tool.py index query \
  --query "attention and memory" --limit 5 --hops 1 --format json
```

Disabled systems perform no scan or segment write. `--hops` accepts `0`, `1`,
or `2` for bounded deterministic link expansion. The index is not a mutation
authority and does not replace `Wiki/catalog.jsonl`.

## Run The Optional Wiki Garden

Gardening is a separate, manual pass. It does not run after every ingestion:

```bash
python3 scripts/librarian_tool.py garden --intent connect --format json
python3 scripts/librarian_tool.py garden --intent grow --target Wiki/Concepts/example.md --format json
python3 scripts/librarian_tool.py garden --intent consolidate --target Wiki/Concepts/example.md --format json
python3 scripts/librarian_tool.py garden --intent archive --target Wiki/Concepts/example.md --format json
python3 scripts/librarian_tool.py garden --prepare-batch --intent connect --review-capacity 3 --format json
python3 scripts/librarian_tool.py garden --prepare-batch --intent connect --collection managed-wiki --exhaustive --format json
python3 scripts/librarian_tool.py garden --next --format json
```

The deterministic scan returns `no_work` with zero model calls when it finds
no bounded opportunity for the requested intent. Otherwise it freezes one Wiki
note and a small set of related candidates into the ordinary semantic contract.
`connect` proposes natural inline links, `grow` adds source-backed substance,
`consolidate` proposes one stronger semantic home without deleting either note,
and `archive` changes maturity metadata while preserving content and history.
Every result uses the same Review, validation, stale-state, receipt, and
optional Git path as any other update.
Use `.agents/skills/llm-wiki-garden/SKILL.md` for the bounded agent workflow.

Managed Wiki Gardener is explicit. Its release contract evaluates the full
eligible managed pool before returning bounded work and keeps independent
changes independently reviewable. This reference intentionally adds no new
Gardener command syntax: use the installed command's existing help for any
version-specific flags.

## Build Indexes And Catalog

```bash
python3 scripts/wiki_tool.py build
```

## Lint Compiled Notes

```bash
python3 scripts/wiki_tool.py lint
```

## Search The Catalog

```bash
python3 scripts/wiki_tool.py search-catalog --query "llm wiki"
python3 scripts/wiki_tool.py search-catalog --query "ai" --tag topic
```

## Scan Raw Source State

```bash
python3 scripts/wiki_tool.py source-scan
python3 scripts/wiki_tool.py source-scan --format json
```

## Update The Raw Source Manifest

```bash
python3 scripts/wiki_tool.py source-scan --update --accept-covered
```

## Check Raw Source Deltas

```bash
python3 scripts/wiki_tool.py source-delta
python3 scripts/wiki_tool.py source-delta --format json
```

Create normalized Raw body hashes, update the librarian source index, and write a
canonical receipt:

```bash
python3 scripts/librarian_tool.py scan
python3 scripts/librarian_tool.py scan --format json
python3 scripts/librarian_tool.py scan --no-update
```

An exit code of `2` means actionable Raw work exists. An exit code of `0` means
the scan completed successfully and nothing new was found.

Captured Raw files are immutable. If the same upstream locator changes, add a
new Raw file with the same `Reference` rather than editing the earlier capture.
The scan assigns a new version-specific source ID and links `supersedes` /
`superseded_by`. Editing an already indexed Raw file remains `SOURCE_DRIFT`.

## Validate A Librarian Proposal

Agents submit typed JSON proposals; deterministic code decides whether the
proposal is eligible for automatic application or must wait in Review:

```bash
python3 scripts/librarian_tool.py validate --proposal path/to/proposal.json
python3 scripts/librarian_tool.py validate --proposal path/to/proposal.json --format json
```

Exit code `0` means the proposal passed and may continue. Exit code `3` means a
durable Review case was created or updated. Exit code `1` means the proposal
contract itself is invalid.

Apply an automatically eligible proposal through an isolated staging vault,
existing build/lint/source checks, and a recoverable transaction:

```bash
python3 scripts/librarian_tool.py apply --proposal path/to/proposal.json
python3 scripts/librarian_tool.py apply --proposal path/to/proposal.json --format json
```

Unsafe or review-first proposals are held in the same Review workflow. Retrying
an already applied proposal returns its original receipt without applying or
logging it again.

## Decide A Review Case

Every human action is revision-checked, receipt-backed, and durable:

```bash
python3 scripts/librarian_tool.py decide \
  --case case_abc123 \
  --action approve \
  --expected-revision 1 \
  --actor "human"
```

Use `modify` with feedback to record an update request for the agent. Add
`--replacement-proposal path/to/revision.json` when the revised proposal is
already available; it is validated and returns to Review. `reject` resolves
without changing Wiki content. `defer` leaves the case queued. Approval
revalidates current files, adds human verification without rewriting origin or
sources, and applies through the same recoverable transaction path. Exit code
`4` means the case or target changed and must be shown again.

Human verification is bound to the approved note hash in the hidden revision
ledger. The visible note event remains limited to its human-readable actor,
time, and decision. A later edit preserves the event but reports it as stale
until another revision-checked decision verifies the changed content. Older
human events without a ledger binding are reported as legacy rather than
current proof.

Contradiction cases must record a typed choice before approval or revision.
Normal semantic contradictions use `keep_both`, `prefer_claim_a`,
`prefer_claim_b`, `not_a_contradiction`, or `decide_later`; legacy and
specialized cases may expose a different bounded `resolution_choices` list:

```bash
python3 scripts/librarian_tool.py decide \
  --case case_abc123 \
  --action modify \
  --expected-revision 2 \
  --contradiction-resolution not_a_contradiction \
  --feedback "Explain the different scopes, then return the revision for review."
```

Add `--memory-preference skip` when this decision must not become an optional
memory episode. This does not remove the historical decision receipt.

The equivalent Obsidian-native workflow uses generated Markdown projections:

```bash
python3 scripts/librarian_tool.py review project
python3 scripts/librarian_tool.py review sync --actor human
```

Open the bounded files in `Review/Inbox/`. An ordinary one-page proposal is the
exact proposed Wiki page with `review_action` and optional feedback first in
Properties. Choose `approve`, `reject`, or `defer`; to revise, edit that same
page and then approve it. The next preflight or explicit sync verifies the case
revision, ETag, base hashes, schema, and exact human diff before invoking the
same canonical decision/apply path. Multi-file or migration packets may still
use `Review/Working/`, but ordinary users never navigate a visible `case_*`
folder. Generated Review Markdown is a projection—not a second authority—and
stale or edited machine-owned fields stop safely. While Markdown input is
pending, the browser Rail marks only that proposal as **Obsidian edit pending**
and rejects Rail actions for it. Review sync then consumes or rejects the input
and unlocks the Rail.

When one semantic result contains several independent pages, the core splits
them into separate flat, revision-bound proposals. The agent may summarize the
current run as **Approve standard**, **Review individually**, **Later**, or
**Open in Obsidian**. Standard means an unflagged new foundational page;
Contextual updates and higher-context synthesis, plus Exception cases such as
contradictions, overlaps, and stale work, remain held for closer review. The
legacy `approve_routine` action ID remains only as a compatibility alias. Every
decision still uses the same existing single-case adapter. Genuinely coupled
contradictions, migrations, and destructive changes may keep a focused packet.

## Undo An Automatic Promotion

```bash
python3 scripts/librarian_tool.py undo --receipt receipt_abc123
python3 scripts/librarian_tool.py undo --receipt receipt_abc123 --format json
```

Undo is a new, receipt-linked compensating operation; it never rewrites Git
history. It is available for automatic promotions while their affected files
still match the recorded result hashes. If a person or later run changed one of
those files, undo stops with exit code `4` and preserves the newer content.
Interactive Review decisions return to the Review workflow instead of using
automatic undo.

## Open The Browser Rail

```bash
python3 scripts/librarian_rail.py
```

Foreground use opens a protected local URL on `127.0.0.1` and a random port.
The rail has no database: it rebuilds Raw, Review, Wiki, run, receipt, Git, and
memory status from durable artifacts. Its default Companion view shows only
the three layer counts, current run, one next decision, and primary actions.
Its expanded view shows priority, new
evidence, dependencies, originating runs, exact diffs, provenance, validation,
typed contradiction choices, recent apply/Git/memory checkpoints, linked
Raw/Review/Wiki artifacts, and revision-safe actions. Eligible automatic
promotions expose receipt-backed Undo; relevant reusable guidance can be
expired, forgotten, or superseded through the existing learning lifecycle;
changed targets cannot be overwritten.
The Wiki inbox can also be filtered by content type (Concept, Entity, Topic,
or synthesis), change (create or update), and derived Review lane (Standard,
Contextual, or Exception). Flat Obsidian Review notes project the same
`proposed_note_type`, `proposed_operation`, and `review_lane` fields.
Use `--no-open` in Docker or headless
workflows. Remote binding is rejected unless `--allow-remote` is supplied
explicitly; the session token remains required.

The equivalent read-only Markdown fallback is:

```bash
python3 scripts/librarian_tool.py status --format markdown
```

## Set Up Or Update The Included Librarian Profile

Decision Studio's **Expansions** view and these commands call the same
headless Expansion coordinator. Preview is read-only. Apply requires the exact
`plan_id` returned by that preview and delegates the profile change to Hermes:

```bash
python3 scripts/librarian_tool.py expansions status --format json
python3 scripts/librarian_tool.py expansions preview \
  --action install --format json
python3 scripts/librarian_tool.py expansions apply \
  --action install --plan-id PLAN_ID_FROM_PREVIEW --format json
```

Use `--action update` only when status offers an update. An unrelated existing
profile named `librarian` is reported as an unmanaged collision and is never
overwritten by normal setup. To convert that exact profile into the managed
Librarian while retaining user-owned state, use the separate adoption preview:

```bash
python3 scripts/librarian_tool.py expansions preview \
  --action adopt --format json
python3 scripts/librarian_tool.py expansions apply \
  --action adopt --plan-id PLAN_ID_FROM_PREVIEW --format json
```

Inspect the declared replacement paths and preserved safe configuration keys
before applying. Adoption snapshots the former unmanaged files and remains
separately reversible through the normal rollback preview.
The Hermes Default profile, memories, sessions, and user-owned local
preferences are outside the Librarian distribution-owned replacement set.

Rollback also has a separate preview and exact-consent step:

```bash
python3 scripts/librarian_tool.py expansions rollback-preview --format json
python3 scripts/librarian_tool.py expansions rollback \
  --plan-id PLAN_ID_FROM_PREVIEW --format json
```

You may instead ask a terminal-capable agent started in this vault: **“Set up
the Librarian included with this Library.”** It should show the same preview
and wait for your approval before running `apply`.

## Connect Optional Native Memory

The rail displays a provider-neutral readiness result supplied by the active
agent or host. Record only a sanitized read-only declaration—never an endpoint,
credential, provider response, bank contents, recall result, or retain result:

```bash
python3 scripts/librarian_tool.py memory check \
  --context provider-readiness.json \
  --format json
```

With no context, the command reports the current durable readiness state.
Memory-off mode runs no check and records nothing. Providers without a safe
live probe may truthfully report `configured` or `not_live_testable`; they must
not be shown as connected without evidence.

The deterministic source scan always runs before memory recall. If no semantic
work exists, stop without calling a provider. When work exists, the active
agent may use provider-auto recall or one bounded native recall and pass a
sanitized capability declaration to `validate`, `apply`, or `decide`:

```bash
python3 scripts/librarian_tool.py apply \
  --proposal candidate.json \
  --memory-context memory-context.json
```

The kit does not ingest into a provider. It prepares only eligible,
receipt-backed episodes so the agent can use Hindsight, Mnemosyne, Hermes
memory, or another provider's existing native retain/remember operation:

```bash
python3 scripts/librarian_tool.py episode render \
  --receipt receipt_abc123 --format json
python3 scripts/librarian_tool.py memory harvest --format json
python3 scripts/librarian_tool.py memory acknowledge \
  --receipt receipt_abc123 \
  --episode episode_abc123 \
  --status confirmed \
  --provider hindsight \
  --provider-ref opaque-provider-id
```

Stable episode IDs provide native idempotency. `provider_auto` episodes are
never harvested for duplicate retention. Rail-only and background feedback may
be rendered without Raw bodies, unrestricted transcripts, or tool traces.
Provider failure is recorded separately and never changes the Wiki verdict.

## Import Exported Memory Knowledge

Memory Knowledge Projections are off by default. They are an import path for a
provider-neutral JSON export, never a provider connector: the librarian makes
no Hindsight, Hermes, or other live-provider request. After explicitly setting
`memory_knowledge_projections: "on"` in `LLM Wiki Settings.md`, validate first
with a dry run, then import an export file:

```bash
python3 scripts/librarian_tool.py knowledge import \
  --input hindsight-export.json --adapter hindsight --dry-run --format json
python3 scripts/librarian_tool.py knowledge import \
  --input hindsight-export.json --adapter hindsight --format json
```

Each changed rendering becomes an immutable, versioned note under
`Raw/Memory Knowledge/`. Stable content, snapshot, and predecessor hashes stay
in hidden durable receipts rather than human-facing properties. Repeating an
unchanged rendering is a no-op; changed older exports are refused. Only
`complete: true` exports create tombstones for
omitted prior projections, and tombstones never delete Raw or Wiki notes.
Provider-derived sources force a Review case even when automatic promotion is
otherwise enabled. Use `knowledge status` only to inspect local snapshots.

The provider handoff belongs to the host, not the core. Place a deliberately
selected temporary export under the ignored
`.wanderloots-llm-wiki/runtime/memory-exports/` directory. Hindsight hosts may
wrap complete page-read responses in a partial `items` export and use
`--adapter hindsight`. Mnemosyne and future providers map curated durable
artifacts to `Schema/librarian-knowledge-bundle.schema.json` and use
`--adapter generic`; a native provider backup must not be imported blindly.
Leave `complete: false` unless the host can prove the whole named scope was
exported. No path gives the core provider credentials or live recall authority.

Inspect reusable receipt-backed guidance without creating another memory
database:

```bash
python3 scripts/librarian_tool.py learning list
```

The human may expire or supersede guidance, or request that it be forgotten:

```bash
python3 scripts/librarian_tool.py learning manage \
  --decision decision_abc123 \
  --action forget \
  --rationale "This preference is no longer valid"
```

If the resulting JSON reports a pending `native_forget` action, the active
agent may use the provider's existing forget, delete, or invalidate operation
and record only its result:

```bash
python3 scripts/librarian_tool.py learning acknowledge \
  --receipt receipt_abc123 \
  --status confirmed \
  --provider hindsight \
  --provider-ref opaque-provider-id
```

Historical decisions and receipts remain immutable. The active-guidance view is
rebuilt from them; provider-native deletion is optional and never changes the
Wiki verdict.

## Propose And Activate Slow Librarian Learning

Policy and skill learning is optional, advanced, and never automatic. A
candidate must cite at least two active reviewed decisions and their frozen
replay fixtures:

```bash
python3 scripts/librarian_tool.py learning propose \
  --candidate Review/learning-candidate.json \
  --format json
```

The proposal is stored as a typed Review case; the active policy or skill
remains byte-identical. Inspect the exact diff, rationale, decision evidence,
revision, and ETag in the browser rail. Reject, Defer, and Request update use
the normal Review controls. Activation is a distinct guarded action:

```bash
python3 scripts/librarian_tool.py learning activate \
  --case case_abc123 \
  --expected-revision 1 \
  --etag <current-etag> \
  --actor human \
  --format json
```

The rail labels this action **Activate**. Both interfaces revalidate the
unchanged target, evidence mapping, replay fixture hashes, candidate shape, and
authority boundary. A failure leaves the active target unchanged and records
`LEARNING_FIXTURE_FAILED`. Successful activation records a decision, proof,
receipt, recoverable transaction, and `LEARNING_CHANGE_ACTIVATED`. The
allowlist is limited to `Schema/librarian-policy.json` and the one portable
librarian skill; the mechanism cannot auto-activate or broaden permissions.

## Check Raw-To-Wiki Source Coverage

```bash
python3 scripts/wiki_tool.py source-coverage
python3 scripts/wiki_tool.py source-coverage Raw/Sources/llm-wiki-starter-demo.md
```

## Lint The Raw Source Manifest

```bash
python3 scripts/wiki_tool.py source-lint
```

## Append To The Wiki Log

```bash
python3 scripts/wiki_tool.py log --title "short title" --details "what changed"
```

## Show Librarian Status

```bash
python3 scripts/librarian_tool.py status
python3 scripts/librarian_tool.py status --format json
```

The primary vocabulary is Raw, Review, and Wiki. Bronze, Silver, and Gold are
secondary visual mappings.

## Git Checkpoints

When `git.enabled` is true and the vault root is a Git worktree, each durable
librarian mutation creates two path-scoped checkpoint commits: first the
validated content/state change, then its terminal receipt and human-visible
projection. The receipt records the content commit, while the second commit
makes the canonical operational proof durable without creating a circular hash.
The librarian uses an isolated temporary index, so unrelated staged and
unstaged user work is not included or cleared. A no-op scan and an idempotent
retry create no commit. If an allowlisted path already has user changes, the
proposal is held in Review with `GIT_STATE_UNSAFE`.

Git is optional history, not operational state. Receipts, checkpoints, scoped
backups, and compensating operations still define success and recovery. The
librarian never resets, amends, rebases, or rewrites history.

## Install The Optional Git Hook

```bash
./scripts/install_hooks.sh
```

## Upgrade An Existing v1 Kit

Recommended: keep the universal Agentic Librarian ZIP separate and ask the
agent to migrate the existing vault. The agent and platform fallbacks use the
same beginner launcher:

```bash
python3 scripts/upgrade_existing_llm_wiki.py \
  --target "/path/to/v1" --preview --format json
python3 scripts/upgrade_existing_llm_wiki.py \
  --target "/path/to/v1" --apply --yes --format json
```

Dry run does not write anything. Apply uses only explicit manifest paths:
pristine v1 kit files may be replaced; unknown, user-owned, customized, Raw,
and Wiki content is preserved. Customized files and occupied new paths create
one `upgrade_collision` Review case with v1 base, user version, and v2
candidate.

When cases exist, the rail presents one non-blocking migration prompt. The
same cases remain available through `Review/index.md` and the Library Base, so
the rail is never required. Resolve each case with `Keep mine`, `Use update`,
`Prepare merge`, or `Defer`. A prepared merge must be frozen at its current
hash and explicitly approved before it can replace the target. All decisions
are revision- and hash-locked; stale evidence stops without overwriting the
member's file. `librarian doctor` reports whether Migration Review is pending,
in progress, complete, or rolled back.

Retrying the same apply is idempotent. After interruption, use explicit
transaction recovery and retry. Rollback is hash-checked:

```bash
python3 scripts/upgrade_existing_llm_wiki.py \
  --target "/path/to/v1" --rollback upgrade_abc123 --yes --format json
```

Rollback never overwrites a post-upgrade edit and leaves receipts, the upgrade
manifest, a compensating Wiki log entry, and the operational directory's
nested `.gitignore` so retained runtime artifacts stay out of Git status.

## Install A Verified Product Update

The Rail and CLI use one `ProductUpdateService`. Entitlement and signature
verification may stage an update, but only explicit Install may mutate
kit-owned paths:

```bash
python3 scripts/librarian_tool.py update check --format json
python3 scripts/librarian_tool.py update authorize --format json
python3 scripts/librarian_tool.py update preview --format json
python3 scripts/librarian_tool.py update install --format json
```

Install creates a full, checksum-manifested vault ZIP outside the vault by
default, then runs the existing frozen-plan transaction. Snapshot failure stops
before mutation. `--snapshot-directory "/outside/path"` selects another
outside-vault directory; `--skip-vault-snapshot` is an explicit opt-out.

Receipt rollback remains the fast changed-file compensation path. Full recovery
is separately available and never overwrites the current vault:

```bash
python3 scripts/librarian_tool.py update snapshots --format json
python3 scripts/librarian_tool.py update restore \
  --snapshot-id vault_snapshot_YYYYMMDDTHHMMSSZ_ID --format json
python3 scripts/librarian_tool.py update restore \
  --snapshot "/outside/path/snapshot.zip" \
  --destination "/outside/path/Restored Vault" --format json
```

Restore verifies the archive manifest and every file digest, writes to a new
sibling folder by default, and refuses links, special files, unsafe archive
paths, existing destinations, and destinations inside the current vault.

## Audit Or Export OKF v0.2

```bash
python3 scripts/wiki_tool.py okf audit
python3 scripts/wiki_tool.py okf audit --format json
python3 scripts/wiki_tool.py okf export --out "/separate/path/okf-bundle"
```

Audit is read-only. Export maps Wiki concepts into a separate Open Knowledge
Format v0.2 bundle with canonical types, structured source references,
generated/verified trust signals, lifecycle status, and standard Markdown
links. It preserves LLM Wiki-specific fields as extensions and excludes Raw
bodies. The destination must be outside the vault.
