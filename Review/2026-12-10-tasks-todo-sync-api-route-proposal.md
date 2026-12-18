---
type: llm-wiki-review
status: rejected
decision: reject
revision: 1
operation: update
target: concepts/tasks-todo-sync.md
sources:
  - Raw/Clippings/How can I get my Google cloud app to connect to Microsoft Outlook to read my to do data.md
  - Raw/Papers/tasks-todo-syncREADME.md at main.md
  - Raw/Clippings/tasks-todo-syncdocsquick-start.md at main.md
  - Raw/Clippings/tasks-todo-syncdocsdeployment.md at main.md
---

# Proposed Wiki change

## What will change

Update `concepts/tasks-todo-sync.md` to add a short "Developer/API route" subsection documenting the Microsoft Graph/Entra way to read Outlook To Do data from a custom app, as an alternative to the self-hosted Apps Script bridge. The page's existing content is otherwise unchanged; only the frontmatter (`updated`, `sources`) and one new section are touched.

## Proposed content

Frontmatter changes:

```yaml
updated: 2026-12-10
sources:
  - Raw/Papers/tasks-todo-syncREADME.md at main.md
  - Raw/Clippings/tasks-todo-syncdocsquick-start.md at main.md
  - Raw/Clippings/tasks-todo-syncdocsdeployment.md at main.md
  - Raw/Clippings/How can I get my Google cloud app to connect to Microsoft Outlook to read my to do data.md
```

Insert this section immediately before `## Sources & related`; all other content is unchanged:

```markdown
## Developer/API route (alternative to the Apps Script bridge)

For a custom application rather than a personal no-code bridge, Microsoft Graph can read To Do data directly. Register an app in Microsoft Entra ID (client ID, tenant ID, and a client secret or certificate; redirect URI such as `http://localhost/` for local testing), grant Microsoft Graph To Do permissions — delegated permissions for user-context access, or application permissions for background/server access with admin consent — then complete OAuth 2.0 and call:

- `GET /me/todo/lists` — list task lists
- `GET /me/todo/lists/{todoTaskListId}/tasks` — read tasks in a list

on `https://graph.microsoft.com/v1.0/`. Keep client secrets in a secret manager, not in the wiki. No-code alternatives: the Gemini Enterprise Microsoft Outlook data store connector, or n8n's Google Cloud/Microsoft To Do integration.

The capture is a search/AI Mode result, not primary documentation; verify scopes and endpoints against Microsoft Learn before building.
```

## Evidence and uncertainty

- Single source: a Google search/AI Mode capture created 2026-12-09. It summarizes Microsoft Learn guidance but is not a primary documentation capture; it includes clipper artifacts ("Copied to clipboard…", "Transcribing…").
- The Graph endpoints and delegated/application permission split are stated by the capture; verify current scopes and endpoint paths against Microsoft Learn before implementation.
- No conflicting source in the vault. The existing page describes the personal Apps Script bridge; this addition is explicitly framed as an alternative for custom apps.
- Low risk to existing content: additive section only, no rewrites or contradictions.

## Rejection / rollback
2026-12-18 — Rolled back with the 2026-12-06 page removal. The Developer/API route section was removed with the page; this update was not retained separately.

## Human feedback

Rolled back with the 2026-12-06 page removal on 2026-12-18; the Developer/API section was removed with the page.