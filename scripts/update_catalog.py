#!/usr/bin/env python3
"""Create or update a per-artifact record in `dist/<entry-id>/artifact.json`.

`dist/<entry-id>/artifact.json` is the source of truth for one selectable catalog
row. This script builds that record from a local build report and the real archive
file, so the digest and size are measured, never typed. It writes a **draft** by
default and never uploads, publishes, or edits `catalog/catalog.json` — run
`scripts/generate_catalog.py` afterwards to regenerate the catalog from the
records.

Base URL convention (release assets are flat, one release per publication):

    --base-url https://github.com/OWNER/linexa-rootfs/releases/download/lrs-2026.12.15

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

DISTRO_NAMES = {"debian": "Debian GNU/Linux"}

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
    args = parser.parse_args()

    report = load_json(args.build_report)
    artifact = args.artifact.resolve()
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
            "rolling": False,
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
            "build_id": report["build_id"],
            "built_at": report["built_at"],
            "source_date_epoch": report["source_date_epoch"],
            "builder": report["builder"]["name"],
            "package_count": report["packages"]["count"],
            "package_inventory_sha256": report["packages"]["inventory_sha256"],
            "sbom_url": f"{base}/{stem}.sbom.spdx.json",
            "licenses_url": f"{base}/{stem}.licenses.tar.xz",
            "build_report_url": f"{base}/{stem}.build-report.json",
        },
        "source": {
            "kind": "built-from-source",
            "urls": [s["url"] for s in report.get("sources", []) if s.get("url")],
            "notes": "Built from official upstream sources by the linexa-rootfs recipe.",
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
    print(f"next: write {record_dir}/SHA256SUMS, then run scripts/generate_catalog.py")


if __name__ == "__main__":
    main()
