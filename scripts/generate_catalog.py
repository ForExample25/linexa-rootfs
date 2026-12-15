#!/usr/bin/env python3
"""Generate catalog/catalog.json from the committed per-artifact records.

`dist/<entry-id>/artifact.json` is the source of truth for one artifact. This
script assembles them into the single document the Linexa app fetches. It is
deterministic given the same records: artifacts are sorted by entry id and the
document is written with stable key order and a two-space indent.

Usage:
    python3 scripts/generate_catalog.py                 # write the catalog
    python3 scripts/generate_catalog.py --check         # exit 1 if out of date
    python3 scripts/generate_catalog.py --catalog PATH  # write elsewhere

This script performs no network operations. Publishing is a separate, explicit
step (scripts/publish_release.sh).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from lrs import ROOT, die, dump_json, load_json  # noqa: E402

DEFAULT_CATALOG = ROOT / "catalog" / "catalog.json"
DEFAULT_DIST = ROOT / "dist"

CATALOG_NOTES = (
    "Published Linexa RootFS catalog. Entries are generated from "
    "dist/<entry-id>/artifact.json by scripts/generate_catalog.py. Every artifact "
    "URL points at an immutable GitHub Release asset; every SHA-256 is the digest "
    "of that exact asset. Draft entries are not installable."
)


def record_paths(dist_root: Path) -> list[Path]:
    return sorted(
        path / "artifact.json"
        for path in dist_root.iterdir()
        if path.is_dir() and (path / "artifact.json").is_file()
    )


def build_catalog(dist_root: Path, catalog_version: str, generated_at: str) -> dict:
    entries: list[dict] = []
    seen_entry_ids: dict[str, str] = {}
    seen_artifact_ids: dict[str, str] = {}
    seen_file_names: dict[str, str] = {}
    seen_urls: dict[str, str] = {}

    for path in record_paths(dist_root):
        record = load_json(path)
        entry_id = record.get("entry_id") or record.get("distro", {}).get("id")
        if not entry_id:
            die(f"{path}: missing entry_id")
        artifact_id = record.get("artifact_id")
        if not artifact_id:
            die(f"{path}: missing artifact_id")
        file_name = record.get("artifact", {}).get("file_name")
        url = record.get("artifact", {}).get("url")
        if not file_name or not url:
            die(f"{path}: missing artifact.file_name or artifact.url")

        for value, seen, label in (
            (entry_id, seen_entry_ids, "entry_id"),
            (artifact_id, seen_artifact_ids, "artifact_id"),
            (file_name, seen_file_names, "artifact.file_name"),
            (url, seen_urls, "artifact.url"),
        ):
            previous = seen.get(value)
            if previous is not None:
                die(f"duplicate {label} '{value}' in {previous} and {path}")
            seen[value] = str(path)

        record.setdefault("entry_id", entry_id)
        entries.append(record)

    entries.sort(key=lambda item: item["entry_id"])
    return {
        "schema_version": "lrs-catalog/1",
        "catalog_version": catalog_version,
        "spec_version": "1.0.0",
        "generated_at": generated_at,
        "notes": CATALOG_NOTES,
        "artifacts": entries,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--dist", type=Path, default=DEFAULT_DIST)
    parser.add_argument("--catalog-version", default=None)
    parser.add_argument("--generated-at", default=None)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Do not write; exit 1 when the committed catalog differs from the records.",
    )
    args = parser.parse_args()

    existing = load_json(args.catalog) if args.catalog.is_file() else {}
    catalog_version = args.catalog_version or existing.get("catalog_version") or "1.0.0"
    generated_at = args.generated_at or existing.get("generated_at") or "1970-01-01T00:00:00Z"

    document = build_catalog(args.dist, catalog_version, generated_at)

    if args.check:
        if not args.catalog.is_file():
            die(f"{args.catalog} does not exist; run scripts/generate_catalog.py")
        if load_json(args.catalog) != document:
            die(
                f"{args.catalog} is out of date with dist/*/artifact.json; "
                "run scripts/generate_catalog.py and commit the result"
            )
        print(f"catalog is up to date: {args.catalog} ({len(document['artifacts'])} artifact(s))")
        return

    dump_json(args.catalog, document)
    print(f"wrote {args.catalog} ({len(document['artifacts'])} artifact(s))")


if __name__ == "__main__":
    main()
