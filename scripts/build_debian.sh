#!/bin/sh
# Build a Debian ARM64 LRS artifact from a pinned recipe.
#
# Usage: scripts/build_debian.sh [recipe.yaml]
#
# This script never publishes anything. Output goes to build/ and dist/.
set -eu

HERE=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
RECIPE=${1:-"$ROOT/recipes/debian/bookworm/recipe.yaml"}
[ -f "$RECIPE" ] || { echo "recipe not found: $RECIPE" >&2; exit 2; }

BUILD_ID=${LRS_BUILD_ID:-"$(date -u +%Y%m%dT%H%M%SZ)-1"}
BUILD_ID=$(printf '%s' "$BUILD_ID" | tr ': ' '--')
BUILT_AT=$(date -u +%Y-%m-%dT%H:%M:%SZ)
SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-1767225600}

ENV_FILE="$ROOT/build/.recipe.env.$$"
mkdir -p "$ROOT/build"
trap 'rm -f "$ENV_FILE"' EXIT INT TERM
python3 "$ROOT/scripts/recipe_info.py" "$RECIPE" > "$ENV_FILE"
set -a
# shellcheck disable=SC1090
. "$ENV_FILE"
set +a

ARTIFACT_ID="${OUTPUT_NAME}-${BUILD_ID}"
WORK="$ROOT/build/$ARTIFACT_ID"
ROOTFS="$WORK/rootfs"
EVIDENCE="$WORK/evidence"
STAGING="$WORK/staging"
KEYRING_DIR="$WORK/keyring"
UPSTREAM_DIR="$WORK/upstream"

case "$WORK" in
    "$ROOT/build/"*) ;;
    *) echo "unsafe work path: $WORK" >&2; exit 1 ;;
esac

if [ -e "$WORK" ]; then
    echo "refusing to overwrite existing build directory: $WORK" >&2
    echo "set a new LRS_BUILD_ID or remove it deliberately" >&2
    exit 1
fi

echo "== LRS Debian build =="
echo "artifact: $ARTIFACT_ID"
echo "recipe:   $RECIPE_REL"
echo "suite:    $SUITE ($DISTRO_VERSION $CODENAME)"
echo "work:     $WORK"

# ---------------------------------------------------------------- preflight --
[ "$(uname -m)" = "aarch64" ] || { echo "host must be aarch64" >&2; exit 1; }
[ "$LRS_ARCH" = "arm64" ] || { echo "recipe architecture must be arm64" >&2; exit 1; }
for tool in debootstrap proot tar xz curl sha256sum python3 ar; do
    command -v "$tool" >/dev/null || { echo "missing tool: $tool" >&2; exit 1; }
done
if [ "$ARCHIVE_FORMAT" = "tar.zst" ]; then
    command -v zstd >/dev/null || { echo "missing tool: zstd" >&2; exit 1; }
fi

mkdir -p "$WORK" "$EVIDENCE" "$KEYRING_DIR" "$UPSTREAM_DIR"

# ------------------------------------------------------------------ keyring --
if [ -z "$KEYRING_VERSION" ]; then
    KEYRING_VERSION=$(curl -fsSL "$MIRROR/pool/main/d/$KEYRING_PACKAGE/" \
        | grep -oE "${KEYRING_PACKAGE}_[^\"]*_all\\.deb" | sort -u | tail -1 \
        | sed -E 's/^.*_([^_]+)_all\.deb$/\1/')
fi
[ -n "$KEYRING_VERSION" ] || { echo "could not determine keyring version" >&2; exit 1; }
KEYRING_DEB="${KEYRING_PACKAGE}_${KEYRING_VERSION}_all.deb"
KEYRING_URL="$MIRROR/pool/main/d/$KEYRING_PACKAGE/$KEYRING_DEB"
echo "== keyring: $KEYRING_DEB =="
curl -fL --retry 5 --retry-all-errors --retry-delay 2 -o "$KEYRING_DIR/$KEYRING_DEB" "$KEYRING_URL"
( cd "$KEYRING_DIR" && ar x "$KEYRING_DEB" && tar -xf data.tar.xz ./usr/share/keyrings )
KEYRING="$KEYRING_DIR/usr/share/keyrings/debian-archive-keyring.gpg"
[ -f "$KEYRING" ] || { echo "keyring not extracted: $KEYRING" >&2; exit 1; }

