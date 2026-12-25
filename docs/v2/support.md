# Support and Diagnostics

Start at [wanderloots.com/feedback](https://wanderloots.com/feedback) and
choose **LLM Wiki / Agentic Librarian**. Include your operating system,
Obsidian version, Python version, whether this was a new v2 installation or a
v1 migration, the step you were taking, what you expected, what happened, and
the exact visible error or reason code. Patreon handle and email are optional.

The Rail feedback link opens this page only. It sends no note text, source
material, vault path, diagnostics, or usage data automatically.

Start with a read-only health check:

```bash
python3 scripts/librarian_tool.py doctor
```

If that command is unavailable because `scripts/` or another fixed root folder
was moved, use the hidden dependency-free checker:

```bash
python3 .wanderloots-llm-wiki/bootstrap/layout.py check --root .
python3 .wanderloots-llm-wiki/bootstrap/layout.py repair --root .
```

Repair previews first and writes nothing. Apply only the exact command it
prints with `--apply` and its plan ID. It restores one uniquely identified
kit-owned directory at a time using atomic directory renames, post-move hashes,
an interruption checkpoint, and a durable receipt. It never automatically
moves or merges `Raw/`, `Review/`, `Wiki/`, or `_templates/`.

If you need to share diagnostic evidence, create a redacted ZIP outside the
vault:

```bash
python3 scripts/librarian_tool.py doctor \
  --support-bundle ../llm-wiki-support.zip
```

The command refuses to write inside the vault or overwrite an existing file.
The bundle contains system health, layer/case counts, reason-code definitions,
and bounded receipt/case summaries. It does not contain note bodies, Review
payloads, source text, provider references, secrets, or absolute paths.

Always inspect the ZIP yourself before sending it to another person.
Share a support bundle privately only when it is requested; do not attach it
to a public comment.

The rail and `librarian status` distinguish provider readiness from memory
retention: `connected`, `configured`, `degraded`, `unavailable`, and
`not_live_testable` are diagnostic states only. A readiness check never recalls
or retains.

For selector, privacy, or unexpected-discovery questions, inspect the exact
note through the same evaluator used by the Rail:

```bash
python3 scripts/librarian_tool.py access check \
  --path "path/to/note.md" --intent all --format json
python3 scripts/librarian_tool.py index rebuild --format json
```

The first command does not grant access. It explains whether discovery, local
read, indexing, model egress, advice, proposal, and apply are allowed. A
corrupt revision ledger or ambiguous writable owner fails closed. Derived
index caches can be rebuilt; do not treat them as canonical knowledge. An
explicit Managed Wiki Gardener request must still produce ordinary Review
proposals rather than direct Wiki edits.
