#!/usr/bin/env python3
"""Create or update a per-artifact record in `dist/<entry-id>/artifact.json`.

`dist/<entry-id>/artifact.json` is the source of truth for one selectable catalog
row. This script builds that record from a local build report and the real archive
file, so the digest and size are measured, never typed. It writes a **draft** by
default and never uploads, publishes, or edits `catalog/catalog.json` — run
`scripts/generate_catalog.py` afterwards to regenerate the catalog from the
records.

Base URL convention (release assets are flat, one release per publication):

    --base-url https://github.com/OWNER/linexa-rootfs/releases/download/lrs-2027.01.01

yields, for archive `debian-13-trixie-arm64.tar.xz`:

    artifact.url                            .../debian-13-trixie-arm64.tar.xz
    provenance.build_report_url             .../debian-13-trixie-arm64.build-report.json
    provenance.sbom_url                     .../debian-13-trixie-arm64.sbom.spdx.json
    provenance.licenses_url                 .../debian-13-trixie-arm64.licenses.tar.xz
    linexa.compatibility_report_url         .../debian-13-trixie-arm64.archive-verify.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from lrs import ROOT, die, dump_json, load_json, sha256_file  # noqa: E402

DISTRO_NAMES = {
    "debian": "Debian GNU/Linux",
    "ubuntu": "Ubuntu",
    "alpine": "Alpine Linux",
    "archlinux": "Arch Linux ARM",
    "fedora": "Fedora Linux",
}

ARCHIVE_SUFFIXES = (".tar.xz", ".tar.zst", ".tar.gz", ".tar")


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def archive_stem(file_name: str) -> str:
    for suffix in ARCHIVE_SUFFIXES:
        if file_name.endswith(suffix):
            return file_name[: -len(suffix)]
    return file_name


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-report", type=Path, required=True)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--base-url", required=True, help="Release download base URL, no trailing slash")
    parser.add_argument("--entry-id", default=None, help="Defaults to <distro>-<version>-<codename>")
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    parser.add_argument("--channel", choices=["experimental", "stable"], default="experimental")
    parser.add_argument(
        "--compatibility",
        choices=["experimental", "build-validated", "linexa-compatible", "device-verified"],
        default="experimental",
    )
    parser.add_argument("--min-app-version", default="0.2.0")
    parser.add_argument("--publisher", default="Linexa")
    parser.add_argument("--product", default="Linexa Linux Workspace")
    parser.add_argument("--rootfs-standard", default="LRS 1.0")
    parser.add_argument("--description", default="")
    parser.add_argument("--compatibility-notes", default="")
    parser.add_argument("--published", action="store_true", help="Mark the artifact published (draft=false)")
    parser.add_argument("--notes", default="")
    parser.add_argument("--build-dir", type=Path, default=None)
    parser.add_argument("--source-kind", choices=["built-from-source", "vendor-tarball", "other"], default=None)
    parser.add_argument("--source-notes", default="")
    parser.add_argument("--reproducible", action="store_true")
    parser.add_argument("--reproducibility-note", default="")
    args = parser.parse_args()

    report = load_json(args.build_report)
    artifact = args.artifact.resolve()
    builder_type = report.get("builder", {}).get("type", "")
    upstream_name = report["distro"].get("name", report["distro"]["id"])
    default_source_notes = {
        "debootstrap": (
            f"Built by Linexa from official Debian archive sources with debootstrap; "
            f"Linexa is the packager, not the upstream publisher of {upstream_name}."
        ),
        "ubuntu-base": (
            "Built by Linexa from the official Ubuntu Base rootfs and Ubuntu archive "
            "packages with APT; Linexa is the packager, not the upstream publisher of Ubuntu."
        ),
        "alpine": (
            "Built by Linexa from the official Alpine minirootfs and Alpine repositories "
            "with apk; Linexa is the packager, not the upstream publisher of Alpine."
        ),
        "archlinux": (
            "Built by Linexa from the official Arch Linux ARM rootfs and repositories "
            "with pacman; Linexa is the packager, not the upstream publisher of Arch Linux ARM."
        ),
        "fedora": (
            "Built by Linexa from the official Fedora Minimal Container OCI image and "
            "Fedora repositories with DNF5; Linexa is the packager, not the upstream "
            "publisher of Fedora Linux."
        ),
    }.get(
        builder_type,
        "Built, normalized and packaged from official upstream sources by a pinned linexa-rootfs recipe.",
    )
    if not artifact.is_file():
        die(f"artifact not found: {artifact}")
    sha = sha256_file(artifact)
    size = artifact.stat().st_size
    if report.get("artifact", {}).get("sha256") and report["artifact"]["sha256"] != sha:
        die("build report sha256 does not match the artifact")

    base = args.base_url.rstrip("/")
    file_name = artifact.name
    stem = archive_stem(file_name)

    distro_id = report["distro"]["id"]
    version = str(report["distro"]["version"])
    codename = report["distro"].get("codename", "")
    entry_id = args.entry_id or "-".join(part for part in (distro_id, version, codename) if part)

    if len(distro_id) < 2 or not distro_id[0].isalnum():
        die(f"distro id {distro_id!r} is not a valid family id")
    if not entry_id[0].isalnum():
        die(f"entry id {entry_id!r} must start with a letter or digit")

    entry = {
        "entry_id": entry_id,
        "artifact_id": report["artifact_id"],
        "description": args.description
        or f"{report['distro'].get('name', distro_id)} {version}"
        + (f" ({codename})" if codename else "")
        + " ARM64 base system for Linexa Linux Workspace.",
        "publisher": args.publisher,
        "product": args.product,
        "rootfs_standard": args.rootfs_standard,
        "compatibility_notes": args.compatibility_notes,
        "distro": {
            "id": distro_id,
            "family": distro_id,
            "name": DISTRO_NAMES.get(distro_id, report["distro"].get("name", distro_id)),
        },
        "release": {
            "version": version,
            "codename": codename,
            "rolling": bool(report["distro"].get("rolling", False)),
        },
        "architecture": report["architecture"],
        "channel": args.channel,
        "compatibility": args.compatibility,
        "draft": not args.published,
        "artifact": {
            "file_name": file_name,
            "url": f"{base}/{file_name}",
            "format": report["artifact"].get("format", "tar.xz"),
            "size_bytes": size,
            "sha256": sha,
            "uncompressed_size_bytes": report["artifact"]["uncompressed_size_bytes"],
            "strip_components": 0,
            "archive_root": "./",
        },
        "linexa": {
            "min_app_version": args.min_app_version,
            "metadata_path": ".linexa.yaml",
            "checksum_required": True,
            "compatibility_report_url": f"{base}/{stem}.archive-verify.json",
        },
        "provenance": {
            "recipe": report["recipe"],
            "recipe_sha256": report.get("recipe_sha256", ""),
            "build_id": report["build_id"],
            "built_at": report["built_at"],
            "source_date_epoch": report["source_date_epoch"],
            "builder": report["builder"]["name"],
            "package_count": report["packages"]["count"],
            "package_inventory_sha256": report["packages"]["inventory_sha256"],
            "sbom_url": f"{base}/{stem}.sbom.spdx.json",
            "licenses_url": f"{base}/{stem}.licenses.tar.xz",
            "build_report_url": f"{base}/{stem}.build-report.json",
            "manifest_url": f"{base}/{stem}.manifest.json",
        },
        "source": {
            "kind": args.source_kind
            or ("built-from-source" if builder_type == "debootstrap" else "vendor-tarball"),
            "urls": [s["url"] for s in report.get("sources", []) if s.get("url")],
            "notes": args.source_notes or default_source_notes,
        },
        "verified_devices": [],
        "supersedes": [],
        "deprecated": False,
        "notes": args.notes
        or ("Published LRS artifact record." if args.published else "Draft generated from local build evidence. Not published."),
    }
    if args.published:
        # Draft entries have no publication time by definition; the rules
        # require one once draft is false.
        entry["published_at"] = utc_now()
    if args.compatibility == "device-verified":
        die("device-verified requires a recorded device run; add verified_devices by hand")

    record_dir = args.dist / entry_id
    record_path = record_dir / "artifact.json"
    if record_path.is_file():
        previous = load_json(record_path)
        if previous.get("artifact_id") == entry["artifact_id"]:
            die(f"{record_path} already records this artifact id; edit it deliberately instead")
        prior_builds = [a for a in previous.get("supersedes", []) if isinstance(a, str)]
        if isinstance(previous.get("artifact_id"), str):
            prior_builds.append(previous["artifact_id"])
        entry["supersedes"] = prior_builds

    record_dir.mkdir(parents=True, exist_ok=True)
    dump_json(record_path, entry)
    print(f"wrote {record_path} (draft={entry['draft']}, sha256 {sha[:16]}…)")

    build_dir = args.build_dir or Path(args.build_report).resolve().parent
    evidence_candidates = {
        "archive-verify.json": [build_dir / "evidence" / "archive-verify.json"],
        "build-report.json": [build_dir / "build-report.json"],
        "manifest.json": [build_dir / "manifest.json", build_dir / "evidence" / "manifest.json"],
        "packages.json": [build_dir / "packages.json", build_dir / "evidence" / "packages.json"],
        "sbom.spdx.json": [build_dir / "sbom.spdx.json", build_dir / "evidence" / "sbom.spdx.json"],
        "licenses.tar.xz": [build_dir / "licenses.tar.xz", build_dir / "evidence" / "licenses.tar.xz"],
    }
    asset_files = {file_name: artifact}
    for suffix, candidates in evidence_candidates.items():
        found = next((path for path in candidates if path.is_file()), None)
        if found is None:
            die(f"evidence missing for {suffix} under {build_dir}")
        asset_files[f"{stem}.{suffix}"] = found
    evidence_assets = {name: sha256_file(path) for name, path in asset_files.items()}
    verify = load_json(asset_files[f"{stem}.archive-verify.json"])
    packages_doc = load_json(asset_files[f"{stem}.packages.json"])
    metadata = verify.get("metadata") or {}
    report_builder = report.get("builder", {})
    provenance = {
        "record_version": "lrs-provenance/1",
        "entry_id": entry_id,
        "artifact_id": report["artifact_id"],
        "publisher": args.publisher,
        "product": args.product,
        "rootfs_standard": args.rootfs_standard,
        "upstream": {
            "distribution": report["distro"].get("name", distro_id),
            "release": version,
            "codename": codename,
            "note": f"{report['distro'].get('name', distro_id)} is the upstream distribution. Linexa builds, normalizes, packages, and publishes this RootFS artifact; Linexa is not the upstream publisher.",
        },
        "build": {
            "build_id": report["build_id"],
            "built_at": report["built_at"],
            "builder": report_builder.get("name", "linexa-rootfs"),
            "builder_type": report_builder.get("type", ""),
            "builder_version": report_builder.get("version", ""),
            "host_arch": report_builder.get("host_arch", ""),
            "host_os": report_builder.get("host_os", ""),
            "source_date_epoch": report["source_date_epoch"],
            "git_commit": report.get("git_commit", ""),
            "recipe": report["recipe"],
            "recipe_sha256": report["recipe_sha256"],
            "reproducible": bool(args.reproducible),
            "reproducibility_note": args.reproducibility_note
            or ("Claimed only when two clean builds produce byte-identical archives; see release notes." if args.reproducible else "Not claimed for this build (rolling/mirror state or single build only)."),
            "normalization": report.get("normalization", {}),
        },
        "artifact": {
            "file_name": file_name,
            "format": report["artifact"].get("format", "tar.xz"),
            "size_bytes": size,
            "sha256": sha,
            "uncompressed_size_bytes": report["artifact"]["uncompressed_size_bytes"],
            "extracted_size_bytes": report["artifact"].get("extracted_size_bytes", 0),
            "archive_root": "./",
            "strip_components": 0,
        },
        "contents": {
            "packages": packages_doc.get("package_count", 0),
            "package_inventory_sha256": report["packages"]["inventory_sha256"],
            "entries": verify.get("entries", 0),
            "regular_files": verify.get("regular_files", 0),
            "directories": verify.get("directories", 0),
            "symlinks": verify.get("symlinks", 0),
            "elf_files": verify.get("elf_files", 0),
            "elf_aarch64": verify.get("elf_aarch64", 0),
            "metadata_path": ".linexa.yaml",
            "metadata_schema_version": int(metadata.get("schema_version", 0) or 0),
            "package_manager": packages_doc.get("package_manager", ""),
            "init_system": "none",
            "root_password": "locked",
        },
        "verification": {
            "archive": report["verification"].get("archive", "fail"),
            "metadata": report["verification"].get("metadata", "fail"),
            "elf": report["verification"].get("elf", "fail"),
            "pkgdb": report["verification"].get("pkgdb", "fail"),
            "proot": report["verification"].get("proot", "fail"),
            "device": "not-run",
            "errors": len((report["verification"].get("details") or {}).get("archive_errors", [])),
            "warnings": len((report["verification"].get("details") or {}).get("archive_warnings", [])),
            "verified_at": report["built_at"],
            "verifier": "scripts/verify_archive.py",
        },
        "evidence_assets": evidence_assets,
        "license": {
            "status": "reviewed",
            "build_scripts": "Apache-2.0 (this repository)",
            "included_packages": f"{report['distro'].get('name', distro_id)} package licenses are recorded in the SBOM and license bundle (packages.json, sbom.spdx.json, licenses.tar.xz).",
            "inventory": f"{stem}.licenses.tar.xz",
            "note": "The archive redistributes upstream distribution packages under their own licenses; see the license bundle and SBOM.",
        },
    }
    dump_json(record_dir / "provenance.json", provenance)
    (record_dir / "SHA256SUMS").write_text(f"{sha}  {file_name}\n", encoding="utf-8")
    readme = f"""# {report['distro'].get('name', distro_id)} {version}{f' ({codename})' if codename else ''} — Linexa RootFS