# --------------------------------------------------------------- debootstrap --
DEBOOTSTRAP_TARBALL="debootstrap_${BUILDER_VERSION}.tar.gz"
DEBOOTSTRAP_URL="$MIRROR/pool/main/d/debootstrap/$DEBOOTSTRAP_TARBALL"
echo "== upstream debootstrap: $DEBOOTSTRAP_TARBALL =="
curl -fL --retry 5 --retry-all-errors --retry-delay 2 -o "$WORK/$DEBOOTSTRAP_TARBALL" "$DEBOOTSTRAP_URL"
tar -xzf "$WORK/$DEBOOTSTRAP_TARBALL" -C "$UPSTREAM_DIR"
[ -f "$UPSTREAM_DIR/debootstrap/debootstrap" ] || { echo "upstream debootstrap missing" >&2; exit 1; }

# ---------------------------------------------------------------- stage one --
echo "== stage 1: debootstrap --foreign =="
debootstrap \
    --arch=arm64 \
    --foreign \
    --variant="$VARIANT" \
    --merged-usr \
    --keyring="$KEYRING" \
    --include="$PACKAGES" \
    "$SUITE" "$ROOTFS" "$MIRROR"

# ---------------------------------------------------------------- stage two --
echo "== stage 2: second stage under PRoot =="
cp "$UPSTREAM_DIR/debootstrap/debootstrap" "$ROOTFS/debootstrap/debootstrap"
cp "$UPSTREAM_DIR/debootstrap/functions" "$ROOTFS/debootstrap/functions"
rm -rf "$ROOTFS/debootstrap/scripts"
cp -r "$UPSTREAM_DIR/debootstrap/scripts" "$ROOTFS/debootstrap/scripts"
chmod 755 "$ROOTFS/debootstrap/debootstrap"
: > "$ROOTFS/var/lib/dpkg/status"
rm -f "$ROOTFS/var/lib/dpkg/updates/"* "$ROOTFS/var/lib/dpkg/status-new"

env -u LD_PRELOAD proot --link2symlink -0 -r "$ROOTFS" -w / \
    -b /dev -b /proc -b /sys \
    /usr/bin/env -i \
    PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root TERM=xterm \
    DEBIAN_FRONTEND=noninteractive \
    /bin/sh /debootstrap/debootstrap --second-stage

# ---------------------------------------------------------------- configure --
echo "== configure: neutral portable defaults =="
printf '%s\n' "$DISTRO_ID" > "$ROOTFS/etc/hostname"
printf '127.0.0.1\tlocalhost\n::1\t\tlocalhost ip6-localhost ip6-loopback\n' \
    > "$ROOTFS/etc/hosts"
printf 'nameserver 1.1.1.1\nnameserver 8.8.8.8\n' > "$ROOTFS/etc/resolv.conf"
{
    printf 'deb %s %s main\n' "$MIRROR" "$SUITE"
    printf 'deb https://security.debian.org/debian-security %s-security main\n' "$SUITE"
} > "$ROOTFS/etc/apt/sources.list"
: > "$ROOTFS/etc/machine-id"
ln -sf /proc/self/mounts "$ROOTFS/etc/mtab"
chmod 644 "$ROOTFS/etc/hostname" "$ROOTFS/etc/hosts" \
    "$ROOTFS/etc/resolv.conf" "$ROOTFS/etc/apt/sources.list" "$ROOTFS/etc/machine-id"

