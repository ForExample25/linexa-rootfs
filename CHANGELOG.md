# Changelog

Notable changes to this repository and to published Linexa RootFS artifacts.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); released
artifacts are immutable, so an entry that is corrected in place says so.

## [Unreleased]

Nothing yet.

## [lrs-2027.01.01] — 2027-01-01

Second public Linexa RootFS release, expanding the catalog from two Debian artifacts
to six artifacts across five distribution families. All six are `linexa-compatible`.

### Added

- Unified builder `scripts/build_rootfs.py` and shared build context
  `scripts/lib/buildctx.py` supporting five native bootstrap builders:
  `debootstrap` (Debian), `ubuntu-base` (Ubuntu), `alpine` (Alpine minirootfs),
  `archlinux` (Arch Linux ARM dependency-closure minimization), and `fedora`
  (Fedora Minimal Container OCI layer + DNF5).
- New recipes and catalog entries:
  - `dist/ubuntu-24.04-noble/` — Ubuntu 24.04 LTS (`noble`), artifact
    `ubuntu-24.04-arm64-20270101-ubuntu-1`, 18,307,152 bytes, 93 packages,
    SHA-256 `3b337a3872f3dc55298d011d5ac8236a7396e39553270adc2cedd2ec3110fdb4`.
  - `dist/alpine-3.25.1/` — Alpine Linux 3.25.1, artifact
    `alpine-3.25.1-arm64-20270101-alpine-1`, 3,235,440 bytes, 17 packages,
    SHA-256 `18e3974fabcf9b7e0aeb00e971af7e48863fb136fc6e63df878c3abd0af211b6`.
  - `dist/archlinux-rolling/` — Arch Linux ARM rolling, artifact
    `archlinux-rolling-arm64-20270101-arch-1`, 70,660,276 bytes, 114 packages,
    SHA-256 `5adfdc4878b1321bf2a4b12e1cf727054ce0c6363645ce77d1fc481d56cec7bf`.
  - `dist/fedora-45/` — Fedora Linux 45, artifact
    `fedora-45-arm64-20270101-fedora-1`, 27,835,512 bytes, 112 packages,
    SHA-256 `f0bb480cacc5aff98adfded5730012ce8b3da083d1034d0045026863e546c6eb`.
- Refreshed Debian entries in `dist/debian-12-bookworm/` and
  `dist/debian-13-trixie/`, superseding the `lrs-2026.12.15` artifacts:
  - Debian 12: `debian-12-bookworm-arm64-20270101-debian12-1`, 29,069,884 bytes,
    94 packages, SHA-256 `7f6fd2745be9b2bed01525649bb0c69ec6dcd4283b04d35b01e60e90a89190dd`.
  - Debian 13: `debian-13-trixie-arm64-20270101-debian13-1`, 28,693,972 bytes,
    84 packages, SHA-256 `717f49befd02b4337376dc48ae273cf16ca9c0f9d9fb92276efb315aa5ea8f3d`.
- `tests/functional_pm.py` — optional host-PRoot package-manager install/remove
  checks for all six artifacts.
- Build evidence `manifest.json` (`lrs-manifest/1`), generalized RPM/DNF and
  multi-manager SBOM/license generation, and per-entry `provenance.json`/`README.md`/
  `SHA256SUMS` generation in `scripts/update_catalog.py`.
- Release notes `docs/releases/lrs-2027.01.01.md`.

### Changed

- `scripts/build_debian.sh` now delegates to the unified builder while preserving the
  Debian wrapper interface.
- Normalization and ownership handling generalized across distros (group ids resolved
  from each rootfs's `/etc/group`, L2S canonical-name selection for RPM hardlinks,
  package-manager cache/log cleanup, shadow-date normalization).
- `scripts/update_catalog.py` writes full entry records from the real build report and
  evidence, records inherited `supersedes`, uses builder-derived `source.notes`, and
  supports `--source-notes`/`--source-kind`.
- `spec/lrs-recipe.schema.json` extended for all five builder types.
- `docs/BUILD_STANDARD.md`, `docs/TESTING.md`, `docs/APP_INTEGRATION.md`,
  `docs/ADDING_NEW_ROOTFS.md`, and `README.md` updated for the multi-distro catalog.
- Build workflow expanded to a six-artifact matrix using `scripts/build_rootfs.py`.

### Verification

- `scripts/verify_archive.py`: **0 errors, 0 warnings** on all six archives.
- Archive verification and ELF checks: all ELF files `EM_AARCH64`; package databases
  (`dpkg/apt`, `apk`, `pacman`, `rpm/dnf5`) checked.
- Host PRoot smoke tests passed for all six extracted archives.
- Host PRoot functional package-manager install/remove tests passed for all six
  distros (`apk`, `pacman`, `apt` ×3, `dnf`).
- `python3 tests/run_tests.py`, `python3 scripts/validate_catalog.py`,
  `python3 scripts/generate_catalog.py --check`, and per-entry
  `python3 scripts/validate_artifact.py` with archive + evidence all pass.
- Site-specific clean rebuild comparisons were not run; byte reproducibility is not
  claimed for this release (live mirrors / rolling Arch / single build per artifact).

### Not done

- **No device acceptance run.** None of the six artifacts was installed through the
  Linexa app on a physical Android device. All entries are `linexa-compatible`, not
  `device-verified`; `verified_devices` is empty.
- The Linexa app-side catalog consumer has an updated published-catalog snapshot test,
  but a freshly built release APK has not been run on a device.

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
