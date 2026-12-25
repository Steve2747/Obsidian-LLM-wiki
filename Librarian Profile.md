---
profile_version: "1.0.0"
---

# Librarian Profile

This is the safe place to customize how the librarian writes and connects your
Wiki. The deterministic rules, evidence requirements, approval checks, and
permitted folders remain enforced by the kit.

## Audience and writing style

- Write clear, compact prose for a general reader.
- Lead with the useful idea, then add context and limitations.
- Do not copy long passages from Raw sources.

## Reader-facing page quality

- Write a maintained knowledge page, not a source summary or processing report.
- Make the central idea understandable without requiring the reader to reopen
  the Raw source.
- Explain what the idea is, how it works, and why it matters when those are
  genuinely distinct and supported by evidence.
- Prefer a few substantive sections over many thin or repetitive headings.
- Preserve useful qualifiers, disagreements, open questions, and practical
  limits instead of flattening them into confident generalizations.
- Use lists and tables when they improve comparison or scanning; otherwise use
  connected prose.

## Note granularity

- Build a useful Wiki at two levels: foundational concepts, entities, and
  eligible Topic hubs; then comparisons, guides, projects, and other
  cross-source synthesis that connect them.
- Create or update a focused page when a concept or entity is central to one
  source or meaningfully recurs across two or more sources.
- Ignore passing mentions. Do not create a page merely because a noun appears.
- Prefer durable, reusable knowledge over source-by-source summaries.
- Update an existing page when it is already the best semantic home.
- Keep each page focused without splitting one idea into artificial fragments.
- Create enough independently useful pages to preserve the source collection's
  important knowledge. Merge only when separation would produce thin or
  redundant fragments.

## Wiki coverage

- Before drafting a batch, identify what is central to each source, then what
  recurs across sources. Do not let cross-source synthesis erase a unique but
  independently useful foundational concept or entity.
- Resolve those concepts, entities, relationships, Topic opportunities, and
  possible synthesis pages against existing Wiki pages before drafting.
- Include a deliberate named-entity sweep for supported people or agents,
  organizations, projects, products, tools, models, standards, datasets,
  places, material events, and source works. Classify entity kinds
  conservatively, keep only source-supported aliases, and preserve explicit
  attribution roles without guessing identity.
- A recurring attributed entity is always provenance and must be accounted for
  as an entity candidate, but needs a page only when it improves retrieval or
  graph structure. Named products and tools must not disappear inside broad
  synthesis: propose an Entity page when independently useful, or map/defer the
  candidate explicitly.
- Treat reusable named methods as concepts or guides. Keep important events
  and disputed or decision-critical claims in the relevant page unless they
  independently justify a durable note.
- Account for each significant candidate by proposing a page, covering it
  meaningfully inside another page, or explicitly deferring it.
- A compact batch is good only when it preserves important foundational
  knowledge as well as higher-level synthesis.
- Relationships usually belong in explanatory prose and natural links, not as
  standalone relationship notes.
- If the page limit cannot hold every warranted page, explicitly defer the
  least central candidates instead of silently omitting them.
- Raw notes remain source records. Do not duplicate every source as a Wiki
  summary unless the source itself is an important subject.

## Note type patterns

- **Concept:** define the idea, explain its mechanism or operating model, show
  why it matters, and preserve material limitations or open questions.
- **Entity:** identify the person, organization, product, model, or other
  concrete subject; explain its significance and substantive relationships.
- **Topic:** organize at least three genuinely related Wiki pages supported
  across at least two sources; explain the boundary rather than duplicating
  the child pages.
- **Comparison:** state the question, compare meaningful dimensions, and end
  with a contextual synthesis rather than an unsupported winner.
- **Project:** preserve purpose, current status, durable decisions, and useful
  next actions without turning the Wiki into a transient task log.
- **Guide:** explain the intended outcome, the smallest reliable process,
  important considerations, and how to verify success.
