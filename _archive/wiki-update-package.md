# Wiki update package — 2026-11-19

Status: prepared, not applied. The target vault is outside this session's writable directories.

## Findings and scope

- Requested `Raw/Papers/karpathy-llm-wiki.md` is absent. The matching source is `Raw/Papers/llm-wiki.md`; preserve its actual path and do not rename or modify it.
- `index.md` contains only its template. There are no populated entity or concept pages. `Welcome.md` is an Obsidian starter note. `Wanderloots.md` yielded no substantive content.
- Supporting evidence: `Raw/Articles/youtube_agentic_librarian_v=_bieksxg6oY.md` is a truncated transcript ending mid-sentence. Its hash is a placeholder; do not imply integrity verification or a complete transcript review.
- Core takeaway: persist synthesis at ingest time, preserve raw evidence, govern maintenance through a schema, and compound knowledge through ingest/query/lint workflows.
- Treat the source's claims about negligible maintenance cost, perfect cross-reference upkeep, and named retrieval products as advocacy, not verified facts. No external product behavior was verified.
- No existing substantive wiki claims conflict. Karpathy's broad agent ownership and Wanderloots's human admission control are compatible configurations with different emphasis, not a factual contradiction.

## SCHEMA.md — add before using the new tags

Append this active taxonomy beneath the existing taxonomy guidance, leaving existing instructions intact:

```markdown
### Active taxonomy — 2026-11-19

- People and tools: person, tool
- Knowledge systems: knowledge-management, architecture, retrieval, synthesis
- Maintenance: workflow, provenance, quality, governance
- Meta: comparison, summary
```

## Create karpathy-llm-wiki-summary.md

```markdown
---
title: Karpathy LLM Wiki — Source Synthesis
created: 2026-11-19
updated: 2026-11-19
type: summary
tags: [summary, knowledge-management, synthesis]
sources: [Raw/Papers/llm-wiki.md]
confidence: medium
---
# Karpathy LLM Wiki — Source Synthesis

The source proposes an [[llm-wiki]] that retains cross-document synthesis rather than reconstructing it for each question. It is an implementation idea, not an empirical evaluation or a fixed software specification.

## Core takeaways

- Separate immutable raw evidence, generated wiki pages, and a governing schema.
- On ingest, integrate claims into existing pages, maintain links, identify disagreements, and update the index and log.
- File useful query results back into the wiki so exploration also contributes durable knowledge.
- Lint for contradictions, stale claims, orphan pages, missing links, and evidence gaps.
- Keep humans responsible for source selection and analytical direction; adapt automation and review to the domain.
- Start with an index when adequate; add search infrastructure only when useful.

[[obsidian]] is the author's browsing environment; the underlying pattern uses Markdown and is modular. [[wiki-maintenance]] describes the operating cycle. [[wiki-provenance-and-review]] explains the evidence and review implications.

## Limits and open questions

The source reports index navigation working at roughly 100 sources and hundreds of pages; this is an author observation, not a benchmark or guaranteed capacity. Claims of near-zero maintenance cost and reliable bookkeeping are aspirational. The source does not establish error rates, review costs, or performance against retrieval systems. Its portrayal of query-time retrieval should not be generalized to every current product.

## Source

[[Raw/Papers/llm-wiki]] — locally available source corresponding to the requested Karpathy ingest; publication date is absent. The clipping date is 2026-11-19.
```

## Create llm-wiki.md

