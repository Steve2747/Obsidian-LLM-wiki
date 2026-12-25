---
settings_version: "1.0.0"
promotion_mode: "inherit"
review_surface: "obsidian"
automation_preference: "manual"
agent_access_mode: "standard"
git_checkpoints: "inherit"
memory_mode: "inherit"
memory_knowledge_projections: "inherit"
external_model_processing: "inherit"
memory_text_egress: "inherit"
wiki_system: "on"
garden_system: "off"
molecular_zettelkasten: "off"
molecular_zettelkasten_root: "inherit"
molecular_agent_proposals: "review"
rail_app_name: "Agentic Librarian"
rail_default_view: "studio"
rail_theme: "system"
rail_font: "system"
rail_width: "focused"
rail_text_size: "standard"
rail_density: "comfortable"
rail_contrast: "standard"
rail_motion: "system"
rail_transparency: "standard"
rail_diff_view: "side-by-side"
rail_provenance_style: "tint-and-label"
rail_action_palette: "balanced"
rail_ai_color: "#9b8be8"
rail_human_color: "#52b7ad"
rail_mixed_color: "#c9a75a"
rail_approve_color: "#d8ad4b"
rail_revise_color: "#6f9fd1"
rail_defer_color: "#8b929c"
rail_reject_color: "#cf7676"
obsidian_open_mode: "split"
---

# LLM Wiki Settings

These optional settings override the kit defaults. Leave a value as `inherit` to receive future improvements without merging this file during upgrades.

For names, locations and the Librarian profile connection, open **Decision Studio → Settings → Components**. Its reviewed preview distinguishes the outer Library / Obsidian vault from the inner LLM Wiki / `LLM_WIKI_ROOT`. Keep the detected locations, review a move or rename first, or cancel. After a move, reopen Studio at the destination and explicitly confirm the profile connection. Changing this note's properties never moves folders or rewrites a profile. See [[docs/v2/library-location-connection|Library names and connection]].

## Recommended starting point

- Keep `promotion_mode` as `inherit` for the safe, review-first default.
- Choose `automatic` only when you explicitly want eligible changes promoted without review.
- Keep `review_surface` as `obsidian` to work entirely inside this vault.
- Automation is host-managed and never runs arbitrary commands from this note.
- Memory remains optional. External providers do not receive edit excerpts unless you explicitly allow them.
- Memory Knowledge Projections remain off unless you explicitly choose `on`. They accept only explicit JSON exports and always enter Raw before a human reviews any Wiki proposal.
- Connect an existing Garden or skip setup. Keep `garden_system` off until you explicitly connect your existing Garden and configure human no-write paths and separate read/egress rules.
- Rail presentation settings change only how canonical proposals are displayed. They never change approval rules or create another review store.
- `obsidian_open_mode` controls where **Open note** asks Obsidian to display the synchronized Markdown proposal.

## Review Companion appearance

These choices are also available from the Rail settings cog and write back to
this note through the validated settings adapter.

| Setting | Choices | Effect |
|---|---|---|
| `rail_app_name` | 1–64 characters | Names the local interface without changing its canonical data or authority. |
| `rail_default_view` | `studio`, `companion`, `dashboard` | Chooses the starting projection; Decision Studio is the recommended default. |
| `rail_theme` | `system`, `dark`, `light` | Follows the operating system or fixes the Rail theme. |
| `rail_font` | `system`, `humanist`, `serif` | Changes reading character without changing content. |
| `rail_width` | `focused`, `wide`, `full` | Controls the maximum review workspace width. |
| `rail_text_size` | `standard`, `large`, `extra-large` | Increases readable interface and proposal text. |
| `rail_density` | `comfortable`, `compact` | Changes spacing, not information authority. |
| `rail_contrast` | `standard`, `high` | Strengthens text and boundary contrast. |
| `rail_motion` | `system`, `reduced` | Follows the operating system or minimizes motion. |
| `rail_transparency` | `standard`, `reduced` | Removes blur and translucent surfaces when preferred. |
| `rail_diff_view` | `side-by-side`, `track-changes` | Sets the default proposal comparison. |
| `rail_provenance_style` | `tint-and-label`, `label-only` | Uses colour as a redundant authorship cue or labels only. |
| `rail_action_palette` | `balanced`, `colorblind`, `custom` | Selects a decision-safe colour preset; custom uses the action colours below. |
| `rail_ai_color`, `rail_human_color`, `rail_mixed_color` | six-digit hex colours | Custom authorship colours; text labels remain visible. |
| `rail_approve_color`, `rail_revise_color`, `rail_defer_color`, `rail_reject_color` | six-digit hex colours | Custom action colours when `rail_action_palette` is `custom`. |
| `obsidian_open_mode` | `split`, `tab`, `window` | Controls the Obsidian URI used by **Open note**. |

> [!warning] Validated settings only
> Unknown or invalid properties are reported and ignored. They cannot expand the librarian’s authority.

## AI boundaries

Wiki is the managed Raw → Review → Wiki system. The optional Rail presents
these controls with readable labels under **Settings → AI Boundaries** and
edits list values one item per line.

- `librarian_no_read_paths` is the hard Librarian read boundary and is checked
  before note content is opened.
- `external_model_processing` and `memory_text_egress` govern separate egress
  decisions. A local adaptive insight never implies that note text may leave
  the vault.
- `librarian_local_only_paths` and `librarian_local_only_tags` keep selected
  material out of external-model context.
- `librarian_no_write_paths` and `librarian_no_write_tags` allow permitted
  local guidance but prevent AI-authored proposals and application.
- `librarian_human_authoring_paths` inventories actual human Garden/MZ/journal,
  Seed, Idea, debrief and scattered-capture folders/files. Each needs explicit
  path-based `librarian_no_write_paths` coverage when connecting or changing
  authoring destinations. Include exact mixed-record files with human prose;
  leave unrelated infrastructure outside this map. The inventory grants no
  read/model/memory permission and does not copy view or Flowcast scopes.

An incomplete map is reported in Settings and rejected by the validated settings
adapter. Hand-edited drift cannot authorize requested/approved Library writes to
declared human paths or human Garden/MZ targets. Matching no-write rules still
take precedence; tags alone cannot guarantee a whole destination's coverage.

A tag requires local frontmatter inspection before it can be classified; it is
not a no-read security boundary. These controls govern Agentic Librarian
operations and do not sandbox unrelated plugins, shell commands, or other
agents with direct filesystem access.

## Three safe customization surfaces

This file controls operations and optional features. [[Librarian Profile]]
controls editorial preferences, and files in `_templates/` control the default
shape and presentation of new notes. Deterministic schemas, source checks,
hashes, Review decisions, and receipts remain kit-owned safety boundaries.

See [[docs/v2/customization|Customize the Librarian]] before changing a
template. Existing Wiki pages retain their established structure when updated.

## Agent access

Choose `library_only` to request a restricted maintenance runtime. The setting alone cannot prevent a host agent from reading the vault. Ordinary host maintenance refuses this request until an explicit restricted launch; use `librarian isolation preview` then `apply --plan-id ...`. Do not describe protection as active until actual mounts and capabilities are verified. See [[docs/v2/integrations/docker]].
