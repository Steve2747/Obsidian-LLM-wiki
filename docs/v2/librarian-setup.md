# Set up the Librarian profile

LLM Wiki includes a compatible Librarian profile so Hermes users can begin
without downloading or assembling a profile separately. The Library itself
still works with another capable file-and-command agent; Hermes remains
optional.

## Easiest path

1. Open **Decision Studio → Expansions**.
2. Select the **Librarian** card.
3. Choose **Set up Librarian** and inspect the exact preview.
4. Confirm that plan. Hermes installs the profile and the Library reports its
   health without changing your Default profile.
5. In **Settings → Components**, review the detected outer vault and inner LLM Wiki, preview **Connect detected Library**, then confirm those paths. Start the selected `librarian` profile. Recheck its root and enabled skill after a location change; review Docker mounts and container working directories separately.

You can instead ask your main Hermes agent: **“Set up the Librarian included
with this Library.”** The bundled Library command previews and confirms the
same plan. A terminal-oriented user can invoke the equivalent `librarian
expansions` command documented in `Schema/command-reference.md`.

An existing unmanaged profile named `librarian` is never overwritten by normal
setup. Instead, the card offers **Adopt existing Librarian**. Its separate
preview names the exact files that become distribution-owned and the safe
personal model, provider, Docker and display settings that remain preserved.
Nothing changes until that exact plan is confirmed. Adoption snapshots the
former unmanaged files, leaves credentials, memories, sessions, custom skills,
workspaces, logs, databases and `local/` state user-owned, and can restore the
former profile through the ordinary rollback preview.

Managed repairs and updates preserve memories, sessions and user-owned files
under the profile's `local/` area. They also preserve the supported personal
settings already configured in this Librarian's `config.yaml`: model name,
provider and base URL; reasoning effort; terminal backend, Docker image,
volumes, working directory and timeout; and supported display preferences.
Docker host-user, network and automatic host-folder mounting settings retain
actual boolean values. Extra Docker arguments are preserved only as an empty
list or exactly `["--workdir=/"]`, the neutral container start folder. Other
arguments or invalid value types stop the preview for explicit handling; they
are never silently dropped or passed through. Keep the existing profile and
review its custom settings before proceeding. The profile's command working
folder remains separate from the container start folder.

The exact preview lists supported values before confirmation. Tool permissions,
disabled toolsets and path passthrough retain the distribution's security floor.
Other configuration changes require review; `local/` is preserved storage,
not an automatically loaded configuration overlay. Librarian releases are versioned
separately from Library releases; a later compatible release can enter through
the Expansion Manager's verified Patreon or selected-signed-ZIP path without
reinstalling the vault. Use the bundled compatible profile or a compatible
verified release offered by the Expansion Manager.

A fresh profile starts with portable defaults. Select its model and terminal
settings explicitly; setup does not import your Default profile or its
credentials. For example, use `hermes --profile librarian config set
model.default <your-model>` and the corresponding `model.provider`,
`model.base_url` or `terminal.backend` setting supported by your Hermes version.
Configure Docker volumes for the container-visible Library path before running
the Librarian. Credentials remain in Hermes's user-owned credential stores.

If installation fails, keep the diagnostic receipt shown by Decision Studio.
It records the failed native apply or health check separately from compensation.
After correcting that cause, preview setup again. A successfully compensated
attempt can retry its own leftover profile directory; it preserves the README
and user files and removes only empty directories created during the attempt.
Unrelated unmanaged profiles still require explicit adoption. If compensation
is incomplete, installation stays blocked so another attempt cannot replace
the original recovery evidence. Use **Recover incomplete setup** to preview
the exact current managed files. Recovery first preserves those files in a
digest-bound snapshot, then restores the original state and keeps user-owned
files in place. Edits after the recovery preview require a new preview. A
completed recovery or rollback can safely finish its pending metadata after a
restart without repeating the profile change. Do not delete the installed index or your
whole Hermes installation to make setup available.

Setup uses the Hermes root even when launched inside an active named profile.
The native default is `%LOCALAPPDATA%/hermes` on Windows and `~/.hermes` on
macOS/Linux; a custom `HERMES_HOME` root is respected. The Expansion state and
diagnostic receipt location are shown in the status response. A resolved root
or healthy setup does not establish model/provider or terminal-backend access.

Advanced users may set `LLM_WIKI_ROOT` in the Librarian profile's `.env` or
launch environment to select a Library explicitly. When using Obsidian or the
guarded Obsidian wrapper from a Docker-backed terminal, set
`OBSIDIAN_VAULT_PATH` and `LLM_WIKI_VAULT_PATH` to the same container-visible
vault root. The profile passes through only these three non-secret path
variables; it does not forward credentials or force a Docker backend or mount.
Library resolution remains: explicit command path, then `LLM_WIKI_ROOT`, then
the current folder and its parents. Do not store machine-specific paths in the
portable profile distribution itself.

## Windows launch and setup diagnostics

1. In the Library folder, type `cmd` in File Explorer's address bar and press Enter. Run `call "Launch Decision Studio.cmd"` in that Command Prompt. The launcher checks existing Python and installs nothing; keeping the prompt open preserves a launch error.
2. If startup stops, copy only its short Python/layout/server error. Exclude the local authorization URL and full terminal or environment output. Save the message or include it in a support report.
3. If Studio opens, use **Expansions → Setup diagnostic → Copy setup diagnostic**. The report distinguishes the selected Hermes executable from its data root and includes versions, failed checks, cleanup and receipt references. If clipboard access is denied, use ordinary Ctrl+C on the selected report.
4. Keep the diagnostic after an install, health, recovery or rollback failure. Successful cleanup does not mean installation succeeded. Retain the receipt and use the reported recovery step; do not delete evidence or force setup. Never share `.env`, auth/profile contents, full environments, source notes or conversations.
5. `HERMES_HOME` chooses data storage, not the executable. Correct the reported prerequisite through the selected runtime's setup, then refresh the roster. Setup stays guarded until compatibility checks pass.
6. Begin knowledge processing with one source and inspect its exact Review proposal. `queued_for_review` / CLI exit 3 is the expected Review handoff. If processing stops without a proposal, retain the short error, reason/receipt and source count/approximate sizes. Do not raise policy limits, rewrite sources or repeatedly retry to force a pass.

The copied report is a bounded setup summary. Copying it does not install software, grant consent or change the Library. Model/provider authentication and backend configuration remain separate from the setup health check.

Profile installation does not grant authority to change knowledge. The
Librarian still submits evidence-bound proposals to the existing human Review
queue, and only the Library's deterministic validator and transaction path may
change the Wiki.
