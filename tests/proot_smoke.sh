#!/bin/sh
# Host PRoot smoke test for an extracted LRS rootfs.
#
# Usage: tests/proot_smoke.sh <rootfs-dir> <log-file> [distro-id] [distro-version]
#
# This is the "linexa-compatible" host test. It is NOT Android device acceptance.
set -eu

ROOTFS=${1:?rootfs directory required}
LOG=${2:?log file required}
DISTRO_ID=${3:-debian}
DISTRO_VERSION=${4:-}

[ -d "$ROOTFS" ] || { echo "not a directory: $ROOTFS" >&2; exit 2; }
mkdir -p "$(dirname "$LOG")"
: > "$LOG"

PROOT=${PROOT:-proot}
command -v "$PROOT" >/dev/null || { echo "proot not found" >&2; exit 2; }

run_guest() {
    script=$1
    # Match Linexa's launch shape: rootfs first, then the runtime binds in the
    # same order. The guest-owned /dev/shm and /run binds must come after the
    # whole-/dev bind, because the longer guest path wins.
    set -- --link2symlink -0 --kill-on-exit --sysvipc \
        "--kernel-release=6.1.0-linexa" \
        -r "$ROOTFS" -w / -b /dev
    if [ -d "$ROOTFS/dev/shm" ]; then
        set -- "$@" -b "$ROOTFS/dev/shm:/dev/shm"
    fi
    set -- "$@" -b /dev/urandom:/dev/random -b /proc -b /sys
    if [ -d "$ROOTFS/run" ]; then
        set -- "$@" -b "$ROOTFS/run:/run"
    fi
    # Termux preloads libtermux-exec into every process; it must not leak into
    # the guest dynamic loader, or every guest exec fails with ENOENT.
    env -u LD_PRELOAD "$PROOT" "$@" \
        /usr/bin/env -i \
        PATH=/usr/sbin:/usr/bin:/sbin:/bin \
        HOME=/root TERM=xterm LC_ALL=C \
        /bin/sh -c "$script" >>"$LOG" 2>&1
}

echo "== LRS PRoot smoke test ==" >>"$LOG"
echo "rootfs: $ROOTFS" >>"$LOG"
echo "distro: $DISTRO_ID $DISTRO_VERSION" >>"$LOG"
echo "date: $(date -u +%Y-%m-%dT%H:%M:%SZ)" >>"$LOG"

run_guest '
set -eu
echo "--- os-release ---"
cat /etc/os-release
echo "--- shell ---"
test -x /bin/sh
/bin/sh -c "echo shell-ok"
echo "--- account files ---"
test -f /etc/passwd
test -f /etc/shadow
test -f /etc/group
test -f /etc/gshadow
getent passwd root
echo "--- runtime ownership checks ---"
test ! -e /home/linexa
test -d /tmp
test "$(stat -c %a /tmp)" = "1777"
test -d /proc
test -d /sys
test -d /dev
test -d /run
test -d /dev/shm
echo "--- l2s scan ---"
if find / -xdev \( -path /proc -o -path /sys -o -path /dev \) -prune -o -name ".l2s.*" -print | grep -q .; then
    echo "L2S artifacts remain" >&2
    exit 1
fi
echo "l2s-clean"
'

# Package-database checks, only when the guest actually ships dpkg.
run_guest '
set -eu
if command -v dpkg >/dev/null 2>&1; then
    echo "--- dpkg ---"
    dpkg --print-architecture
    test "$(dpkg --print-architecture)" = "arm64"
    audit="$(dpkg --audit || true)"
    if [ -n "$audit" ]; then
        echo "dpkg --audit reported problems:" >&2
        printf "%s\n" "$audit" >&2
        exit 1
    fi
    echo "dpkg-audit-clean"
    if command -v apt-get >/dev/null 2>&1; then
        apt-get check >/dev/null 2>&1 || {
            echo "apt-get check failed" >&2
            exit 1
        }
        echo "apt-check-clean"
    fi
else
    echo "dpkg-not-present"
fi
'

run_guest '
set -eu
echo "--- health check ---"
if [ -x /bin/bash ] && [ -x /usr/bin/apt-get ]; then
    echo "health-ok"
else
    echo "health check failed" >&2
    exit 1
fi
echo "PROOT_SMOKE_OK"
'

if ! grep -q "PROOT_SMOKE_OK" "$LOG"; then
    echo "PRoot smoke test did not reach PROOT_SMOKE_OK" >&2
    tail -40 "$LOG" >&2 || true
    exit 1
fi

echo "PRoot smoke test passed: $LOG"
