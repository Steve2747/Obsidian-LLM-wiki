# Requested revision

Use only when preflight returns `source_state: review_feedback`.

- Work from the supplied case revision, ETag, proposal base, feedback, and
  target. A pending new page uses its hashed prior proposal as immutable base.
- Return only requested section changes. One explicitly requested,
  source-supported sibling may be allowed and receives its own Review case.
- Append by default. Intentional replacement needs `mode: replace` and
  `replacement_reason`; a full rewrite also needs `full_rewrite_reason`.
- Prefer a preserved resumable semantic input over rereading sources. When
  validator refresh is required, resubmit it once, then fix only reported
  structural fields.
- The revision reuses its original case and must re-enter Review. Never submit
  AI-authored replacement prose as a human actor.