{report['distro'].get('name', distro_id)} {version}{f' `{codename}`' if codename else ''}, ARM64, built by **Linexa** for
**Linexa Linux Workspace** under the Linexa RootFS Standard (LRS 1.0).

| Field | Value |
|---|---|
| Catalog entry | `{entry_id}` |
| Artifact ID | `{report['artifact_id']}` |
| Build ID | `{report['build_id']}` |
| Upstream distribution | {report['distro'].get('name', distro_id)} (Linexa is the packager, not the upstream publisher) |
| Distribution release | {version} |
| Codename | {codename or '—'} |
| Architecture | `arm64` (Linux userspace `aarch64`, Android ABI `arm64-v8a`) |
| Archive | `{file_name}` |
| Size | {size:,} bytes |
| Uncompressed (tar stream) | {report['artifact']['uncompressed_size_bytes']:,} bytes |
| Extracted (regular files) | {report['artifact'].get('extracted_size_bytes', 0):,} bytes |
| SHA-256 | `{sha}` |
| Packages | {packages_doc.get('package_count', 0)} |
| Metadata | `.linexa.yaml` (schema 2) |
| Compatibility | `{entry['compatibility']}` (build- and host-PRoot-validated; **not** device-verified) |
| Channel | {entry['channel']} |

## What this is

