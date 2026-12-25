# Lint Checklist

Use [the command reference](command-reference.md) for exact commands.

## System health

- `librarian doctor` reports no contract failure or unresolved interrupted
  transaction.
- `librarian preflight` is current; `no_work` is a valid clean result.
- No agent wrote Wiki, Review state, receipts, indexes, or operational state
  outside the canonical proposal/transaction path.

## Knowledge quality

- Required frontmatter is present.
- Tags are plain role tags.
- `topics` links resolve.
- `sources` links resolve.
- `source_count` equals the number of `sources`.
- `origin`, `created_by`, and generation metadata accurately describe
  provenance.
- Compiled notes include `## Related`. The first page in an otherwise empty
  Wiki may explicitly say that no related page exists yet; once a second page
  exists, normal related-link requirements apply.
- Compiled notes include `## Sources`.
- Contradictions, stale targets, uncertain provenance, and policy exceptions
  remain in Review rather than being silently promoted.

## Derived state

- Indexes and `Wiki/catalog.jsonl` are rebuilt.
- Raw source manifest is current.
- Every terminal librarian outcome has a receipt and the human activity log is
  current.
- Ready Markdown Review decisions have been synchronized or reported without
  bypassing their revision and hash guards.
