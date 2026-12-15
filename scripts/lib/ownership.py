"""Ownership exceptions for Debian-family LRS archives.

The build host cannot chown, so the tar writer restores these identities in the
archive. Keep this map in sync with docs/BUILD_STANDARD.md and the tests.
"""
from __future__ import annotations

# relpath -> (gid, gname, mode override or None)
DEBIAN_OWNERSHIP = {
    "etc/shadow": (42, "shadow", None),
    "etc/gshadow": (42, "shadow", None),
    "usr/bin/chage": (42, "shadow", None),
    "usr/bin/expiry": (42, "shadow", None),
    "usr/sbin/unix_chkpwd": (42, "shadow", None),
    "usr/bin/wall": (5, "tty", None),
    "usr/bin/write": (5, "tty", None),
    "var/spool/mail": (8, "mail", None),
    "var/log/lastlog": (43, "utmp", 0o664),
    "var/log/wtmp": (43, "utmp", 0o664),
    "var/log/btmp": (43, "utmp", 0o660),
}


def ownership_for(rel: str) -> tuple[int, int, str, str, int | None]:
    gid, gname, mode = DEBIAN_OWNERSHIP.get(rel, (0, "root", None))
    return 0, gid, "root", gname, mode
