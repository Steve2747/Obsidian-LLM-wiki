# Frontmatter Schema

Compiled notes in `Wiki/` use this frontmatter:

```yaml
---
type: Concept
tags:
  - concept
topics:
  - "[[AI]]"
status: active
created: 2026-05-04
updated: 2026-05-04
sources:
  - "[[Raw/Sources/example-source]]"
source_count: 1
aliases: []
origin: ai
author: "optional credited person or organization"
generated:
  by: llm-wiki-librarian/2.0
  at: 2026-07-26T16:00:00Z
verified:
  - by: process:llm-wiki-validator
    at: 2026-07-26T16:00:05Z
  - by: human:member
    at: 2026-08-09T12:00:00Z
    decision: approve
---
```

## Required Fields

- `tags`: plain note-role tags only
- `topics`: wikilinks to notes in `Wiki/Topics/`
- `status`: `seed`, `active`, `archived`, `canonical`, `stale`, or
  `needs_review`. In the current semantic workflow, `seed`, `active`, and
  `archived` are maturity states; they never replace Review or verification.
- `created`: `YYYY-MM-DD`
- `updated`: `YYYY-MM-DD`
- `sources`: wikilinks to Raw sources or canonical references
- `source_count`: derived count of `sources`

New or substantively revised v2 notes also require:

- `type`: canonical artifact type such as `Concept`, `Topic`, `Entity`, or
  `Project`
- `origin`: authorship origin — `external`, `human`, `ai`, or `mixed`
- `generated`: responsible actor and time
- `verified`: append-only process, agent, or human verification events

A human approval event is bound to the exact approved note content by the
hidden revision/provenance ledger. The visible event stays limited to `by`,
`at`, and `decision`; machine hashes and the hash method are not frontmatter.
Editing the note later preserves the event but marks that verification
**stale** until a later revision-checked decision verifies the new hash. Older
human events without a ledger binding remain visible as **legacy**, not
current proof.

`author` is optional and credits a named person or organization. It is not the
same as `origin`, and neither replaces factual provenance in `sources`.
`stale_after` is an optional review signal. Untouched v1 notes may omit these
v2 fields; the upgrader reports gaps but does not rewrite those notes.

`knowledge_shape` is an optional reader-facing refinement for new semantic
pages. It maps to an existing physical type—for example `mental_model` remains
a Concept and `workflow` remains a Guide—so it does not create another folder
or migration contract.

For new pages, the matching user-owned template may also provide safe defaults
for `tags`, `status`, `aliases`, and `cssclasses`. Templates cannot set or
override machine-owned provenance, source, verification, or revision fields.

## Core Tags

- `topic`
- `concept`
- `entity`
- `project`
- `log`

Raw source notes may use `source`.

## Compiled Page Contract

Every compiled Wiki note should use:

1. Frontmatter
2. `# Title`
3. Short summary
4. Main content
5. `## Related`
6. `## Sources`

Raw → Review → Wiki is the lifecycle vocabulary. Bronze → Silver → Gold is a
visual mapping derived from the folder layer, not note frontmatter.
