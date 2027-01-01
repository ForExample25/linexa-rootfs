#!/bin/sh
# Publish the catalog's archives as one GitHub Release.
#
# This is the only script that uploads anything. It:
#   1. validates the catalog and every record (offline);
#   2. locates each archive and re-checks its size and SHA-256;
#   3. assembles a release directory with the archives, per-artifact evidence
#      assets (name-prefixed so two Debian releases can coexist in one release),
#      and a release-level SHA256SUMS;
#   4. creates the release with `gh release create` (draft by default).
#
# Archives are never committed to git. Nothing is uploaded with --dry-run.
#
# Asset naming, for artifact id debian-13-trixie-arm64-20261211-debian13-repro-10
# and archive debian-13-trixie-arm64.tar.xz:
#   debian-13-trixie-arm64.tar.xz
#   debian-13-trixie-arm64.archive-verify.json
#   debian-13-trixie-arm64.build-report.json
#   debian-13-trixie-arm64.manifest.json
#   debian-13-trixie-arm64.packages.json
#   debian-13-trixie-arm64.sbom.spdx.json
#   debian-13-trixie-arm64.licenses.tar.xz
#   SHA256SUMS
#
# Usage:
#   scripts/publish_release.sh --tag lrs-2027.01.01 --repo OWNER/linexa-rootfs [--dry-run]
#   scripts/publish_release.sh --tag ... --repo ... --publish   # publish, not draft
set -eu

TAG=""
REPO=""
DRY_RUN=0
PUBLISH=0
ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
OUT_ROOT="$ROOT_DIR/build/release"

usage() {
    sed -n '2,30p' "$0" | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
    case "$1" in
        --tag) TAG=${2:?}; shift 2 ;;
        --repo) REPO=${2:?}; shift 2 ;;
        --dry-run) DRY_RUN=1; shift ;;
        --publish) PUBLISH=1; shift ;;
        --out) OUT_ROOT=${2:?}; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown argument: $1" >&2; usage; exit 2 ;;
    esac
done

[ -n "$TAG" ] || { echo "--tag is required" >&2; exit 2; }
[ -n "$REPO" ] || { echo "--repo is required" >&2; exit 2; }

cd "$ROOT_DIR"

python3 scripts/validate_catalog.py
python3 scripts/generate_catalog.py --check

OUT="$OUT_ROOT/$TAG"
rm -rf "$OUT"
mkdir -p "$OUT"

python3 - "$OUT" <<'PY'
"""Copy archives and evidence for every catalog entry into one release directory."""
import json
import shutil
import sys
from pathlib import Path

out = Path(sys.argv[1])
root = Path.cwd()
catalog = json.loads((root / "catalog" / "catalog.json").read_text(encoding="utf-8"))

EVIDENCE = {
    "archive-verify.json": ("evidence/archive-verify.json",),
    "build-report.json": ("build-report.json",),
    "manifest.json": ("manifest.json", "evidence/manifest.json"),
    "packages.json": ("packages.json", "evidence/packages.json"),
    "sbom.spdx.json": ("sbom.spdx.json", "evidence/sbom.spdx.json"),
    "licenses.tar.xz": ("licenses.tar.xz", "evidence/licenses.tar.xz"),
}

failures = []
for record in catalog["artifacts"]:
    artifact_id = record["artifact_id"]
    file_name = record["artifact"]["file_name"]
    stem = file_name
    for suffix in (".tar.xz", ".tar.zst", ".tar.gz", ".tar"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break

    archive = None
    for candidate in (
        root / "dist" / record["entry_id"] / file_name,
        root / "dist" / artifact_id / file_name,
        root / "build" / artifact_id / file_name,
    ):
        if candidate.is_file():
            archive = candidate
            break
    if archive is None:
        failures.append(f"{artifact_id}: archive {file_name} not found")
        continue
    shutil.copy2(archive, out / file_name)

    for asset, relatives in EVIDENCE.items():
        source = None
        for base in (root / "dist" / artifact_id, root / "build" / artifact_id):
            for relative in relatives:
                candidate = base / relative
                if candidate.is_file():
                    source = candidate
                    break
            if source:
                break
        if source is None:
            failures.append(f"{artifact_id}: evidence {asset} not found")
            continue
        shutil.copy2(source, out / f"{stem}.{asset}")

if failures:
    for failure in failures:
        print(f"error: {failure}", file=sys.stderr)
    raise SystemExit(1)
PY

( cd "$OUT" && find . -type f ! -name SHA256SUMS -print | sort | sed 's|^\./||' | while read -r f; do
    sha256sum "$f"
done ) > "$OUT/SHA256SUMS"

# Re-verify every published archive against the catalog digest before upload.
python3 - "$OUT" <<'PY'
import json
import sys
from pathlib import Path

out = Path(sys.argv[1])
root = Path.cwd()
sys.path.insert(0, str(root / "scripts" / "lib"))
from lrs import sha256_file  # noqa: E402

catalog = json.loads((root / "catalog" / "catalog.json").read_text(encoding="utf-8"))
problems = []
for record in catalog["artifacts"]:
    artifact = record["artifact"]
    path = out / artifact["file_name"]
    size = path.stat().st_size
    digest = sha256_file(path)
    if size != artifact["size_bytes"]:
        problems.append(f"{path.name}: size {size} != catalog {artifact['size_bytes']}")
    if digest != artifact["sha256"]:
        problems.append(f"{path.name}: sha256 {digest} != catalog {artifact['sha256']}")
if problems:
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    raise SystemExit(1)
print(f"release staging verified: {out}")
PY

echo
echo "Release staging directory: $OUT"
ls -1 "$OUT"
echo

if [ "$DRY_RUN" -eq 1 ]; then
    echo "DRY RUN: nothing uploaded."
    exit 0
fi

command -v gh >/dev/null 2>&1 || { echo "gh CLI is required to publish" >&2; exit 1; }

NOTES_FILE="$ROOT_DIR/docs/releases/$TAG.md"
if [ ! -f "$NOTES_FILE" ]; then
    echo "missing release notes: $NOTES_FILE" >&2
    echo "create it before publishing so the release describes itself" >&2
    exit 1
fi

if gh release view "$TAG" --repo "$REPO" >/dev/null 2>&1; then
    echo "release $TAG already exists in $REPO; refusing to replace it" >&2
    echo "delete or retag deliberately, then re-run" >&2
    exit 1
fi

set -- release create "$TAG" --repo "$REPO" --title "Linexa RootFS $TAG" --notes-file "$NOTES_FILE"
if [ "$PUBLISH" -eq 0 ]; then
    set -- "$@" --draft
fi
for asset in "$OUT"/*; do
    set -- "$@" "$asset"
done

echo "running: gh $*"
gh "$@"

echo
if [ "$PUBLISH" -eq 0 ]; then
    echo "Release created as a DRAFT. Review it, then publish with:"
    echo "  gh release edit $TAG --repo $REPO --draft=false"
else
    echo "Release published: https://github.com/$REPO/releases/tag/$TAG"
fi
echo "The catalog already points at https://github.com/$REPO/releases/download/$TAG/…"
