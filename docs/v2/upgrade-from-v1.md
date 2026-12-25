# Upgrade An Existing LLM Wiki to Library 2.1.1

The Library 2.1.1 download includes an upgrade launcher for each operating
system. It adds the Review-first Librarian around your existing Raw and Wiki
and preserves your existing folders, unknown files, and customizations.

The same launcher supports direct upgrades from the released 1.0.0 and 2.0.5
versions to 2.1.1. It reports the detected version before confirmation.

## Fastest member path

1. Unzip the member download. Keep your existing vault where it is.
2. Open the upgrade launcher for your platform from the download’s top folder.
3. Select the existing vault, inspect the preview, create the recommended backup,
   and confirm the migration.
4. Open the migrated vault, launch Decision Studio, and choose
   **Expansions → Set up Librarian**.
5. Start the installed `librarian` profile from that vault and ask:
   **“Check that this Library is ready.”**

The Librarian is installed after migration so it begins with the finished
Library structure. It does not replace the deterministic, previewable migration
or its backup and rollback protections.

If Hermes already contains your own unmanaged `librarian` profile, Decision
Studio offers **Adopt existing Librarian** instead of normal setup. That
separate exact preview preserves safe personal configuration and all user-owned
profile state, snapshots the files that become distribution-owned, and remains
reversible. It never changes the Default profile.

## Beginner path

1. Keep your v1 vault where it is. Make a normal backup or Git commit if you
   use one.
2. Unpack the Agentic Librarian v2 ZIP into a separate folder. Do not extract
   it over the v1 vault. Keep **Installer Files - Keep Together** with the launchers.
3. Recommended: ask a capable agent:

   ```text
   Upgrade my existing LLM Wiki using this kit. Preview first, preserve my
   content and customizations, then give me the receipt and any Review choices.
   ```

   The agent uses the same canonical upgrader as the platform launchers. To run
   it yourself instead:

   - macOS: double-click `Upgrade Existing LLM Wiki.command`
   - Windows: double-click `Upgrade Existing LLM Wiki.cmd`
   - Linux: run `./upgrade-existing-llm-wiki.sh`

   Paste or drag the existing folder when asked. Every launcher previews
   before it offers to apply anything.
4. Read the `add`, `replace`, `preserve`, and `review` counts. Preview
   writes nothing. `review` means your file is customized or a new v2 path is
   already occupied; your version remains untouched.
5. Confirm **Apply** only after the target and counts are correct.
6. Open the upgraded vault and pin `LLM Wiki Home.md`. If customizations need
   a choice, use Decision Studio or `Review/index.md` to select **Keep mine**,
   **Use update**, **Prepare merge**, or **Defer**. A stale comparison stops
   safely rather than applying an outdated decision.
7. Ask the agent to **check this vault's health**, or run:

   ```bash
   python3 scripts/librarian_tool.py doctor
   python3 scripts/librarian_tool.py preflight
   ```

The upgrade preserves Raw sources, compiled Wiki notes, unknown files,
customized kit files, existing Settings/Profile files, and unrelated Git work.
Untouched v1 templates may advance once to structurally valid v2 defaults;
customized templates become Review choices. New v2 canvases use namespaced
paths, and an occupied path is preserved for Review rather than overwritten.

If the v1 vault contains the optional Molecular Zettelkasten bonus, those notes
remain byte-for-byte in place. The separate compatibility feature stays off,
and this Library update does not upgrade the original Molecular kit.

## Advanced preview and apply

Run these commands from **Installer Files - Keep Together → EXISTING LLM WIKI - UPDATE KIT**:

```bash
python3 scripts/wiki_tool.py \
  --root "/path/to/your-existing-llm-wiki" \
  librarian upgrade --source . --dry-run
```

For a guided apply bound to its exact preview, use the launcher:

```bash
python3 -B scripts/upgrade_existing_llm_wiki.py \
  --target "/path/to/your-existing-llm-wiki" --apply
```

The frozen `upgrade/v1-base/` inside the existing-user folder is comparison
evidence for the three-way migration. It is intentionally absent from the new
user vault and should not be opened as a working Obsidian vault.

## Recovery, retry, and rollback

If an interruption occurs, keep the extracted v2 kit folder and run:

