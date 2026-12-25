# Optional Hermes bridge

This wrapper gives Hermes a namespaced skill, one allowlisted tool, a
`/librarian` session command, and a `hermes librarian` terminal command. The
vault-local scripts, schemas, receipts, and Review queue remain authoritative.
The plugin adds no hooks, background work, memory provider, dependencies, or
state store.

## Enable the reliable member path

Hermes plugins are deliberately opt-in. Current Hermes 0.19.x reliably
allowlists plugins discovered under the active profile's user-plugin folder:

```bash
mkdir -p ~/.hermes/plugins
cp -R .hermes/plugins/agentic-librarian ~/.hermes/plugins/
hermes plugins enable --no-allow-tool-override agentic-librarian
export LLM_WIKI_ROOT="/absolute/path/to/this-vault"
hermes
```

Then ask Hermes to load `agentic-librarian:agentic-librarian`, or use:

```text
/librarian status
/librarian preflight
/librarian complete
/librarian molecular_status
/librarian knowledge_status
```

The structured tool also exposes `knowledge_import` for one explicitly chosen,
vault-relative JSON export. It accepts the generic or Hindsight adapter shape,
but never fetches from a provider or accepts credentials.

Hosts should place that short-lived handoff under the gitignored
`.wanderloots-llm-wiki/runtime/memory-exports/` directory. Hindsight page-read
objects can use the convenience adapter. Mnemosyne and future providers map
deliberately selected durable material into the generic schema; native backups
and entire episodic banks are not imported by default.

Run `hermes librarian status` from a terminal for the same adapter. If Hermes
starts in the vault, `LLM_WIKI_ROOT` can be omitted.

For semantic work, the agent-facing tool has a two-call normal path:

1. `preflight` returns exact source, target, template, and related-note paths;
   verbose schemas remain in a returned hidden runtime reference.
2. `submit` accepts one semantic result or one bounded multi-assignment batch
   and calls the existing validator/apply/Review/receipt engine.

The wrapper never asks the model to manufacture proposal IDs, timestamps,
hashes, provenance boilerplate, or JSON envelopes. `submit` is intentionally a
tool action rather than a slash command because it requires a structured,
hash-bound payload.

The tool schema is derived from the same repo-owned semantic and memory
schemas as the core, with only opaque preflight fields removed. When bounded
memory recall actually informed the work, `submit` may carry its body-free
references, digests, lesson hashes, and influence declaration in the core's
request envelope. An empty memory-off declaration is omitted. Model and
provider provenance comes from explicit host configuration or host invocation
metadata; the bridge never reads a provider's private session database.

Hermes runtime discovery also supports the copy that remains project-local
under `.hermes/plugins/`, gated by `HERMES_ENABLE_PROJECT_PLUGINS=1` and the
profile's `plugins.enabled` allowlist. Hermes 0.19.x's `plugins enable` command
does not enumerate that project source, so the user-plugin copy above is the
stable beginner path. The wrapper code and vault contracts remain identical.

The three `molecular_*` actions remain dormant while Molecular Zettelkasten is
off. They expose the same optional status, projection, and lint commands used
by a generic agent; agent-authored candidates still go through the repo-local
Molecular skill and unified Review engine.

Knowledge import remains export-only: the bridge reads one explicit local JSON
bundle and never connects to Hindsight or another provider. The layout and
enablement follow the official
[Hermes plugin guide](https://hermes-agent.nousresearch.com/docs/developer-guide/plugins).
Memory remains owned by the selected
[Hermes memory provider](https://hermes-agent.nousresearch.com/docs/user-guide/features/memory-providers/).