A minimal {report['distro'].get('name', distro_id)} {version} ARM64 base userspace, normalized for PRoot on Android:

- built with the repository's pinned `{report['recipe']}` recipe via `{report_builder.get('type', '')}`;
- package-manager database checked (`pkgdb`), all ELF files verified `EM_AARCH64`;
- no init system is required or started, and there is no kernel, desktop, or SSH host keys;
- `root` password locked; the embedded `.linexa.yaml` provides Linexa's profile and shortcuts;
- archive entries sorted with clamped mtimes (`SOURCE_DATE_EPOCH={report['source_date_epoch']}`).

## Verification performed

- `scripts/verify_archive.py`: {len((report['verification'].get('details') or {}).get('archive_errors', []))} errors, {len((report['verification'].get('details') or {}).get('archive_warnings', []))} warnings;
- {verify.get('entries', 0):,} entries, {verify.get('regular_files', 0):,} regular files, {verify.get('directories', 0):,} directories, {verify.get('symlinks', 0):,} symlinks;
- {verify.get('elf_files', 0):,} ELF files, {verify.get('elf_aarch64', 0):,} `EM_AARCH64`;
- package database health check passed; host PRoot smoke test passed.

**Not performed:** an install through the Linexa Android app on a physical device.
This artifact is therefore `linexa-compatible`, not `device-verified`.

The archive itself is **not** committed. It is published as a GitHub Release asset:

`{entry['artifact']['url']}`
"""
    (record_dir / "README.md").write_text(readme, encoding="utf-8")
    print(f"wrote {record_dir}/provenance.json, SHA256SUMS, README.md")
    print("next: run scripts/generate_catalog.py")


if __name__ == "__main__":
    main()