```bash
python3 scripts/wiki_tool.py \
  --root "/path/to/your-existing-llm-wiki" \
  librarian doctor
python3 scripts/wiki_tool.py \
  --root "/path/to/your-existing-llm-wiki" \
  librarian recover --run <run-id>
```

Retrying the same upgrade is idempotent. Rollback uses the reported
`upgrade_id`:

```bash
python3 scripts/wiki_tool.py \
  --root "/path/to/your-existing-llm-wiki" \
  librarian upgrade --source . --rollback upgrade_abc123
```

Rollback restores only hash-matching upgrade changes. It refuses to overwrite
anything edited afterward and leaves receipts plus a compensating history
entry. Migration Review remains resumable across restarts; `doctor` reports it
complete only after every upgrade case is resolved or the upgrade is rolled
back.

## Obsolete v1 tools

Upgrading installs the current agent-neutral Librarian workflow. It does not revive the old local-draft, PDF, Molecular or macOS bonus tool workflows. The preview names any exact, unchanged v1 tool files that will be preserved in an inactive `legacy-tools.zip` beside the upgrade's durable manifest. The same canonical transaction creates the verified archive before retiring those old file paths, records backups and a receipt, and lets upgrade rollback restore the originals. This happens for both folder choices. Staying on v1 changes nothing.

Only the declared original v1 code/docs/fixtures qualify. Customized, protected or unknown files remain unchanged and require manual compatibility review before consolidation. Human Raw/Wiki/MZ notes and all templates are excluded from this retirement declaration. An archive collision or a change after preview stops the operation; later archive edits or recreated old paths block rollback rather than being overwritten.

## Optional same-vault folder consolidation

The guided launcher offers **Keep my current folders** or **Move into LLM Wiki/**. Keeping folders is the default. If you choose the move, the launcher first previews and applies the software upgrade, then shows the existing consolidation engine's exact folder/file preview for a separate confirmation in the same journey. Close writers, pause sync on all devices and use hydrated local files. Each step has its own receipt and rollback identity. If the move is blocked or declined, the software stays upgraded and the current folders remain; inspect the reported result before retrying or recovering.

You can also consolidate later in **Decision Studio → Settings → Components → Reorganize Library files or import notes → Reorganize legacy Library files after upgrading**. This is a same-vault operation. It does not transfer a working Wiki to another vault.

For an explicit guided move, use `--layout consolidate --quiesced` with the launcher; `--destination` selects a new component folder (default `LLM Wiki`). A software-only `--preview` does not claim to preview the later folder transaction. To undo both steps through the launcher, use `--rollback UPGRADE_ID --consolidation-plan-id PLAN_ID`: it invokes folder rollback before software rollback, preserving the canonical later-edit checks.

Ordinary standalone Git repositories can consolidate while the repository root and `.git/` stay at the vault root. The tracked files and index must be clean. If the upgrade leaves changes, inspect `git status` and `git diff`, explicitly commit your intended upgrade first, then request a new consolidation preview. The move itself never stages files or creates a Git commit. Review the resulting move and commit it normally before running the Librarian; earlier history remains available. Unrelated untracked files remain in place. Git worktrees, shared/external Gitdirs, nested repositories, submodules, unsafe Git operations, mixed unrecognized content and interrupted transactions remain excluded. Do not move files around the guard. Contained layouts use the existing relocation/reconnect actions instead.

The preview reports references outside its scan: human inbound links, custom Dataview/Bases/Canvas queries, bookmarks, publishing paths and external launchers/schedulers. Inspect those separately. Installed Hermes bindings and Docker mounts may still name the old path: stop those integrations, then preview their existing setup against the actual new component path. Do not copy credentials, silently broaden profile permissions or assume external bindings were migrated. Custom host template folders stay unchanged; only an exact managed `_templates` folder setting is remapped.

After a supported move, open `LLM Wiki/LLM Wiki Home.md`; run doctor and preflight, launch Decision Studio, then restart it. Root tool dispatchers follow the paired location record. Use the operation's own plan ID for recovery or rollback. If you want to undo both operations, roll back consolidation before rolling back the earlier upgrade; later edits remain protected.

For Git migrations, automatic organization recovery and rollback require unchanged repository identity, HEAD, refs and index. Before the ordinary migration commit, use the operation’s own recovery/rollback plan. A later commit or staged change blocks that automatic rollback rather than rewriting Git state; preserve your work and inspect the report.
