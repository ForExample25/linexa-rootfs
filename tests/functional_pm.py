#!/usr/bin/env python3
"""Host-PRoot functional package-manager test for staged LRS rootfs trees.

This is local validation, not part of a published artifact and not Android device
acceptance. It requires network access to each distribution's configured mirror and
mutates only the disposable extracted staging tree (`build/<artifact-id>/staging`).

Usage:
    python3 tests/functional_pm.py                  # all cases found under build/
    python3 tests/functional_pm.py alpine fedora    # selected cases
    python3 tests/functional_pm.py --rootfs DIR alpine
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"

# case -> (glob under build/, shell script run as guest root under PRoot)
CASES: dict[str, tuple[str, str]] = {
    "alpine": (
        "alpine-*-arm64-*/staging",
        r"""
set -eu
echo "--- alpine network ---"
wget -q -O /dev/null https://dl-cdn.alpinelinux.org/alpine/v3.25/main/aarch64/APKINDEX.tar.gz && echo https-ok
echo "--- apk update ---"
apk update
echo "--- apk add tzdata ---"
apk add --no-cache --no-progress tzdata
test -s /usr/share/zoneinfo/UTC
apk info -e tzdata >/dev/null
echo "--- apk del tzdata ---"
apk del tzdata
if apk info -e tzdata >/dev/null 2>&1; then
    echo "tzdata still installed" >&2
    exit 1
fi
rm -rf /var/cache/apk/*
echo PM_FUNCTIONAL_OK
""",
    ),
    "archlinux": (
        "archlinux-rolling-*-arm64-*/staging",
        r"""
set -eu
echo "--- arch network ---"
getent hosts fl.us.mirror.archlinuxarm.org | head -3
echo "--- pacman sync and install less ---"
pacman -Sy --noconfirm --needed less
less --version | head -1
pacman -Q less
echo "--- pacman remove less ---"
pacman -R --noconfirm less
if pacman -Q less >/dev/null 2>&1; then
    echo "less still installed" >&2
    exit 1
fi
rm -rf /var/cache/pacman/pkg/* /var/lib/pacman/sync/*
echo PM_FUNCTIONAL_OK
""",
    ),
    "debian12": (
        "debian-12-bookworm-*-arm64-*/staging",
        r"""
set -eu
echo "--- debian12 network ---"
getent hosts deb.debian.org | head -3
echo "--- apt update ---"
apt-get -o APT::Sandbox::User=root update -qq
echo "--- apt install hello ---"
DEBIAN_FRONTEND=noninteractive apt-get -o APT::Sandbox::User=root install -y --no-install-recommends hello
hello
echo "--- apt remove hello ---"
DEBIAN_FRONTEND=noninteractive apt-get -o APT::Sandbox::User=root remove -y hello
DEBIAN_FRONTEND=noninteractive apt-get -o APT::Sandbox::User=root autoremove -y
if dpkg-query -W -f='${Status}' hello 2>/dev/null | grep -q 'install ok installed'; then
    echo "hello still installed" >&2
    exit 1
fi
apt-get -o APT::Sandbox::User=root clean
rm -rf /var/lib/apt/lists/*
echo PM_FUNCTIONAL_OK
""",
    ),
    "debian13": (
        "debian-13-trixie-*-arm64-*/staging",
        r"""
set -eu
echo "--- debian13 network ---"
getent hosts deb.debian.org | head -3
echo "--- apt update ---"
apt-get -o APT::Sandbox::User=root update -qq
echo "--- apt install hello ---"
DEBIAN_FRONTEND=noninteractive apt-get -o APT::Sandbox::User=root install -y --no-install-recommends hello
hello
echo "--- apt remove hello ---"
DEBIAN_FRONTEND=noninteractive apt-get -o APT::Sandbox::User=root remove -y hello
DEBIAN_FRONTEND=noninteractive apt-get -o APT::Sandbox::User=root autoremove -y
if dpkg-query -W -f='${Status}' hello 2>/dev/null | grep -q 'install ok installed'; then
    echo "hello still installed" >&2
    exit 1
fi
apt-get -o APT::Sandbox::User=root clean
rm -rf /var/lib/apt/lists/*
echo PM_FUNCTIONAL_OK
""",
    ),
    "ubuntu": (
        "ubuntu-24.04-*-arm64-*/staging",
        r"""
set -eu
echo "--- ubuntu network ---"
getent hosts ports.ubuntu.com | head -3
echo "--- apt update ---"
apt-get -o APT::Sandbox::User=root update -qq
echo "--- apt install hello ---"
DEBIAN_FRONTEND=noninteractive apt-get -o APT::Sandbox::User=root install -y --no-install-recommends hello
hello
echo "--- apt remove hello ---"
DEBIAN_FRONTEND=noninteractive apt-get -o APT::Sandbox::User=root remove -y hello
DEBIAN_FRONTEND=noninteractive apt-get -o APT::Sandbox::User=root autoremove -y
if dpkg-query -W -f='${Status}' hello 2>/dev/null | grep -q 'install ok installed'; then
    echo "hello still installed" >&2
    exit 1
fi
apt-get -o APT::Sandbox::User=root clean
rm -rf /var/lib/apt/lists/*
echo PM_FUNCTIONAL_OK
""",
    ),
    "fedora": (
        "fedora-45-*-arm64-*/staging",
        r"""
set -eu
echo "--- fedora network ---"
getent hosts mirrors.fedoraproject.org | head -3
echo "--- dnf install less ---"
dnf -y --setopt=install_weak_deps=False install less
less --version | head -1
rpm -q less
echo "--- dnf remove less ---"
dnf -y remove less
if rpm -q less >/dev/null 2>&1; then
    echo "less still installed" >&2
    exit 1
fi
dnf clean all
rm -rf /var/cache/dnf/* /var/cache/libdnf5/*
echo PM_FUNCTIONAL_OK
""",
    ),
}


