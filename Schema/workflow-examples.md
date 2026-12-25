# Workflow Examples

These examples explain intent. Use
[the command reference](command-reference.md) for the canonical syntax and exit
codes.

## Ingest or maintain

1. Capture source material anywhere under `Raw/`; do not rewrite its body after
   capture except for metadata corrections.
2. Run `librarian doctor`, then deterministic `librarian preflight`.
3. Stop successfully on `no_work`. Do not start an agent, model, or memory
   provider.
4. If requested, synchronize ready Markdown Review decisions and run preflight
   again.
5. For semantic work, read only the bounded Raw changes and relevant
   Schema/catalog/adjacent Wiki notes. Optional recalled memory is editorial
   advice, never evidence.
6. Prepare one typed proposal. Do not write Wiki, Review state, receipts,
   indexes, or operational state directly.
7. Run the canonical validate/apply path. Review-first is the default; explicit
   automatic mode may move eligible work directly from Raw to Wiki.
8. Let the transaction rebuild affected indexes, append the human log, and
   record the terminal receipt.
9. Report Raw, Review, Wiki, reason codes, and receipt IDs.

## Review in Obsidian

1. Open `Review/index.md` or the Review view in `LLM Wiki Library.base`.
2. Open the flat proposed page and select Approve, Reject, or Defer.
3. To revise it, edit that same proposed page, optionally add feedback, and
   select Approve. `Review/Working/` is reserved for genuinely coupled packets.
4. Let the next preflight synchronize and revalidate the revision, ETag, target
   hashes, and human diff.
5. Treat the browser rail as an optional projection of the same durable case,
   not another Review database.

## Query

1. Start with `Wiki/index.md`.
2. Search `Wiki/catalog.jsonl`.
3. Open only the relevant compiled pages.
4. Open Raw only when the Wiki is insufficient or source-level verification is
   required.
5. Answer from approved Wiki knowledge and preserve source links.
