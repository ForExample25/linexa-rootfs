#!/bin/sh
# Stage an LRS release directory locally. This script never uploads anything.
set -eu

ARTIFACT_ID=""
BUILD_DIR=""
ARTIFACT_INPUT=""
OUT_ROOT="dist"
FORCE=0

usage() {
    cat <<'EOF'
Usage: scripts/stage_release.sh --artifact-id ID --build-dir DIR [--artifact FILE] [--out DIR] [--force]

Copies the artifact and its evidence into <out>/<artifact-id>/, verifies the
SHA-256, checks the 2 GiB asset limit, and writes SHA256SUMS. It performs no
network operations and does not create a GitHub release.

Pass --artifact when the build directory also contains downloaded source
archives (for example debootstrap_<version>.tar.gz); otherwise the script
scans for exactly one archive.
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --artifact-id) ARTIFACT_ID=${2:?}; shift 2 ;;
        --build-dir) BUILD_DIR=${2:?}; shift 2 ;;
        --artifact) ARTIFACT_INPUT=${2:?}; shift 2 ;;
        --out) OUT_ROOT=${2:?}; shift 2 ;;
        --force) FORCE=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown argument: $1" >&2; usage; exit 2 ;;
    esac
done

[ -n "$ARTIFACT_ID" ] || { echo "--artifact-id is required" >&2; exit 2; }
[ -n "$BUILD_DIR" ] || { echo "--build-dir is required" >&2; exit 2; }
[ -d "$BUILD_DIR" ] || { echo "build dir not found: $BUILD_DIR" >&2; exit 2; }

OUT="$OUT_ROOT/$ARTIFACT_ID"
if [ -e "$OUT" ]; then
    if [ "$FORCE" -ne 1 ]; then
        echo "refusing to overwrite $OUT (use --force)" >&2
        exit 1
    fi
    rm -rf "$OUT"
fi

mkdir -p "$OUT/evidence"

ARTIFACT=""
if [ -n "$ARTIFACT_INPUT" ]; then
    [ -f "$ARTIFACT_INPUT" ] || { echo "artifact not found: $ARTIFACT_INPUT" >&2; exit 2; }
    ARTIFACT=$ARTIFACT_INPUT
else
    for candidate in "$BUILD_DIR"/*.tar.xz "$BUILD_DIR"/*.tar.zst "$BUILD_DIR"/*.tar.gz "$BUILD_DIR"/*.tar; do
        [ -f "$candidate" ] || continue
        case "$candidate" in
            *.sha256) continue ;;
        esac
        if [ -z "$ARTIFACT" ]; then
            ARTIFACT=$candidate
        else
            echo "multiple artifact archives found in $BUILD_DIR" >&2
            echo "pass --artifact FILE to choose the release artifact" >&2
            exit 1
        fi
    done
fi

[ -n "$ARTIFACT" ] || { echo "no artifact archive found in $BUILD_DIR" >&2; exit 1; }
SIZE=$(wc -c < "$ARTIFACT")
if [ "$SIZE" -ge 2147483648 ]; then
    echo "artifact is >= 2 GiB and cannot be a GitHub release asset" >&2
    exit 1
fi

cp "$ARTIFACT" "$OUT/"
if [ -f "$ARTIFACT.sha256" ]; then
    cp "$ARTIFACT.sha256" "$OUT/"
else
    ( cd "$(dirname "$ARTIFACT")" && sha256sum "$(basename "$ARTIFACT")" ) > "$OUT/$(basename "$ARTIFACT").sha256"
fi

for name in build-report.json manifest.json packages.json sbom.spdx.json licenses.tar.xz inventory-summary.json; do
    if [ -f "$BUILD_DIR/$name" ]; then
        cp "$BUILD_DIR/$name" "$OUT/"
    elif [ -f "$BUILD_DIR/evidence/$name" ]; then
        cp "$BUILD_DIR/evidence/$name" "$OUT/"
    fi
done

for name in build-report.json manifest.json packages.json sbom.spdx.json licenses.tar.xz; do
    [ -f "$OUT/$name" ] || { echo "missing required evidence: $name" >&2; exit 1; }
done

for name in archive-verify.json elf-check.log proot-smoke.log pkgdb-check.log dpkg-audit.log normalize-report.json archive-report.json reproducibility-cleanup.json manifest.json; do
    if [ -f "$BUILD_DIR/evidence/$name" ]; then
        cp "$BUILD_DIR/evidence/$name" "$OUT/evidence/"
    fi
done

EXPECTED=$(awk '{print $1}' "$OUT/$(basename "$ARTIFACT").sha256")
ACTUAL=$(sha256sum "$OUT/$(basename "$ARTIFACT")" | awk '{print $1}')
if [ "$EXPECTED" != "$ACTUAL" ]; then
    echo "sha256 mismatch: expected $EXPECTED, got $ACTUAL" >&2
    exit 1
fi

( cd "$OUT" && find . -type f ! -name SHA256SUMS -print | sort | while read -r f; do
    sha256sum "${f#./}"
done ) > "$OUT/SHA256SUMS"

echo "staged: $OUT"
echo "artifact: $(basename "$ARTIFACT") ($SIZE bytes)"
echo "sha256: $ACTUAL"
echo "This directory has not been uploaded anywhere."
