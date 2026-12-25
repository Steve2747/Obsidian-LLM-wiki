# Decision Studio, Companion, Dashboard, and Obsidian

The Rail offers three views of the same canonical Review case used by your
agent and Obsidian. It is not another inbox or database.

As the Wiki grows, use the compact Content, Change, and Review lane selectors
to separate Concepts, Entities, Topics, and synthesis; creates from updates;
and Standard work from Contextual or Exception decisions. These are filters
over the same durable inbox, not separate queues.

**Previous** and **Next** move through only the cases currently visible under
those selectors. The position label always describes that filtered set, and a
one-case set disables both controls.

```mermaid
flowchart LR
  P["Canonical proposal + exact revision"] --> A["Agent chat"]
  P --> O["Obsidian Review note"]
  P --> R["Local Rail"]
  R --> S["Studio: understand and decide"]
  R --> C["Companion: fastest decision"]
  R --> D["Dashboard: global health"]
  A --> X["One decision + receipt"]
  O --> X
  S --> X
  C --> X
```

- **Studio** is the default adaptive review workspace.
- **Companion** is the ultra-light option for a narrow pane or quick choice.
- **Dashboard** shows global Wiki health, recent operations, and
  the complete technical audit when needed.

Choose Obsidian, Studio, or Companion for normal review. They resolve the same
proposal revision and receipt.

## Start the Rail

On macOS, double-click `Launch Decision Studio.command`. It finds the kit root
from its own location and starts the existing Rail server. Or ask your agent to
start the Rail. The cross-platform command is:

```bash
python3 scripts/librarian_rail.py
```

The Rail is local and token-protected. Its default clean address is
`http://127.0.0.1:8977/`. The displayed launch URL authorizes a browser once;
the untracked per-install credential then survives normal restarts, so the same
Obsidian Web Viewer can refresh without replacing its URL. If port 8977 is
already occupied, stop the older Rail or choose another stable value with
`--port`. It opens on Studio by default and works without Obsidian. Closing it
loses nothing because decisions live in the vault, not the browser.

If the Rail and vault-owned settings schema do not match, Settings explains the
version mismatch, disables only unsupported presentation controls, and keeps
supported settings safe to apply. Update the
kit-owned Rail and Schema files together to restore every control.

The launcher prints two labels for the same local Rail: the ordinary browser
URL and **Obsidian Web Viewer**. Paste the latter into Obsidian's core Web
Viewer once. Both authorize the same durable Review state; the small surface
marker is then remembered only in that browser context. Web Viewer tabs can
live in a tab, split, or pop-out window. The Rail's **Open note** button uses an
`obsidian://open` link to open the matching Markdown proposal in the configured
pane.

No plugin is required. A Web Viewer cannot safely infer which Obsidian note is
active, so the Companion uses its explicit **Inbox** selector. Automatic
active-note following is reserved for a future optional bridge; such a bridge
must never own review state or bypass the canonical decision API.

