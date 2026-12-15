#!/bin/sh
# Verify every published archive against its committed SHA256SUMS record.
#
# Only *publication records* are checked: a directory `dist/<entry-id>/` that
# contains `artifact.json`. Local staging output (`dist/<artifact-id>/`, dated)
# is not a record and is ignored, so a stale POC build can never masquerade as
# the published artifact.
#
# Each expected archive is searched for in, in order:
#   1. dist/<entry-id>/<file>            (a record directory that also stages it)
#   2. dist/<artifact-id>/<file>         (stage_release.sh output)
#   3. build/<artifact-id>/<file>        (the canonical build tree)
#   4. $LINEXA_ROOTFS_ARCHIVE_DIR/<file> (explicit override)
#
# An archive that cannot be found is a failure by default: silence about a
# missing artifact is how a release path rots. Pass --allow-missing when the
# archives legitimately live only on a release (CI), where only present files
# are checked.
#
# Usage:
#   scripts/verify_checksums.sh [--allow-missing] [--root DIR]
set -eu

ALLOW_MISSING=0
ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)

while [ $# -gt 0 ]; do
    case "$1" in
        --allow-missing) ALLOW_MISSING=1; shift ;;
        --root) ROOT_DIR=$2; shift 2 ;;
        -h|--help)
            sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *) echo "unknown argument: $1" >&2; exit 2 ;;
    esac
done

cd "$ROOT_DIR"

[ -d dist ] || { echo "no dist/ directory under $ROOT_DIR" >&2; exit 1; }

status=0
checked=0
missing=0

for record in dist/*/artifact.json; do
    [ -f "$record" ] || continue
    entry_dir=$(dirname "$record")
    entry_id=$(basename "$entry_dir")
    sums="$entry_dir/SHA256SUMS"
    [ -f "$sums" ] || { echo "MISSING: $sums" >&2; status=1; continue; }

    artifact_id=$(sed -n 's/.*"artifact_id": *"\([^"]*\)".*/\1/p' "$record" | head -1)
    file_name=$(sed -n 's/.*"file_name": *"\([^"]*\)".*/\1/p' "$record" | head -1)
    if [ -z "$artifact_id" ] || [ -z "$file_name" ]; then
        echo "INVALID: $record does not declare artifact_id and artifact.file_name" >&2
        status=1
        continue
    fi

    while read -r expected name; do
        [ -n "${expected:-}" ] || continue
        case "$expected" in \#*) continue ;; esac
        [ -n "${name:-}" ] || continue

        if [ "$name" != "$file_name" ]; then
            echo "INVALID: $sums lists '$name', record publishes '$file_name'" >&2
            status=1
            continue
        fi

        checked=$((checked + 1))
        found=""
        for candidate in \
            "$entry_dir/$name" \
            "dist/$artifact_id/$name" \
            "build/$artifact_id/$name"
        do
            if [ -f "$candidate" ]; then
                found=$candidate
                break
            fi
        done
        if [ -z "$found" ] && [ -n "${LINEXA_ROOTFS_ARCHIVE_DIR:-}" ]; then
            if [ -f "$LINEXA_ROOTFS_ARCHIVE_DIR/$name" ]; then
                found="$LINEXA_ROOTFS_ARCHIVE_DIR/$name"
            fi
        fi

        if [ -z "$found" ]; then
            if [ "$ALLOW_MISSING" -eq 1 ]; then
                echo "skip: $name (archive not present; --allow-missing)"
            else
                echo "MISSING: $name ($artifact_id)" >&2
                missing=$((missing + 1))
                status=1
            fi
            continue
        fi

        actual=$(sha256sum "$found" | awk '{print $1}')
        if [ "$actual" = "$expected" ]; then
            echo "OK: $entry_id  $name  sha256 $(printf '%s' "$actual" | cut -c1-16)…"
        else
            echo "MISMATCH: $name" >&2
            echo "  expected $expected" >&2
            echo "  actual   $actual" >&2
            echo "  file     $found" >&2
            status=1
        fi
    done < "$sums"
done

echo "checked $checked archive digest(s), $missing missing"
exit $status