# -------------------------------------------------------------------- clean --
rm -rf "$ROOTFS/debootstrap" "$ROOTFS/var/lib/apt/lists" \
    "$ROOTFS/var/cache/apt" "$ROOTFS/var/log/apt"
rm -rf "$ROOTFS/var/log/"*
mkdir -p "$ROOTFS/var/lib/apt/lists/partial" \
    "$ROOTFS/var/cache/apt/archives/partial" "$ROOTFS/var/log/apt"
touch "$ROOTFS/var/log/lastlog" "$ROOTFS/var/log/wtmp" "$ROOTFS/var/log/btmp"

# ---------------------------------------------------------------- normalize --
echo "== normalize =="
set -- "$ROOTFS" --metadata "$METADATA_PATH" --remove-host-tree data \
    --report "$EVIDENCE/normalize-report.json"
for path in $EXTRA_REMOVE; do
    set -- "$@" --extra-remove "$path"
done
python3 "$ROOT/scripts/normalize_rootfs.py" "$@"

# -------------------------------------------------------------- tree checks --
guest() {
    # Clear Termux's LD_PRELOAD exec shim: it is meaningless inside the guest
    # and makes the guest dynamic loader fail with ENOENT.
    env -u LD_PRELOAD proot --link2symlink -0 -r "$ROOTFS" -w / \
        -b /dev -b /proc -b /sys \
        /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root \
        DEBIAN_FRONTEND=noninteractive /bin/sh -c "$1"
}

echo "== tree checks: dpkg/apt =="
guest 'dpkg --audit' > "$EVIDENCE/dpkg-audit.log" 2>&1 || {
    echo "dpkg --audit failed" >&2
    cat "$EVIDENCE/dpkg-audit.log" >&2
    exit 1
}
if [ -s "$EVIDENCE/dpkg-audit.log" ]; then
    echo "dpkg --audit reported problems:" >&2
    cat "$EVIDENCE/dpkg-audit.log" >&2
    exit 1
fi
guest 'test "$(dpkg --print-architecture)" = "arm64"'
guest 'dpkg-query -W -f="\${db:Status-Abbrev}\t\${Package}\t\${Version}\n"' > "$EVIDENCE/packages.tsv"
guest 'apt-get check' > "$EVIDENCE/apt-check.log" 2>&1 || {
    echo "apt-get check failed" >&2
    cat "$EVIDENCE/apt-check.log" >&2
    exit 1
}

echo "== tree checks: ELF =="
python3 - "$ROOTFS" "$EVIDENCE/elf-check.log" <<'PY'
import os, stat, sys
from pathlib import Path
root = Path(sys.argv[1])
out = Path(sys.argv[2])
EM_AARCH64 = 183
total = aarch64 = other = 0
bad = []
for dirpath, dirnames, filenames in os.walk(root):
    for name in filenames:
        p = Path(dirpath) / name
        try:
            st = p.lstat()
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode) or st.st_size < 20:
            continue
        with p.open("rb") as f:
            head = f.read(20)
        if head[:4] != b"\x7fELF":
            continue
        total += 1
        machine = int.from_bytes(head[18:20], "little") if head[5] == 1 else -1
        if machine == EM_AARCH64:
            aarch64 += 1
        else:
            other += 1
            bad.append(f"{p.relative_to(root)} machine={machine}")
lines = [f"ELF total={total} aarch64={aarch64} other={other}"]
lines += bad[:50]
if other:
    out.write_text("\n".join(lines) + "\n")
    sys.exit(1)
out.write_text("\n".join(lines + ["ELF_CHECK_OK"]) + "\n")
PY

# --------------------------------------------------- final reproducibility --
# Guest checks above (dpkg --audit, apt-get check) can recreate APT caches.
# Remove them and normalize shadow dates as the very last tree mutation, so the
# archive contains no build-time state that a rebuild would change.
echo "== final reproducibility cleanup =="
python3 "$ROOT/scripts/normalize_rootfs.py" "$ROOTFS" \
    --reproducible-cleanup-only --report "$EVIDENCE/reproducibility-cleanup.json"

