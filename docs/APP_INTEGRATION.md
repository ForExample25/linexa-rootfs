# App integration: consuming the LRS catalog

Status: the catalog is **live** (refreshed 2027-01-01 with six entries across five
distribution families). The app-side consumer described here is implemented in the
Linexa app and covered by JVM unit tests, but the six published artifacts have not
been installed on an Android device. All six remain `linexa-compatible`; no
`device-verified` claim exists.

This document describes how the Android app consumes `catalog.json` without adding a
second installer or weakening any existing pipeline stage.

## 1. Authority and fallback

The app has exactly one catalog source, `LrsCatalogRepository`:

1. **Last accepted LRS document.** A fetched document is validated, then cached
   verbatim in internal storage (`filesDir/lrs-catalog/catalog.json`). It survives
   process death and works offline.
2. **Bundled entries.** `DistroCatalog.installable` is used only while no LRS
   document has ever been accepted.

A valid document is authoritative. Draft, deprecated, under-validated, malformed, or
non-arm64 entries are **absent**; they are not replaced by a bundled entry with the
same id. That rule is what prevents a broken catalog entry from silently installing a
different artifact than the publisher named.

A malformed document or an unsupported `schema_version` is rejected whole, so the
last-known-good cache stays in place. A structurally valid document with zero
installable entries is accepted as authoritative and therefore shows an empty picker;
it is not treated as a failure that falls back to bundled URLs.

## 2. Transport and cache

- `LrsCatalogConfig.CATALOG_URL` is
  `https://raw.githubusercontent.com/ForExample25/linexa-rootfs/main/catalog/catalog.json`.
  It is fetched from `main` because the catalog is generated from the reviewed
  per-artifact records and may be corrected (a description fix, a compatibility
  downgrade) without a new release. Every **artifact** URL inside it is an immutable
  release asset, so a moved catalog can never point at changed bytes under an
  unchanged digest. The constant must never point at a `latest` alias.
- Fetching uses the existing `SimpleHttpTextFetcher` (HTTPS, 15 s timeouts, identity
  encoding) with a 4 MiB catalog-specific body cap — enough for the 1,000-asset release
  limit, still bounded against a malicious response. Checksum fetches keep their 1 MiB
  cap.
- Refresh runs from `HomeViewModel.init` when the cache is older than 24 hours, with a
  15-minute failure backoff. A failed refresh changes nothing the user sees.
- The cache is written through a temp file and rename; the previous document is only
  replaced after the new one parses and validates.
- The catalog document is not signed. Authenticity currently rests on HTTPS and the
  release account; the schema's `signature` field is reserved for a later spec
  revision. Artifact bytes are independently verified by the inline SHA-256 and the
  published size, so a tampered catalog cannot make the app accept different bytes for
  a known artifact without changing what it publishes.

## 3. Entry acceptance rules

`LrsCatalogParser` (domain layer, unit-tested) accepts an artifact only when all of
these hold:

| Rule | Value |
|---|---|
| `schema_version` | `lrs-catalog/1` |
| `entry_id` | optional; when present, URL-safe `[a-z0-9][a-z0-9.-]{2,127}` and unique in the document |
| `distro.family` | optional; when present, must equal `distro.id` |
| `draft` | `false` |
| `deprecated` | `false` |
| `architecture` | `arm64` (mapped to `arm64-v8a` at the Android boundary) |
| `compatibility` | `linexa-compatible` or `device-verified` |
| `channel` | `experimental` or `stable` |
| `linexa.metadata_path` | `.linexa.yaml` |
| `linexa.checksum_required` | `true` |
| `linexa.min_app_version` | less than or equal to the running `versionName` |
| `artifact.url` | HTTPS |
| `artifact.sha256` | 64 hex characters |
| `artifact.size_bytes` | 1 byte … 2 GiB |
| `artifact.format` | `tar.xz`, `tar.zst`, `tar.gz`, or `tar` |
| `artifact.strip_components` | `0` |
| `artifact.archive_root` | `.` or `./` |

`build-validated` and `experimental` artifacts remain visible in the repository's
catalog but are not offered by the app: those levels mean build evidence, not a
completed Linexa installation.

### One row per `entry_id`, one family per `distro.id`

`entry_id` is the selectable row. `distro.id` remains the canonical family (`debian`),
so a third Debian release would be a third entry, not a replacement and not a second
family. Releases of one distribution are therefore independently selectable. The live
`lrs-2027.01.01` catalog publishes:

