# Changelog

Notable changes to this repository and to published Linexa RootFS artifacts.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); released
artifacts are immutable, so an entry that is corrected in place says so.

## [Unreleased]

Nothing yet.

## [lrs-2026.12.15] — 2026-12-15

First public Linexa RootFS Standard (LRS 1.0) release. Two ARM64 artifacts, both
`linexa-compatible`.

### Added

- `catalog/catalog.json` — machine-readable `lrs-catalog/1` document served from
  `main` at
  `https://raw.githubusercontent.com/ForExample25/linexa-rootfs/main/catalog/catalog.json`.
- `dist/debian-12-bookworm/` — Debian 12 (`bookworm`) ARM64 artifact
  `debian-12-bookworm-arm64-20261211-debian12-repro-6`, 36,888,720 bytes,
  98 packages.
- `dist/debian-13-trixie/` — Debian 13 (`trixie`) ARM64 artifact
  `debian-13-trixie-arm64-20261211-debian13-repro-10`, 36,655,644 bytes,
  88 packages.
- `entry_id` field in `lrs-catalog/1` — a unique selectable catalog row, distinct from
  the canonical `distro.id` family. Two Debian releases are now two independent
  entries instead of one overwriting the other.
- Optional catalog fields: `description`, `publisher`, `product`, `rootfs_standard`,
  `compatibility_notes`, `distro.family`. Additive; older consumers ignore them.
- `scripts/generate_catalog.py` — the catalog is generated from
  `dist/<entry-id>/artifact.json` records, with `--check` for CI drift detection.
- `scripts/validate_catalog.py`, `scripts/validate_artifact.py`,
  `scripts/verify_checksums.sh` — offline validation of the catalog, of one record
  against its archive and evidence, and of every published digest.
- `scripts/publish_release.sh` — the single upload path. Stages archives plus
  name-prefixed evidence, re-verifies size and SHA-256 against the catalog, and refuses
  to replace an existing tag.
- `standard/` — the normative index plus `CATALOG_SCHEMA.md`, `METADATA_SCHEMA.md`,
  `COMPATIBILITY_LEVELS.md`, `RELEASE_POLICY.md`, and `LRS_STANDARD.md`.
- `docs/ADDING_NEW_ROOTFS.md`, `docs/TROUBLESHOOTING.md`, and a manual
  `release-check` workflow that verifies published assets without publishing.
- `PublicationRecordTests` — pins the records, the generated catalog, immutable
  release-URL shape, checksums, and that no entry is claimed `device-verified`.

### Changed

- `scripts/update_catalog.py` now writes `dist/<entry-id>/artifact.json` (a draft by
  default) instead of editing `catalog/catalog.json` directly, and name-prefixes
  evidence URLs.
- `scripts/verify_checksums.sh` resolves archives by the record's `artifact_id` and
  ignores dated staging directories, so a stale build can no longer produce a false
  mismatch or a false pass.
- `spec/lrs-catalog.schema.json` accepts the new optional fields.

### Verification

- `scripts/verify_archive.py`: **0 errors, 0 warnings** on both archives — structure,
  `.linexa.yaml` (schema 2), `EM_AARCH64` ELF check, `dpkg --audit`, `apt-get check`,
  PRoot smoke test, host-path scan.
- `xz -t` and a full tar walk on both archives.
- SHA-256 and byte size recomputed from the exact files published.
- `python3 tests/run_tests.py` green; catalog validated offline and regenerated
  byte-identically.

### Not done

- **No device acceptance run.** Neither artifact was installed through the Linexa app
  on a physical Android device. Both entries are `linexa-compatible`, not
  `device-verified`; `verified_devices` is empty.
- The Linexa app-side catalog switch, per-entry picker, and size enforcement are
  separate work tracked in the app repository.
