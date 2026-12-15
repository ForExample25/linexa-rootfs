# Build evidence — 2026-12-10

Local build record for the two Debian ARM64 artifacts. Nothing here has been
published; both catalog entries are drafts with placeholder URLs.

## Environment

| Component | Value |
|---|---|
| Host | `aarch64` Android/Termux |
| debootstrap | 1.0.145 |
| Python | 3.14.10 |
| XZ Utils | 5.8.4 |
| zstd | 1.5.7 |
| GNU tar | 1.35 |
| PRoot | Termux build with `--link2symlink` |
| Source date epoch | 1767225600 (2026-01-01T00:00:00Z) |

## Artifacts

| | Debian 12 | Debian 13 |
|---|---|---|
| Artifact ID | `debian-12-bookworm-arm64-20261210-debian12-poc-1` | `debian-13-trixie-arm64-20261210-debian13-poc-2` |
| Suite | bookworm (12) | trixie (13) |
| Archive | `debian-12-bookworm-arm64.tar.xz` | `debian-13-trixie-arm64.tar.xz` |
| Compressed size | 36,906,212 bytes | 36,676,400 bytes |
| Uncompressed size | 181,504,000 bytes | 178,892,800 bytes |
| SHA-256 | `889f53f0056e18c081bebc0c8a084de9c9153bd748ff408d4292e54ab4110a5b` | `cd05363e69a3ba9f2eb2c7fe6cc3bcdfe90fd800eb74e1e750f9f70cd57febc8` |
| Packages | 98 | 88 |
| Archive entries | 8,371 | 7,371 |
| ELF files | 723 | 678 |
| Archive errors/warnings | 0 / 0 | 0 / 0 |
| L2S entries removed | 4 | 3 |
| Symlinks rewritten | 202 | 198 |
| Hardlinks broken | 0 | 0 |
| Special files removed | 0 | 0 |
| Compatibility | `linexa-compatible` | `linexa-compatible` |
| Device verification | not-run | not-run |

Both build reports record `archive`, `metadata`, `elf`, `pkgdb`, and `proot` as
`pass`.

## Commands

```sh
LRS_BUILD_ID=20261210-debian12-poc-1 KEEP_TREE=1 \
  scripts/build_debian.sh recipes/debian/bookworm/recipe.yaml

LRS_BUILD_ID=20261210-debian13-poc-2 KEEP_TREE=1 \
  scripts/build_debian.sh recipes/debian/trixie/recipe.yaml
```

The first trixie attempt (`20261210-debian13-poc-1`) failed in stage 1 because
debootstrap could not download `apt_3.0.4_arm64.deb`; the URL answered HTTP 200
and the package validated when fetched directly. It was a transient transfer
failure that debootstrap does not retry. The retry used a new build ID and a
fresh work directory, as required by the release rules.

Canonical reproducible pair:

```sh
LRS_BUILD_ID=20261211-debian12-repro-6 KEEP_TREE=1 \
  scripts/build_debian.sh recipes/debian/bookworm/recipe.yaml

LRS_BUILD_ID=20261211-debian13-repro-10 KEEP_TREE=1 \
  scripts/build_debian.sh recipes/debian/trixie/recipe.yaml
```

The Debian 13 canonical build needed three attempts (mirror connection resets);
the failed attempts used `repro-5`, `repro-7`, and `repro-9`, each with a fresh work
directory. Failed directories are kept but never reused.

## Evidence locations

- `build/debian-12-bookworm-arm64-20261210-debian12-poc-1/evidence/`
- `build/debian-13-trixie-arm64-20261210-debian13-poc-2/evidence/`
- `dist/debian-12-bookworm-arm64-20261210-debian12-poc-1/`
- `dist/debian-13-trixie-arm64-20261210-debian13-poc-2/`
- `build/debian-12-bookworm-arm64-20261211-debian12-repro-6/evidence/`
- `build/debian-13-trixie-arm64-20261211-debian13-repro-10/evidence/`
- `dist/debian-12-bookworm-arm64-20261211-debian12-repro-6/`
- `dist/debian-13-trixie-arm64-20261211-debian13-repro-10/`
- `build/finalcheck-*-compare.json` and `build/repro-crosscheck*.json` (reproducibility)

