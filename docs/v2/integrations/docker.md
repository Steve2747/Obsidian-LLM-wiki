# Docker And Headless Setup

Mount the vault read/write and run the same repo-owned commands used on desktop.
No Obsidian binary, Obsidian CLI, headless Obsidian, plugin, Git repository, or
memory provider is required.

```bash
export LLM_WIKI_RUNTIME=docker
export LLM_WIKI_BACKEND=filesystem
python3 scripts/librarian_tool.py doctor
python3 scripts/librarian_tool.py preflight
```

Use `automation/run_if_needed.py` from your container scheduler when you want
automatic runs. It performs a zero-model preflight and invokes the host-selected
agent command only when work exists. Never store executable commands in
`LLM Wiki Settings.md`.

The Obsidian Home, Base, Review Markdown notes, Settings, receipts, and Wiki are
ordinary files on the mounted volume. A desktop user can later open that same
folder in Obsidian without conversion.

To expose the optional browser rail through an explicitly mapped port:

```bash
python3 scripts/librarian_rail.py \
  --host 0.0.0.0 --port 8787 --allow-remote --no-open
```

Use the printed token-protected URL only on a trusted host or reverse proxy.
The filesystem backend keeps scoped staging, hashes, locks, atomic replacement,
receipts, and recovery. It does not weaken the desktop Obsidian CLI firewall;
desktop CLI access still requires the separate safe wrapper.

Memory readiness is similarly host-owned. A container may perform a
provider-native, read-only health check and submit only its sanitized status
with `librarian memory check`. The deterministic core never guesses a provider
URL, reads credentials, recalls a bank, or retains data during a health check.

## Optional Library-only maintenance

New installations contain maintenance state in `Library/`; existing root layouts still work. For isolation, mount only the selected Library directory. Do not mount its parent vault, Human folders, the Docker socket, a host filesystem, Obsidian/MCP bridges, or a host memory provider. Existing notes and caches already inside Library remain accessible. A fresh maintenance process does not inherit an agent conversation or recall human context.

Settings → Agent access → `library_only` requests this boundary. The adjacent **Preview Library-only preflight** and **Run reviewed preflight** controls use the same exact-plan launcher as the commands below. A setting or `LLM_WIKI_LIBRARY_ONLY=1` is an application control, not sandbox proof. Host maintenance refuses broad fallback. `librarian isolation status` reports setup required/unverified until a reviewed restricted run is executed. The repo-local launcher supports zero-model doctor/preflight maintenance. A semantic host agent requires its own explicit isolation setup; this launcher does not place it inside that boundary.

With Docker already installed and a local `python:3.11-slim` image (nothing is automatically installed or pulled):

```bash
python3 scripts/librarian_tool.py isolation preview --maintenance preflight
python3 scripts/librarian_tool.py isolation apply --maintenance preflight --plan-id <exact-preview-id>
```

The launcher pins the local image, mounts only Library, disables network and host bridges, drops capabilities, uses a read-only container filesystem plus a temporary `/tmp`, verifies Docker's actual mount/capability record before starting, and checks Library access plus Human/socket absence inside that process. Its completed report proves that run, not other host agents or Obsidian plugins. Unsupported runtimes stay unverified. Additional adviser mounts and external semantic-agent launchers need their own explicit isolation setup; they are never added silently.
