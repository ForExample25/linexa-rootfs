"""Semantic rules for `lrs-catalog/1` documents and artifact records.

`spec/lrs-catalog.schema.json` pins the JSON *shape*. This module pins the rules a
shape alone cannot express — the ones the Android parser also enforces, so a
catalog that passes here is one the app can actually install from:

* every installable entry declares an immutable HTTPS release asset URL;
* `entry_id` is unique per selectable row, while `distro.id` stays the canonical
  distribution family (`debian` for both Debian 12 and Debian 13);
* digests are lowercase 64-character hex and sizes are positive;
* a non-draft entry is `published_at`-stamped and its URL filename matches
  `artifact.file_name`;
* no placeholder hosts (`example.invalid`, `localhost`) are ever published.

Only the Python standard library is required; `jsonschema` adds stricter shape
validation when installed.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
ENTRY_ID_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{2,127}$")
DISTRO_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
FILE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
MIN_APP_VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+(\.[0-9]+)?$")
HTTPS_RE = re.compile(r"^https://[^\s]+$")

SCHEMA_VERSION = "lrs-catalog/1"
SUPPORTED_FORMATS = {"tar.xz", "tar.zst", "tar.gz", "tar"}
SUPPORTED_ARCHITECTURES = {"arm64"}
INSTALLABLE_COMPATIBILITY = {"linexa-compatible", "device-verified"}
KNOWN_COMPATIBILITY = {"experimental", "build-validated"} | INSTALLABLE_COMPATIBILITY
CHANNELS = {"experimental", "stable"}
PLACEHOLDER_HOSTS = ("example.invalid", "example.com", "localhost", "127.0.0.1")
MAX_ASSET_BYTES = 2 * 1024 * 1024 * 1024


def looks_like_url(value: str) -> bool:
    return bool(HTTPS_RE.match(value))


def is_placeholder_url(value: str) -> bool:
    lowered = value.lower()
    return any(host in lowered for host in PLACEHOLDER_HOSTS)


def check_artifact(record: Any, *, expected_entry: str | None = None) -> list[str]:
    """Return one problem string per violated rule. Empty means acceptable."""
    problems: list[str] = []
    if not isinstance(record, dict):
        return ["artifact record is not a JSON object"]

    entry_id = record.get("entry_id")
    if not isinstance(entry_id, str) or not ENTRY_ID_RE.match(entry_id):
        problems.append(f"entry_id {entry_id!r} is not a URL-safe catalog entry id")
    elif expected_entry and entry_id != expected_entry:
        problems.append(f"entry_id '{entry_id}' does not match directory '{expected_entry}'")

    artifact_id = record.get("artifact_id")
    if not isinstance(artifact_id, str) or not ENTRY_ID_RE.match(artifact_id):
        problems.append(f"artifact_id {artifact_id!r} is not URL-safe")

    distro = record.get("distro") or {}
    distro_id = distro.get("id")
    if not isinstance(distro_id, str) or not DISTRO_ID_RE.match(distro_id):
        problems.append(f"distro.id {distro_id!r} is not a canonical distribution family id")
    family = distro.get("family")
    if family is not None and family != distro_id:
        problems.append(f"distro.family '{family}' must equal distro.id '{distro_id}'")
    if not isinstance(distro.get("name"), str) or not distro.get("name", "").strip():
        problems.append("distro.name is blank")

    release = record.get("release") or {}
    if not isinstance(release.get("version"), str) or not release.get("version", "").strip():
        problems.append("release.version is blank")

    architecture = record.get("architecture")
    if architecture not in SUPPORTED_ARCHITECTURES:
        problems.append(f"architecture {architecture!r} is not arm64")

    channel = record.get("channel")
    if channel not in CHANNELS:
        problems.append(f"channel {channel!r} is not one of {sorted(CHANNELS)}")

    compatibility = record.get("compatibility")
    if compatibility not in KNOWN_COMPATIBILITY:
        problems.append(f"compatibility {compatibility!r} is not a known level")

    if not isinstance(record.get("publisher"), str) or not record.get("publisher", "").strip():
        problems.append("publisher is blank")
    if not isinstance(record.get("description"), str) or not record.get("description", "").strip():
        problems.append("description is blank")

    artifact = record.get("artifact") or {}
    file_name = artifact.get("file_name")
    if not isinstance(file_name, str) or not FILE_NAME_RE.match(file_name):
        problems.append(f"artifact.file_name {file_name!r} is not a safe file name")

    url = artifact.get("url")
    if not isinstance(url, str) or not looks_like_url(url):
        problems.append(f"artifact.url {url!r} is not HTTPS")
    elif is_placeholder_url(url):
        problems.append(f"artifact.url {url!r} is a placeholder, not a published asset")
    elif file_name and not url.endswith("/" + file_name):
        problems.append(f"artifact.url does not end with artifact.file_name '{file_name}'")

    if artifact.get("format") not in SUPPORTED_FORMATS:
        problems.append(f"artifact.format {artifact.get('format')!r} is unsupported")

    size = artifact.get("size_bytes")
    if not isinstance(size, int) or not (1 <= size <= MAX_ASSET_BYTES):
        problems.append(f"artifact.size_bytes {size!r} is outside 1..{MAX_ASSET_BYTES}")

    uncompressed = artifact.get("uncompressed_size_bytes")
    if not isinstance(uncompressed, int) or uncompressed <= 0:
        problems.append("artifact.uncompressed_size_bytes must be a positive integer")

    sha256 = artifact.get("sha256")
    if not isinstance(sha256, str) or not SHA256_RE.match(sha256):
        problems.append("artifact.sha256 is not a lowercase 64-character hex digest")

    if artifact.get("strip_components") != 0:
        problems.append("artifact.strip_components must be 0")
    if artifact.get("archive_root") not in (".", "./"):
        problems.append("artifact.archive_root must be '.' or './'")

    linexa = record.get("linexa") or {}
    if linexa.get("metadata_path") != ".linexa.yaml":
        problems.append("linexa.metadata_path must be .linexa.yaml")
    if linexa.get("checksum_required") is not True:
        problems.append("linexa.checksum_required must be true")
    min_app = linexa.get("min_app_version")
    if not isinstance(min_app, str) or not MIN_APP_VERSION_RE.match(min_app):
        problems.append(f"linexa.min_app_version {min_app!r} is not dotted numeric")

    provenance = record.get("provenance") or {}
    if not provenance.get("build_id"):
        problems.append("provenance.build_id is missing")
    if not provenance.get("recipe"):
        problems.append("provenance.recipe is missing")
    if not provenance.get("built_at"):
        problems.append("provenance.built_at is missing")
    for key in ("build_report_url", "sbom_url", "licenses_url"):
        value = provenance.get(key)
        if not isinstance(value, str) or not looks_like_url(value):
            problems.append(f"provenance.{key} is not HTTPS")
        elif is_placeholder_url(value):
            problems.append(f"provenance.{key} is a placeholder URL")

    draft = bool(record.get("draft", False))
    if not draft and not record.get("published_at"):
        problems.append("a non-draft artifact must declare published_at")

    if compatibility == "device-verified" and not record.get("verified_devices"):
        problems.append("device-verified requires at least one verified_devices entry")

    return problems


def check_catalog(document: Any) -> list[str]:
    """Validate a whole catalog document. Returns one problem per violation."""
    problems: list[str] = []
    if not isinstance(document, dict):
        return ["catalog is not a JSON object"]

    if document.get("schema_version") != SCHEMA_VERSION:
        problems.append(f"schema_version {document.get('schema_version')!r} is not {SCHEMA_VERSION}")

    artifacts = document.get("artifacts")
    if not isinstance(artifacts, list):
        return problems + ["artifacts is not an array"]

    seen_entry: dict[str, int] = {}
    seen_artifact: dict[str, int] = {}
    seen_file: dict[str, int] = {}
    seen_url: dict[str, int] = {}
    seen_release: dict[tuple[str, str], int] = {}

    for index, record in enumerate(artifacts):
        problems.extend(
            f"artifacts[{index}]: {problem}" for problem in check_artifact(record)
        )
        if not isinstance(record, dict):
            continue
        entry = record.get("entry_id") or (record.get("distro") or {}).get("id")
        artifact_id = record.get("artifact_id")
        artifact = record.get("artifact") or {}
        for value, seen, label in (
            (entry, seen_entry, "entry_id"),
            (artifact_id, seen_artifact, "artifact_id"),
            (artifact.get("file_name"), seen_file, "artifact.file_name"),
            (artifact.get("url"), seen_url, "artifact.url"),
        ):
            if not isinstance(value, str):
                continue
            if value in seen:
                problems.append(
                    f"duplicate {label} '{value}' at artifacts[{seen[value]}] and artifacts[{index}]"
                )
            else:
                seen[value] = index
        release_key = (
            str((record.get("distro") or {}).get("id")),
            str((record.get("release") or {}).get("version")),
        )
        if release_key in seen_release:
            problems.append(
                f"duplicate distribution release {release_key[0]} {release_key[1]} "
                f"at artifacts[{seen_release[release_key]}] and artifacts[{index}]"
            )
        else:
            seen_release[release_key] = index

    return problems


def check_dist_records_match_catalog(dist_root: Path, document: dict) -> list[str]:
    """Every catalog entry must be exactly its `dist/<entry>/artifact.json` record."""
    problems: list[str] = []
    catalog_by_entry = {
        record.get("entry_id"): record
        for record in document.get("artifacts", [])
        if isinstance(record, dict)
    }
    record_dirs = sorted(
        path for path in dist_root.iterdir() if path.is_dir() and (path / "artifact.json").is_file()
    )
    for path in record_dirs:
        record = __import__("json").loads((path / "artifact.json").read_text(encoding="utf-8"))
        entry = record.get("entry_id")
        if entry not in catalog_by_entry:
            problems.append(f"{path}: entry '{entry}' is missing from the catalog")
            continue
        if catalog_by_entry[entry] != record:
            problems.append(f"{path}: record differs from catalog entry '{entry}'")
    for entry in catalog_by_entry:
        if entry not in {p.name for p in record_dirs}:
            problems.append(f"catalog entry '{entry}' has no dist/<entry>/artifact.json record")
    return problems
