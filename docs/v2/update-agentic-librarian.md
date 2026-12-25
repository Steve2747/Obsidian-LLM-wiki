# Update Agentic Librarian

After a software update completes, stop the running Decision Studio server and
start the launcher again from your current Library folder. Use the new browser
link. On an older v2.0.5 screen the install can finish with only an installed
status, so use this restart step even if the screen gives no restart instruction.

If you installed v2.1.0 from the standalone starter vault or used **Add Fresh
LLM Wiki**, use the v2.1.1 update kit. Extract the member ZIP beside your vault.
From the download’s top folder, open **Upgrade Existing LLM Wiki.command**
on macOS, **Upgrade Existing LLM Wiki.cmd** on Windows, or
**upgrade-existing-llm-wiki.sh** on Linux. Select your existing vault, preview
the update, and review any customization cases it flags. The launcher keeps
your current Library folder. The v2.1.0 browser updater accepts the baseline
installed by the sequence-6 software update.

If the restarted Studio offers **Review consolidation**, you can preview moving
managed Library files into a folder in the same outer Obsidian vault. **LLM Wiki**
is the suggested name and you can choose another. **Keep current folders** and
**Later** leave your layout in place. Return
through Settings → Components → Reorganize Library files or import notes.
After applying a reviewed move, Studio reconnects in the same tab when the new
Library folder is ready. If the move completes and Studio cannot reconnect,
stop that Studio server and open Launch Decision Studio from the folder shown
in the confirmation. Keep using the same outer vault in Obsidian. Access and
permissions have separate settings.

Agentic Librarian updates use the same preview, Review, receipt, and rollback
safeguards as the LLM Wiki v1 migration. An update never guesses between
versions: the shipped updater declares the exact installed version it accepts
and the exact version it will install.

This is also the normal path for future `v2.1`, `v2.2`, or `v3` releases. It
does not repeat the special v1 → v2 migration. Each downloaded release declares
the smaller supported edge from the installed version and changes only the
eligible kit-owned files in that edge. Version 2.0.5 supersedes the immutable
published 2.0.4 package; members on 2.0.4 receive a direct 2.0.5 edge.

## Verified delivery in 2.0.5

The software-update icon in the Rail Settings header and `librarian update`
commands can check a signed release channel, authorize member delivery in the
browser, and download a package into hidden staging. The icon opens a focused,
dismissible dialog rather than occupying the main knowledge workspace.
Delivery ends at a `VerifiedStagedPackage`:
entitlement allows the download and cryptographic verification establishes
the package identity, but neither one grants permission to edit the vault.

There are two acquisition routes into that same verified stage:

- Patreon members choose **Continue with Patreon** and approve access in the
  opened browser tab. The updater waits for authorization, then downloads,
  verifies, and prepares the update automatically. If the browser blocks the
  tab, use the visible Patreon link.
- A member who received the ZIP another way, such as YouTube membership,
  chooses **Choose signed ZIP**. The Rail uploads it only to the local loopback
  service and verifies it against the checked signed channel metadata.

The selected-file route does not trust the filename or bypass entitlement; it
simply assumes the member already received the package through an authorized
channel. Both routes enforce the same product, version, length, package hash,
manifest signature, file hashes, declared upgrade edge, staging, Preview and
explicit Install gates. The temporary upload is deleted after verification.

Both routes automatically prepare a preview and freeze the exact upgrade plan.
The dialog shows **Open Review** when a decision is needed, or **Install update**
when the plan is ready. Nothing installs automatically. User-owned settings and
custom paths stay yours. The planner applies deterministic three-way rules:
an unchanged update preserves your copy, an unchanged member copy receives the
update, identical copies need no work, and provably disjoint UTF-8 line edits
merge automatically. These automatic resolutions are included in the receipt.
Only incompatible overlapping edits enter the ordinary Review Inbox, where the
Rail shows your current file beside the shipped update. A Review choice records
the exact candidate artifact but does not apply it. Only the separate
**Install update** action may run the existing transaction and receipt path. **Roll
back** uses that same receipt system and places the rejected package on hold
until **Resume updates** is chosen.

By default, **Install** first creates a complete, portable vault snapshot in a
new sibling folder named `<Vault Name> Backups`. The Rail shows this location
before installation. The snapshot includes notes, Obsidian configuration,
settings, scripts, and durable Librarian state; only Git metadata and
disposable `.wanderloots-llm-wiki/runtime/` data are excluded. It is a standard
ZIP with an exact checksum manifest. Installation stops before changing the
vault if the snapshot cannot be created or there is not enough free space.

This full snapshot complements rather than replaces transaction rollback:

- **Roll back** quickly compensates the most recent update through its receipt
  and changed-file backup.
- **Restore to new vault copy** verifies the complete ZIP and creates a new
  sibling vault folder. It never overwrites the open vault or an existing
  folder.
- If the Rail cannot start, extract the ZIP normally and open its `vault/`
  folder as a separate Obsidian vault.

The recommended snapshot checkbox may be cleared when another verified backup
already exists. Skipping it is explicit; it is never inferred from Git,
Obsidian Sync, Time Machine, or another backup product.

Authorization secrets, poll tokens, grants, Patreon identity, and telemetry
are not stored in the vault. If authorization is cancelled or interrupted,
start it again. A package that already reached verified staging can safely be
previewed after restart.

The checked-in `Schema/product-update.json` pins the production stable-channel
URL and public verification key. The private signing key is never included.
If either public value is missing or changed incompatibly, the Librarian
refuses remote checks rather than inventing trust.

