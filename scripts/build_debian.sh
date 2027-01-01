#!/bin/sh
# Backward-compatible wrapper around the unified LRS builder.
# Usage: scripts/build_debian.sh [recipe.yaml]
set -eu
HERE=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
RECIPE=${1:-"$HERE/../recipes/debian/bookworm/recipe.yaml"}
exec python3 "$HERE/build_rootfs.py" "$RECIPE"
