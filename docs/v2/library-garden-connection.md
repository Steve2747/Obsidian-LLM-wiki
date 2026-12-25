# LLM Wiki locations and optional human collections

For new standalone, fresh attachment to an existing vault and in-place upgrade, see [[new-install|Choose your LLM Wiki location]]. Fresh components default to `LLM Wiki`; existing root layouts and selected names remain supported. Discovery records identify the host, component and actual Obsidian configuration directory. They do not grant permission to human collections.

## Existing locations and external profiles

The existing organization preview supports same-vault consolidation/relocation and reconnecting a registered component. These are explicit structural actions, separate from everyday writing and ordinary upgrades. A reconnect requires the registered identity and selected location; it does not guess by basename or transfer a running wiki across vaults.

Folder moves can affect discovery, external launchers and explicit absolute profile bindings such as `LLM_WIKI_ROOT`, Docker mounts or Obsidian paths. Inspect those bindings before using a new location. Starting a portable profile from the actual component folder is different from repairing a previously pinned absolute path.

## Connect a human collection deliberately

Connect an existing Garden or skip setup. Your Home, Base, templates, notes, preferences, saved locations, permissions and installed-component records stay intact. Molecular remains off unless separately selected.

Use **Settings → AI Boundaries** to choose actual roots, Home and any creation destination. Declare each human authoring path and explicit no-write protection before connection. This includes journals, scattered captures and mixed records with human prose. Folder display scopes and tags alone do not establish protection coverage or model permission.

No-read is checked before content is opened. Local-only/model processing and memory-text egress are separate choices. Connecting or registering a collection does not silently enable an adviser, background gardening or publishing.

[[LLM Wiki Help|Back to LLM Wiki Help]]

## Knowledge Adviser

Invoke the distinct knowledge-adviser skill with an explicit question/claim:

```bash
python3 scripts/librarian_tool.py adviser --request sources --question "Your question" --path "Wiki/Concepts/selected-note.md" --processing model --format json
python3 scripts/librarian_tool.py adviser --request claim --question "Your claim" --path "Wiki/Concepts/selected-note.md" --processing model --format json
```

The existing CLI advice surface returns bounded selected passages, line locators,
questions and honest unavailable/insufficient results. It fetches no backlinks
or original URLs, calls no provider and writes no prose/relationships. Wiki
passages remain summaries; references alone do not establish that an original
was checked. The host can develop permitted advice in chat; the person writes
any interpretation. Tool output to an agent is already model processing: agents
must not use local mode to bypass a denied model check. Local mode is for a
human local UI. Adviser text has no qualified memory export, even if global
memory-text permission is allowed.

The established Wiki Gardener remains separate: explicitly requested managed
Wiki improvements use normal proposals, independent Review, hashes and receipts.
Connecting Garden or requesting advice does not invoke it.

## Upgrade and recovery

The ordinary upgrade launcher previews v2.0.5 → v2.1.0 against the frozen verified
member manifest and merge bases. Apply only the exact authorized plan. Existing
human notes/settings and custom same-path files are preserved; actionable
conflicts remain in existing Review. Backups/receipts/rollback use the established
engine. This Library update neither installs nor upgrades Garden and never rewrites
the separately connected live Garden.
