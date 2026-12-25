---
name: llm-wiki-librarian
description: Run the agent-neutral LLM Wiki librarian for bounded Raw-to-Review-to-Wiki compilation, requested revisions, and deterministic completion. Load this skill alone before planning, search, Git, or other tools; then follow layout to preflight.
---

# LLM Wiki Librarian

Use semantic judgment only inside the assignment returned by the deterministic
core. Let repo-owned commands validate, project Review, write Wiki, record
receipts, and recover transactions.

## Select one path

Run preflight before loading source bodies, schemas, examples, or broad Wiki
context. Then load only the reference named by the returned state:

- normal new or changed Raw work: continue below;
- `review_feedback`: read `references/requested-revision.md`;
- `research_package`: read `references/research-package.md`;
- explicit update or upgrade request: read `references/upgrade.md` before
  preflight;
- explicit semantic blocker requiring the legacy typed-proposal path: read
  `references/legacy-recovery.md`;
- explicit memory, import, or learning operation: read
  `references/memory-and-learning.md`;
- explicit managed Wiki gardening: use the separate `llm-wiki-garden` skill;
- explicit Molecular work: use the separate Molecular skill.

Do not load special-case references speculatively.

## Normal bounded run

1. Read `AGENTS.md`, then run:

   ```bash
   python3 .wanderloots-llm-wiki/bootstrap/layout.py check --root . --format json
   ```

   If a uniquely identified kit-owned folder moved, preview its exact repair
   plan and require human confirmation. Never automatically move or merge Raw,
   Review, Wiki, or templates.

2. Run the change gate:

   ```bash
   python3 scripts/librarian_tool.py preflight --format agent-json
   ```

   If preflight reports `no_work`, stop successfully. Do not call a model or
   memory provider. Resolve a `blocked` result. If `sync_review` is requested,
   run Review sync and then preflight once more; deterministic Review work
   needs no model.

   Keep this order exact: layout, then preflight, then assignment reads. Use
   commands and contracts returned by the core. Do not create a parallel task
   list or inspect settings, command references, schemas, scripts, tests, help,
   or examples unless the active result names that file as a required read or
   a failed submission explicitly permits its diagnostic schema.

3. On the normal semantic path, use the one active assignment. Read every
   `read_path`, preferably in one
   bounded host call. Inspect thin `context_candidates`; open an
   `expandable_context_path` only for a concrete update, relationship, overlap,
   or contradiction, and an `expandable_evidence_ref` only to verify its older
   claim. Record only opened paths as consulted. Do not search scripts, tests,
   schemas, help, or examples.

   Resolve before drafting. For each significant candidate, decide whether it
   belongs in an exposed existing page, a new page, another proposed page, or
   an explicit deferral. Open a bounded existing page when its thin identity or
   summary indicates a plausible update, overlap, contradiction, or useful
   relationship; do not omit a justified update or natural link merely to
   avoid that read. Do not expand unrelated context or scan the Wiki.

4. If memory is enabled, use it only when the returned assignment explicitly
   permits it; otherwise make no memory call. Fill `submission.semantic_stub`
   using `semantic_contract` and its compact
   page and batch stubs.
   Copy opaque IDs exactly and stay within returned types, paths, sources, and
   maximum. Open `diagnostic_schema_ref` only after a validation error.
   For uncertainty resolutions, `cannot_resolve`, `request_source`, and
   `request_human_decision` always use `resolved: false`; only
   `use_allowed_context` can use `resolved: true`, with consulted context.

