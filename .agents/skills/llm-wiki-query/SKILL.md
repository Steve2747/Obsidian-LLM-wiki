---
name: llm-wiki-query
description: Use when answering questions from the compiled Wiki through narrow retrieval from indexes and catalog before opening deep pages.
---

# LLM Wiki Query

1. Start with `Wiki/index.md` for the managed Wiki.
2. Search the compatible Wiki catalog, or use the collection-aware local index
   when the requested scope includes enabled Garden or Molecular collections:
   `python3 scripts/wiki_tool.py search-catalog --query "..."`
   `python3 scripts/librarian_tool.py index query --query "..." --limit 5`
3. Open only the pages needed for the answer.
4. Preserve source traceability when answering.

Do not scan broad Raw context when the compiled Wiki can route the question.
Never open a result denied by the shared access evaluator or send a local-only
result to an external model.

If the user explicitly asks for a precise claim, connected framework, or
expression-ready sequence and Molecular Zettelkasten is enabled, inspect its
status and route narrowly:

- Atoms for one reusable claim;
- Molecules for connected mechanisms, questions, or applications;
- Alloys for teaching or output sequences.

Do not scan the optional root while it is off. Treat Molecular notes as
Wiki/Gold knowledge with the same factual source requirements, and record which
notes influenced the answer.
