# Handoff Report — Terminal Working Directory (cwd= /workspace)

**Task:** Set the terminal tool's default working directory to `/workspace` for all sessions (now + future).
**Status:** IN PROGRESS — unresolved at handoff.

## Environment (observed)
- Running on: Windows host (Hermes desktop) inside WSL2 → a Debian 13 (trixie) container.
- `pwd` (current, before config) = `/root`.
- `/root` and `/workspace` are **9p binds of the host `C:` drive** (`symlinkroot=/mnt/host/`). Container's `/root/.hermes` maps to the host's Hermes home `.hermes` subdir.
- Agent tools (terminal/file/execute_code) run in the container, not the desktop app's Windows process.
- No `hermes` CLI / `hermes_agent` python module is importable in the container.
- Key env: `AI_AGENT=hermes-agent`, `HERMES_AGENT=true`, `HOME=/root`, `HERMES_RUNTIME_DIR=/tmp/hermes-runtime`. `HERMES_HOME` was unset/empty.

## What I set (authoritative config)
Official docs (hermes-agent.nousresearch.com/docs/user-guide/configuration) say:
~/.hermes/config.yaml, section `terminal:`, key `cwd:`. Examples:
```
terminal:
  backend: ...     # local | docker | ssh | ...
  cwd: /workspace
```

Files I wrote:
- `/root/.hermes/config.yaml` with `terminal: cwd: /workspace` (documented location)
- `/root/config.yaml` with the same content (_guard flagged `/root/.hermes` as a per-task mirror and pointed to "config.yaml under the real HERMES_HOME", which in this container is `/root`)
Both contain `terminal: cwd: /workspace` (I also added `_config_version: 54` to the `/root/.hermes` copy).

## What I verified
- YAML is valid in both places (`cat` showed the content).
- `terminal.cwd` is a documented key for the docker backend.

## What I tested (and it FAILED)
- Test A: wrote `terminal: cwd: /workspace` → `pwd` still `/root`.
- Test B: wrote `terminal: cwd: /nonexistent_test_dir_xyz` → `pwd` still `/root`, and a file landed in `/root`, not `/workspace`.
- Conclusion: the terminal tool is **not reading config.yaml at invocation time** in the container (either the path, the watch/reload, or the docker-backend `cwd` key is not wired as documented here).

## Most likely root causes (still to confirm)
1. The config is only read at session/container startup; this session already started, so the running container still has workdir `/root`.
2. The container's terminal backend uses the docker image's default workdir, and `terminal.cwd` is not applied to `docker exec` in this Hermes build.
3. The config is read from a path/homedir the container cannot see (e.g., the host's Hermes home on Windows), which the container-side tools can't mutate.
4. A `_config_version`/schema requirement or per-profile HERMES_HOME routing is needed.

## What a resumed worker should do first (cheapest checks)
1. Confirm whether the running Hermes processes/reuse the existing docker container: `docker ps --filter label=hermes-agent` and `docker inspect <container> --format '{{json .Config.WorkingDir}}'` (or `docker top`).
2. Read the agent source for the terminal/docker backend cwd resolution (e.g. `hermes_cli` / `plugins/terminal`, or the `terminal.cwd` handler) to see where cwd is ultimately applied.
3. Test config reload: `/reset` (or restart the Hermes session) and re-run `pwd` — if cwd then = `/workspace`, config is loaded at startup.
4. If config isn't read, find the real config path (check `HERMES_HOME` resolution, `~/.hermes/config.yaml`, and any host-side `config.yaml`), and set `terminal.cwd` there.

## Open questions for the user
- Desired "now" semantics: should the *current* session's shell start in `/workspace` (requires resetting the session/container), or is "all new sessions" enough?
- If the config isn't read, do they have a host-side way to patch `C:\Users\steve\AppData\Local\hermes\config.yaml` (or whatever the real `HERMES_HOME` is) — otherwise the container can't be pointed from inside.

## Notes
- `/workspace` is the Obsidian-LLM-wiki vault root (also contains `/raw`, `/scripts`). Working there matches the project.
- Do NOT commit/push unless asked (this is a dev container, not a repo to change). No secrets involved.
