#!/bin/sh
set -eu

LIBRARY_ROOT=$(CDPATH= cd "$(dirname "$0")" && pwd -P)
cd "$LIBRARY_ROOT"

PYTHON_BIN=${LLM_WIKI_PYTHON:-}
if [ -z "$PYTHON_BIN" ]; then
    for candidate in python3.14 python3.13 python3.12 python3.11 python3.10 python3.9 python3 python; do
        if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
            PYTHON_BIN=$candidate
            break
        fi
    done
fi
if [ -z "$PYTHON_BIN" ] || ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
    printf '%s\n' "Decision Studio needs Python 3.8 or later. Software updates need CPython 3.9.2–3.14." >&2
    exit 1
fi

if ! "$PYTHON_BIN" .wanderloots-llm-wiki/bootstrap/layout.py check --root "$LIBRARY_ROOT"; then
    printf '%s\n' "Decision Studio stopped before launch. Inspect the layout result and preview its explicit repair." >&2
    exit 4
fi
printf '%s\n' "Launching Decision Studio for: $LIBRARY_ROOT"
printf '%s\n' "Keep this terminal open. The printed local URL means the listener is ready. Press Control-C to stop."
exec "$PYTHON_BIN" scripts/librarian_rail.py --root "$LIBRARY_ROOT" --trigger interactive "$@"
