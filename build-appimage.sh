#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
DEST="$SCRIPT_DIR/ActionDoomLauncher.AppImage"
if [ -e "$DEST" ]; then
    printf '%s\n' "Die Datei existiert bereits: $DEST" >&2
    exit 1
fi
if [ "$(uname -m)" != x86_64 ]; then
    printf '%s\n' "Für diesen Build wird Linux x86-64 benötigt." >&2
    exit 1
fi

BUILD_DIR=$(mktemp -d)
printf 'Build-Ausgabe: %s\n' "$BUILD_DIR"
docker build -t action-doom-launcher-builder:ubuntu22.04 - < "$SCRIPT_DIR/packaging/Dockerfile"
docker run --rm --user "$(id -u):$(id -g)" \
    --mount "type=bind,src=$SCRIPT_DIR,dst=/src,readonly" \
    --mount "type=bind,src=$BUILD_DIR,dst=/out" \
    action-doom-launcher-builder:ubuntu22.04

set -C
cat "$BUILD_DIR/ActionDoomLauncher.AppImage" > "$DEST"
set +C
chmod +x "$DEST"
rm "$BUILD_DIR/ActionDoomLauncher.AppImage"
rmdir "$BUILD_DIR"
printf 'AppImage erstellt: %s\n' "$DEST"
