#!/bin/sh

set -eu

SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)

if [ -f "$SCRIPT_DIR/ActionDoomLauncher.AppImage" ]; then
    exec "$SCRIPT_DIR/ActionDoomLauncher.AppImage" "$@"
fi

if ! command -v python3 >/dev/null 2>&1; then
    printf '%s\n' "Python 3 wurde nicht gefunden." >&2
    exit 1
fi

exec python3 "$SCRIPT_DIR/main.py" "$@"
