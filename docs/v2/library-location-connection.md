# Library names and Librarian connection

Your **outer Library** is the folder you open as an Obsidian vault. It contains
your human collections and, when contained, one **inner LLM Wiki**. The inner
folder is the technical `LLM_WIKI_ROOT`; its Raw, Review, Wiki, Schema and tools
stay together. In an older layout both locations can be the same folder.

Open **Decision Studio → Settings → Components** for the same handoff after a
fresh installation or an upgrade. Review both detected absolute paths. Keep and
confirm them, choose **Move or rename first**, or cancel. A software upgrade keeps
your folders and profile configuration; optional consolidation has its own file
preview and confirmation. You do not need to rename an existing collection.

**Organize and repair** offers separate actions to rename the outer Library,
consolidate a legacy layout, rename or relocate the inner LLM Wiki within its
vault, or reconnect a registered inner folder that was moved manually. Outer
renaming stays in the same parent. Preview shows old/new locations, exact managed
changes, dependencies, blocked conditions and recovery requirements. Close other
writers, pause sync everywhere, and confirm local hydrated files. Active work,
collisions, reserved/case-only names, unsupported Git layouts and cross-filesystem
moves are refused. A later edit can block rollback; retain the receipt and use
the canonical recovery action for an interrupted operation.

After a structural change, close and reopen Studio and Obsidian at the displayed
destination. In Components, preview **Connect detected Library**, explicitly
approve replacement if another root is already connected, then confirm the
location. Only the selected `librarian` profile's three root/vault variables,
the managed Librarian skill entry and a literal local working directory under
the old roots are mapped. Other profiles, Default, credentials and unrelated
configuration stay outside that connection action. Review external scripts,
schedulers and shortcuts yourself; they are not searched or rewritten. An
existing Docker connection requires a separate mount/cwd review before a move;
a new host path alone cannot establish its container mapping.

Readiness reports profile installation, persistent root resolution, enabled skill
discovery and model configuration separately. It makes no model call or claim of
provider access. The walkthrough becomes available when those setup checks pass;
model/provider and backend access remain explicitly untested until exercised.
The connection persists across restarts and does not require opening a terminal
in the Library folder. Settings note edits do not trigger moves, plugins,
watchers or startup actions.

Before applying, review the storage estimate for staged results, all original-file
backups, temporary writes and a recovery reserve. Known permission failures,
offline/cloud placeholders, missing files and sharing-lock errors block the
operation with an action to take. Make files available locally yourself; the
move does not download files or change sync settings. These checks do not reserve
space or guarantee that no application will acquire a lock afterward. Apply
rechecks the conditions and retains the existing journal and recovery path if a
later filesystem operation fails.

After reopening, use **Check current locations and selected connections** in
Organize and repair, or run `python3 scripts/librarian_tool.py organization check`.
The read-only report shows the registered identity, root and eligible registered
component directories. Components also checks the selected profile's root, vault,
direct skill path, ordinary enabled-skill discovery and supported local cwd;
refresh it after an explicit reconnect. A CLI check without a selected profile
reports that scope as unknown. Unknown external automation, shortcuts, custom
configuration and mounts still require manual review. A configured model is
shown separately and no provider/backend request is made.

Preview retains supported relative component, collection and launcher paths and
shows exact declared profile mapping updates. File-based inner moves do not copy
empty directories: a selected profile cwd that would disappear blocks preview.
Choose the LLM Wiki root or another supported nonempty cwd before moving. Other
external/custom cwd and skill paths are preserved and reported for manual review.

Optional empty-directory cleanup has its own preview and confirmation after a
completed migration. Keep the migration plan ID in **Organize and repair**, then
choose **Preview empty directories from this migration**. Only directories with
recorded source identity and migration provenance can be proposed. Hidden or
custom files, protected locations, declared directory dependencies and changed
identities remain in place. The tool removes empty directories only; it never
recursively prunes the vault. Apply checks the exact plan again. Undo cleanup
before undoing its migration; recovery preserves newly appeared data.

Earlier migrations that did not record directory provenance are held for cleanup.
The tool will keep those folders instead of guessing ownership, and does not ask
you to repeat a migration merely to remove empty folders. You can keep them.
A disconnected Studio has not verified its current inbox; any previous review
is only the last connected snapshot. Open the complete current private browser
link from the launcher for the intended vault. Windows uses
**Launch Decision Studio.cmd**. An older launcher may still serve another vault;
keep other vaults and unknown work running. Startup identifies the requested
vault/root, but does not automatically reuse an unidentified server.