# ------------------------------------------------------------------ archive --
echo "== archive =="
case "$ARCHIVE_FORMAT" in
    tar.xz) EXT="tar.xz" ;;
    tar.zst) EXT="tar.zst" ;;
    tar.gz) EXT="tar.gz" ;;
    tar) EXT="tar" ;;
    *) echo "unsupported archive format: $ARCHIVE_FORMAT" >&2; exit 1 ;;
esac
ARTIFACT="$WORK/${OUTPUT_NAME}.${EXT}"
python3 "$ROOT/scripts/archive_rootfs.py" "$ROOTFS" "$ARTIFACT" \
    --format "$ARCHIVE_FORMAT" --report "$EVIDENCE/archive-report.json"
ARTIFACT_SHA=$(sha256sum "$ARTIFACT" | awk '{print $1}')
printf '%s  %s\n' "$ARTIFACT_SHA" "$(basename "$ARTIFACT")" > "$ARTIFACT.sha256"

# -------------------------------------------------------------------- SBOM --
echo "== inventory, SBOM, licenses =="
python3 "$ROOT/scripts/generate_sbom.py" "$ROOTFS" \
    --out "$EVIDENCE" \
    --artifact-id "$ARTIFACT_ID" \
    --artifact-sha256 "$ARTIFACT_SHA" \
    --built-at "$BUILT_AT" \
    --epoch "$SOURCE_DATE_EPOCH"

# ---------------------------------------------------------------- verify ----
echo "== archive verification =="
python3 "$ROOT/scripts/verify_archive.py" "$ARTIFACT" \
    --sha256 "$ARTIFACT_SHA" \
    --expect-distro "$DISTRO_ID" \
    --expect-version "$DISTRO_VERSION" \
    --require-runtime-dirs \
    --json "$EVIDENCE/archive-verify.json"

# ------------------------------------------------------------- PRoot smoke --
echo "== host PRoot smoke test (extracted archive) =="
mkdir -p "$STAGING"
env -u LD_PRELOAD proot --link2symlink tar -xf "$ARTIFACT" -C "$STAGING" \
    --delay-directory-restore --preserve-permissions
"$ROOT/tests/proot_smoke.sh" "$STAGING" "$EVIDENCE/proot-smoke.log" \
    "$DISTRO_ID" "$DISTRO_VERSION"

# -------------------------------------------------------------- build report --
echo "== build report =="
python3 "$ROOT/scripts/make_build_report.py" \
    --work "$WORK" \
    --artifact "$ARTIFACT" \
    --artifact-id "$ARTIFACT_ID" \
    --build-id "$BUILD_ID" \
    --built-at "$BUILT_AT" \
    --recipe "$RECIPE_REL" \
    --recipe-sha256 "$(sha256sum "$RECIPE" | awk '{print $1}')" \
    --epoch "$SOURCE_DATE_EPOCH" \
    --distro-id "$DISTRO_ID" \
    --distro-version "$DISTRO_VERSION" \
    --codename "$CODENAME" \
    --compatibility "linexa-compatible" \
    --source "$KEYRING_URL=$KEYRING_DIR/$KEYRING_DEB" \
    --source "$DEBOOTSTRAP_URL=$WORK/$DEBOOTSTRAP_TARBALL" \
    --source "$MIRROR"

# ------------------------------------------------------------------ stage ----
echo "== stage release (local only) =="
"$ROOT/scripts/stage_release.sh" \
    --artifact-id "$ARTIFACT_ID" \
    --build-dir "$WORK" \
    --artifact "$ARTIFACT" \
    --out "$ROOT/dist"

if [ "${KEEP_TREE:-0}" != "1" ]; then
    rm -rf "$ROOTFS" "$STAGING"
fi

echo "done:"
echo "  evidence: $EVIDENCE"
echo "  staging:  $ROOT/dist/$ARTIFACT_ID"
echo "  artifact: $ARTIFACT"
