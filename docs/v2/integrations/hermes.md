# Hermes integration

Hermes can operate this kit exactly like any other agent by reading the
repo-local `llm-wiki-librarian` skill and calling
`scripts/librarian_tool.py`.
The optional `.hermes/plugins/agentic-librarian/` wrapper makes those stable
commands easier to discover without coupling the vault to Hermes. Follow its
README for the reliable Hermes 0.19.x user-plugin activation path; the
project-local copy remains the versioned source shipped with the vault.

For this vault, use the repo-local `llm-wiki-librarian` skill instead of
Hermes's bundled `llm-wiki` mutation skill. The bundled skill can remain
installed for other projects; its direct-write assumptions do not replace this
kit's proposal, validation, Review, receipt, and recovery contracts.

The wrapper is deliberately thin:

- one allowlisted deterministic tool;
- a `preflight` → `submit` normal path with compact JSON;
- `/librarian` and `hermes librarian` convenience commands;
- one namespaced bridge skill;
- no hooks, direct Wiki writes, policy overrides, background agent, memory
  provider, or duplicate recall/retention.

On work-required runs, preflight supplies one active assignment. Exact
`read_paths` are the mandatory evidence and targets that Hermes reads first.
`context_candidates` are thin catalog records; their bodies remain outside the
prompt unless one is needed for a specific update, link, overlap check, or
contradiction. Only then may Hermes open its allowlisted
`host_expandable_context_paths` or `host_expandable_evidence_refs`, and only
paths actually opened may be returned as consulted context. Ordinary Raw files
arrive as one frozen cross-source batch; Hermes reads that collection together,
proposes pages by concept, accounts for every source, and submits the plan
once. For three or more dependent reads it may use one Programmatic Tool
Calling batch only when its code sandbox shares the assignment workspace.
Docker or separated sandboxes use bounded parallel file reads instead. Hermes
then sends one semantic object to `submit`. The
deterministic core supplies IDs, timestamps, hashes, provenance, proposal
serialization, validation, Review routing, transactions, and receipts. The
bridge uses `agent-json`: bounded work, exact field enums, and compact
page/batch stubs remain inline, while verbose schemas and audit details are
saved under the returned hidden runtime reference. This
reduces repeated tool-output context without making the optional plugin an
authority or a requirement. The legacy typed-proposal skill is loaded only for
an explicit contract blocker.

After a person's exact Review decisions, the bridge calls `complete` once. The
core synchronizes Review and checks Doctor, source/Wiki lint, receipt integrity,
and final preflight without asking Hermes to rediscover those steps or spend a
model turn on deterministic verification.

Preflight also reports an estimated assigned-input budget. If the mandatory
evidence alone cannot fit beneath the configured model-token limit and output
reserve, it returns `CONTEXT_SPLIT_REQUIRED` before any model call. This is a
deterministic safety stop, not permission to truncate evidence silently.
That estimate covers only the deterministic assignment. Provider system text,
tool schemas, prior chat history, and host-managed memory remain explicitly
unmeasured unless Hermes reports actual usage; assignment estimates are never
presented as total provider consumption.

An unattended or `--oneshot` Hermes run ends when work reaches Review. It must
not answer its own approval question, infer consent from a non-response, or use
a clarification answer as a human decision. A person approves, revises,
rejects, or defers the exact held revision later in Obsidian, Rail, or an
interactive agent session.

When a person requests a revision, Hermes submits section-level changes through
the returned bounded assignment. The core hashes the previous pending proposal,
preserves unchanged content, attributes the replacement to
`librarian-agent`, and reuses the same Review case. Hermes must not call the
generic decision command with an omitted or invented human actor.

When Hermes uses a container-backed terminal, start Hermes from the actual kit
folder and confirm that the container working directory is that same mounted
folder. A host-side `--in` argument may orient the conversation without moving
an already configured terminal backend. If preflight unexpectedly reports an
unrelated Wiki, stop and correct the mounted working directory before running
the Librarian; do not process an unrelated Wiki.

