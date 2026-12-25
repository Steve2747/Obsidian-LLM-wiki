---
name: agentic-librarian
description: Use the optional Hermes bridge to operate a vault-local LLM Wiki without replacing its canonical agent-neutral skill, contracts, or memory-provider behavior.
---

# Agentic Librarian Bridge

When the person asks to set up, install, update, repair, or roll back the
included Librarian profile, use
`python3 scripts/librarian_tool.py expansions status --format json` and the
matching `expansions preview` command. Present the exact target and changes,
then wait for explicit approval before passing that preview's `plan_id` to
`expansions apply` or `expansions rollback`. Never overwrite an unmanaged
`librarian` profile or the Hermes Default profile.

1. Locate the vault from `LLM_WIKI_ROOT` or the current workspace. Before the
   ordinary bridge call, run the hidden dependency-free layout checker:

   ```bash
   python3 .wanderloots-llm-wiki/bootstrap/layout.py check --root . --format json
   ```

   If a uniquely identified kit-owned folder moved, preview `repair` and show
   the person its exact plan. Apply only after confirmation with the printed
   `--apply --plan-id ...` command. Never automatically move or merge Raw,
   Review, Wiki, or templates.
2. Call `llm_wiki_librarian` with `preflight` before semantic work. Stop on
   `no_work`; resolve `blocked` state; run `review_sync` first when requested.
3. On the normal path, read every returned assignment path in `host_read_paths`;
   the wrapper resolves these absolute host paths from canonical `read_paths`.
   Inspect the thin `context_candidates` before opening anything else. Open a
   path from `host_expandable_context_paths` only for a specific update, link,
   overlap, or contradiction, and open a path from
   `host_expandable_evidence_refs` only to validate
   its older claim. Report required paths plus only the expandable paths
   actually opened as canonical relative consulted context. When
   three or more dependent reads or transformations are needed, the wrapper
   cannot supply them, and the code sandbox shares the assignment workspace,
   use one `execute_code` Programmatic Tool Calling batch. With a Docker or
   otherwise separated code sandbox, use bounded parallel file reads instead.
   Print only the bounded source/template/context needed for synthesis.
   Do not search help, implementation, schemas, or examples. Never read the
   vault skill before preflight returns an explicit blocker, and do not
   parallelize such a read with preflight.
4. Obey the assignment's `builder_mode` exactly. Use its semantic stub,
   `semantic_contract`, and compact page/batch stubs without
   expanding scope. For `semantic_page_plan`, propose zero to five
   independently reusable pages, prefer a bounded update over a near-duplicate
   create, bind every page to exact evidence anchors, and use `no_page` only
   when no standalone page is justified. For `semantic_batch_plan`, read the
   frozen Raw collection together, cluster evidence by useful concept rather
   than source filename, and return one complete cross-source plan within the
   assignment's page limit. Fill exactly one `source_coverage` record per
   source; `supports_page` requires an exact page anchor, while `duplicate`,
   `deferred`, and `out_of_scope` require a concise reason. Never submit the
   sources serially. State material uncertainty. Add the allowed semantic
   `proposed_page` candidate for every `pages[]` item, including updates;
   `covered_by_page` is only for an additional candidate absorbed into one of
   those pages. Add the allowed semantic
   `contradiction` object only when exact bounded Raw claims conflict; preserve
   both claims as contested for human review. Add nothing outside
   the compact `semantic_contract`, `page_contract`, `page_stub`, and
   `batch_stubs`; open the diagnostic schema only after a validation error.
   In uncertainty resolutions, `cannot_resolve`, `request_source`, and
   `request_human_decision` always mean `resolved: false`; only
   `use_allowed_context` can be resolved, with consulted context paths.
   The wrapper binds the opaque preflight, fingerprint, contract, and
   semantic-version fields; never resend or reconstruct them. Never invent topics/tags,
   operational metadata, or frontmatter. Host configuration supplies exact model/provider provenance
   when available; never infer it from private session state.
   For a requested revision, update the exact hashed proposal base with only
   requested section changes. When explicitly allowed, one related
   source-supported create may accompany it and enters its own Review case.
   Never regenerate the whole pending page or submit an AI replacement as a
   human actor.
   For any existing Wiki target, prefer `section_updates` and targeted scope.
   Section updates append by default. Use `mode: replace` with a specific
   `replacement_reason` only when retaining that section would be misleading,
   incorrect, or needlessly duplicative. Preserve useful unrequested sections.
   Put existing Wiki relationships in `related_paths`. Use
   `related_page_titles` only for create-page titles also present in the same
   `pages[]` batch; updates normally leave it empty.
   Declare `update_scope: full_rewrite`
   with a specific `full_rewrite_reason` only when keeping the existing
   substantive sections would be misleading or incomplete.
5. Send only that small semantic result back through
   `llm_wiki_librarian(action="submit", semantic_proposal=...)`. The wrapper
   calls the agent-neutral core once, owns no canonical state, and returns a
   compact receipt-backed outcome. When it returns `review_batch`, present
   **Approve routine**, **Review individually**, **Later**, and **Open in
   Obsidian**; any routine approvals still call the existing revision-bound
   decision once per listed case. Stop on hold, stale contract, failure, or
   required action.
   Verbose schemas and audit detail remain available through the returned
   hidden diagnostic runtime reference; open them only when a validation
   error requires that detail.
   After a person's exact decisions have been applied, call
   `llm_wiki_librarian(action="complete")` once. It deterministically
   synchronizes Review input and runs Doctor, both lints, receipt integrity,
   and final preflight; do not rediscover those checks with separate calls.
6. Only when preflight reports an explicit semantic blocker, read and follow
   `.agents/skills/llm-wiki-librarian/SKILL.md` for the legacy typed-proposal
   path. Never write Raw, Wiki, Review state, receipts, policy, or settings
   directly.
7. Do not call or replace Hermes' built-in `llm-wiki` skill for this vault.
8. Let Hermes' active memory provider perform its native automatic recall and
   retention. When bounded recall actually informed the proposal, pass only
   its references, digests, lesson hashes, and claimed influence through the
   body-free `memory_context`; omit it when memory is off. Follow the vault
   skill only for bounded librarian episodes that are explicitly eligible;
   never re-retain whole conversations.
   When the user separately asks to capture durable provider knowledge, use
   the provider's own tools to select only those artifacts, write a partial
   handoff under `.wanderloots-llm-wiki/runtime/memory-exports/`, and call
   `knowledge_import` with `hindsight` or `generic`. A Mnemosyne backup is not
   itself a generic knowledge bundle; map only deliberate curated or
   consolidated artifacts. Never give the bridge credentials, infer a bank,
   mark a partial selection complete, or bypass Raw → Review → Wiki.
9. Use `/librarian status` for an on-demand user-visible check. The Obsidian Base
   and browser rail remain projections of the same canonical state.
