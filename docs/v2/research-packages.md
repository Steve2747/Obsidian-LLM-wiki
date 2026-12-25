# Research Packages: reports with verifiable evidence

A Research Package lets a person or research agent deliver one readable report
without asking the Wiki to trust that report as evidence.

```text
Person or compatible research producer
  -> report.md (readable synthesis; context only)
  -> evidence-manifest.json (claims and short exact excerpts)
  -> captured original sources under Raw/

Librarian
  -> verifies every excerpt against the captured original
  -> records verified Bronze evidence in the hidden operational ledger
  -> prepares one ordinary Review proposal

Human
  -> approves, revises, rejects, or defers in agent chat, Obsidian, or Rail

Validator
  -> rechecks the exact evidence and revision before Wiki admission
```

The resulting lineage is:

```text
Wiki claim -> verified Bronze excerpt -> original source -> research report
```

The original paper, article, webpage, PDF, transcript, or video remains the
factual source. The report records where the research question and synthesis
came from; it is never substituted into a Wiki note's factual `sources`.

## Package layout

Keep the report and manifest together. Original source captures can use any
nested Raw folders.

```text
Raw/
  reports/<report-id>/
    report.md
    evidence-manifest.json
  articles/
  papers/
  transcripts/
  assets/
```

Research authoring happens outside Library Core. A person or compatible
research producer may prepare the same portable manifest. The canonical consumer schema is
`Schema/librarian-research-package.schema.json`; unsupported schema versions
fail closed. Producer review or Critic work is useful but advisory. The
Librarian independently verifies every captured excerpt, and the human retains
the only authority to admit the resulting proposal to the Wiki.

A plain report and source handoff is still useful context, but it does not
claim verified excerpts, hashes, stale-state enforcement, or receipts unless
it includes a valid Research Package manifest and captured originals.

## What a person sees

Review shows the claim count, source titles, and short verified excerpts. Exact
hashes, durable evidence IDs, and full machine lineage stay under
`.wanderloots-llm-wiki/` and appear only in **Technical record**. This is the
same Review queue and decision flow used for ordinary sources—not a second
research dashboard.

In Decision Studio, **Sources** opens both sides of the lineage without
recreating a research application:

- **Research report · context only** opens the readable synthesis in the same
  side-by-side Knowledge Peek used for Wiki relationships. It then links to the
  original captured sources.
- Each original source opens a Source Peek containing the exact verified
  excerpt, the claim it supports, matching line information, and its original
  URL when declared.
- A stable Obsidian heading or `^block-id` is offered as **Open in Obsidian**
  only after the Librarian verifies that anchor against the captured Raw note.

The proposal stays readable while either Peek is open. On an explicitly
labelled Obsidian Web Viewer surface, the native Obsidian handoff remains
available for editing; neither Peek owns review state.

## Fail-closed behavior

The Librarian holds the package when:

- a factual claim has no evidence;
- an original source is missing;
- the excerpt cannot be found in that source;
- a declared stable Obsidian heading or `^block-id` does not identify the
  verified passage;
- a claim or excerpt points to an undeclared source;
- the agent adds factual Wiki prose outside the manifest claims; or
- a source, manifest, target, or approved proposal changes before apply.

Inference and editorial claims remain explicitly labelled. Material qualifiers
belong in the manifest claim statement rather than in unverified prose.
Human-readable locators such as `page 7, Results` remain useful context, but
they are not treated as verified Obsidian deep links.

## Compatibility

Ordinary Markdown anywhere under `Raw/` continues through the normal Librarian
path. Research Packages are detected automatically and need no setting,
migration, Obsidian CLI, memory provider, Git repository, or agent-specific
integration.