Each staged directory contains `SHA256SUMS`; `sha256sum -c SHA256SUMS` passed in
both directories.

Independent re-verification of the staged archives (after staging, not reused from
the build log):

| Check | Debian 12 | Debian 13 |
|---|---|---|
| `verify_archive.py --require-runtime-dirs` | 0 errors, 0 warnings | 0 errors, 0 warnings |
| Archive entries / ELF files | 8,371 / 723 | 7,371 / 678 |
| `.l2s.*` entries | 0 | 0 |
| Hardlinks | 0 | 0 |
| Character/block/FIFO entries | 0 | 0 |
| Host-path markers (`com.termux`, `/data/data`, `linexa-rootfs`, `/apex`) | 0 | 0 |
| `.linexa.yaml` parses as schema 2, `distro.id=debian`, `architecture=arm64` | yes | yes |

The canonical 2026-12-11 artifacts were independently scanned again after staging:

| Check | Debian 12 `repro-6` | Debian 13 `repro-10` |
|---|---|---|
| `verify_archive.py --require-runtime-dirs` | 0 errors, 0 warnings | 0 errors, 0 warnings |
| Archive entries / ELF files | 8,368 / 723 | 7,368 / 678 |
| `.l2s.*`, hardlinks, devices | 0 / 0 / 0 | 0 / 0 / 0 |
| Host-path markers | 0 | 0 |
| Absolute symlinks | 1 (`etc/mtab -> /proc/self/mounts`) | 1 (same) |
| `.linexa.yaml` schema 2, `debian`, `arm64` | yes | yes |

`./etc/mtab -> /proc/self/mounts` is a stock Debian symlink that resolves inside the
guest through PRoot; it is not a host path.

## Reproducibility

Two claims are recorded separately and must not be conflated.

### Archive determinism (proved)

Re-archiving the retained normalized trees with the same epoch
(`1767225600`) and `xz -6 -T1` reproduced the published bytes exactly:

| Artifact | Re-archived SHA-256 | Compare |
|---|---|---|
| Debian 12 | `889f53f0056e18c081bebc0c8a084de9c9153bd748ff408d4292e54ab4110a5b` | byte-identical |
| Debian 13 | `cd05363e69a3ba9f2eb2c7fe6cc3bcdfe90fd800eb74e1e750f9f70cd57febc8` | byte-identical |

Reports: `build/rearchive-debian12-compare.json`,
`build/rearchive-debian13-compare.json`. This proves tar ordering, header fields,
mtimes, ownership, and compression are deterministic for a fixed tree. It does not
prove that a fresh debootstrap resolves the same package versions.

### Clean rebuild (2026-12-11)

Both distributions were rebuilt from new, empty build directories with the same
recipes, mirror, toolchain, and `SOURCE_DATE_EPOCH=1767225600`. Package sets and
versions resolved identically (98 packages for Debian 12, 0 version changes).

| Debian 12 | Value |
|---|---|
| Original | `889f53f0…110a5b`, 36,906,212 bytes |
| Clean rebuild | `e08e5650…d25741`, 36,911,368 bytes |
| Compare | 0 members added/removed, order identical, **3 content differences** |

| Debian 13 | Value |
|---|---|
| Original | `cd05363e…7febc8`, 36,676,400 bytes |
| Clean rebuild | `f244be93…35bebb`, 36,674,304 bytes |
| Compare | `var/cache/ldconfig/aux-cache` absent in the rebuild, **2 content differences** |

The differences are build-time state, not package content:

| Path | Why it differs |
|---|---|
| `etc/shadow` | “last change” day is the build date (`20797` vs `20798`); the root entry stays locked (`root:*`) |
| `var/cache/apt/pkgcache.bin` | APT binary cache, derived from fetch order/time |
| `var/cache/ldconfig/aux-cache` | ldconfig cache, embeds file mtimes (absent entirely in the Debian 13 rebuild) |

That build therefore **does not** establish byte reproducibility. It identifies the
three inputs to normalize. `scripts/normalize_rootfs.py` now removes the two cache
files and sets every `etc/shadow` day field to `0`; `tests/run_tests.py` covers both.
A second pair of clean rebuilds follows and is recorded below.

### Normalized clean rebuild (2026-12-11)

