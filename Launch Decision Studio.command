#!/bin/zsh

set -eu

KIT_ROOT="$(cd "$(dirname "$0")" && pwd -P)"
cd "$KIT_ROOT"

if ! command -v python3 >/dev/null 2>&1; then
  printf '%s\n' "Decision Studio needs Python 3, the same runtime used by the Librarian tools."
  printf '%s\n' "Install Python 3, then double-click this launcher again."
  printf '%s' "Press Return to close."
  read -r _answer
  exit 1
fi

# Prefer an already-installed modern Python so the optional verified-update
# runtime works without asking the member to install Python packages. The core
# Studio still falls back to the member's ordinary python3 when needed.
PYTHON_BIN=""
python_candidates=(
  "$HOME"/.local/bin/python3.{13,12,11,10,9}
  /opt/homebrew/bin/python3.{13,12,11,10,9}
  /usr/local/bin/python3.{13,12,11,10,9}
  /Library/Frameworks/Python.framework/Versions/{3.13,3.12,3.11,3.10,3.9}/bin/python3
  python3.13 python3.12 python3.11 python3.10 python3.9
  /opt/homebrew/bin/python3 /usr/local/bin/python3 python3
)
for candidate in "${python_candidates[@]}"; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9, 2) else 1)' >/dev/null 2>&1; then
    PYTHON_BIN="$candidate"
    break
  fi
done
if [[ -z "$PYTHON_BIN" ]]; then
  PYTHON_BIN=python3
fi

if ! "$PYTHON_BIN" .wanderloots-llm-wiki/bootstrap/layout.py check --root "$KIT_ROOT"; then
  printf '%s\n' "Decision Studio stopped before launch because a required vault folder moved."
  printf '%s\n' "Preview the safe repair with:"
  printf '%s\n' "python3 .wanderloots-llm-wiki/bootstrap/layout.py repair --root ."
  printf '%s' "Press Return to close."
  read -r _answer
  exit 1
fi

if [[ ! -f "$KIT_ROOT/rail/index.html" || ! -f "$KIT_ROOT/rail/rail.js" ]]; then
  printf '%s\n' "Decision Studio's rail/ folder is not in its expected vault-root location."
  printf '%s\n' "Preview the safe repair with:"
  printf '%s\n' "python3 .wanderloots-llm-wiki/bootstrap/layout.py repair --root . --component rail"
  printf '%s' "Press Return to close."
  read -r _answer
  exit 1
fi

printf '%s\n' "Launching Decision Studio for: $KIT_ROOT"
printf '%s\n' "Keep this window open while you use the Studio. Press Control-C to stop it."
exec "$PYTHON_BIN" scripts/librarian_rail.py --root "$KIT_ROOT" --trigger interactive