Signed update verification requires CPython 3.9.2 or newer. It does **not**
require a pip command or a global dependency install. On the first manual
update check, the existing `ProductUpdateService` downloads only five official
PyPI wheels compatible with the current Python and operating system, verifies
their frozen SHA-256 digests, and extracts them into
`.wanderloots-llm-wiki/runtime/product-update/python-deps/`. That hidden folder
is generated and disposable; nothing is installed into the user's Python,
vault content, package manager, or operating-system directories.

The supported matrix is macOS Intel and Apple Silicon, Windows x64, and glibc
Linux x64 and ARM64 on Python 3.9–3.14. The first check downloads about 4–8 MB;
later checks reuse the verified private runtime. PyPI receives an ordinary
package-file request, not Patreon identity, vault content, or product-update
authorization. The Librarian then continues the signed channel check in the
same click.

The core Raw → Review → Wiki workflow remains dependency-free and can continue
on its existing Python if the optional update runtime is unavailable. A missing,
unsupported, or modified runtime fails the update check closed without changing
Library content. Release packaging freezes exact wheel filenames and SHA-256
digests in `scripts/wanderloots_release_bridge/runtime-lock.json`. PyPI metadata
may locate a matching official file, but it cannot authorize a different
filename or digest.

The CLI exposes the same service as the Rail:

```bash
python3 scripts/librarian_tool.py update status --format json
python3 scripts/librarian_tool.py update check --format json
python3 scripts/librarian_tool.py update authorize --format json
python3 scripts/librarian_tool.py update stage-local \
  --package "/path/to/member-update.zip" --format json
python3 scripts/librarian_tool.py update preview --format json
python3 scripts/librarian_tool.py update install --format json
python3 scripts/librarian_tool.py update rollback --format json
python3 scripts/librarian_tool.py update snapshots --format json
python3 scripts/librarian_tool.py update restore \
  --snapshot-id vault_snapshot_YYYYMMDDTHHMMSSZ_ID --format json
python3 scripts/librarian_tool.py update resume --format json
```

Advanced CLI users may choose an outside-vault snapshot directory with
`update install --snapshot-directory "/path/to/backups"`. Use
`--skip-vault-snapshot` only when intentionally relying on another backup.
Restore also accepts `--snapshot "/path/to/snapshot.zip"` for a portable ZIP
that is not in the local history and an optional unused `--destination` path.

`authorize` performs browser authorization and verified staging in one CLI
process so no grant needs to be persisted. The Rail automatically continues
through download, verification, staging, and preview after **Continue with
Patreon**. Keep the local service running while this happens. The dialog can
be closed with its × control, the backdrop, or Escape without approving an
installation. **Cancel authorization** discards the process-local authorization
state.

If the Studio reports that its session is no longer authorized, reopen it with
**Launch Decision Studio.command** on macOS, or restart
`python3 scripts/librarian_rail.py` on Windows or Linux and open the new link
printed in the terminal. Repeatedly retrying an old browser link cannot restore
its authorization.

When the fully verified signed channel already names the installed version,
the dialog reports **You’re up to date** and offers only another check or a
close action. A missing edge to any different release remains a verification
error rather than being softened into an up-to-date result.

## Before you update

1. Keep an independent vault backup or Git checkpoint. Remote Rail installs
   offer the recommended automatic snapshot above; the standalone/manual
   migration launcher does not replace your independent backup.
2. Download the new Agentic Librarian ZIP. Its nested `NEW USER - LIBRARY
   VAULT - OPEN THIS/` folder is the fresh-install product; its separate
   `EXISTING V1 USER - Upgrade Your Wiki/` folder is the declared update
   source.
3. Extract it outside your vault. Do not drag its files over your vault.

## Recommended: ask your agent

Give the agent the extracted download folder and ask: **“Update this LLM Wiki
to the version in this downloaded kit. Preview first, preserve my
customizations, and return the receipt and any Review choices.”** The agent
uses the same launcher and deterministic engine described below. No manual
copying or version-specific agent prompt is required.

Updates are intentionally pull-based rather than silently pushed into a local
vault. Patreon delivery can fetch the package after browser authorization;
other members can select the signed ZIP they received. The preview is the
member's opportunity to inspect the exact version edge and any customization
conflicts before files change.

From `EXISTING V1 USER - Upgrade Your Wiki/`, double-click
`Upgrade Existing LLM Wiki.command` on macOS or
`Upgrade Existing LLM Wiki.cmd` on Windows. On Linux, run
`./upgrade-existing-llm-wiki.sh`. Paste the existing vault path and inspect the
preview before confirming.

## Advanced preview

From the updater folder, point the command at your vault:

```bash
python3 scripts/upgrade_existing_llm_wiki.py \
  --target "/path/to/your/vault" --preview --format json
```

The preview changes nothing. It lists files that can update automatically,
files that stay untouched, and customized files that need Review. If your
installed version is not a supported starting point, the updater stops.

## Apply the update

Run the same command with `--apply`:

```bash
python3 scripts/upgrade_existing_llm_wiki.py \
  --target "/path/to/your/vault" --apply --yes --format json
```

Pristine Librarian files update automatically. Human-owned notes, Raw, Wiki
content, Settings, Profile, and unknown files remain preserved. A customized
shipped file enters Review only when both the member and the update changed the
same content incompatibly. That case provides **Keep mine**, **Use update**, and
merge choices with the exact comparison visible.

The result includes an `upgrade_id`. Repeating the same completed update is
safe and returns its existing receipt. A rollback restores the exact prior
files only while no later edit has changed them:

```bash
python3 scripts/upgrade_existing_llm_wiki.py \
  --target "/path/to/your/vault" --rollback UPGRADE_ID --yes --format json
```

After rollback, you may preview and apply the same update again. Every apply
and rollback remains separately receipted.

## If you are moving from LLM Wiki v1

Use [Upgrade from LLM Wiki v1](upgrade-from-v1.md). It uses the same safety
engine, with a compatibility route specifically for the public v1 kit.
