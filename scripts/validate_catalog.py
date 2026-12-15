#!/usr/bin/env python3
"""Validate the published LRS catalog and its per-artifact records.

Checks, in order:

1. shape against `spec/lrs-catalog.schema.json` (when `jsonschema` is installed);
2. the semantic rules in `scripts/lib/catalog_rules.py` — the same rules the
   Linexa Android parser enforces;
3. that every entry is byte-for-byte the committed `dist/<entry>/artifact.json`
   record, so the generated catalog cannot drift from the reviewed records.

This is an offline check. `--verify-urls` additionally performs an HTTPS HEAD
request per asset URL and is meant for release-time verification, not CI.

Usage:
    python3 scripts/validate_catalog.py
    python3 scripts/validate_catalog.py --catalog catalog/catalog.json --verify-urls
"""
from __future__ import annotations

import argparse
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from catalog_rules import (  # noqa: E402
    check_catalog,
    check_dist_records_match_catalog,
)
from lrs import ROOT, SPEC_DIR, die, load_json  # noqa: E402


def schema_problems(document: dict) -> list[str]:
    try:
        import jsonschema
    except ImportError:
        print("note: jsonschema is not installed; shape validation skipped", file=sys.stderr)
        return []
    schema_path = SPEC_DIR / "lrs-catalog.schema.json"
    schema = load_json(schema_path)
    validator = jsonschema.Draft202012Validator(schema)
    return [
        f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}: {error.message}"
        for error in sorted(validator.iter_errors(document), key=lambda e: list(e.absolute_path))
    ]


def url_problems(document: dict) -> list[str]:
    problems: list[str] = []
    for record in document.get("artifacts", []):
        entry = record.get("entry_id", "?")
        url = (record.get("artifact") or {}).get("url")
        if not url:
            continue
        request = urllib.request.Request(url, method="HEAD")
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                if response.status != 200:
                    problems.append(f"{entry}: HEAD {url} returned HTTP {response.status}")
        except urllib.error.HTTPError as error:
            problems.append(f"{entry}: HEAD {url} returned HTTP {error.code}")
        except Exception as error:  # noqa: BLE001 - report any transport failure verbatim
            problems.append(f"{entry}: HEAD {url} failed: {error}")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", type=Path, default=ROOT / "catalog" / "catalog.json")
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    parser.add_argument(
        "--verify-urls",
        action="store_true",
        help="Also HEAD every artifact URL (release-time network check).",
    )
    args = parser.parse_args()

    if not args.catalog.is_file():
        die(f"catalog not found: {args.catalog}")
    document = load_json(args.catalog)

    problems = schema_problems(document)
    problems += check_catalog(document)
    problems += check_dist_records_match_catalog(args.dist, document)
    if args.verify_urls:
        problems += url_problems(document)

    if problems:
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        die(f"catalog validation failed with {len(problems)} problem(s)")

    entries = document.get("artifacts", [])
    print(f"catalog OK: {args.catalog}")
    for record in entries:
        artifact = record.get("artifact", {})
        print(
            f"  {record.get('entry_id'):<22} {record.get('release', {}).get('version', '?'):<4} "
            f"{artifact.get('file_name', '?'):<38} {artifact.get('size_bytes', 0):>10} bytes  "
            f"{record.get('compatibility', '?')}"
        )


if __name__ == "__main__":
    main()
