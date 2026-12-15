#!/usr/bin/env python3
"""Verify an LRS archive against the compatibility contract.

This is a streaming/read-only check: it never extracts the archive. It inspects
entry names, types, modes, symlink targets, metadata, account files, runtime
paths, and ELF machine types.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import posixpath
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from lrs import (  # noqa: E402
    EM_AARCH64,
    die,
    dump_json,
    elf_machine_name,
    human_size,
    log,
    sha256_file,
)

HOST_MARKERS = (
    "/data/data/com.termux",
    "/data/user/0",
    "/system/bin",
    "/sdcard",
    "/storage/emulated",
)
RUNTIME_ABSOLUTE_PREFIXES = ("/proc/", "/sys/", "/dev/", "/run/", "/tmp/")
ACCOUNT_FILES = ("etc/passwd", "etc/shadow", "etc/group", "etc/gshadow")
FORBIDDEN_PREFIXES = ("data/data/", "debootstrap/")
FORBIDDEN_FILES = (
    "home/linexa",
    "root/.bash_history",
    "root/.viminfo",
    "etc/ssh/ssh_host_rsa_key",
    "etc/ssh/ssh_host_ed25519_key",
)


def open_tar(path: Path):
    """Open a tar archive, including zstd via the zstd CLI if needed."""
    if path.suffix == ".zst" or path.name.endswith(".tar.zst"):
        # Python 3.14 may support zstd directly; fall back to the CLI.
        try:
            return tarfile.open(path, mode="r:zst"), None
        except (tarfile.TarError, ValueError, OSError):
            tmp = tempfile.NamedTemporaryFile(
                prefix="lrs-verify-", suffix=".tar", dir=str(path.parent), delete=False
            )
            tmp.close()
            tmp_path = Path(tmp.name)
            with tmp_path.open("wb") as out:
                result = subprocess.run(
                    ["zstd", "-dc", str(path)], stdout=out, stderr=subprocess.PIPE
                )
            if result.returncode != 0:
                tmp_path.unlink(missing_ok=True)
                die("zstd decompression failed: " + result.stderr.decode("utf-8", "replace"))
            return tarfile.open(tmp_path, mode="r:"), tmp_path
    return tarfile.open(path, mode="r:*"), None


def normalized(name: str) -> str:
    if name.startswith("./"):
        return name[2:]
    return name


def dirname_of(name: str) -> str:
    return posixpath.dirname(name)


def check_relative_escape(name: str, target: str, errors: list[str]) -> None:
    if target.startswith("/"):
        return
    resolved = posixpath.normpath(posixpath.join(dirname_of(name), target))
    if resolved == ".." or resolved.startswith("../"):
        errors.append(f"{name}: relative symlink escapes root: {target}")


def is_under(prefix: str, name: str) -> bool:
    return name == prefix.rstrip("/") or name.startswith(prefix.rstrip("/") + "/")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify an LRS archive")
    parser.add_argument("archive", type=Path)
    parser.add_argument("--sha256")
    parser.add_argument("--expect-distro")
    parser.add_argument("--expect-version")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--max-uncompressed", type=int, default=8 * 1024 * 1024 * 1024)
    parser.add_argument(
        "--require-runtime-dirs",
        action="store_true",
        help="require proc, sys, dev, run, dev/shm to exist as empty directories "
        "(the LRS build profile; the compatibility spec also permits them to be absent)",
    )
    args = parser.parse_args()

    path = args.archive.resolve()
    if not path.is_file():
        die(f"archive not found: {path}")

    errors: list[str] = []
    warnings: list[str] = []
    names: set[str] = set()
    types: dict[str, str] = {}
    metadata_bytes: bytes | None = None
    account_types: dict[str, str] = {}
    machine_id: bytes | None = None
    tmp_mode: int | None = None
    package_status_bytes = 0
    elf_files = 0
    elf_aarch64 = 0
    elf_other: list[str] = []
    total_uncompressed = 0
    regular_files = 0
    symlinks = 0
    dirs = 0

    archive_sha = sha256_file(path)
    if args.sha256 and archive_sha.lower() != args.sha256.lower():
        errors.append(f"sha256 mismatch: expected {args.sha256}, got {archive_sha}")
    if path.stat().st_size >= 2 * 1024 * 1024 * 1024:
        errors.append("compressed artifact is >= 2 GiB (GitHub asset limit)")

    tf, temp_tar = open_tar(path)
    try:
        for member in tf:
            raw_name = member.name
            name = normalized(raw_name)
            if name in ("", "."):
                continue
            if not raw_name.startswith("./"):
                errors.append(f"entry is not ./ prefixed: {raw_name}")
            if name.startswith("/") or name.startswith("../") or "/../" in name:
                errors.append(f"unsafe entry name: {raw_name}")
            if name in names:
                errors.append(f"duplicate entry: {name}")
            names.add(name)

            if any(marker in name for marker in HOST_MARKERS):
                errors.append(f"host path in entry name: {name}")
            if ".l2s." in name:
                errors.append(f"L2S artifact in archive: {name}")
            for prefix in FORBIDDEN_PREFIXES:
                if is_under(prefix, name):
                    errors.append(f"forbidden path in archive: {name}")
            if name in FORBIDDEN_FILES:
                errors.append(f"forbidden file in archive: {name}")

            if member.isdir():
                dirs += 1
                types[name] = "dir"
            elif member.issym():
                symlinks += 1
                types[name] = "symlink"
                target = member.linkname
                if any(marker in target for marker in HOST_MARKERS):
                    errors.append(f"{name}: host path in symlink target: {target}")
                check_relative_escape(name, target, errors)
                if target.startswith("/") and not target.startswith(RUNTIME_ABSOLUTE_PREFIXES):
                    # A guest-absolute target is acceptable, but record it.
                    pass
            elif member.isreg():
                regular_files += 1
                types[name] = "file"
                total_uncompressed += member.size
                if total_uncompressed > args.max_uncompressed:
                    errors.append("uncompressed size exceeds the configured limit")
                    break
                if member.size > 0:
                    handle = tf.extractfile(member)
                    if handle is not None:
                        head = handle.read(20)
                        if head[:4] == b"\x7fELF":
                            elf_files += 1
                            machine = None
                            if len(head) >= 20 and head[5] == 1:
                                machine = int.from_bytes(head[18:20], "little")
                            if machine == EM_AARCH64:
                                elf_aarch64 += 1
                            else:
                                elf_other.append(f"{name} ({elf_machine_name(machine)})")
                if name in ACCOUNT_FILES:
                    if not member.isreg():
                        errors.append(f"{name} must be a regular file")
                if name == ".linexa.yaml":
                    handle = tf.extractfile(member)
                    metadata_bytes = handle.read(1 << 20) if handle else b""
                if name == "etc/machine-id":
                    handle = tf.extractfile(member)
                    machine_id = handle.read(4096) if handle else b""
                if name == "var/lib/dpkg/status":
                    package_status_bytes = member.size
                if name == "tmp":
                    pass
            elif member.islnk():
                errors.append(f"hardlink entry not allowed: {name}")
            else:
                errors.append(f"special entry not allowed: {name} (type {member.type!r})")

            if name == "tmp" and member.isdir():
                tmp_mode = member.mode & 0o7777

            if is_under("tmp", name) and name != "tmp":
                errors.append(f"populated /tmp entry: {name}")
            if is_under("run", name) and name != "run":
                errors.append(f"populated /run entry: {name}")
            if is_under("proc", name) and name != "proc":
                errors.append(f"populated /proc entry: {name}")
            if is_under("sys", name) and name != "sys":
                errors.append(f"populated /sys entry: {name}")
            if is_under("dev", name) and name not in ("dev", "dev/shm"):
                errors.append(f"unexpected /dev entry: {name}")
            if is_under("var/lib/apt/lists", name) and name not in ("var/lib/apt/lists", "var/lib/apt/lists/partial"):
                errors.append(f"APT list in artifact: {name}")
            if is_under("var/log", name) and member.isreg() and member.size > 0:
                errors.append(f"populated log file: {name} ({member.size} bytes)")
    finally:
        tf.close()
        if temp_tar is not None:
            temp_tar.unlink(missing_ok=True)

    for account in ACCOUNT_FILES:
        if account not in types:
            errors.append(f"required account file missing: {account}")
        elif types[account] != "file":
            errors.append(f"{account} is {types[account]}, expected a regular file")

    if ".linexa.yaml" not in names:
        errors.append("missing root .linexa.yaml")
    elif types.get(".linexa.yaml") != "file":
        errors.append(
            f".linexa.yaml is {types.get('.linexa.yaml')}, expected a regular file"
        )
    if "bin/sh" not in names and "usr/bin/sh" not in names:
        errors.append("missing /bin/sh (or /usr/bin/sh)")
    if "tmp" not in names:
        errors.append("missing /tmp directory")
    elif tmp_mode != 0o1777:
        errors.append(f"/tmp mode is {oct(tmp_mode or 0)}, expected 01777")

    for runtime_dir in ("proc", "sys", "dev", "run", "dev/shm"):
        kind = types.get(runtime_dir)
        if kind is None:
            if args.require_runtime_dirs:
                errors.append(f"missing /{runtime_dir} directory")
            else:
                warnings.append(f"/{runtime_dir} is absent (allowed; runtime creates it)")
        elif kind != "dir":
            errors.append(f"/{runtime_dir} is {kind}, expected a directory")

    if "home/linexa" in names:
        errors.append("image bakes /home/linexa (runtime-owned)")
    if "etc/machine-id" in names and machine_id:
        errors.append("/etc/machine-id is not empty")

    metadata: dict = {}
    if metadata_bytes is not None and not metadata_bytes.strip():
        errors.append(".linexa.yaml is empty")
    if metadata_bytes:
        try:
            import yaml

            doc = yaml.safe_load(metadata_bytes)
            linexa = doc.get("linexa") if isinstance(doc, dict) else None
            if not isinstance(linexa, dict):
                errors.append(".linexa.yaml has no top-level 'linexa' mapping")
            else:
                metadata = {
                    "schema_version": linexa.get("schema_version"),
                    "distro": linexa.get("distro"),
                    "architecture": linexa.get("architecture"),
                }
                if linexa.get("schema_version") not in (1, 2):
                    errors.append(f"unsupported .linexa.yaml schema_version: {linexa.get('schema_version')}")
                distro = linexa.get("distro")
                if not isinstance(distro, dict) or not distro.get("id") or not distro.get("name"):
                    errors.append(".linexa.yaml must declare distro.id and distro.name")
                if linexa.get("architecture") != "arm64":
                    errors.append(f".linexa.yaml architecture is {linexa.get('architecture')!r}, expected 'arm64'")
                if args.expect_distro and isinstance(distro, dict) and distro.get("id") != args.expect_distro:
                    errors.append(f"metadata distro.id is {distro.get('id')!r}, expected {args.expect_distro!r}")
                if args.expect_version and isinstance(distro, dict) and distro.get("version") != args.expect_version:
                    errors.append(f"metadata distro.version is {distro.get('version')!r}, expected {args.expect_version!r}")
        except Exception as exc:
            errors.append(f"could not parse .linexa.yaml: {exc}")

    if elf_files and elf_aarch64 != elf_files:
        errors.append(
            f"{elf_files - elf_aarch64} ELF file(s) are not aarch64: "
            + ", ".join(elf_other[:10])
        )
    if elf_files == 0:
        warnings.append("no ELF files were detected")

    report = {
        "archive": str(path),
        "sha256": archive_sha,
        "size_bytes": path.stat().st_size,
        "uncompressed_size_bytes": total_uncompressed,
        "entries": len(names),
        "regular_files": regular_files,
        "directories": dirs,
        "symlinks": symlinks,
        "elf_files": elf_files,
        "elf_aarch64": elf_aarch64,
        "metadata": metadata,
        "dpkg_status_bytes": package_status_bytes,
        "errors": errors,
        "warnings": warnings,
        "ok": not errors,
    }
    if args.json:
        dump_json(args.json, report)
    log(
        f"{path.name}: {human_size(path.stat().st_size)} compressed, "
        f"{human_size(total_uncompressed)} uncompressed, {len(names)} entries, "
        f"{elf_files} ELF files, {len(errors)} error(s), {len(warnings)} warning(s)"
    )
    if errors:
        for error in errors:
            print(f"  ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