5. For a semantic batch, reason once across the frozen sources: identify
   source-central concepts, named entities, attribution, and reusable methods;
   find recurring concepts and relationships; resolve significant candidates
   against bounded pages; then propose a balanced set of independently useful
   foundational and synthesis pages. Defer lower-priority candidates explicitly
   when capacity is exhausted. Do not create one summary per source. A broad
   synthesis cannot replace a focused concept or entity that remains useful.
   Create a Topic only for a stable cluster of at least three related pages
   across two sources. Relationships usually belong in prose and links.

   Perform that batch reasoning in four passes before returning the single
   response: (1) identify source-central concepts, named entities, attribution,
   reusable methods, and material relationships for each source; (2) identify
   what recurs across sources; (3) resolve every significant candidate against
   the bounded existing pages; and (4) design the smallest balanced set of
   foundational and synthesis pages. Record every significant candidate in
   `knowledge_candidates`, including existing or same-batch concepts and
   entities that are substantively covered rather than proposed. Never let a
   broad guide silently replace an independently useful foundational page.

   Account for every `required_entity_candidate`; a named tool, person,
   organization, or place warrants an Entity only when it is central enough to
   remain independently useful, otherwise mark it covered or deferred with a
   reason. Use `proposed_page` for the candidate that maps to every proposed
   page, including an update; `covered_by_page` is only an additional candidate
   absorbed into another proposed page. Complete one `source_coverage` record per frozen source. Use
   `supports_page` only with an exact evidence anchor; every other status needs
   a truthful reason. If nothing deserves a page, submit the explicit no-page
   outcome instead of filling capacity.

   Keep candidate and page types compatible: Concept pages map to `concept`,
   Entity pages to `entity`, Topic pages to `topic`, and Guide, Comparison, or
   Project pages to `synthesis`. Relationship candidates must be covered or
   deferred, never proposed as standalone Relationship pages. Put durable
   `knowledge_shape` only on a proposed page, using a shape allowed for that
   page type; never repeat it in `knowledge_candidates`.

6. Every page needs exact source anchors and a rationale. Use only declared
   existing, Topic, or same-batch relationships for natural inline wikilinks.
   Every existing `related_path` or Topic must be an opened consulted path with
   a `used` or `relate` context decision; omit declined or unopened paths. Use
   `related_page_titles` for same-batch creates. Do not force lexical links.
   Record material uncertainty. Preserve both sides of an exact source conflict
   for typed human review. Use the assigned template and editorial profile.
   Preserve known creator or author attribution, but do not infer identity,
   authorship, model, provider, or provenance from style.

7. Existing pages use `section_updates`, which append by default. Use
   `mode: replace` only when prior text would be misleading, incorrect, or
   needlessly duplicative, and include `replacement_reason`. A full-page
   rewrite also needs `update_scope: full_rewrite` and
   `full_rewrite_reason`. Neither is a drafting shortcut.

8. Submit one small result:

   ```bash
   python3 scripts/librarian_tool.py submit \
     --semantic-input <vault-relative-json> --format agent-json
   ```

   Prefer `--stdin` when safe; otherwise use only the hidden semantic-input
   directory. If one structural repair is permitted, change only that field
   and retry once. A queued Review case is terminal success for the current agent turn.
   Never call a clarification tool to "pick the best option" or
   supply a Review choice unless a person has explicitly chosen it. Instead,
   report the case and stop.

   After a successful submission, do not run status, list Review files, inspect
   Git, reopen the assignment, or perform extra verification. Report the
   returned proposal count and Review state, then stop. The later `complete`
   command owns terminal verification after human decisions.

9. After the person's exact Review decisions, run one terminal check:

   ```bash
   python3 scripts/librarian_tool.py complete --format agent-json
   ```

   It synchronizes Review input, checks Doctor, both lints, receipt integrity,
   and final preflight without a model.

## Non-negotiable boundaries

- Keep Raw source-faithful. Never directly mutate Wiki, Review, receipts,
  indexes, logs, policy, or settings.
- Let the core own publication: do not edit `Wiki/` directly. Never treat
  memory as factual evidence or as permission to bypass policy. Never create
  an agent-specific folder structure.
- Preserve traceability, hashes, stale checks, review-first authority, and
  recovery. Memory and generated reports are guidance, never evidence or
  permission.
- `origin: ai` identifies an agent-created page; a substantive agent revision
  of human, mixed, or external material becomes `mixed`. Approval changes
  verification, not authorship.
- Preserve host-reported `agent_host`, `agent_integration`, `model`, and
  `model_provider` fields when known. Do not guess an identity that the host does not expose.
  These fields describe provenance and never provide approval authority.
- Never invent citations, identities, topics, tags, verification, provider
  acknowledgements, or provenance.
- Assignment estimates are not total host context. Report usage only when the
  host supplies it.
- A held, conflicting, destructive, uncertain, or stale change remains in
  Review. Silence is never approval.
