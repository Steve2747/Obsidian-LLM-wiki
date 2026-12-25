---
type: "LLM Wiki Guide"
status: "active"
---

# Customize the Librarian

The shipped kit is complete as-is. Customize only when you have a clear
preference; no code changes are required.

## The three supported surfaces

1. **[[LLM Wiki Settings]]** controls operations and optional features.
2. **[[Librarian Profile]]** describes editorial priorities, writing style,
   linking preferences, and boundaries in plain language.
3. **`_templates/`** controls safe defaults and heading order for each new note
   type.

Preflight freezes the relevant Profile, template, and scoped learned guidance
into the exact semantic assignment. Their hashes make a mid-run edit stale
instead of silently changing the instruction. Deterministic schemas, verified
sources, allowed paths, Review decisions, and receipts remain authoritative.

## Templates without lock-in

Edit the matching template when you want a different page presentation. Plain
tags, safe status, aliases, `cssclasses`, and headings are supported. Reserved
provenance and verification fields remain system controlled.

The six reader-facing semantic roles each have a matching template:

| Role | Use it for | Template |
|---|---|---|
| Concept | an idea, mechanism, or operating model | `_templates/concept-note.md` |
| Entity | a person, organization, tool, or other named thing | `_templates/entity-note.md` |
| Topic | a durable hub with at least three related pages and evidence from at least two sources | `_templates/topic-note.md` |
| Comparison | meaningful differences and trade-offs | `_templates/comparison-note.md` |
| Project | an initiative, its state, and durable decisions | `_templates/project-note.md` |
| Guide | a reusable process and how to verify it | `_templates/guide-note.md` |

Comparison and Guide pages remain in `Wiki/Concepts/` so customization does
not create more top-level folders. Their distinct `type`, tag, and template
still let Obsidian Bases, agents, and future upgrades identify them reliably.
Choose a type for what the page *means*, not merely for a preferred layout.

These six roles are the shipped registry, not an architectural ceiling. A
future kit version can add a role through one registry entry, one template,
and its validation tests without changing the proposal or Review lifecycle.
Within the current roles, the Profile may contain additional editorial
headings and each template may be freely adapted within the documented safe
fields.

Templates guide **new** pages. When an existing Wiki page is updated, the
Librarian preserves its established useful headings and style instead of
rewriting it to match a later template.

## Learning without a hidden prompt

Human feedback remains attached to its decision and receipt. Reusable guidance
is selected only when its recorded topic, source type, and review domain apply.
The Profile wins when intentional preferences conflict with learned guidance.
Memory providers may retain eligible episodes, but memory is never evidence or
authority.

## Seed preferences and knowledge shapes

`Librarian Profile.md` is also the intentional control surface for what may
start small and compound over time. Its **Seed preferences** can name the tools,
models, people, organizations, projects, standards, datasets, methods,
workflows, mental models, or recurring patterns that matter to the member.
Evidence and Review are still mandatory: a preference makes a supported seed
worth considering, not automatically true or publishable.

The optional page-level `knowledge_shape` refines an existing page type rather
than creating another folder or schema family. For example, a mental model is
still a Concept and a workflow is still a Guide. The internal candidate ledger
does not repeat this field; the proposed page remains its one semantic source.
This lets templates and Profile guidance improve presentation while the six
stable physical page types keep upgrades predictable.

## Optional gardening

The Managed Wiki Gardener is an explicit maintenance action for connecting,
developing, consolidating, or reversibly archiving managed Wiki knowledge. It
never runs automatically, mass-links, auto-deletes, or creates a second inbox;
every consequential suggestion uses the ordinary Review lifecycle.

## Upgrades

Settings, Profile, and templates are user-owned. A missing default is added;
an existing member version is preserved byte-for-byte. Kit-owned validators
and skills continue to receive compatible updates around those surfaces.