def find_staging(pattern: str) -> Path | None:
    matches = sorted(BUILD.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    return matches[0] if matches else None


def proot_args(rootfs: Path, script: str) -> list[str]:
    args = [
        "proot", "--link2symlink", "-0", "--kill-on-exit", "--sysvipc",
        "--kernel-release=6.1.0-linexa",
        "-r", str(rootfs), "-w", "/", "-b", "/dev",
    ]
    if (rootfs / "dev/shm").is_dir():
        args += ["-b", f"{rootfs}/dev/shm:/dev/shm"]
    args += ["-b", "/dev/urandom:/dev/random", "-b", "/proc", "-b", "/sys"]
    if (rootfs / "run").is_dir():
        args += ["-b", f"{rootfs}/run:/run"]
    args += [
        "/usr/bin/env", "-i",
        "PATH=/usr/sbin:/usr/bin:/sbin:/bin",
        "HOME=/root", "TERM=xterm", "LC_ALL=C",
        "/bin/sh", "-c", script,
    ]
    return args


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("cases", nargs="*", choices=sorted(CASES), metavar="CASE")
    parser.add_argument("--rootfs", type=Path, default=None)
    parser.add_argument("--log-dir", type=Path, default=BUILD)
    args = parser.parse_args()
    names = args.cases or sorted(CASES)
    if args.rootfs is not None and len(names) != 1:
        parser.error("--rootfs requires exactly one case")

    failures = 0
    for name in names:
        rootfs = args.rootfs or find_staging(CASES[name][0])
        log = args.log_dir / f"functional-pm-{name}.log"
        print(f"== {name} ==", flush=True)
        if rootfs is None or not rootfs.is_dir():
            print(f"missing rootfs for {name} (expected build/{CASES[name][0]})", flush=True)
            failures += 1
            continue
        env = dict(os.environ)
        env.pop("LD_PRELOAD", None)
        try:
            result = subprocess.run(
                proot_args(rootfs, CASES[name][1]),
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=1200,
            )
        except subprocess.TimeoutExpired as exc:
            log.write_text(str(exc.stdout or "") + "\nTIMEOUT\n", encoding="utf-8")
            print(f"{name}: TIMEOUT", flush=True)
            failures += 1
            continue
        log.write_text(result.stdout, encoding="utf-8")
        ok = result.returncode == 0 and "PM_FUNCTIONAL_OK" in result.stdout
        print(f"{name}: {'PASS' if ok else 'FAIL'} (rc={result.returncode}, log={log})", flush=True)
        if not ok:
            print("\n".join(result.stdout.splitlines()[-25:]), flush=True)
            failures += 1
    print(f"functional package-manager test failures: {failures}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
