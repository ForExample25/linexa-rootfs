"""Ownership exceptions for LRS archives.

The build host cannot chown, so the tar writer restores these identities in
the archive. Group ids are resolved from the rootfs's own /etc/group first
(Debian, Ubuntu, Alpine, Arch and Fedora do not all use the same gids), with
the historical Debian map as a fallback for fixtures that have no groups.
"""
from __future__ import annotations

from pathlib import Path

# relpath -> (fallback gid, group name, fallback gname, mode override or None)
GROUP_PATHS = {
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


def load_groups(root: Path) -> dict[str, tuple[int, str]]:
    groups: dict[str, tuple[int, str]] = {}
    path = root / "etc/group"
    if not path.is_file() or path.is_symlink():
        return groups
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return groups
    for line in lines:
        fields = line.split(":")
        if len(fields) < 3:
            continue
        name = fields[0]
        try:
            gid = int(fields[2])
        except ValueError:
            continue
        groups[name] = (gid, name)
    return groups


class OwnershipMap:
    def __init__(self, groups: dict[str, tuple[int, str]]) -> None:
        self.groups = groups

    def for_path(self, rel: str) -> tuple[int, int, str, str, int | None]:
        spec = GROUP_PATHS.get(rel)
        if spec is None:
            return 0, 0, "root", "root", None
        fallback_gid, group_name, mode = spec
        if group_name in self.groups:
            gid, gname = self.groups[group_name]
        else:
            gid, gname = fallback_gid, group_name
        return 0, gid, "root", gname, mode


def load_ownership(root: Path) -> OwnershipMap:
    return OwnershipMap(load_groups(root))


def ownership_for(rel: str) -> tuple[int, int, str, str, int | None]:
    """Backward-compatible Debian default used by tests and older callers."""
    return OwnershipMap({}).for_path(rel)