Enable it only in a trusted vault by following its README. Hermes project
plugins are opt-in, and bundled plugin skills are namespaced, so the bridge does
not shadow Hermes' built-in `llm-wiki` skill. The vault skill explicitly tells
Hermes to use this kit's more rigorous proposal, validation, Review,
transaction, receipt, and memory-episode workflow.

Hermes automatically prefetches and syncs the selected external memory
provider. The wrapper therefore does not add memory hooks. It reports readiness
through the provider-neutral vault contract and lets the canonical skill
request only eligible, bounded librarian episodes through the provider's native
tools.

An explicitly requested Managed Wiki Gardener run can inspect the maintained
Library for stale, underlinked, or weakly supported pages. It uses the same
bounded proposal and Review lifecycle as ordinary Librarian work; it does not
run as a background gardener or edit the Wiki directly.

## Optional change-gated schedule

Hermes cron scripts live under the active profile's `scripts/` directory.
For Default this is normally `~/.hermes/scripts/` on macOS/Linux; a named
profile uses its own profile home. Confirm the home selected by the same
Hermes command/profile used for cron, and substitute that absolute scripts
directory below. Copy the shipped adapter there, then create a script-only
watchdog whose working directory is the Library:

```bash
mkdir -p ~/.hermes/scripts
cp automation/hermes_cron.py ~/.hermes/scripts/llm_wiki_hermes_cron.py
hermes cron create "every 30m" \
  --name "LLM Wiki Librarian" \
  --script ~/.hermes/scripts/llm_wiki_hermes_cron.py \
  --no-agent \
  --workdir "/absolute/path/to/your/llm-wiki"
```

`--no-agent` prevents a model call on every timer tick. The deterministic
preflight first synchronizes already-chosen valid human Review actions through
the canonical `review sync` command and rechecks preflight. Stale or invalid
Review input stops the tick without a model. Truly idle work remains
`no_work`. Oversized assignments, exhausted correction work and unchanged
all-deferred batches also stop dispatch. A local dispatch lock prevents an
overlapping watchdog tick from starting another agent.
If a nested agent exits while the deterministic input fingerprint is unchanged
and work remains, the same wrapper preserves a small no-progress diagnostic
under ignored runtime state and stops the next identical dispatch. It records
hashes and exit status, never command arguments or source content. A foreground
diagnosis can use `run_if_needed.py --retry-no-progress` to allow exactly one
new attempt; keep that option out of recurring cron commands. Changed inputs
or valid human Review progress are re-evaluated normally.

preflight starts one nested Hermes `--oneshot` run only when actionable work
exists. That run preloads only the namespaced skill, scopes its toolsets to the
bridge plus code/file/terminal/memory fallbacks, and caps tool-calling
iterations at eight. This adapter and the optional plugin are complementary:
neither is required for manual or non-Hermes operation.

To select a route explicitly, configure both non-secret values
`LLM_WIKI_HERMES_MODEL` and `LLM_WIKI_HERMES_PROVIDER` in the watchdog's
environment. The adapter passes them as Hermes `--model` and `--provider`
arguments and records those selected values in Librarian provenance. A
partial selection stops before launch. With neither set, Hermes uses its
active profile's default route and the adapter reports `unknown` until the
host bridge exposes the actual route. It never guesses a local model or
copies credentials. Use flags supported by your Hermes version and configure
provider authentication and the terminal backend separately. The
eight-iteration bound remains in force; use smaller assignments rather than
an unlimited loop.

References:

- [Hermes plugin guide](https://hermes-agent.nousresearch.com/docs/developer-guide/plugins)
- [Hermes plugin overview](https://hermes-agent.nousresearch.com/docs/user-guide/features/plugins)
- [Hermes memory providers](https://hermes-agent.nousresearch.com/docs/user-guide/features/memory-providers/)
