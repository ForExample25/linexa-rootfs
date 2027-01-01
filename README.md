# linexa-rootfs

**Reproducible ARM64 Linux RootFS artifacts for Linexa.**

This repository is the producer side of Linexa’s RootFS pipeline. It builds,
normalizes, verifies, and catalogs Linux userspaces that the Linexa Android app can
download and install under PRoot — without a second installer, without init-system
assumptions, and without weakening the app’s existing security checks.

> **Status: six artifacts published, none device-verified.** Release
> [`lrs-2027.01.01`](https://github.com/ForExample25/linexa-rootfs/releases/tag/lrs-2027.01.01)
> carries ARM64 RootFS archives for Debian 12 `bookworm`, Debian 13 `trixie`,
> Ubuntu 24.04 LTS `noble`, Alpine Linux 3.25.1, Arch Linux ARM `rolling`, and
> Fedora Linux 45. All six are `linexa-compatible`: build, archive, metadata, ELF,
> package-database, and host PRoot checks pass with 0 errors and 0 warnings.
>
> None of the six artifacts has been installed through the Linexa app on a physical
> Android device. They are **not** `device-verified`, and `verified_devices` is empty.
> The device gate and its evidence requirements are in
> [`docs/DEVICE_ACCEPTANCE.md`](docs/DEVICE_ACCEPTANCE.md).

## Why this exists

Linexa’s app originally hardcoded five upstream RootFS sources. That was enough to
install some distributions, but it provided no canonical catalog, no provenance, no
SBOM, no license inventory, no compatibility level, and no way to detect an upstream
URL going away. This repository replaces that supply with a controlled, versioned,
machine-readable channel:

- one unified repository for all distributions,
- one canonical `catalog/catalog.json` consumed by the app,
- pinned recipes and deterministic archive construction,
- normalization that removes PRoot/host build artifacts,
- SHA-256 for every artifact,
- build reports, package inventories, SPDX SBOMs, and license bundles,
- explicit compatibility levels and release channels, and
- tested evidence for every claim.

## Published artifacts

Release [`lrs-2027.01.01`](https://github.com/ForExample25/linexa-rootfs/releases/tag/lrs-2027.01.01):

| Entry | Distribution | Archive | Size (bytes) | Packages | Compatibility |
|---|---|---|---:|---:|---|
| `debian-12-bookworm` | Debian 12 (bookworm) | `debian-12-bookworm-arm64.tar.xz` | 29,069,884 | 94 | `linexa-compatible` |
| `debian-13-trixie` | Debian 13 (trixie) | `debian-13-trixie-arm64.tar.xz` | 28,693,972 | 84 | `linexa-compatible` |
| `ubuntu-24.04-noble` | Ubuntu 24.04 LTS (noble) | `ubuntu-24.04-arm64.tar.xz` | 18,307,152 | 93 | `linexa-compatible` |
| `alpine-3.25.1` | Alpine Linux 3.25.1 | `alpine-3.25.1-arm64.tar.xz` | 3,235,440 | 17 | `linexa-compatible` |
| `archlinux-rolling` | Arch Linux ARM (rolling) | `archlinux-rolling-arm64.tar.xz` | 70,660,276 | 114 | `linexa-compatible` |
| `fedora-45` | Fedora Linux 45 | `fedora-45-arm64.tar.xz` | 27,835,512 | 112 | `linexa-compatible` |

Exact full SHA-256 digests, URLs, package inventories, and build provenance are in
`catalog/catalog.json` and `dist/<entry-id>/`. Debian 12 and Debian 13 are **two
independent catalog entries** in one family (`distro.id: debian`), distinguished by
`entry_id`; the refreshed Debian 12 and Debian 13 builds supersede the artifacts
published in [`lrs-2026.12.15`](https://github.com/ForExample25/linexa-rootfs/releases/tag/lrs-2026.12.15).
The other four entries are the first catalog entries for their distributions.

Each release also ships name-prefixed evidence assets for every artifact:
`<stem>.archive-verify.json`, `<stem>.build-report.json`, `<stem>.manifest.json`,
`<stem>.packages.json`, `<stem>.sbom.spdx.json`, `<stem>.licenses.tar.xz`, plus a
release-level `SHA256SUMS`.

The existing `projects/Rootfs` Debian 13 build is preserved as a reference. It is not
publishable as-is: it contains PRoot `--link2symlink` artifacts, an absolute build-host
path skeleton, no `.linexa.yaml`, and no provenance. See
[`docs/audit/2026-12-10-baseline-audit.md`](docs/audit/2026-12-10-baseline-audit.md).

## Repository layout

```
catalog/                 canonical machine-readable catalog (generated)
dist/                    per-entry publication records (no binaries)
docs/                    specification, build standard, testing, licensing, releases
recipes/                 per-distro build recipes, package lists, metadata
scripts/                 build, normalize, archive, SBOM, validation, staging
spec/                    JSON Schemas for catalog, recipe, build report
standard/                normative index and summaries (LRS 1.0)
tests/                   conformance suite, PRoot smoke test, functional PM check
.github/workflows/       validation and release-check workflows (never publish)
```

Binaries are **not** committed. Releases host artifacts and their evidence bundles.

## Quick start (build host)

Requirements: aarch64 Android/Termux or Linux, `proot`, `tar`, `xz`, `zstd`, `ar`,
`curl`, `python3` with PyYAML and jsonschema, plus `debootstrap` for Debian recipes.
DNF5 is run inside the Fedora build guest from the downloaded official image, and
APK/pacman/APT run inside their respective build guests; no host package manager is
used for guest packages. Network access to the declared upstream mirrors is required.

```sh
# Validate the catalog, records, recipes, and tooling
python3 tests/run_tests.py
python3 scripts/validate_catalog.py
./scripts/verify_checksums.sh --allow-missing

# Build a Debian 12 ARM64 artifact (the wrapper delegates to the unified builder)
scripts/build_debian.sh recipes/debian/bookworm/recipe.yaml

# Or use the unified builder for any of the five builder types
python3 scripts/build_rootfs.py recipes/ubuntu/noble/recipe.yaml
python3 scripts/build_rootfs.py recipes/alpine/3.25/recipe.yaml
python3 scripts/build_rootfs.py recipes/archlinux/rolling/recipe.yaml
python3 scripts/build_rootfs.py recipes/fedora/45/recipe.yaml

# Inspect the staged artifact and evidence
ls -la build/debian-12-bookworm-arm64-*/
```

The build is intentionally conservative: it does not use host root, host mounts, or
hardlinks, and it does not publish anything. Publishing is one reviewed command —
`scripts/publish_release.sh` — and it refuses to replace an existing release.

## Compatibility levels

| Level | Meaning |
|---|---|
| `experimental` | Build exists; not ready for users. |
| `build-validated` | Reproducible build, archive checks, metadata, SBOM, and licenses pass. |
| `linexa-compatible` | Above plus host PRoot extraction and smoke tests using Linexa’s command shape. |
| `device-verified` | Above plus installation on a real Android device through unmodified Linexa. |

See [`docs/LINEXA_ROOTFS_COMPATIBILITY_SPEC.md`](docs/LINEXA_ROOTFS_COMPATIBILITY_SPEC.md).

## Safety and scope

- ARM64 only in LRS 1.x (`arm64`, `aarch64`, `arm64-v8a` at the Android boundary).
- No init system is required or started, and there is no kernel, bootloader, kernel
  module set, desktop, X11, or Wayland. Arch Linux ARM’s `pacman` package declares a
  package dependency on `systemd`; the package is carried intact for a valid pacman
  database and is never started or used as init.
- No device nodes, hardlinks, `.l2s.*` entries, host paths, secrets, or baked `linexa`
  user/home.
- The app owns bind mounts, the `linexa` account, `/home/linexa`, DNS, `/tmp`,
  `/dev/shm`, `/run`, sudo, and generation identity.
- The app’s existing download, checksum, extraction, boundary, fixup, staging, and
  activation pipeline is authoritative and is not duplicated here.

## Documentation

Start with [`standard/README.md`](standard/README.md) — it names the normative document
for every rule, so there is exactly one place to change.

- [Linexa RootFS Standard 1.0](standard/LRS_STANDARD.md)
- [Catalog schema](standard/CATALOG_SCHEMA.md) · [metadata schema](standard/METADATA_SCHEMA.md)
- [Compatibility levels](standard/COMPATIBILITY_LEVELS.md) · [release policy](standard/RELEASE_POLICY.md)
- [Adding a RootFS artifact](docs/ADDING_NEW_ROOTFS.md) · [troubleshooting](docs/TROUBLESHOOTING.md)
- [Baseline audit](docs/audit/2026-12-10-baseline-audit.md)
- [LRS compatibility specification](docs/LINEXA_ROOTFS_COMPATIBILITY_SPEC.md)
- [Build standard](docs/BUILD_STANDARD.md)
- [Testing and evidence](docs/TESTING.md)
- [Device acceptance runbook](docs/DEVICE_ACCEPTANCE.md)
- [App integration](docs/APP_INTEGRATION.md)
- [Licensing and redistribution](docs/LICENSING.md)
- [Release process](docs/RELEASE_PROCESS.md)
- [Governance](docs/GOVERNANCE.md)
- [Changelog](CHANGELOG.md)

## License

Repository code and documentation: Apache License 2.0 (provisional; the final license is
part of the publication approval). See `LICENSE`.

Artifacts contain third-party distribution packages under their own licenses. See
[`docs/LICENSING.md`](docs/LICENSING.md) and each release’s license bundle/SBOM.

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`docs/GOVERNANCE.md`](docs/GOVERNANCE.md).
Do not submit proprietary packages, vendor blobs, or checksum waivers.
