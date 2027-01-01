#!/usr/bin/env python3
"""Validate one published artifact record and, when available, its archive.

Given `dist/<entry-id>/` (or a path to its `artifact.json`), this checks:

* the catalog rules for that entry (`scripts/lib/catalog_rules.py`);
* that `provenance.json` agrees with `artifact.json` on entry id, artifact id,
  build id, size, and SHA-256;
* that `SHA256SUMS` carries exactly the archive digest from `artifact.json`;
* that the recorded evidence assets hash to the values in `provenance.json`
  (when the build directory or a staged release directory is supplied);
* optionally, that a real archive file has the recorded size and SHA-256.

It never extracts or modifies an archive and never touches the network.

Usage:
    python3 scripts/validate_artifact.py dist/debian-13-trixie-arm64
    python3 scripts/validate_artifact.py dist/debian-13-trixie-arm64 \
        --archive build/debian-13-.../debian-13-trixie-arm64.tar.xz \
        --evidence-dir build/debian-13-...
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from catalog_rules import check_artifact  # noqa: E402
from lrs import die, load_json, sha256_file  # noqa: E402

EVIDENCE_SOURCES = {
    "archive-verify.json": ("evidence/archive-verify.json",),
    "build-report.json": ("build-report.json",),
    "manifest.json": ("manifest.json", "evidence/manifest.json"),
    "packages.json": ("packages.json", "evidence/packages.json"),
    "sbom.spdx.json": ("sbom.spdx.json", "evidence/sbom.spdx.json"),
    "licenses.tar.xz": ("licenses.tar.xz", "evidence/licenses.tar.xz"),
}


def parse_sums(path: Path) -> dict[str, str]:
    sums: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        digest, _, name = line.partition("  ")
        if not name:
            digest, _, name = line.partition(" ")
        if digest and name:
            sums[name.strip()] = digest.strip().lower()
    return sums


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("record", type=Path, help="dist/<entry>/ or dist/<entry>/artifact.json")
    parser.add_argument("--archive", type=Path, default=None, help="Verify this archive file")
    parser.add_argument(
        "--evidence-dir",
        type=Path,
        default=None,
        help="Build or staged-release directory holding build-report.json and evidence/",
    )
    args = parser.parse_args()

    record_dir = args.record if args.record.is_dir() else args.record.parent
    artifact_json = record_dir / "artifact.json"
    provenance_json = record_dir / "provenance.json"
    sums_path = record_dir / "SHA256SUMS"
    for required in (artifact_json, provenance_json, sums_path):
        if not required.is_file():
            die(f"missing required record file: {required}")

    record = load_json(artifact_json)
    provenance = load_json(provenance_json)
    problems = check_artifact(record, expected_entry=record_dir.name)

    artifact = record.get("artifact", {})
    file_name = artifact.get("file_name", "")
    sha256 = artifact.get("sha256", "")
    size = artifact.get("size_bytes")

    if provenance.get("entry_id") != record.get("entry_id"):
        problems.append("provenance.entry_id does not match artifact.json")
    if provenance.get("artifact_id") != record.get("artifact_id"):
        problems.append("provenance.artifact_id does not match artifact.json")
    if provenance.get("artifact", {}).get("sha256") != sha256:
        problems.append("provenance.artifact.sha256 does not match artifact.json")
    if provenance.get("artifact", {}).get("size_bytes") != size:
        problems.append("provenance.artifact.size_bytes does not match artifact.json")
    if provenance.get("build", {}).get("build_id") != record.get("provenance", {}).get("build_id"):
        problems.append("provenance.build.build_id does not match artifact.json provenance.build_id")

    sums = parse_sums(sums_path)
    if file_name not in sums:
        problems.append(f"SHA256SUMS has no entry for '{file_name}'")
    elif sums[file_name] != sha256:
        problems.append(
            f"SHA256SUMS digest {sums[file_name]} does not match artifact.sha256 {sha256}"
        )

    evidence_assets = provenance.get("evidence_assets", {})
    archive_asset = evidence_assets.get(file_name)
    if archive_asset is not None and archive_asset != sha256:
        problems.append("provenance.evidence_assets archive digest does not match artifact.sha256")

    if args.evidence_dir is not None:
        archive_stem = file_name
        for suffix in (".tar.xz", ".tar.zst", ".tar.gz", ".tar"):
            if archive_stem.endswith(suffix):
                archive_stem = archive_stem[: -len(suffix)]
                break
        for asset, digest in evidence_assets.items():
            if asset == file_name:
                continue
            suffix = asset
            if archive_stem and suffix.startswith(archive_stem + "."):
                suffix = suffix[len(archive_stem) + 1 :]
            candidates: list[Path] = []
            for relative in EVIDENCE_SOURCES.get(suffix, (suffix,)):
                candidates.append(args.evidence_dir / relative)
            found = next((path for path in candidates if path.is_file()), None)
            if found is None:
                problems.append(f"evidence source for '{asset}' not found under {args.evidence_dir}")
                continue
            actual = sha256_file(found)
            if actual != digest:
                problems.append(f"{found}: sha256 {actual} does not match recorded {digest}")

    if args.archive is not None:
        if not args.archive.is_file():
            problems.append(f"archive not found: {args.archive}")
        else:
            actual_size = args.archive.stat().st_size
            if actual_size != size:
                problems.append(f"archive size {actual_size} does not match recorded {size}")
            actual_sha = sha256_file(args.archive)
            if actual_sha != sha256:
                problems.append(f"archive sha256 {actual_sha} does not match recorded {sha256}")

    if problems:
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        die(f"{record_dir.name}: {len(problems)} problem(s)")

    print(
        f"{record_dir.name}: OK — {file_name} {size} bytes sha256 {sha256[:16]}… "
        f"({record.get('compatibility')})"
    )


if __name__ == "__main__":
    main()