Two **independent** debootstrap runs per distribution were normalized with the final
pre-archive cleanup (caches removed, `etc/shadow` day fields set to `0`) and archived
with the same epoch and compressor. Each pair produced identical bytes:

| Artifact | Build A | Build B | Result |
|---|---|---|---|
| Debian 12 | `8bdd9fb0937e7b0dc8f79b4a83e035119c14d802ad22ae2843036a41e17e6dd5` | `8bdd9fb0…17e6dd5` | byte-identical |
| Debian 13 | `6d7e93f24d45fde0e74d0b7e0bc850a4de7079b1e8feef918d5c16e46a11e52a` | `6d7e93f2…e46a11e52a` | byte-identical |

Reports: `build/finalcheck-12-compare.json`, `build/finalcheck-13-compare.json`.
Build A for Debian 13 removed `var/cache/ldconfig/aux-cache`; build B did not create
it. The final archives still matched, which confirms the cleanup removes the
nondeterministic inputs rather than relying on them.

Scope of the claim: reproducibility is proven **for the package set the Debian mirror
resolved on 2026-12-11**. The recipes do not pin a snapshot, so a later mirror update
can change package contents legitimately. Any release claim must state that
qualification.

### Canonical reproducible artifacts (2026-12-11)

These are the artifacts produced end-to-end by the committed build script after the
final cleanup step. They match the cross-check hashes above.

| Distribution | Artifact ID | SHA-256 | Size |
|---|---|---|---|
| Debian 12 | `debian-12-bookworm-arm64-20261211-debian12-repro-6` | `8bdd9fb0937e7b0dc8f79b4a83e035119c14d802ad22ae2843036a41e17e6dd5` | 36,888,720 |
| Debian 13 | `debian-13-trixie-arm64-20261211-debian13-repro-10` | `6d7e93f24d45fde0e74d0b7e0bc850a4de7079b1e8feef918d5c16e46a11e52a` | 36,655,644 |

Both match the cross-check hashes above, passed archive verification with 0 errors and
0 warnings, and remain `draft: true`. Their evidence includes
`evidence/reproducibility-cleanup.json`.

The Debian 13 build needed three attempts because the Debian mirror reset connections
during package download; each failed attempt used a new build ID and no failed
directory was reused. The successful run is the one recorded here.

## What is not proven

- No Android device install through Linexa; `device-verified` is not claimed. The
  acceptance checklist in [`docs/DEVICE_ACCEPTANCE.md`](../DEVICE_ACCEPTANCE.md) is
  not yet executed; every device endpoint tried was `offline`.
- Reproducibility is proven for the package set resolved on 2026-12-11, not against a
  pinned Debian snapshot. A mirror update can change package content legitimately.
- Catalog URLs point at `example.invalid`; both entries are `draft: true` and are
  not installable from a published catalog.
- The app integration compiles and its catalog parser/downloader unit tests pass
  locally (see below), but it has not been exercised against a live catalog URL
  and has not been built into a device-tested APK.

## App integration verification

- `./gradlew :app:compileDebugKotlin --offline` — passed (0 errors, 19 pre-existing
  warnings), including the final `versionName` suffix handling in
  `LrsCatalogRepository`.
- Targeted unit tests — 71 tests, 0 failures
  (`build/linexa-tests-guard.log` and `app/build/test-results/testDebugUnitTest/`):
  - `LrsCatalogParserTest` — 17 (draft, deprecated, compatibility, architecture,
    checksum, extraction, min-version, multi-version selection, whole-document
    rejection)
  - `RootFsArchiveDownloaderTest` — 14 (including inline catalog digest
    verification, mismatched digest, malformed digest refusal, digest-change
    invalidation of a cached archive, and inline-digest precedence over a sidecar)
  - `InstallCoordinatorTest` — 28 (including a changed catalog digest not being
    offered as a reusable archive; the stale file survives until a replacement
    validates)
  - `InstallFlowViewModelProfileTest` — 4
  - `SimpleHttpTextFetcherCapTest` — 3
  - `HomeViewModelEnrichmentTest` — 5
- Not exercised: a live catalog URL, a real API 34 device install, airplane-mode
  cache fallback, and a mirror-override install against an LRS artifact.

No repository creation, push, release, upload, or catalog publication was
performed.
