#!/usr/bin/env python3
"""Assemble the LRS build report from evidence files."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from lrs import ROOT, die, dump_json, load_json, sha256_file, tool_version  # noqa: E402


def read_json(path: Path, default=None):
    if not path.is_file():
        return default
    try:
        return load_json(path)
    except Exception:
        return default


def git_info() -> tuple[str, bool]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        )
        dirty = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return (
            commit.stdout.strip() if commit.returncode == 0 else "",
            bool(dirty.stdout.strip()) if dirty.returncode == 0 else True,
        )
    except Exception:
        return "", True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--artifact-id", required=True)
    parser.add_argument("--build-id", required=True)
    parser.add_argument("--built-at", required=True)
    parser.add_argument("--recipe", required=True)
    parser.add_argument("--recipe-sha256", required=True)
    parser.add_argument("--epoch", type=int, required=True)
    parser.add_argument("--distro-id", required=True)
    parser.add_argument("--distro-name", default="")
    parser.add_argument("--distro-version", required=True)
    parser.add_argument("--codename", default="")
    parser.add_argument("--rolling", action="store_true")
    parser.add_argument("--compatibility", default="build-validated")
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--note", action="append", default=[])
    parser.add_argument("--builder-type", default="debootstrap")
    parser.add_argument("--builder-version", default="")
    parser.add_argument("--tool", action="append", default=[])
    args = parser.parse_args()

    work = args.work
    evidence = work / "evidence"
    norm = read_json(evidence / "normalize-report.json", {})
    archive = read_json(evidence / "archive-report.json", {})
    inventory = read_json(evidence / "inventory-summary.json", {})
    verify = read_json(evidence / "archive-verify.json", {})
    packages = read_json(evidence / "packages.json", {})

    proot_log = evidence / "proot-smoke.log"
    proot_ok = proot_log.is_file() and "PROOT_SMOKE_OK" in proot_log.read_text(
        encoding="utf-8", errors="replace"
    )
    pkgdb_ok = False
    pkgdb_log = evidence / "pkgdb-check.log"
    if pkgdb_log.is_file() and "PKGDB_CHECK_OK" in pkgdb_log.read_text(
        encoding="utf-8", errors="replace"
    ):
        pkgdb_ok = True
    else:
        dpkg_audit = evidence / "dpkg-audit.log"
        if dpkg_audit.is_file() and dpkg_audit.stat().st_size == 0:
            pkgdb_ok = True
    elf_log = evidence / "elf-check.log"
    elf_ok = elf_log.is_file() and "ELF_CHECK_OK" in elf_log.read_text(
        encoding="utf-8", errors="replace"
    )
    archive_ok = bool(verify.get("ok"))

    all_ok = archive_ok and pkgdb_ok and elf_ok and proot_ok
    compatibility = args.compatibility if all_ok else "build-validated"

    sources = []
    for item in args.source:
        if "=" in item:
            url, file_name = item.split("=", 1)
        else:
            url, file_name = item, ""
        source = {"url": url}
        p = Path(file_name) if file_name else None
        if p is not None and p.is_file():
            source["file"] = p.name
            source["sha256"] = sha256_file(p)
            source["bytes"] = p.stat().st_size
        sources.append(source)

    tools = {
        "debootstrap": tool_version("debootstrap"),
        "proot": tool_version("proot"),
        "tar": tool_version("tar"),
        "xz": tool_version("xz"),
        "zstd": tool_version("zstd"),
        "python": sys.version.split()[0],
    }
    for item in args.tool:
        if "=" in item:
            key, value = item.split("=", 1)
            tools[key] = value

    commit, dirty = git_info()
    build_report = {
        "schema_version": "lrs-build-report/1",
        "artifact_id": args.artifact_id,
        "recipe": args.recipe,
        "recipe_sha256": args.recipe_sha256,
        "build_id": args.build_id,
        "built_at": args.built_at,
        "source_date_epoch": args.epoch,
        "git_commit": commit,
        "git_dirty": dirty,
        "builder": {
            "name": os.environ.get("LRS_BUILDER", "linexa-rootfs"),
            "type": args.builder_type,
            "version": args.builder_version,
            "host_arch": os.uname().machine,
            "host_os": os.uname().sysname,
        },
        "tools": tools,
        "distro": {
            "id": args.distro_id,
            "name": args.distro_name or args.distro_id,
            "version": args.distro_version,
            "codename": args.codename,
            "rolling": bool(args.rolling),
        },
        "architecture": "arm64",
        "sources": sources,
        "packages": {
            "count": packages.get("package_count", 0),
            "inventory_sha256": inventory.get("packages_sha256", ""),
            "inventory_file": "packages.json",
            "sbom_file": "sbom.spdx.json",
        },
        "artifact": {
            "file_name": args.artifact.name,
            "sha256": archive.get("sha256") or sha256_file(args.artifact),
            "size_bytes": archive.get("size_bytes") or args.artifact.stat().st_size,
            "uncompressed_size_bytes": archive.get("uncompressed_tar_bytes", 0),
            "extracted_size_bytes": archive.get("file_bytes", verify.get("uncompressed_size_bytes", 0)),
            "format": archive.get("format", ""),
        },
        "normalization": {
            "l2s_removed": norm.get("l2s_removed", 0),
            "host_trees_removed": len(norm.get("host_trees_removed", [])),
            "hardlinks_broken": norm.get("hardlinks_broken", 0),
            "symlinks_rewritten": norm.get("symlinks_rewritten", 0),
            "special_files_removed": norm.get("special_files_removed", 0),
            "notes": "; ".join(norm.get("warnings", [])),
        },
        "verification": {
            "archive": "pass" if archive_ok else "fail",
            "metadata": "pass" if archive_ok else "fail",
            "elf": "pass" if elf_ok else "fail",
            "pkgdb": "pass" if pkgdb_ok else "fail",
            "proot": "pass" if proot_ok else "fail",
            "device": "not-run",
            "details": {
                "archive_errors": verify.get("errors", []),
                "archive_warnings": verify.get("warnings", []),
                "proot_log": "evidence/proot-smoke.log",
                "pkgdb_check": "evidence/pkgdb-check.log",
                "elf_check": "evidence/elf-check.log",
            },
        },
        "compatibility": compatibility,
        "evidence": {
            "build_report": "build-report.json",
            "packages": "packages.json",
            "sbom": "sbom.spdx.json",
            "licenses": "licenses.tar.xz",
            "manifest": "manifest.json",
            "archive_verify": "evidence/archive-verify.json",
            "proot_smoke": "evidence/proot-smoke.log",
            "pkgdb_check": "evidence/pkgdb-check.log",
            "elf_check": "evidence/elf-check.log",
            "normalize": "evidence/normalize-report.json",
        },
        "notes": "\n".join(args.note),
    }
    dump_json(work / "build-report.json", build_report)
    print(f"build report: {work / 'build-report.json'} (compatibility: {compatibility})")
    if compatibility != args.compatibility:
        die("evidence did not reach the requested compatibility level")


if __name__ == "__main__":
    main()