```markdown
---
title: LLM Wiki
created: 2026-11-19
updated: 2026-11-19
type: concept
tags: [knowledge-management, architecture, synthesis]
sources: [Raw/Papers/llm-wiki.md, Raw/Articles/youtube_agentic_librarian_v=_bieksxg6oY.md]
confidence: medium
---
# LLM Wiki

An LLM wiki is a persistent collection of interlinked Markdown pages synthesized and maintained by an agent from curated evidence. [[karpathy-llm-wiki-summary]] summarizes the source proposal.

## Architecture

| Layer | Responsibility |
| --- | --- |
| Raw sources | Preserve the evidence; the agent reads rather than rewrites it. |
| Wiki | Store summaries, entities, concepts, comparisons, and evolving synthesis. |
| Schema | Define page formats, linking rules, provenance, and maintenance workflows. |

[[wiki-maintenance]] connects ingest, query, and lint. [[obsidian]] supplies one possible interface for browsing the resulting files.

## Current understanding

The intended advantage is accumulated synthesis and reusable cross-references. This is a proposed workflow benefit, not a demonstrated accuracy advantage over every retrieval system. Persistent mistakes can also compound; [[wiki-provenance-and-review]] addresses this risk using the available Wanderloots excerpt.

## Open questions

How much human review is needed? How are source changes propagated? At what scale should index navigation be supplemented with search? The available sources do not quantify these thresholds.

## Sources

- [[Raw/Papers/llm-wiki]]
- [[Raw/Articles/youtube_agentic_librarian_v=_bieksxg6oY]] — partial transcript only.
```

## Create wiki-maintenance.md

```markdown
---
title: Wiki Maintenance
created: 2026-11-19
updated: 2026-11-19
type: concept
tags: [workflow, quality, knowledge-management]
sources: [Raw/Papers/llm-wiki.md]
confidence: medium
---
# Wiki Maintenance

[[llm-wiki]] maintenance converts source material and useful answers into durable, navigable knowledge under the local schema.

| Operation | Expected work |
| --- | --- |
| Ingest | Read a source, summarize it, identify existing coverage, integrate claims, flag disagreements, cross-link pages, update the index, and append to the log. |
| Query | Read the index and relevant pages, answer with evidence, and optionally retain useful synthesis as a page. |
| Lint | Inspect contradictions, stale statements, orphan pages, missing links, missing concepts, and evidence gaps. |

The index catalogs current content; the append-only log records actions over time. They serve different purposes and both require upkeep.

## Local application

Use SCHEMA.md for naming, dates, tags, page thresholds, and contradiction metadata. A concept central to a single source can justify a page. Do not create pages for every named tool or passing historical analogy.

[[wiki-provenance-and-review]] covers evidence traceability. [[karpathy-llm-wiki-summary]] records the underlying proposal and its limits.

## Open questions

The source leaves lint frequency, automation scope, and acceptance criteria to each implementation. Describing an agent as the maintainer does not establish that its updates are correct without checking.

## Source

[[Raw/Papers/llm-wiki]]
```

## Create wiki-provenance-and-review.md

```markdown
---
title: Wiki Provenance and Review
created: 2026-11-19
updated: 2026-11-19
type: concept
tags: [provenance, governance, quality]
sources: [Raw/Papers/llm-wiki.md, Raw/Articles/youtube_agentic_librarian_v=_bieksxg6oY.md]
confidence: medium
---
# Wiki Provenance and Review

Persistent synthesis needs traceable evidence and review because errors can persist and support further mistaken conclusions. The available Wanderloots transcript explicitly emphasizes this risk; it does not establish that any review procedure eliminates it.

## Source positions

| Source | Position | Evidence limit |
| --- | --- | --- |
| Karpathy idea file | Humans curate sources and direct analysis; agents maintain the wiki. Human involvement is configurable. | Conceptual proposal without measured reliability. |
| Wanderloots excerpt | Human judgment controls what enters a trusted library; agent memory can amplify false notes. | Truncated before the full review and deterministic-tool workflow is described. |

These positions differ in emphasis but are not a direct contradiction: Karpathy allows human involvement, and Wanderloots adds admission control to the same three-layer architecture. No unresolved claim conflict is established, so contested metadata is not added.

## Application to this vault

Preserve raw sources and cite their actual paths. Distinguish source statements from maintainer inference. Follow SCHEMA.md when a real disagreement arises: record both dated positions, add contradiction metadata, and surface the issue for review. A newer source should not silently erase an incompatible older claim.

The transcript's `sha256` is a placeholder, and the Karpathy clipping lacks the schema's raw integrity fields. Record these as provenance gaps; do not rewrite immutable evidence to conceal them.

See [[llm-wiki]] for architecture and [[wiki-maintenance]] for the operating cycle.

## Sources

- [[Raw/Papers/llm-wiki]]
- [[Raw/Articles/youtube_agentic_librarian_v=_bieksxg6oY]] — partial transcript.
```

