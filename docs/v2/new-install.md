# Choose your LLM Wiki location

Python runs the core tools; any capable file-and-command agent can help with synthesis. Hermes is optional.

## Before you start

Back up an existing vault before changing it. Have Obsidian and a working Python 3 available to the normal launchers. A capable file-and-command agent supplies synthesis; Hermes is optional. If you choose Hermes, install its supported runtime, configure the chosen model/provider through its normal setup, then use the bundled Librarian profile setup. Docker is needed only when you select that terminal backend; its Library path and mounts must match the installed location.

Close other writers, pause sync and make sure cloud-stored files are available locally before an apply. Keep the original download, backup, previews and receipts.

## New standalone vault

Open the fresh **Wanderloots Starter Vault** folder in Obsidian and rename the vault if you like. Its **LLM Wiki** component contains Raw, Review, Wiki, scripts and AI templates. Obsidian settings and plugins belong to the host vault.

Open LLM Wiki Home and follow LLM Wiki Help to capture your first source. Keep the component’s internal folders together. A selected component name can differ from the default; paired discovery records remember the actual location.

## Add a fresh wiki to an existing vault

Extract the complete download beside your vault. Use **Add Fresh LLM Wiki.command** on macOS, **Add Fresh LLM Wiki.cmd** on Windows, or **add-fresh-llm-wiki.sh** on Linux from the download’s top folder. Keep **Installer Files - Keep Together** alongside the launcher. Select your actual vault, a new empty component destination and the actual Obsidian configuration directory. Close writers and pause sync before applying a reviewed plan.

Preview is read-only. Apply creates only the declared component, paired discovery and bounded audit records. It preserves existing host Raw/Wiki/Home notes, AGENTS, plugins, templates, bookmarks, settings and launchers. It refuses collisions and existing wiki discovery. Open the installed component’s **LLM Wiki Home**; invoke its own Python tools or run `sh "Launch Decision Studio.sh"` from that folder on macOS/Linux. Windows can use **Launch Decision Studio.cmd**.

For command-line attachment, the `fresh-attachment.json` beside the fresh payload declares its descriptor hash. Use that value for `--component-sha256` when calling `librarian_tool.py attach` directly. Save the preview JSON outside the component folder. Apply needs the same source descriptor hash, exact plan and plan ID. Recovery and rollback use the same `attach` command with the actual target, destination, configuration directory and saved plan ID. They retain audit records, refuse to overwrite later edits and never recursively remove user files.

This is fresh attachment, not transfer of an installed wiki’s knowledge, runtime, credentials or AI profile. Optional Hermes setup follows as a separate exact preview bound to the actual installed paths.

## Upgrade in place

Use the upgrade launcher for your operating system from the download’s top folder. The released v2.0.5 fresh layout is a user-renamable root vault with Raw, Review and Wiki directly inside it. It does not require a Library subfolder. Upgrade keeps that layout in place, just as it preserves existing `Library/` and arbitrary selected component names.

Preview first, then apply only that exact plan. Customized files remain preserved or enter ordinary Review. Do not extract a fresh download over an existing vault, drag a running component across vaults or copy an installed profile to create a new binding.

## Keep your folders or review consolidation

**Keep current folders is the upgrade default.** The software upgrade does not require moving your notes. Optional consolidation into **LLM Wiki/** has a separate preview and confirmation after the upgrade. Declining or blocking that move leaves the completed software upgrade in place.

Ordinary standalone Git vaults can also consolidate: `.git/` and the repository stay at the vault root. First inspect and explicitly commit any intended upgrade changes so tracked files and the index are clean; then review the separate move preview. After checking the move, commit it normally before running the Librarian. The move never stages files, commits or rewrites history. Worktrees, shared/external Gitdirs, nested repositories, submodules and in-progress Git operations remain unsupported. Mixed or protected human content, unsupported layouts and occupied destinations can block a move. Keep the current layout or follow the reported manual guidance. Never delete protected content or recovery records to make a preview pass. Only declared unchanged retired v1 helpers are archived; edited or unknown files remain protected. Released v2.0.5 already omitted those helpers.

Existing Garden notes, saved locations, links and permissions remain compatible. Connect an existing Garden or skip it. Existing notes from the original Molecular Zettelkasten kit stay in place. This Library update does not upgrade that kit.

## Recovery and limits

After interruption, retain the kit and the diagnostic output, use its canonical recovery command, then obtain a fresh preview when required. Rollback refuses later edits. If both operations were applied, undo consolidation before rolling back the software upgrade; keep any occupied recovered destination and its audit files.

If Git reports ownership, path-identity or permission errors, stop and keep the original error output. Do not change ownership, add broad Git trust exceptions, repeatedly retry, or switch backends to bypass the check. Correct the selected paths and supported filesystem configuration before taking a fresh preview. The package does not transfer a Docker volume into an existing vault.

A profile's configured model and paths do not establish provider or backend access. Review Docker mounts and container working directories explicitly, and use one selected Library binding at a time. Configure sign-in and model/provider settings through the chosen runtime's normal setup.

Processing time and model output depend on your sources, context budget, model and provider. Oversized or unsupported sources can remain pending; retain their reported reason rather than rewriting them to force completion. Review the proposed claims against their evidence. If a checkpoint or history warning appears, retain its receipt and terminal error output; earlier missing history is not backfilled automatically.

## Optional maintenance

[[librarian-setup|Librarian setup]] · [[customization|Settings, Profile and templates]] · [[library-garden-connection|Locations and human collections]] · [[update-agentic-librarian|Software updates]]

[[LLM Wiki Help|Back to LLM Wiki Help]]
