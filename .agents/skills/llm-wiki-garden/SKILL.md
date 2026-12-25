---
name: llm-wiki-garden
description: Deliberately improve approved managed Wiki knowledge through the normal Librarian Review workflow. Use only when a person explicitly asks to garden the Wiki.
---

# Managed Wiki Gardener — reviewed

Improve the Wiki without creating a second maintenance system.

This skill owns deliberate maintenance of the managed Wiki through the one
global Librarian Review lifecycle. It is not a human Digital Garden or a second
queue, and it never invokes another product or companion skill automatically.

1. Read `AGENTS.md`. Do not edit Wiki notes directly.
2. Run the deterministic candidate gate:

   ```bash
   python3 scripts/librarian_tool.py garden --prepare-batch --intent connect --format json
   ```

   Choose one explicit intention. Full-pool batch preparation supports
   `connect`, `grow`, or `consolidate`; add `--collection ID` when more than one
   managed Wiki collection is enabled. Use the compatible single-note command
   with `--target Wiki/...md` for an exact request; Archive always requires an
   exact target.
3. The deterministic gate evaluates the full eligible managed Wiki pool before
   it returns a small, revision-bound set of read paths. If it returns
   `no_work`, stop; this path uses zero model calls.
4. If it returns `work_required`, obey only its bounded assignments. Preserve
   the intention. Connect adds natural inline links; Grow adds source-supported
   substance; Consolidate prepares a stronger semantic home without deleting a
   compared note; Archive changes maturity while preserving body, sources, and
   history.
5. Submit each independent proposed change through the normal Librarian stub.
   Each result must remain an ordinary, independently reviewable proposal with
   the same approval, hashes, receipts, and Git behavior as any other Wiki
   update. Never treat grouped work as one blanket approval.
6. After the active child has reached the ordinary Review inbox, explicitly
   stage the next prepared child with `garden --next --format json`. Stop when
   the manifest is exhausted. `--review-capacity N` controls the default
   proposal-attention budget after the evidence gate; `--exhaustive` prepares
   every qualifying child but never bypasses independent Review.

Never mass-link by keyword, create a second queue, or run automatically after
every ingest. This is a manual, delta-driven refinement pass, not an autonomous
gardener.
