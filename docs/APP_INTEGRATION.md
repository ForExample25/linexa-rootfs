# App integration: consuming the LRS catalog

Status: implemented locally in the Linexa app on 2026-12-10, not yet built into a
release, not device-tested, and not published. The catalog URL switch is deliberately
empty until a release is approved.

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
it is not treated as a failure that falls back to bundled URLs. The first published
catalog must contain at least one non-draft artifact.

## 2. Transport and cache

- `LrsCatalogConfig.CATALOG_URL` is the release asset URL of `catalog.json`. It is
  empty in the current tree: the first linexa-rootfs release has not been approved, so
  the app makes no catalog request and keeps its bundled entries.
- After publication the constant becomes the immutable release URL. It must never
  point at a `latest` alias.
- Fetching uses the existing `SimpleHttpTextFetcher` (HTTPS, 15 s timeouts, identity
  encoding) with a 4 MiB catalog-specific body cap — enough for the 1,000-asset release
  limit, still bounded against a malicious response. Checksum fetches keep their 1 MiB
  cap.
- Refresh runs from `HomeViewModel.init` when the cache is older than 24 hours, with a
  15-minute failure backoff. A failed refresh changes nothing the user sees.
- The cache is written through a temp file and rename; the previous document is only
  replaced after the new one parses and validates.
- The catalog document is not signed yet. Authenticity currently rests on HTTPS and
  release-account security; the schema's `signature` field is reserved for a later
  spec revision. Artifact bytes are independently verified by the inline SHA-256, so a
  tampered catalog cannot make the app accept different bytes for a known artifact
  without changing the digest it publishes.

## 3. Entry acceptance rules

`LrsCatalogParser` (domain layer, unit-tested) accepts an artifact only when all of
these hold:

| Rule | Value |
|---|---|
| `schema_version` | `lrs-catalog/1` |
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

A catalog may publish several installable artifacts for one distro id (Debian 12 and
13, for example). The app renders one picker row per distro, so it selects one with a
fixed rule: stable channel first, then the highest release version (numeric segments
compare numerically, so `3.20` beats `3.9`), then the lexicographically greatest
artifact id (build ids carry a date suffix). Other versions stay published for other
consumers; they are neither duplicated in the picker nor allowed to hide the distro.
A draft or deprecated version never blocks a published one.

## 4. Field mapping

| LRS field | App value |
|---|---|
| `distro.id` | `DistroManifest.id` |
| `distro.name` | `displayName` |
| `release.version` + `release.codename` | `version` (`12 (Bookworm)`) |
| `artifact.url` | `DistroSource.LrsArtifact.downloadUrl` |
| `artifact.sha256` | `DistroSource.LrsArtifact.sha256` |
| `artifact.size_bytes` | `sizeBytes` and `approxDownloadSizeLabel` |
| `artifact_id` | `DistroSource.LrsArtifact.artifactId` (traceability) |
| avatar fields | deterministic letter/color derived from id/name |

No LRS field can declare the `linexa` account, `/home/linexa`, bind mounts, DNS,
`/tmp`, `/dev/shm`, `/run`, sudo, generation identity, or install commands. Those stay
owned by the app.

## 5. Download and verification

`DistroSource.LrsArtifact` carries the expected digest inline, so verification never
depends on a second request that can fail independently:

- `ResolvedDownload.sha256` and `RootFsArchiveRequest.sha256` carry it through the
  existing download path.
- `RootFsArchiveDownloader` treats the inline digest as authoritative; the sidecar
  resolver is only consulted for legacy sources that have no inline digest.
- A malformed inline digest fails the transfer before any network work, even when a
  previously validated archive is already cached. It never falls back to "unverified"
  and never falls back to a sidecar.
- A cached archive is reused only when it was verified against the same digest the
  catalog publishes now. If a publisher republishes different bytes at the same URL,
  the digest changes and the app must download and verify again.
- `InstallCoordinator`'s "use the archive already on disk" prompt applies the same
  digest rule before it is shown. The prompt returns the completed file directly, so
  it cannot rely on the downloader's guard.
- The digest is part of the service intent extras, so a resumed transfer after process
  death still verifies the same expected bytes.
- `RootFsDownloadStore.commit` performs the existing SHA-256 comparison; a mismatch
  fails the transfer exactly as an upstream sidecar mismatch does today.
- The user's RootFS mirror override still replaces only the URL: the inline digest is
  preserved, so a mirror serving different bytes fails validation.

## 6. Where the app was changed

- `domain/distro/LrsCatalog.kt` — wire model, acceptance policy, parser, mapping.
- `domain/distro/DistroManifest.kt` — `DistroSource.LrsArtifact`,
  `ResolvedDownload.sha256`, and the single `staticDownload()` mapping used by both
  the install coordinator and the download service.
- `service/distro/LrsCatalogRepository.kt` — fetch, strict validation, atomic cache,
  last-known-good state.
- `service/distro/DownloadService.kt` — catalog lookup through the repository, inline
  digest in intents.
- `service/distro/RootFsArchiveDownloader.kt` — inline digest precedence and
  malformed-digest refusal.
- `service/distro/RootFsDownloadStore.kt` — request carries the digest.
- `service/distro/ChecksumResolver.kt` — one SHA-256 predicate shared by both paths.
- `service/installer/InstallCoordinator.kt` — LRS source resolution and request
  construction.
- `ui/screens/home/HomeViewModel.kt`, `WorkspacesScreen.kt` — picker renders the
  repository state instead of the static `DistroCatalog.all`.
- `ui/screens/install/InstallFlowViewModel.kt` — resolves the selected id through the
  same repository.
- `test/domain/distro/LrsCatalogParserTest.kt` — draft/deprecated/arch/compatibility/
  checksum/extraction/version/multi-version selection/rejection rules.

## 7. Rollout gates

Before `CATALOG_URL` is set to a live value:

1. Both artifacts pass the real Linexa install flow on an Android device, producing
   `device-verified` evidence; the catalog entries are updated accordingly.
2. The repository owner, visibility, license, first tag, and release notes are
   explicitly approved.
3. The release exists and `catalog.json` is uploaded as an immutable asset.
4. A fresh app install is tested against the live URL, including: airplane-mode first
   launch (bundled fallback), a normal refresh, a forced 404 (last-known-good kept),
   and a corrupted cached document (bundled fallback).
5. A mirror-override install is repeated against an LRS artifact to confirm the inline
   digest still rejects altered bytes.

Until then, the app runs exactly as it does today: bundled entries, same URLs, same
verification behavior, plus the dormant catalog code.
