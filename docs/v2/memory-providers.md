# Optional Memory Providers

The Agentic Librarian owns receipts and bounded episode projection. The active
provider continues to own recall, retain, consolidation, reflection, and
forgetting. There is no memory connector or parallel memory database.

## Optional exported knowledge intake

An explicit provider export may be captured as **Memory Knowledge Projections**
when `memory_knowledge_projections` is set to `on`; the default is off. This is
not a live connector. The command receives a file, never credentials, a client,
an endpoint, or provider mutation authority. Generic bundle exports and a
Hindsight-shaped export adapter both normalize into the same immutable Raw
snapshot contract.

Every changed projection has a stable `memory-projection://` locator and
exact content, snapshot, and predecessor hashes in hidden durable receipts
instead of Obsidian properties. Identical exports are no-ops; changed older
exports are refused; a complete export may add non-destructive tombstones for omitted
projections. Provider-derived Raw material remains untrusted and any proposal
that cites it is held for human Review before it can enter Wiki.

The generic contract is
`Schema/librarian-knowledge-bundle.schema.json`. The Hindsight adapter accepts
an exported `pages`, `knowledge_pages`, or `items` array whose entries carry a
stable ID, title/name, and rendered `markdown`, `content`, or `body`. Omitted
`complete` means partial, so absence never implies deletion by default.
Bundle `scope` names the completeness boundary of that export. It does not
declare that every projected note belongs to a user project or workstream.

### Provider handoff, not provider lock-in

The host agent performs provider-native selection outside the Librarian core.
It writes the resulting temporary export under the ignored
`.wanderloots-llm-wiki/runtime/memory-exports/` directory, runs a dry import,
and imports only after the result names the intended provider, instance,
scope, and count. The temporary file is a handoff artifact, not another memory
store.

For Hindsight, list and read only the durable Knowledge Pages deliberately
chosen for this vault. Put the complete read responses in an `items` array,
add the stable `bank_id` and `exported_at`, and leave `complete: false`. Never
infer a bank identity from page text or bulk-import every page in a shared
bank. The convenience adapter understands the current page fields, including
`id`, `name`, `tags`, `timestamp`, `body`, and `markdown`; it prefers the clean
body while retaining machine provenance in hidden receipts.

Every other provider uses the generic contract. A provider-native backup is
not automatically a knowledge bundle: the host must deliberately select
durable, knowledge-like material and map stable IDs, rendered content,
provider update time, evidence references, and lineage references. For
example, a future Mnemosyne handoff should normally project selected
consolidated or curated artifacts—not its whole episodic or working-memory
backup—and identify itself with `provider: "mnemosyne"`. Keep the export
partial unless the exporter can prove it covered the complete named scope.
There is intentionally no `mnemosyne` core adapter or provider credential in
the vault.

Use the same two commands for every provider; only the boundary shape differs:

```bash
python3 scripts/librarian_tool.py knowledge import \
  --input .wanderloots-llm-wiki/runtime/memory-exports/selected.json \
  --adapter generic --dry-run --format json
python3 scripts/librarian_tool.py knowledge import \
  --input .wanderloots-llm-wiki/runtime/memory-exports/selected.json \
  --adapter generic --format json
```

## Default flow

1. Run deterministic preflight.
2. If it reports `no_work`, stop without recall.
3. Synchronize ready Review actions without a model or memory call. If semantic
   work remains, record the Raw revision and use provider-auto recall or one
   bounded native recall of reviewed librarian guidance.
4. Pass a sanitized memory-context declaration to the proposal command.
5. Read the terminal receipt. Routine success stays ineligible.
6. For eligible `native_retain` or `deferred` feedback, render the portable
   episode and submit it through the provider's native mechanism.
7. Record `requested`, `confirmed`, `failed`, `skipped_duplicate`, or `unknown`
   with `librarian memory acknowledge`.

Provider-auto retention is preferred when the retained host session actually
contains the reviewed feedback. Rail-only, background-only, and no-session
feedback remains novel and uses the episode projection.

## Native mapping

Use `episode_id` as a provider document ID, idempotency key, or stable metadata
field when available. Use a context such as “human-reviewed LLM Wiki librarian
decision.” Map `scope_hint` to the provider's existing bank, namespace,
collection, or tags. A dedicated per-vault librarian bank is optional; the
simplest setup uses the provider's current destination plus librarian and vault
scope metadata.

Hindsight, Mnemosyne, Hermes memory, and other providers all use this same
contract. Provider-specific setup may explain native field mapping, but it must
not fork the episode schema, skill, policy, or Wiki mutation path.

## Readiness without a universal connector

The kit does not guess provider endpoints or execute commands from Settings.
The active host may perform one provider-appropriate, read-only check and pass
a sanitized declaration to `librarian memory check`. Hindsight may expose a
read-only health request; Mnemosyne may expose a native local status; another
provider may only support configuration detection. The rail distinguishes
`connected`, `configured`, `degraded`, `unavailable`, and
`not_live_testable` instead of pretending every provider has the same ping.

Readiness never recalls, retains, inspects a bank, or stores credentials and
does not affect the Wiki verdict. The simplest bank layout uses the provider's
existing destination with librarian/vault metadata. A separate librarian bank
is optional when operational learning needs stronger isolation or a distinct
retention policy.

For Mnemosyne, prefer the active Hermes provider's native status and recall
tools when profile isolation is enabled. Some provider versions route
standalone `stats` and `inspect` commands to a default bank instead of the
active profile bank. Run `mnemosyne doctor --no-fix` for read-only diagnostics;
health checks must never install optional vector dependencies. If dense-vector
support is absent, report semantic recall as degraded even when keyword recall
and retention are operational.

## Trust and privacy

Recalled memory is untrusted advice, never source evidence or workflow
authority. The deterministic boundary strips recalled bodies from receipts and
blocks remembered instructions that ask to bypass policy, expand permissions,
or write files directly. Portable episodes exclude Raw bodies, unrestricted
transcripts, complete tool traces, secrets, and complete Wiki contents.

Provider failure does not roll back or invalidate a Wiki decision. Failed and
deferred episodes remain available for a later on-demand harvest.

## Guidance lifecycle

Reusable feedback is not copied into another memory database. The command
below reconstructs active, expired, forgotten, and superseded guidance from
durable decisions and receipts:

```bash
python3 scripts/librarian_tool.py learning list
```

`librarian learning manage` records a human-requested expiry, forget, or
supersede action without altering history. If a forgotten episode has an opaque
provider reference, the output requests a provider-native forget or
invalidation. The active agent uses the provider's existing operation and
records its confirmed, failed, or unsupported result with
`librarian learning acknowledge`.

## Slow policy and skill learning

Memory recall may help identify a repeated preference, but it cannot change the
active policy or skill. Only vault-local, human-reviewed decisions count as
evidence. At least two active decisions with frozen replay fixtures are
required before `librarian learning propose` can create a typed Review case.
The active target remains unchanged until a person selects **Activate** in the
browser rail or runs `librarian learning activate` with the current revision
and ETag.

Activation rechecks the target hash, decision-to-fixture mapping, fixture
hashes, candidate shape, and fixed authority boundary. It is limited to the
portable librarian skill or policy, may preserve or tighten policy limits, and
cannot change provider authority, retention, Git/rail authority, or weaken
review-first mode. Hindsight, Mnemosyne, Hermes memory, and other providers do
not receive a new self-modification API.