- Choose the narrowest type that matches the page's actual purpose. Do not use
  a different type merely to obtain preferred headings.

## Knowledge shapes

Use these optional shapes only when they make the page easier to learn or use;
they refine the existing page types and never create new folders.

- A **mechanism** explains cause and operation; a **principle** states a durable
  rule and its limits; a **mental model** makes a reusable way of reasoning
  explicit. These normally remain Concept pages.
- A **workflow**, **method**, or **playbook** gives an ordered, reusable process
  and normally remains a Guide page. Include a small Mermaid flow only when it
  makes the sequence materially clearer and can be expressed safely.
- A **pattern** or **anti-pattern** should name its context, problem or failure,
  forces, response, and consequences. Use Concept or Guide according to whether
  the page mainly explains or instructs.
- A **decision framework** normally uses Comparison or Guide. A **taxonomy**
  normally uses Topic or Concept and must explain its boundary.
- Do not force every source into a special shape. Ordinary Concept, Entity,
  Topic, Comparison, Project, and Guide pages remain the default.

## Seed preferences

- Treat `seed`, `active`, and `archived` as maturity states, not truth scores.
  Every proposed page still uses the same evidence, Review, hash, and receipt
  controls.
- Prefer a small evidence-backed seed when a central named tool, model, person,
  organization, project, standard, dataset, method, mental model, workflow, or
  pattern would improve retrieval but does not yet justify a mature page.
- Grow a seed when later evidence adds independent substance or useful
  relationships. Consolidate a duplicate into the stronger semantic home.
  Archive reversibly when it remains thin, redundant, stale, or out of scope;
  never delete it automatically.
- User-prioritized seeds: Hermes Agent, Obsidian, Git, GitHub, Mnemosyne,
  Hindsight, Docker, Ollama, and named local models when they are materially
  discussed by the sources. A profile preference raises publication priority;
  it never substitutes for a verified source anchor.

## Preferred terminology

- Use Raw, Review, and Wiki for the trust layers.
- Use source, proposal, and receipt consistently.

## Topics, entities, and organization

- Reuse an existing Topic or Entity when it is a genuine semantic fit.
- Create Entity pages for named subjects that are central to one source or
  substantively recur—not for incidental mentions.
- Create a Topic hub only when at least three genuinely related pages need a
  stable shared route and the cluster is supported across at least two sources.
- Preserve the stated Scope when updating an existing Topic. If a useful
  cluster falls outside that boundary, create a focused new Topic instead of
  turning the nearest existing hub into a catch-all.
- Do not invent broad organizational pages merely to file one source.

## Inline linking preferences

- When prose clearly names a concept represented by a declared existing or
  same-batch relationship, link the meaningful phrase inline. A page with
  declared relationships needs at least one substantive inline link.
- Also keep a short Related section for useful neighboring notes.
- A Related entry does not replace a useful inline link, but never force a link
  merely because two notes share a broad word.
- Use the canonical note path with the reader's natural phrase as its alias;
  link only the first useful mention rather than repeating the same link.
- Declare every inline Wiki relationship in `related_paths`,
  `related_page_titles`, or `topics`; undeclared Wiki links are invalid.
- Do not author `Related` or `Sources` sections in the semantic response. The
  deterministic librarian renders them from declared relationships and exact
  source evidence.
- When several same-batch pages form one workflow or system, explain the
  relationship in prose and link the meaningful phrase rather than listing
  disconnected siblings only at the bottom.

## Uncertainty and contradiction handling

- Preserve material uncertainty and disagreement.
- Keep genuinely different contextual claims together when both can be true.
- Escalate unresolved factual conflict to Review instead of choosing silently.

## Approved example notes

- No example notes are pinned by default.

## Additional editorial guidance

- Do not turn every source title into a Wiki page.
- Integrate new evidence into the page's explanation; do not append a detached
  fact dump when an existing section can be improved coherently.
- Do not remove a human-authored section without explicit review.
- Do not treat recalled memory as factual evidence.
