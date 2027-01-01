#!/usr/bin/env python3
"""Normalize a staged RootFS tree for LRS packaging.

This removes PRoot --link2symlink artifacts, build-host path leakage, hardlinks,
special files, and runtime-owned state, then installs the curated metadata file.

The normalizer is intentionally conservative: anything it cannot prove safe is a hard
failure, not a silent deletion. The archive verifier re-checks the result.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from lrs import (  # noqa: E402
    die,
    dump_json,
    human_size,
    is_dir,
    is_elf,
    is_symlink,
    log,
    regular_file,
    remove_path,
    sha256_file,
    sorted_walk,
)


def lexists(path: Path) -> bool:
    return os.path.lexists(path)


def within_root(root: Path, path: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def target_exists(root: Path, path: Path) -> bool:
    try:
        return lexists(path)
    except OSError:
        return False


def map_absolute_target(root: Path, target: str) -> Path | None:
    """Map an absolute symlink target to a path inside the (moved) root.

    Build-host paths captured by PRoot --link2symlink point at the original build
    directory. After moving the tree, the longest suffix that exists inside the
    current root is the intended path. Guest-absolute targets such as
    /proc/self/mounts have no existing suffix and are left alone.
    """
    if not target.startswith("/"):
        return None
    parts = [part for part in target.split("/") if part]
    for start in range(len(parts)):
        candidate = root.joinpath(*parts[start:])
        if target_exists(root, candidate):
            return candidate
    return None


def chain_target(root: Path, link: Path) -> Path | None:
    target = os.readlink(link)
    if target.startswith("/"):
        return map_absolute_target(root, target)
    return (link.parent / target).resolve(strict=False)


def resolve_chain(root: Path, link: Path, max_depth: int = 64) -> Path | None:
    current = link
    seen: set[str] = set()
    for _ in range(max_depth):
        key = str(current)
        if key in seen:
            return None
        seen.add(key)
        if not is_symlink(current):
            return current if lexists(current) else None
        nxt = chain_target(root, current)
        if nxt is None:
            return None
        current = nxt
    return None


def remove_empty_host_tree(root: Path, rel: str, removed: list[str], warnings: list[str]) -> None:
    top = root / rel
    if not lexists(top):
        return
    if not is_dir(top):
        warnings.append(f"host tree candidate {rel} is not a directory; not removed")
        return
    files = []
    for dirpath, dirnames, filenames in os.walk(top):
        for name in filenames + dirnames:
            p = Path(dirpath) / name
            if is_symlink(p) or not is_dir(p):
                files.append(str(p.relative_to(root)))
    if files:
        warnings.append(
            f"host tree candidate {rel} contains non-directory entries; not removed: "
            + ", ".join(files[:8])
        )
        return
    shutil.rmtree(top)
    removed.append(rel)
    log(f"removed empty host tree: {rel}")


def l2s_cleanup(root: Path, report: dict) -> None:
    symlinks = []
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            if is_symlink(p):
                symlinks.append(p)
    # Temporary entries created by PRoot --link2symlink carry `.l2s.` in their
    # own name. Clean-named symlinks that merely point at such a chain are
    # public aliases and must survive; promote the payload to one of them.
    temp_links = [p for p in symlinks if ".l2s." in p.name]
    if not temp_links:
        report["l2s_removed"] = 0
        return

    groups: dict[Path, set[Path]] = {}
    unresolved: list[str] = []
    for p in temp_links:
        final = resolve_chain(root, p)
        if final is None or not lexists(final):
            unresolved.append(str(p.relative_to(root)))
            continue
        groups.setdefault(final, set()).add(p)

    removed_links: set[Path] = set()
    for final, links in groups.items():
        # Any clean-named symlink resolving to the same final payload is a
        # public alias, whether or not it is part of this `.l2s.` group.
        public: list[Path] = []
        for p in symlinks:
            if ".l2s." in p.name:
                continue
            if resolve_chain(root, p) == final:
                public.append(p)

        if public:
            # Prefer the most specific public name (perl5.40.1 over perl), then
            # the longest name. This is deterministic and covers dpkg's
            # link2symlink leftovers. When a link came from an RPM hardlink,
            # its temporary name carries the original basename before ';' —
            # prefer that exact public name over metadata aliases such as
            # usr/lib/.build-id/... so getconf/build-id symlink semantics stay
            # intact.
            original_name = None
            for link in links:
                if link.name.startswith(".l2s.") and ";" in link.name:
                    original_name = link.name[len(".l2s."):].split(";", 1)[0]
                    break

            def score(path: Path) -> tuple[int, int, int, str]:
                name = path.name
                exact = 1 if original_name and name == original_name else 0
                metadata = 1 if "/.build-id/" in path.as_posix() or path.as_posix().startswith("usr/lib/.build-id/") else 0
                digits = 1 if re.search(r"\d", name) else 0
                return (exact, -metadata, digits + len(name), name)

            canonical = max(public, key=score)
            if canonical != final:
                if lexists(canonical):
                    remove_path(canonical)
                os.replace(final, canonical)
                log(f"renamed L2S payload: {final.relative_to(root)} -> {canonical.relative_to(root)}")
            for p in public:
                if p == canonical:
                    continue
                if lexists(p):
                    remove_path(p)
                os.symlink(os.path.relpath(canonical, p.parent), p)
                log(f"relinked public name: {p.relative_to(root)} -> {canonical.relative_to(root)}")
            for p in links:
                if lexists(p):
                    remove_path(p)
                removed_links.add(p)
        else:
            # Orphaned temporary payload: remove the chain and the payload.
            for p in links:
                if lexists(p):
                    remove_path(p)
                removed_links.add(p)
            if lexists(final):
                remove_path(final)
            log(f"removed orphaned L2S payload: {final.relative_to(root)}")

    # Remove any remaining .l2s.* entry (including regular files).
    for dirpath, dirnames, filenames in os.walk(root, topdown=False):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            if ".l2s." in name and lexists(p):
                remove_path(p)
                removed_links.add(p)

    report["l2s_removed"] = len(removed_links)
    report["l2s_unresolved"] = unresolved


def rewrite_symlinks(root: Path, report: dict) -> None:
    rewritten = 0
    rejected: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            link = Path(dirpath) / name
            if not is_symlink(link):
                continue
            target = os.readlink(link)
            rel = str(link.relative_to(root))
            if any(marker in target for marker in REPORT_MARKERS):
                rejected.append(f"{rel} -> {target}")
                continue
            if target.startswith("/"):
                mapped = map_absolute_target(root, target)
                if mapped is not None and mapped != link:
                    new_target = os.path.relpath(mapped, link.parent)
                    if new_target != target:
                        remove_path(link)
                        os.symlink(new_target, link)
                        rewritten += 1
                # A guest-absolute target that does not map into the tree is
                # left as-is (e.g. /proc/self/mounts). A host path is rejected
                # above by marker.
                continue
            # Relative target must not escape the guest root.
            resolved = Path(os.path.normpath(link.parent / target))
            if not within_root(root, resolved):
                rejected.append(f"{rel} -> {target} (escapes root)")
    report["symlinks_rewritten"] = rewritten
    report["symlinks_rejected"] = rejected


def break_hardlinks(root: Path, report: dict) -> None:
    broken = 0
    for dirpath, dirnames, filenames in os.walk(root):
        for name in filenames:
            p = Path(dirpath) / name
            try:
                st = p.lstat()
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode) or st.st_nlink <= 1:
                continue
            tmp = p.with_name(p.name + ".lrs-hardlink-tmp")
            shutil.copyfile(p, tmp)
            shutil.copystat(p, tmp, follow_symlinks=False)
            os.replace(tmp, p)
            broken += 1
    report["hardlinks_broken"] = broken


def remove_special_files(root: Path, report: dict) -> None:
    removed = 0
    for dirpath, dirnames, filenames in os.walk(root):
        for name in list(dirnames + filenames):
            p = Path(dirpath) / name
            try:
                st = p.lstat()
            except OSError:
                continue
            if stat.S_ISCHR(st.st_mode) or stat.S_ISBLK(st.st_mode) or stat.S_ISFIFO(st.st_mode) or stat.S_ISSOCK(st.st_mode):
                remove_path(p)
                removed += 1
                log(f"removed special file: {p.relative_to(root)}")
    report["special_files_removed"] = removed


def ensure_dir(root: Path, rel: str, mode: int | None = None) -> None:
    p = root / rel
    if lexists(p) and not is_dir(p):
        remove_path(p)
    p.mkdir(parents=True, exist_ok=True)
    if mode is not None:
        os.chmod(p, mode)


def clear_dir(root: Path, rel: str, keep_files: bool = False) -> None:
    p = root / rel
    if not lexists(p):
        return
    if not is_dir(p):
        remove_path(p)
        p.mkdir(parents=True, exist_ok=True)
        return
    for dirpath, dirnames, filenames in os.walk(p, topdown=False):
        for name in filenames:
            child = Path(dirpath) / name
            if keep_files and child.is_file() and not is_symlink(child):
                try:
                    child.write_bytes(b"")
                except OSError:
                    pass
            else:
                remove_path(child)
        for name in dirnames:
            child = Path(dirpath) / name
            if is_dir(child) and not any(child.iterdir()):
                child.rmdir()


def has_apt(root: Path) -> bool:
    return (root / "var/lib/dpkg").is_dir() or (root / "etc/apt").is_dir()


def taint_free_ensure_dir(root: Path, rel: str, mode: int = 0o755) -> None:
    ensure_dir(root, rel, mode)


def runtime_cleanup(root: Path, report: dict) -> None:
    ensure_dir(root, "tmp", 0o1777)
    ensure_dir(root, "var/tmp", 0o1777)
    clear_dir(root, "tmp")
    clear_dir(root, "var/tmp")

    for rel in ("proc", "sys", "dev", "run"):
        ensure_dir(root, rel)
        clear_dir(root, rel)
    ensure_dir(root, "dev/shm", 0o1777)

    # Keep the /var/log directory and its filenames (lastlog/wtmp/btmp
    # ownership is meaningful) but truncate their contents.
    ensure_dir(root, "var/log", 0o755)
    clear_dir(root, "var/log", keep_files=True)
    if has_apt(root):
        ensure_dir(root, "var/log/apt")
        ensure_dir(root, "var/lib/apt/lists/partial")
        ensure_dir(root, "var/cache/apt/archives/partial")

    # Standard account-file modes: /root is private, /home is public.
    ensure_dir(root, "root", 0o700)
    ensure_dir(root, "home", 0o755)

    for rel in ("etc/machine-id",):
        p = root / rel
        if is_symlink(p):
            remove_path(p)
        if lexists(p) and not is_symlink(p):
            p.write_bytes(b"")
            os.chmod(p, 0o644)

    for pattern in ("etc/ssh/ssh_host_*",):
        for p in root.glob(pattern):
            remove_path(p)

    for rel in (".bash_history", ".viminfo", ".lesshst", ".wget-hsts"):
        remove_path(root / "root" / rel)


def normalize_shadow_dates(root: Path, report: dict) -> None:
    shadow = root / "etc/shadow"
    normalized = 0
    if regular_file(shadow) and not is_symlink(shadow):
        original_mode = stat.S_IMODE(shadow.lstat().st_mode)
        try:
            if not (original_mode & stat.S_IRUSR):
                os.chmod(shadow, original_mode | stat.S_IRUSR | stat.S_IWUSR)
            lines = shadow.read_text(encoding="utf-8", errors="surrogateescape").splitlines()
            rewritten = []
            for line in lines:
                fields = line.split(":")
                if len(fields) >= 3 and fields[2].isdigit():
                    fields[2] = "0"
                    normalized += 1
                rewritten.append(":".join(fields))
            shadow.write_text(
                "\n".join(rewritten) + ("\n" if lines else ""),
                encoding="utf-8",
                errors="surrogateescape",
            )
        finally:
            try:
                os.chmod(shadow, original_mode)
            except OSError:
                pass
    report["shadow_dates_normalized"] = normalized


def clear_cache_contents(root: Path, rel: str, report: dict, removed: list[str]) -> None:
    p = root / rel
    if not lexists(p) or not is_dir(p) or is_symlink(p):
        return
    for dirpath, dirnames, filenames in os.walk(p):
        for name in filenames:
            child = Path(dirpath) / name
            if regular_file(child):
                remove_path(child)
                removed.append(child.relative_to(root).as_posix())
        for name in dirnames:
            child = Path(dirpath) / name
            if is_dir(child) and not is_symlink(child):
                try:
                    if not any(child.iterdir()):
                        child.rmdir()
                except OSError:
                    pass


def reproducible_cleanup(root: Path, report: dict) -> None:
    """Remove build-time state that changes even when every package is identical.

    Package-manager binary caches, ldconfig's aux-cache, log contents, and
    /etc/shadow's "last change" day are build-time state. None affect the
    installed system's functionality, but each changes the archive between
    clean builds.
    """
    removed = []
    for rel in (
        "var/cache/apt/pkgcache.bin",
        "var/cache/apt/srcpkgcache.bin",
        "var/cache/ldconfig/aux-cache",
        "var/lib/dnf/history.sqlite",
        "var/lib/dnf/history.sqlite-shm",
        "var/lib/dnf/history.sqlite-wal",
    ):
        p = root / rel
        if lexists(p):
            remove_path(p)
            removed.append(rel)
    for cache_dir in (
        "var/cache/apt/archives",
        "var/cache/apk",
        "var/cache/dnf",
        "var/cache/libdnf5",
        "var/cache/yum",
        "var/cache/pacman/pkg",
        "var/cache/xbps",
        "var/lib/pacman/sync",
    ):
        clear_cache_contents(root, cache_dir, report, removed)
    report["cache_files_removed"] = removed

    # Guest checks run after the first normalization can write log lines.
    log_dir = root / "var/log"
    if is_dir(log_dir) and not is_symlink(log_dir):
        for dirpath, dirnames, filenames in os.walk(log_dir):
            for name in filenames:
                child = Path(dirpath) / name
                if regular_file(child) and not is_symlink(child):
                    try:
                        if child.stat().st_size:
                            child.write_bytes(b"")
                    except OSError:
                        pass

    normalize_shadow_dates(root, report)


def enforce_account_files(root: Path) -> None:
    for rel in ("etc/passwd", "etc/shadow", "etc/group", "etc/gshadow"):
        p = root / rel
        if not lexists(p):
            die(f"required account file missing: {rel}")
        if is_symlink(p):
            die(f"account file must be a regular file, not a symlink: {rel}")
        if not regular_file(p):
            die(f"account file is not a regular file: {rel}")


def install_metadata(root: Path, metadata: Path, report: dict) -> None:
    if not metadata.is_file():
        die(f"metadata file not found: {metadata}")
    dest = root / ".linexa.yaml"
    if lexists(dest):
        remove_path(dest)
    shutil.copyfile(metadata, dest)
    os.chmod(dest, 0o644)
    report["metadata_installed"] = True
    report["metadata_sha256"] = sha256_file(dest)


def remove_build_state(root: Path, recipe_remove: list[str], report: dict) -> None:
    removed = []
    for rel in recipe_remove:
        p = root / rel
        if lexists(p):
            remove_path(p)
            removed.append(rel)
    # Standard build-only paths.
    for rel in (
        "debootstrap",
        "var/lib/apt/lists",
        "var/cache/apt/archives",
        "var/log/apt",
        "tmp",
        "var/tmp",
    ):
        p = root / rel
        if lexists(p) and rel not in removed:
            # directories are recreated by runtime_cleanup
            if is_dir(p):
                clear_dir(root, rel)
            else:
                remove_path(p)
    report["build_state_removed"] = removed


def ensure_owner_writable_dirs(root: Path) -> int:
    """Add owner rwx to directories so host-side normalization can unlink.

    Container base layers (Fedora) and Arch/Fedora rootfs images may restore
    directories as 0555. The app repairs `/` at launch, but the producer side
    must be able to normalize and trim the tree. Group/other bits are kept
    unchanged; this only adds the owner bits the build owner already needs.
    """
    changed = 0
    targets: list[Path] = [root]
    for dirpath, dirnames, _filenames in os.walk(root):
        targets.extend(Path(dirpath) / name for name in dirnames)
    for path in targets:
        try:
            st = path.lstat()
        except OSError:
            continue
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            continue
        mode = stat.S_IMODE(st.st_mode)
        new_mode = mode | 0o700
        if new_mode != mode:
            try:
                os.chmod(path, new_mode)
                changed += 1
            except OSError:
                pass
    return changed


def report_summary(report: dict) -> str:
    lines = [
        f"rootfs: {report['rootfs']}",
        f"size: {human_size(report['size_bytes'])}",
        f"l2s removed: {report.get('l2s_removed', 0)}",
        f"host trees removed: {report.get('host_trees_removed', [])}",
        f"symlinks rewritten: {report.get('symlinks_rewritten', 0)}",
        f"hardlinks broken: {report.get('hardlinks_broken', 0)}",
        f"special files removed: {report.get('special_files_removed', 0)}",
        f"cache files removed: {report.get('cache_files_removed', [])}",
        f"shadow dates normalized: {report.get('shadow_dates_normalized', 0)}",
        f"metadata: {report.get('metadata_sha256', 'none')}",
    ]
    if report.get("symlinks_rejected"):
        lines.append(f"symlinks rejected: {report['symlinks_rejected']}")
    if report.get("l2s_unresolved"):
        lines.append(f"l2s unresolved: {report['l2s_unresolved']}")
    return "\n".join(lines)


REPORT_MARKERS = (
    "/data/data/com.termux",
    "/data/user/0",
    "/system/bin",
    "/sdcard",
    "/storage/emulated",
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Normalize an LRS rootfs tree")
    parser.add_argument("rootfs", type=Path)
    parser.add_argument("--metadata", type=Path)
    parser.add_argument("--remove-host-tree", action="append", default=[])
    parser.add_argument("--extra-remove", action="append", default=[])
    parser.add_argument("--report", type=Path)
    parser.add_argument(
        "--reproducible-cleanup-only",
        action="store_true",
        help="only remove build-time caches and normalize shadow dates; run after "
        "guest checks and immediately before archiving",
    )
    args = parser.parse_args()

    root = args.rootfs.resolve()
    if not root.is_dir():
        die(f"not a directory: {root}")

    if args.reproducible_cleanup_only:
        report = {"rootfs": str(root), "cache_files_removed": [], "shadow_dates_normalized": 0}
        reproducible_cleanup(root, report)
        if args.report:
            dump_json(args.report, report)
        log(
            f"final cleanup: caches removed {report['cache_files_removed']}, "
            f"shadow dates normalized {report['shadow_dates_normalized']}"
        )
        return

    ensure_owner_writable_dirs(root)

    report: dict = {
        "rootfs": str(root),
        "size_bytes": 0,
        "l2s_removed": 0,
        "host_trees_removed": [],
        "symlinks_rewritten": 0,
        "hardlinks_broken": 0,
        "special_files_removed": 0,
        "metadata_installed": False,
    }

    for rel in args.remove_host_tree:
        remove_empty_host_tree(root, rel, report["host_trees_removed"], report.setdefault("warnings", []))

    l2s_cleanup(root, report)
    rewrite_symlinks(root, report)
    if report.get("symlinks_rejected"):
        die("unsafe symlinks remain:\n" + "\n".join(report["symlinks_rejected"]))
    if report.get("l2s_unresolved"):
        die("unresolved L2S links remain:\n" + "\n".join(report["l2s_unresolved"]))

    break_hardlinks(root, report)
    remove_special_files(root, report)
    remove_build_state(root, args.extra_remove, report)
    runtime_cleanup(root, report)
    reproducible_cleanup(root, report)
    enforce_account_files(root)

    if args.metadata is not None:
        install_metadata(root, args.metadata.resolve(), report)

    # Final host-path scan on names and symlink targets.
    bad: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            rel = p.relative_to(root).as_posix()
            if any(marker.lstrip("/") in rel for marker in REPORT_MARKERS):
                bad.append(rel)
            if is_symlink(p):
                target = os.readlink(p)
                if any(marker in target for marker in REPORT_MARKERS):
                    bad.append(f"{rel} -> {target}")
    if bad:
        die("host-path contamination remains:\n" + "\n".join(bad[:20]))

    total = 0
    for dirpath, dirnames, filenames in os.walk(root):
        for name in filenames:
            p = Path(dirpath) / name
            try:
                total += p.lstat().st_size
            except OSError:
                pass
    report["size_bytes"] = total

    if args.report:
        dump_json(args.report, report)
    log(report_summary(report))


if __name__ == "__main__":
    main()
