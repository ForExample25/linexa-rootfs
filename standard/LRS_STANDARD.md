# Linexa RootFS Standard (LRS) 1.0

A short, normative summary of what an LRS artifact **is**. The authoritative
specification is
[`../docs/LINEXA_ROOTFS_COMPATIBILITY_SPEC.md`](../docs/LINEXA_ROOTFS_COMPATIBILITY_SPEC.md);
this page exists so a new contributor can read the whole contract in one screen.

## Definition

An LRS 1.0 artifact is a single archive that contains a bootable-without-boot Linux
userspace for the Linexa Android app, plus the metadata the app needs to turn it into a
workspace. It is not a virtual machine image, not a container image, and not an
installer.

## The ten requirements

1. **Architecture.** `arm64` (Linux `aarch64`, Android ABI `arm64-v8a`). LRS 1.x has no
   other architecture.
2. **Format.** `tar`, `tar.gz`, `tar.xz`, or `tar.zst`, with the archive root at `./`
   and no leading directory to strip (`strip_components == 0`).
3. **Metadata.** `.linexa.yaml` at the archive root, schema 2, declaring exactly the
   distribution the catalog says it is. See [`METADATA_SCHEMA.md`](METADATA_SCHEMA.md).
4. **No host coupling.** No init system, kernel modules, device nodes, hardlinks,
   `.l2s.*` entries, host build paths, `sudoers` grants, SSH host keys, or secrets.
5. **Identity.** `root` is locked. No `linexa` account or `/home/linexa` is baked in;
   the app creates them. PAM and `/etc/shadow` are untouched by the build.
6. **Determinism.** The archive is reproducible byte-for-byte from the recipe with the
   same mirror state: sorted entries, clamped mtimes, fixed `SOURCE_DATE_EPOCH`.
7. **Evidence.** Build report, package inventory, SPDX SBOM, license bundle, and a
   verification report accompany the archive. Missing evidence means no publication.
8. **Integrity.** The catalog publishes the exact byte size and SHA-256 of the archive.
   The app enforces both; nothing in LRS may bypass or relax that check.
9. **Catalog identity.** One catalog entry per selectable row, identified by
   `entry_id`; several entries may share the canonical `distro.id` family. See
   [`CATALOG_SCHEMA.md`](CATALOG_SCHEMA.md).
10. **Compatibility honesty.** The claimed level matches recorded evidence. See
    [`COMPATIBILITY_LEVELS.md`](COMPATIBILITY_LEVELS.md).

## What the app owns

An artifact never declares, configures, or overrides: bind mounts (`/proc`, `/sys`,
`/dev`, `/tmp`, `/dev/shm`, `/run`), DNS, the guest user's UID/GID, the privilege
bridge, workspace generation identity, install commands, download endpoints, or the
download pipeline itself.

Linexa's existing pipeline is authoritative and there is exactly one of each stage:

```
LrsCatalogRepository → DistroManifest
  → RootFsArchiveDownloader → RootFsDownloadStore → RootFsDownloadHub
  → InstallCoordinator → StagedRootFsInstaller → RootfsExtractor
  → RootfsFixupService → RootfsRuntimeVerifier → RootFsFinalizer
```

An artifact that needs a second downloader, a second extractor, or a pre-install hook
is out of scope for LRS 1.x.

## Versioning

| Change | Version impact |
|---|---|
| new distribution, new release, new build | none — new catalog entry |
| optional catalog field | none — `lrs-catalog/1` is additive |
| new required catalog field, changed acceptance rule | `lrs-catalog/2` + app support for both |
| new archive format requirement, new architecture | LRS 2.0 |

## Conformance

```sh
python3 tests/run_tests.py
python3 scripts/validate_catalog.py
python3 scripts/validate_artifact.py dist/<entry-id> --archive <file> --evidence-dir <build-dir>
python3 scripts/verify_archive.py --archive <file> --expect-distro debian --expect-release 13 --expect-arch arm64
```

Everything above is offline except where noted. None of it modifies an archive.

## Normative documents

[`README.md`](README.md) indexes them. If this summary disagrees with a normative
document, the normative document wins and this file is wrong.