```
debian-12-bookworm   distro.id: debian     release 12 (bookworm)
debian-13-trixie     distro.id: debian     release 13 (trixie)
ubuntu-24.04-noble   distro.id: ubuntu     release 24.04 (noble)
alpine-3.25.1        distro.id: alpine     release 3.25.1
archlinux-rolling    distro.id: archlinux  release rolling
fedora-45            distro.id: fedora     release 45
```

Each family selects its preferred row first (stable channel, then highest version,
then newest artifact id), so a legacy deep link that names only `debian` still resolves
to one sensible entry while the picker shows both Debian rows.

Rules enforced by the parser:

- A duplicate `entry_id` is a publisher error: the problem is reported and one entry
  is kept, deterministically (artifacts are processed in `artifact_id` order).
- A `distro.family` that differs from `distro.id` is rejected.
- An unsafe `entry_id` (spaces, `..`, `/`, uppercase) is rejected.
- A document with **no** `entry_id` fields keeps the pre-`entry_id` behaviour: exactly
  one entry per `distro.id` (stable channel first, then the highest release version,
  then the lexicographically greatest artifact id). That keeps older `lrs-catalog/1`
  documents working.
- The family's preferred entry (same preference order) sorts first, so a legacy
  workspace attribute or deep link that names only `debian` still resolves to a single
  sensible entry.
- A draft or deprecated version never blocks a published one.

## 4. Field mapping

