# Legacy typed-proposal recovery

Use only for an explicit unsupported semantic shape or legacy blocker.

Prepare input matching `Schema/librarian-proposal.schema.json`; do not directly
write canonical state. Read the matching template for a create and preserve
existing headings on update unless Review authorizes removal. Validate through
`librarian_tool.py validate`. Apply only automatically eligible work through
`librarian_tool.py apply`; otherwise report the case and wait for an exact
human action on its current revision and ETag. Never bypass proposal,
validation, Review, receipt, or transaction controls.