See [Obsidian Web Viewer](https://obsidian.md/help/plugins/web-viewer) and
[Obsidian URI](https://obsidian.md/help/Extending%2BObsidian/Obsidian%2BURI).

## Review one proposal

1. Choose a proposal from **Inbox**, or move through the current filtered set
   with **Previous** and **Next**. The URL becomes a stable `?case=` link to
   that exact case; the session token is kept out of the visible URL.
2. Read the large decision question, the librarian's affirmative reason, and
   the short case-specific pause. Open
   **Why review?** only when you want the full **Trigger → Evidence → Risk →
   Suggestion** explanation.
3. Inspect the rendered proposal. Updates and possible overlaps compare current
   approved knowledge with the proposed wording; **Track changes** is optional.
4. Choose the action. Only the selected action is emphasized, and its exact
   consequence appears directly below it.
5. Add optional feedback, then confirm. The deterministic core revalidates the
   exact revision before any write and records a receipt. A completed case
   immediately leaves the active review and the Rail returns to the next
   eligible case—or **All caught up**. The approved Wiki result and proposal
   snapshot remain available in recently resolved history, but are never left
   looking like two active copies.

**Request revision** also leaves the actionable inbox immediately. It remains
visible in complete case history as **Waiting for librarian**, but
Previous/Next skips it until a new exact revision is ready. The refreshed case
then compares the replacement with the proposal you actually reviewed, so the
requested change is visible without presenting the whole page as newly
written. After every successful decision, the active review surface returns to
its top before showing the next actionable case.

If you edit the synchronized proposal in Obsidian, the Rail locks only that
case so two interfaces cannot race. Choose **Prepare edited revision** in the
Rail—or ask the agent to sync Review—to bind the exact Markdown edit as a new
mixed-origin proposal revision. Nothing enters the Wiki yet: review the fresh
revision, then approve, revise, defer, or reject it normally.

**Context** shows topics, workflow tags, related-note suggestions, and directs
you to Obsidian backlinks/local graph instead of recreating that graph. **Why
review?**, **Why can I trust this?**, **Sources**, and **Technical record** use
progressive-disclosure dialogs.

Clear, declared relationships also appear as restrained inline links inside
the rendered proposal. In an ordinary browser, selecting one opens a
lightweight **Knowledge Peek** beside the current review. The proposal stays
readable, scrollable, and interactive while the Peek follows related links; on
a narrow screen the same surface becomes a full-width sheet. An approved
target shows its canonical Wiki page; a same-batch pending target shows the
exact proposal and offers **Review proposal**. Older bare Obsidian wikilinks
remain navigable when an exact filename, title, or alias resolves through the
canonical Wiki catalog. Collisions and missing references are reported rather
than guessed. Either target can still open in Obsidian. In the explicitly
labelled Obsidian Web Viewer context, selecting the same link skips the Peek
and opens the approved Wiki note—or the pending Review note—directly in
Obsidian so it can be edited there.

For a Research Package, the ordinary review card adds a short verified-evidence
summary: claim and excerpt counts, readable source titles, and bounded excerpts.
Open **Sources** to inspect the generated **Research report · context only** or
any captured original. The report reuses Knowledge Peek and links onward to
its originals; an original Source Peek shows the exact verified passage,
supported claim, matching lines, and stable Obsidian heading or block target
when the package producer supplied one. The proposal remains visible beside either
Peek. **Open in Obsidian** opens the captured Raw note at that verified anchor
when possible. The generated report provides research context, never factual
authority; approved Wiki `sources` continue to name the originals only. Hashes
and durable evidence IDs remain available only in **Technical record**.

Paths remain available as tooltips and technical evidence, while everyday
references use readable page names. Bronze Raw, silver Review, and gold Wiki
chips show where a note lives; every chip also has a text or symbol label so
colour is never the only signal.

A missing Topic or related-note chip is not fabricated away. It means the
bounded run did not expose a relevant existing Topic hub or Wiki candidate;
the Context and Why-review panels say this explicitly. When the semantic
contract does expose appropriate candidates, the librarian is instructed to
use the narrowest useful links.

## Dashboard

Dashboard is operating intelligence rather than another everyday review card.
It derives source coverage, catalog and source traceability, review health,
receipts, recent runs, Git readiness, automation, and optional memory readiness
from existing durable artifacts. It creates no analytics database or second
source of truth.

## AI Boundaries

**Settings → AI Boundaries** is the human-readable projection of the same
deny-first evaluator used by discovery, indexing, model context, proposals,
and apply. It shows enabled systems, selected folders or frontmatter tags, and
counts for **Librarian cannot read**, **Keep local**, and **No AI changes**.
Lists are edited one item per line.

A per-note check explains discovery, local read, indexing, model use, advice,
proposal, and exact approved application separately. The UI never describes a
tag as preventing local inspection: only a folder exclusion can stop the
Librarian before metadata is read. The equivalent no-Rail command is
`librarian access check`.

The same access and model-egress decision applies to adaptive advice and
Managed Wiki Gardener work. Opening an insight does not authorize egress or a
mutation; explicit Gardener changes still arrive as ordinary independent Review
proposals.

When an exact between-run revision has no receipt or actor attestation, the
Rail may show one body-free attribution prompt. **Me**, **AI tool**, **Both**,
and **Not sure** append only the explicit answer to the existing provenance
ledger. The Rail does not inspect writing style, rewrite the note, or expose
hashes in the everyday surface.

## Adaptive review lenses

- New page: rendered page preview, then Create / Revise / Defer / Reject.
- Update: current and proposed knowledge side by side or as tracked changes.
- Possible overlap: closest approved page beside the proposed page, with Update
  existing / Create separate / Defer.
- Contradiction: scoped claims with **Keep both**, **Prefer Claim A**, **Prefer
  Claim B**, **Not a contradiction**, or **Defer**.
- Stale proposal: no old approval is accepted; prepare a fresh review, defer,
  or reject.

## Appearance and accessibility

Rail settings write through the validated `LLM Wiki Settings.md` adapter. You
can name the app and choose its default view, font, text size, information
density, workspace width, contrast, reduced motion, transparency, default
comparison, AI/Human/Mixed provenance colours, action colours, and Obsidian
open mode.
The small sun/moon control in the header switches between light and dark by
updating that same validated `rail_theme` setting. The Appearance tab still
offers `system`; there is no separate browser-only theme state.
Mixed provenance is displayed as a 50/50 split of the selected Human and AI
colours rather than as a third independent authorship colour. The **Guide** tab
contains compact architecture flows and can render Start Here or the Review
guide inside the Rail; opening the same guide in Obsidian remains optional.
These colours describe authorship, not authority or truth. Every state also has
a text label; colour is never the only signal.

The Companion supports keyboard focus, labelled dialogs, reduced-motion system
preferences, high contrast, large text, narrow Web Viewer panes, and a single
vertical layout without horizontal scrolling.


## Preserve or repair local Review work

Changing only property formatting does not count as a draft revision: quote/key order changes and lost YAML comments are accepted when every property value and the body match. Real prose, nested provenance, machine identity and unsupported or duplicate properties still require attention.

For an unfinished edited candidate, choose **Preserve draft and reject** in Rail, or set `review_action: reject_preserve` in the Review note and run `python3 scripts/librarian_tool.py review sync --format json`. The canonical rejection archives exact local bytes, records a disposition in the decision and receipt, and keeps candidate prose out of Wiki. `decide --action reject --preserve-draft` provides the same path. A Rail “Prepare edited revision” imports an edit into a new Review revision; it does not apply a Properties action selected in Obsidian.

For damaged/stale properties or annotations inside generated guidance, choose **Preview preservation and repair**, inspect the listed files, then **Preserve files and repair projection**. From the terminal: `python3 scripts/librarian_tool.py review repair --case CASE` returns a plan; repeat with `--confirm-plan PLAN_SHA256` to archive the exact inputs and regenerate only the projection. Any edit since preview blocks repair. Local working drafts remain available. Inert copies retained during cleanup live under `Review/.retained/`; they are not an action queue or Wiki evidence.

An unresolved topic error means the topic must identify a Wiki topic hub: use `[[Wiki/Topics/agents]]` for an existing `Wiki/Topics/agents.md`, or propose the new hub in the same bounded proposal. Plain tags remain ordinary words; topics and sources remain wikilinks.

If Git holds a checkpoint, inspect the exact listed paths with `git status` and `git diff`, preserve or commit the intended edits, and preview again. The hold protects conflicting user edits. Unrelated dirty paths may remain; do not delete content or disable Git merely to force apply.