## Create obsidian.md

```markdown
---
title: Obsidian
created: 2026-11-19
updated: 2026-11-19
type: entity
tags: [tool, knowledge-management]
sources: [Raw/Papers/llm-wiki.md, Raw/Articles/youtube_agentic_librarian_v=_bieksxg6oY.md]
confidence: medium
---
# Obsidian

Obsidian is the note-browsing environment used in both available accounts of an [[llm-wiki]]. Karpathy describes browsing agent-maintained Markdown and following links while the agent edits the files. Wanderloots also places the demonstrated library in Obsidian while stating that the pattern can be organized elsewhere.

## Relationships

Obsidian presents the wiki to the reader; [[wiki-maintenance]] describes the agent's work. It is an implementation choice rather than a required layer of the architecture. [[wiki-provenance-and-review]] covers trust concerns that a browsing interface alone does not resolve.

## Evidence limits

These sources describe author workflows. No current product feature inventory, plugin availability, or version-specific instructions were verified for this ingest. Neither source provides a dated product history suitable for a timeline.

## Sources

- [[Raw/Papers/llm-wiki]]
- [[Raw/Articles/youtube_agentic_librarian_v=_bieksxg6oY]] — partial transcript.
```

## index.md — proposed replacement

```markdown
# Wiki Index

> Content catalog. Every wiki page listed under its type with a one-line summary.
> Last updated: 2026-11-19 | Total pages: 5

## Entities

- [[obsidian]] — Browsing environment used in the source workflows; optional to the architecture.

## Concepts

- [[llm-wiki]] — Persistent synthesis over immutable sources, governed by a schema.
- [[wiki-maintenance]] — Ingest, query, lint, indexing, and chronological logging.
- [[wiki-provenance-and-review]] — Evidence traceability, human judgment, and compounding-error risks.

## Comparisons

## Queries

## Summaries

- [[karpathy-llm-wiki-summary]] — Source takeaways, scope, and unverified claims.
```

## log.md — append after the updates are applied

Do not replace the existing log. Append the following only after actually applying the listed changes:

```markdown
## [2026-11-19] ingest | Karpathy LLM Wiki
- Requested source: Raw/Papers/karpathy-llm-wiki.md (absent). Processed the matching available source, [[Raw/Papers/llm-wiki]], without renaming or modifying it.
- Read SCHEMA.md, index.md, log.md, root notes, and the available partial Wanderloots article transcript. The index was a template; no substantive existing entity/concept coverage was available to update.
- Synthesized persistent knowledge compilation, three-layer architecture, ingest/query/lint operations, source curation, reusable answers, indexing, and append-only logging.
- Created [[karpathy-llm-wiki-summary]], [[llm-wiki]], [[wiki-maintenance]], [[wiki-provenance-and-review]], and [[obsidian]]. Each includes dated frontmatter, source paths, and at least two outbound wikilinks.
- Added an active 12-tag taxonomy to SCHEMA.md before using its tags. Preserved prior conventions.
- Updated index.md with five pages, categorized by type, plus the ingest date and page count.
- Consistency review: no substantive existing claims contradicted. Recorded Karpathy's configurable human involvement and Wanderloots's stronger human admission emphasis as compatible positions, not an unresolved factual contradiction.
- Qualified claims about maintenance cost, bookkeeping reliability, retrieval products, and index scale as source assertions rather than verified general findings.
- Provenance gaps: Karpathy publication date absent; raw integrity metadata missing from that clipping; supporting transcript truncated and its SHA-256 a placeholder. Raw evidence left unchanged.
- Deferred passing mentions of named agent products, optional plugins, qmd, and Memex rather than creating thin entity pages. No independently verified retrieval comparison was created.
- Structural review of prepared content: five indexed pages; all new tags present in the proposed taxonomy; every new page has at least two outgoing links and an index backlink; no new unresolved local wikilinks intended. Existing raw author-ID link and starter-note links are outside this ingest.
- Follow-up: obtain the complete Wanderloots transcript and resolve raw integrity metadata through a separate provenance workflow. Verify the requested filename if it denotes a different source.
```