| LRS field | App value |
|---|---|
| `entry_id` | `DistroManifest.catalogId`; `selectionId` is `catalogId ?: id` |
| `distro.id` | `DistroManifest.id` (canonical family; workspace attribute, icon, retry) |
| `distro.name` | `displayName` |
| `release.version` + `release.codename` | `version` (`13 (Trixie)`), plus `releaseVersion` / `codename` |
| `description` | `description` (picker subtitle) |
| `architecture` | `architecture` (`arm64`, the artifact's, not the ABI) |
| `artifact.size_bytes` | `downloadSizeBytes` and `approxDownloadSizeLabel` |
| `provenance.build_id` | `buildId` |
| `publisher`, `product`, `rootfs_standard` | `publisher`, `product`, `rootfsStandard` |
| `compatibility`, `compatibility_notes` | `compatibility`, `compatibilityNotes` |
| `notes` | `releaseNotes` |
| `artifact.url` | `DistroSource.LrsArtifact.downloadUrl` |
| `artifact.sha256` | `DistroSource.LrsArtifact.sha256` |
| `artifact.size_bytes` | `DistroSource.LrsArtifact.sizeBytes` |
| `artifact_id` | `DistroSource.LrsArtifact.artifactId` (traceability) |
| avatar fields | deterministic letter/color derived from id/name |

`DistroManifest.catalogSubtitle()` renders those fields for the picker: release,
architecture, exact download size, build id, description, compatibility with its
notes, the attribution line (`Built by <publisher> for <product>.`), and release
notes. Nothing is invented for an entry that does not declare a field; bundled entries
keep their existing one-line label.

No LRS field can declare the `linexa` account, `/home/linexa`, bind mounts, DNS,
`/tmp`, `/dev/shm`, `/run`, sudo, generation identity, or install commands. Those stay
owned by the app.

## 5. Download and verification

`DistroSource.LrsArtifact` carries the expected digest and size inline, so neither
depends on a second request that can fail independently:

- `ResolvedDownload.sha256` / `sizeBytes` and `RootFsArchiveRequest.sha256` /
  `expectedSizeBytes` carry them through the existing download path.
- `RootFsArchiveDownloader` treats the inline digest as authoritative; the sidecar
  resolver is only consulted for legacy sources that have no inline digest.
- A malformed inline digest fails the transfer before any network work, even when a
  previously validated archive is already cached. It never falls back to "unverified"
  and never falls back to a sidecar.
- A cached archive is reused only when it was verified against the same digest the
  catalog publishes now **and** its length equals the published size. If a publisher
  republishes different bytes at the same URL, the app downloads and verifies again.
- A completed transfer of any other length fails with a message naming the catalog,
  sets the record `FAILED`, and discards the partial so a retry starts clean. It is
  never handed to the installer.
- The catalog size is also persisted as the transfer total, so progress is meaningful
  even when the server sends no `Content-Length`.
- `InstallCoordinator`'s "use the archive already on disk" prompt applies the same
  digest and size rules before it is shown. The prompt returns the completed file
  directly, so it cannot rely on the downloader's guard.
- Digest and size are part of the service intent extras (`sha256`,
  `expected_bytes`), so a resumed transfer after process death still verifies the same
  expected bytes.
- `RootFsDownloadStore.commit` performs the existing SHA-256 comparison; a mismatch
  fails the transfer exactly as an upstream sidecar mismatch does today.
- The user's RootFS mirror override still replaces only the URL: the inline digest and
  size are preserved, so a mirror serving different bytes fails validation.

## 6. Provenance recorded on the workspace

Catalog installs record what was installed in ordinary `WorkspaceMetadata.attributes`
— no database migration:

| Attribute | Value |
|---|---|
| `distroId` (existing) | canonical family, `debian` |
| `sha256` (existing) | verified archive digest |
| `lrs.entryId` | `entry_id` |
| `lrs.familyId` | `distro.id` |
| `lrs.artifactId` / `lrs.buildId` | artifact and build identity |
| `lrs.release` / `lrs.codename` | distribution release (codename is empty when upstream has none, e.g. Alpine, Arch, Fedora) |
| `lrs.rootfsStandard` / `lrs.compatibility` | claimed standard and level |
| `lrs.publisher` / `lrs.product` | attribution |
| `lrs.sourceRepo` | `github.com/owner/repo` derived from the release URL |
| `lrs.catalogSha256` | digest the catalog published at install time |

Nothing reads these to decide whether an install may proceed; the catalog, the inline
digest/size, and the archive analysis own that. They only let a workspace state its own
origin after the catalog moves on. Bundled installs write no `lrs.*` attributes — there
is no catalog record to cite.

## 7. Where the app was changed

- `domain/distro/LrsCatalog.kt` — wire model (`entry_id`, description, publisher,
  product, standard, compatibility notes, `distro.family`, `provenance.build_id`),
  acceptance policy, per-entry grouping, mapping.
- `domain/distro/DistroManifest.kt` — catalog/display fields, `selectionId`,
  `catalogSubtitle()`, `LrsProvenance`, `DistroSource.LrsArtifact.sizeBytes`,
  `ResolvedDownload.sizeBytes`.
- `service/distro/LrsCatalogRepository.kt` — fetch, strict validation, atomic cache,
  last-known-good state, `findById` matching `selectionId` then family.
- `service/distro/DownloadService.kt` — catalog lookup through the repository, inline
  digest and size in intents, catalog provenance attributes, `EXTRA_EXPECTED_BYTES`.
- `service/distro/RootFsArchiveDownloader.kt` — inline digest precedence,
  malformed-digest refusal, cached-size check, completed-size enforcement.
- `service/distro/RootFsDownloadStore.kt` — request carries digest and expected size;
  `begin` persists the expected total.
- `service/distro/ChecksumResolver.kt` — one SHA-256 predicate shared by both paths.
- `service/installer/InstallCoordinator.kt` — LRS source resolution, request
  construction, workspace provenance written at creation and merged at success.
- `ui/screens/home/HomeViewModel.kt`, `WorkspacesScreen.kt` — picker renders the
  repository state, selects by `selectionId`, and shows `catalogSubtitle()`.
- `ui/screens/install/InstallFlowViewModel.kt` — resolves the selected id through the
  same repository.
- `test/domain/distro/LrsCatalogParserTest.kt`, `LrsProvenanceTest.kt`,
  `test/service/distro/RootFsArchiveDownloaderTest.kt` — entry-id independence, family
  preference, metadata mapping, duplicate/mismatch/unsafe id rejection, provenance,
  and both size rules.

## 8. Remaining gates

The catalog URL is live and all six entries parse. What is **not** done:

1. The app-side catalog consumer is covered by JVM tests, including the published
   catalog snapshot, but has not been built into a signed release APK for device runs.
2. None of the six artifacts has been installed through the app on a physical device,
   so all six stay `linexa-compatible`, not `device-verified`. Raising the level
   requires appending the run record under [`DEVICE_ACCEPTANCE.md`](DEVICE_ACCEPTANCE.md),
   updating `provenance.json` and the artifact record, and regenerating the catalog — no
   rebuild.
3. A device acceptance run should cover: a fresh install with airplane mode (bundled
   fallback), a normal catalog refresh showing all six entries (both Debian rows
   independently selectable), each download matching the published size and digest, a
   truncated-file test (size rejection), and an install of each entry producing the
   `lrs.*` attributes above. Because Alpine ships BusyBox/ash and no bash by design,
   its `.linexa.yaml` declares `/bin/sh`; the other five entries declare `/bin/bash`.
