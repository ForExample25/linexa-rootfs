# Linexa RootFS Distribution — Baseline Audit

- **Date:** 2026-12-10
- **Status:** Read-only audit complete. No application code, existing build artifacts,
  remotes, releases, or upstream projects were modified.
- **Auditor:** OpenCode agent, at the request of the Linexa maintainer.
- **Scope:**
  - `projects/Linexa` — the Android application and its RootFS install/runtime pipeline.
  - `projects/Rootfs` — the existing Debian 13 ARM64 build workspace and artifacts.
  - Upstream distribution publishers named by the Linexa catalog.
- **Out of scope for this audit:** packaging changes, repository publication, release
  creation, Android device acceptance, and app-code edits. Those are covered by the
  implementation plan and its approval gates.

---

## 1. Executive summary

Linexa already has a strong RootFS **consumer** pipeline: resumable downloads, mandatory
checksum verification for catalog sources that publish one, archive boundary validation,
PRoot-aware extraction, L2S repair, account fixups, staging, an atomic activation step,
a runtime smoke test, and a persisted integrity baseline. That pipeline is authoritative
and should not be duplicated or weakened by an image producer.

The missing half is a controlled **producer** system. Today the app hardcodes five sources
in `DistroCatalog`, each with a different quality of supply:

- one source is stale (Alpine 3.24.1 while 3.25.0 is current),
- one source is intentionally checksum-waived (Arch Linux ARM),
- one source is broken upstream (Fedora 42 returns 404; Fedora 43 exists),
- one source is a moving LinuxContainers build directory whose contents the app resolves at
  install time (Debian 12), and
- only Ubuntu 22.04.5 is both version-pinned and checksum-verified.

There is no canonical machine-readable catalog shared by the app and a build system, no
provenance record, no SBOM, no license inventory, no compatibility level, no deprecation
policy, and no release channel. The architecture field used by the app is the Android ABI
string `arm64-v8a`, not the Linux userspace architecture `arm64`, and two code paths
construct download identities independently.

The existing Debian 13 build in `projects/Rootfs` proves the build method but is not
publishable as-is:

- it contains PRoot `--link2symlink` artifacts (`/.l2s.*` symlinks, including
  `usr/bin/perl` and `var/lib/dpkg/status-old` chains),
- it contains an absolute build-host path tree at `data/data/com.termux/...`,
- it has no `.linexa.yaml`, SBOM, package inventory, build report, conformance tests, or
  manifest entry, and
- it is Debian 13, while the current catalog installs Debian 12.

**Recommendation:** build the unified `linexa-rootfs` monorepo around the **Linexa RootFS
Standard (LRS)**, produce a Debian 12 ARM64 proof of concept from official Debian sources,
normalize and validate it against the actual app contracts, test it under host PRoot, then
pass it through the unmodified Linexa install pipeline on a real Android device before any
public release. The app should later consume the LRS catalog through a single resolver,
with the existing catalog retained only as an offline fallback and with no silent
verification downgrade.

---

## 2. Method and evidence

The audit was performed without installing or executing the Linexa APK and without
changing any tracked file. Evidence came from:

1. **Static inspection** of the Linexa catalog, download store, downloader, LinuxContainers
   resolver, install coordinator, staged installer, extractor, fixup service, guest
   initializer, metadata provider, architecture compatibility check, boundary auditor, and
   integrity/generation models.
2. **Static inspection** of the Rootfs build scripts, extracted Debian 13 tree, tar archive,
   checksum sidecar, and `BUILD.md`.
3. **Upstream checks** made on 2026-12-10: HTTP HEAD/GET of catalog URLs, directory
   listings, release indexes, and checksum sidecars.
4. **Archive inspection** with `tar --zstd -tvf`, symlink resolution, hardlink counts,
   `dpkg` status parsing, and filesystem size/entry counts.

No upstream package was installed on the audit host and no device acceptance was attempted.
Therefore every statement about installability below is a **static compatibility
assessment**, not a device-verified claim.

---

## 3. Current Linexa RootFS architecture

### 3.1 Catalog and source model

`app/src/main/java/com/fem/linexa/domain/distro/DistroManifest.kt` defines
`DistroManifest`, `DistroSource.Direct`, `DistroSource.Resolved`, and `ChecksumFormat`.
The catalog is a Kotlin `listOf(...)` with five entries:

| id | version | source | checksum policy | size label |
|---|---|---|---|---|
| `alpine` | 3.24.1 | Alpine CDN `alpine-minirootfs-3.24.1-aarch64.tar.gz` | `<file>.sha256`, single hash | ~4 MB |
| `ubuntu` | 22.04.5 LTS (Jammy) | Ubuntu Base `ubuntu-base-22.04.5-base-arm64.tar.gz` | `SHA256SUMS`, multi-hash | ~26 MB |
| `archlinux` | `latest (rolling)` | ALARM mirror `ArchLinuxARM-aarch64-latest.tar.gz` | **none** (explicitly waived) | ~500 MB (inaccurate) |
| `debian` | 12 (Bookworm) | LinuxContainers `debian/bookworm/arm64/default/<timestamp>/rootfs.tar.xz` | `SHA256SUMS`, multi-hash | ~95 MB |
| `fedora` | 42 | LinuxContainers `fedora/42/arm64/default/<timestamp>/rootfs.tar.xz` | `SHA256SUMS`, multi-hash | ~180 MB |

The `enabled` flag is `true` for all five. The comment history records a prior Debian/Ubuntu
gate that was reopened on 2026-09-04. `CHECKSUM_WAIVED` contains only `archlinux`, and
`checksumPolicyViolations()` is pinned by `DistroCatalogChecksumPolicyTest`.

`LinuxContainersResolver` lists the timestamped build directory, percent-decodes both
`HH:MM` and `HH%3AMM` spellings, picks the lexicographically newest timestamp, and returns
`rootfs.tar.xz` plus `SHA256SUMS`. This means the Debian and Fedora entries are **not
version-pinned to a build**; they follow whichever build is newest at install time.

### 3.2 Download pipeline

1. `DownloadService` or `InstallCoordinator` resolves the `DistroSource`.
2. It constructs a `RootFsArchiveRequest`.
3. `RootFsDownloadStore.identityFor()` derives the archive identity from
   `SHA-256(distroId, version, architecture, sourceUrl)`.
4. `HttpDistroDownloader` downloads with resume support and emits durable state.
5. The declared checksum is verified **before** the archive is committed.
6. The completed archive is attached to the install path.

Two independent request-construction sites exist:

- `DownloadService.kt` passes `architecture = "arm64-v8a"` explicitly.
- `InstallCoordinator.kt` omits `architecture`, so it receives the default
  `RootFsArchiveRequest.architecture = "arm64-v8a"`.

Both currently produce the same value, but the duplication is a latent identity bug: any
future change to one path (for example, mapping the artifact architecture to `arm64`) can
split the download identity between the download UI and the installer.

A missing checksum is a hard failure. `archlinux` is the sole intentional exception, and
that exception is explicit and tested rather than silent.

### 3.3 Install pipeline

The app-owned contract, in order:

1. **Analysis** — inspect the archive, capture root-level metadata candidates
   (`.linexa.yaml` > `linexa.yaml` > `config.yaml` > `.tiny.yaml`), collect markers,
   validate paths, enforce size/entry limits, and decide on stripping.
2. **Staging extraction** — run
   `proot --link2symlink <tar> -xf <archive> -C <staging> --delay-directory-restore --preserve-permissions`.
   Supported inputs include plain tar, gzip, bzip2, xz, lzma, zstd, and ZIP. A single
   top-level wrapper directory is supported through `stripComponents`. Archives may use
   bare names or `./`-prefixed names.
3. **L2S repair** — `L2sLinkRewriter` repairs PRoot `--link2symlink` artifacts that were
   captured in an image built on a filesystem without hardlinks.
4. **Boundary audit** — `ArchiveBoundaryAuditor` rejects escaping symlinks, rejects
   symlinked account files, and rewrites safe absolute in-staging symlinks to relative
   ones.
5. **Fixups** — `RootfsFixupService` seeds `/etc/resolv.conf` from the host, normalizes
   account files, and appends the app's own user/group identity where needed.
6. **Guest initialization** — `GuestRootfsInitializer` creates `/tmp` (`1777`), `/dev/shm`,
   `/run`, `/proc`, `/sys`, the `linexa` account, `/home/linexa`, the sudo bridge, and
   standard home directories. Images must not bake these runtime-owned objects.
7. **Runtime smoke test** — verify the staged tree can execute the declared health check.
8. **Atomic activation** — rename staging into the final workspace and persist the
   integrity manifest and generation identity.

The app's generation identity is created per install and records workspace/generation
sequence. It is not something an image can or should declare.

### 3.4 Runtime contract

From `docs/architecture/RUNTIME_ARCHITECTURE.md` and the initializer:

- `/dev`, `/proc`, and `/sys` are host binds.
- `/dev/shm` and `/run` must originate from the rootfs; the runtime ensures them.
- There is no init system assumption: no systemd, no OpenRC, no kernel modules, no mount
  privileges.
- The terminal runs as the real `linexa` account via PRoot `--change-id`; the account is
  created at install/runtime if absent.
- `/home/linexa` is the home and startup directory; the runtime provisions the standard
  layout.
- `sudo` is provided through Linexa's privilege bridge, with the distro's own `sudo`
  package optional.
- The guest must tolerate `/etc/resolv.conf` replacement and account-file edits.

### 3.5 Security controls that must be preserved

- Path traversal and archive-boundary validation.
- A maximum archive/uncompressed size (8 GiB class) and entry-count limits.
- Checksum verification before commit; no silent fallback to unchecked downloads.
- Symlink guard and account-file regular-file enforcement.
- Staging extraction and atomic activation.
- Integrity baseline and generation identity.
- No image-supplied runtime initialization that bypasses app rules.
- No secrets, credentials, host paths, device nodes, or root-only mount assumptions.

---

## 4. Distribution matrix and upstream findings

All checks below were made on 2026-12-10. “Catalog” is the app’s current declaration;
“Upstream” is what the publisher actually serves.

| Distro | Catalog state | Upstream finding | Assessment |
|---|---|---|---|
| Alpine Linux | 3.24.1, SHA-256 sidecar | 3.25.0 is latest stable; 3.24.4 exists in the 3.24 branch | Catalog is stale by two point releases and one minor release. The URL still works, so installs are possible, but the catalog is not current. |
| Ubuntu | 22.04.5 LTS, `SHA256SUMS` | `ubuntu-base-22.04.5-base-arm64.tar.gz` and `SHA256SUMS` exist | Best-behaved catalog entry: version-pinned, checksum-verified, reasonable size. |
| Arch Linux ARM | `latest (rolling)`, no checksum | Latest tarball is **829,367,415 bytes**; ALARM publishes `.md5` and a detached `.sig`, not a SHA-256 sidecar | Installable only because checksum verification is explicitly waived. The “~500 MB” label is materially wrong. The moving `latest` URL makes reproducible pinning impossible without our own archive. |
| Debian | 12 Bookworm via LinuxContainers | Latest build timestamp observed: `20261210_05:24`; `rootfs.tar.xz` and `SHA256SUMS` exist | Works, but follows the newest build rather than a pinned build ID. The source is a third-party mirror of Debian, not Debian’s own published rootfs. |
| Fedora | 42 via LinuxContainers | `fedora/42/arm64/default/` returns 404; Fedora 43 exists | **Broken**: every Fedora 42 install attempt fails during preparation. Must be fixed by removing, deprecating, or retargeting the entry. |

Additional observations:

- The catalog comments claim “real, currently-live sources as of the last time this catalog
  was checked (Jul 2026)”. The Fedora 42 break shows that a static catalog has no way to
  detect upstream disappearance.
- The Debian entry was changed on 2026-11-26 after the previous debuerreotype URL returned
  404. This is exactly the failure mode an LRS catalog plus CI link checks is meant to
  catch before users do.
- `archlinux` is the only checksum-waived entry. A producer system must not copy that
  waiver to new artifacts. LRS can require SHA-256 for every artifact it publishes.
- LinuxContainers publishes per-build `SHA256SUMS`, so the checksum itself is strong; the
  weakness is identity stability (the same catalog version can resolve to a different
  build), not integrity at download time.

**POC decision:** Debian 12 ARM64 is the first target because it matches the current
catalog and because Debian’s official archive provides a reproducible, DFSG-free package
set. Debian 13 remains useful as a second build and as the source of the already-working
local tree; it should be built as a separate artifact, not silently substituted for 12.

---

## 5. Existing Rootfs workspace audit

### 5.1 Layout and artifacts

`projects/Rootfs` is not a git repository. It contains:

| File | Size | Meaning |
|---|---:|---|
| `build.sh` | 5,551 B | debootstrap + PRoot Debian 13 builder |
| `archive-rootfs.py` | 3,072 B | deterministic tar writer with ownership correction |
| `BUILD.md` | 4,329 B | build/verification record |
| `debian13-arm64-rootfs/` | ~182 MB, 7,366 entries | extracted tree |
| `debian13-arm64-rootfs.tar.zst` | 39,938,010 B | zstd-19 archive |
| `debian13-arm64-rootfs.tar.zst.sha256` | 96 B | SHA-256 sidecar |

Recorded SHA-256:
`c32de11ba23b340d571ac191beeb7b8a732f2daa53c21fa04010adda725958e0`.

### 5.2 Build method

1. `debootstrap --arch=arm64 --foreign --variant=minbase --merged-usr` on an
   aarch64 Android/Termux host, with a keyring extracted from the official
   `debian-archive-keyring` package.
2. Replace the guest’s Termux-patched debootstrap with the pristine upstream
   `debootstrap_1.0.144` script, then run second stage under
   `proot --link2symlink -0 -r <rootfs> -b /dev -b /proc -b /sys`.
3. Restore ownership in the archive: uid 0 for all entries, plus Debian-specific gids for
   shadow/utmp/tty/mail files.
4. Deterministic tar: sorted entries, GNU format, mtimes clamped to
   `2026-01-01T00:00:00Z`.
5. Compress with zstd level 19.

The method is sound and portable. The `BUILD.md` verification claims are credible:
Debian 13, aarch64 ELF binaries, clean `dpkg --audit`, working HTTPS `apt-get update`, and
an archive extraction that matches the tree. None of those claims constitute Linexa
device acceptance, and none cover the metadata or normalization requirements below.

### 5.3 Findings

**F-1 — L2S artifacts are present in the tree and archive.**
Seven symlinks point at absolute build-host paths under
`/data/data/com.termux/files/home/projects/Rootfs/debian13-arm64-rootfs/`:

- `var/lib/dpkg/.l2s.status0001` → `.l2s.status0001.0001`
- `var/lib/dpkg/.l2s.diversions0001` → `.l2s.diversions0001.0001`
- `var/lib/dpkg/status-old` → `.l2s.status0001`
- `var/lib/dpkg/diversions-old` → `.l2s.diversions0001`
- `usr/bin/.l2s.perl.dpkg-new0002` → `.l2s.perl.dpkg-new0002.0002`
- `usr/bin/perl` → `.l2s.perl.dpkg-new0002`
- `usr/bin/perl5.40.1` → `.l2s.perl.dpkg-new0002`

The final Perl payload is a regular 3.8 MB file named
`.l2s.perl.dpkg-new0002.0002`; `perl` and `perl5.40.1` are symlinks to it. The dpkg
`status-old` and `diversions-old` targets are regular files. The archive contains six
`.l2s.*` entries and no hardlink entries.

The app’s `L2sLinkRewriter` can repair this exact shape, but publishing an image that
depends on repair is fragile and obscures provenance. LRS must require producers to
normalize L2S artifacts out and verify their absence.

**F-2 — Absolute host-path tree.**
The extracted tree contains empty directories:

```
data/
data/data/
data/data/com.termux/
data/data/com.termux/files/
data/data/com.termux/files/home/
```

The archive itself does not contain `data/` entries, so this is a tree-only artifact from
the build environment. It must never be packaged. The normalizer should remove the skeleton
only when it is empty and matches known host markers, and the archive verifier should reject
any remaining `data/data/com.termux` entry.

**F-3 — No native Linexa metadata.**
The image carries no `.linexa.yaml`. A catalog install of the raw Debian tree therefore
falls back to Linexa’s bundled Debian profile. That profile is good, but an LRS artifact
should declare its own identity, architecture, package manager, environment, and health
check, and it must not lose the bundled profile’s init/shortcut behavior by declaring a
half-empty native file.

**F-4 — No provenance or inventory.**
There is no machine-readable record of:

- the exact package versions installed,
- the source mirror and debootstrap version,
- the build timestamp or source date epoch,
- the builder or build command,
- the uncompressed size or file inventory,
- the package licenses and copyright files,
- the SBOM, or
- the archive’s intended Linexa compatibility level.

The archive hash alone is not provenance.

**F-5 — No reproducibility guarantee.**
The script clamps mtimes and sorts entries, which is a strong start. It does not pin the
package set to a Debian snapshot, record resolved versions, or suppress all host-dependent
metadata. Two builds on different days can legitimately differ. The archive’s determinism
claim is “same package set ⇒ byte-identical”, not “same recipe ⇒ byte-identical at any
time”.

**F-6 — No conformance tests.**
There is no automated test that opens the archive, checks for host paths or L2S entries,
validates `.linexa.yaml`, verifies account files, checks symlink boundaries, compares the
package inventory to the SBOM, or runs a PRoot smoke test. `BUILD.md` records manual
verification only.

**F-7 — Ownership correction is hand-maintained.**
`archive-rootfs.py` has a `SPECIAL` map for shadow/utmp/tty/mail gids. It is correct for
the current Debian set, but it is a static list that can drift as packages change. The
build report should record the ownership exceptions and the verifier should check them.

**F-8 — No license aggregation.**
Debian base packages ship `/usr/share/doc/<pkg>/copyright` inside the image, which
preserves notices in situ, but there is no collected license bundle, no machine-readable
license inventory, and no redistribution review. Publishing the artifact without those is
not acceptable.

---

## 6. Compatibility contract derived from the app

The following is the producer-facing contract inferred from the actual app code. LRS
formalizes it; the app remains authoritative if the two ever disagree.

### 6.1 Archive shape and format

- Root may be bare or `./`-prefixed. LRS uses `./` for every entry.
- A single top-level wrapper directory is tolerated, but LRS forbids it; `stripComponents`
  is `0`.
- Supported compression: plain tar, gzip, bzip2, xz, lzma, zstd, ZIP. LRS defaults to
  `tar.xz`; `tar.zst` is allowed; ZIP is not used for new artifacts.
- The archive must be a regular file under the app’s size limit and under GitHub’s
  **2 GiB per release asset** limit. GitHub allows up to 1,000 assets per release and has
  no total release-size limit, so no chunking is needed for the current matrix.
- Every artifact must publish a SHA-256. The app treats a missing declared checksum as a
  hard failure.

### 6.2 Filesystem rules

- No absolute host paths in entry names or symlink targets.
- No `.l2s.*` entries, no PRoot link2symlink artifacts, no hardlinks.
- No device nodes, FIFOs, sockets, or other special files.
- `/etc/passwd`, `/etc/shadow`, `/etc/group`, and `/etc/gshadow` must be regular files,
  not symlinks.
- `/etc/resolv.conf` may be a regular file; the app replaces it. It may also be absent.
- `/proc`, `/sys`, `/dev`, `/run`, `/dev/shm`, and `/tmp` are runtime-owned. Images may
  contain empty mount-point directories, but must not ship runtime state, device nodes, or
  populated `/run`, `/dev/shm`, or `/tmp`.
- `/etc/machine-id` must be empty or absent.
- `/etc/hostname` and `/etc/hosts` should be neutral.
- No baked `linexa` account, home directory contents, SSH host keys, shell history,
  credentials, or generation identity.
- Setuid bits may exist in the base distribution but are not a security boundary under
  PRoot. LRS documents this rather than stripping them and breaking package metadata.
- File capabilities/xattrs are not preserved by the current tar writer and are not needed
  under PRoot. LRS records this limitation.

### 6.3 Metadata rules

- A root-level `.linexa.yaml` is the highest-priority native declaration.
- It must parse under Linexa’s schema (`schema_version` 1 or 2) and declare at least
  `distro.id`, `distro.name`, and `architecture`.
- It must not declare a different architecture than the artifact’s LRS architecture.
- It must not bake runtime initialization that the app owns (user creation, home layout,
  `/tmp`, `/dev/shm`, `/run`, sudo bridge, bind mounts).
- Init commands, if declared, must be idempotent, non-interactive, and must not assume
  systemd, kernel modules, mount privileges, or network availability.
- An embedded profile may only choose existing install steps and must not relax safety
  rules. The producer must not ship arbitrary root command strings outside the documented
  schema fields.
- Because native metadata **replaces** the bundled profile rather than merging with it,
  the Debian POC will embed the full curated Debian profile content (identity, environment,
  init, health check, shortcuts) rather than a partial file that would silently drop
  behavior.

### 6.4 Architecture rules

- LRS artifact architecture identifier: `arm64`.
- Linux userspace: `aarch64`.
- Android ABI: `arm64-v8a`.
- The app must map explicitly between these; it must not store `arm64-v8a` as the artifact
  identity or pass it into a Linux-architecture field.
- Non-ARM64 architectures are rejected by the app today. LRS’s schema is architecture-
  extensible, but only `arm64` artifacts are published in this phase.

### 6.5 Runtime ownership

- The app owns bind mounts and runtime directories.
- The app creates the `linexa` account and home.
- The app seeds DNS.
- The app generates the generation identity.
- The image must boot under PRoot without init, mounts, or kernel modules.

---

## 7. Gaps and risks

| # | Risk | Severity | Evidence | Mitigation |
|---|---|---|---|---|
| R-1 | Fedora 42 source is dead | High | LinuxContainers `fedora/42/...` 404; Fedora 43 exists | Mark `fedora` deprecated/broken in the catalog; do not ship a Fedora POC until retargeted and verified. |
| R-2 | Arch has no SHA-256 | High | Only `.md5` and `.sig` published; catalog waives checksum | Do not publish an LRS Arch artifact from the floating tarball. Require our own SHA-256 and a pinned build. |
| R-3 | Alpine catalog is stale | Medium | 3.25.0 current, 3.24.4 available, catalog 3.24.1 | Update only through the manifest process with a verified checksum and changelog. |
| R-4 | Debian source follows a moving build | Medium | Resolver picks newest timestamp | LRS pins a build URL and checksum; app catalog points at the pinned LRS artifact. |
| R-5 | Architecture identity mismatch | Medium | `arm64-v8a` used as archive architecture | Centralize request construction; add explicit mapping and tests. |
| R-6 | No manifest / two request paths | Medium | Hardcoded catalog; `DownloadService` and `InstallCoordinator` build requests independently | Add one LRS catalog resolver and one artifact-identity factory; keep bundled fallback. |
| R-7 | Existing image has L2S and host-path contamination | High for publishing | 7 absolute symlinks, 6 `.l2s` entries, `data/` skeleton | Normalizer + archive verifier + PRoot test; rebuild before release. |
| R-8 | No provenance/SBOM/license bundle | High for publishing | No such files in workspace | Generate build report, SBOM, package inventory, license bundle; block release if missing. |
| R-9 | Reproducibility is not pinned | Medium | Mirror and package versions resolve at build time | Snapshot option, recorded versions/hashes, deterministic archive; document residual drift. |
| R-10 | Hardlinks are denied on Android storage | Medium | Existing build uses `--link2symlink`; host `ln` fails | Keep PRoot for build stage 2; normalize L2S out before packaging; never require host hardlinks. |
| R-11 | Device acceptance not performed | High | No APK/device run for this image | Real-device install through unmodified Linexa before claiming compatibility. |
| R-12 | GitHub asset limits | Low | 2 GiB per file, 1,000 assets/release | Current artifacts are far below; Arch is ~0.83 GB and still under. No chunking. |
| R-13 | Multi-distro recipes can silently substitute upstream images | High | Temptation to repackage vendor tarballs | LRS provenance and “no silent substitution” rule; recipe review; checksum and SBOM required. |
| R-14 | Metadata drift between repo and app assets | Medium | Bundled Debian profile is large and versioned | Validate embedded profile against app asset in CI; version the profile and record the source commit. |

---

## 8. Recommended design

### 8.1 One unified repository

Create `linexa-rootfs` as a single repository containing:

- `docs/LINEXA_ROOTFS_COMPATIBILITY_SPEC.md` — the normative LRS contract.
- `spec/` — JSON Schemas for the catalog, recipes, build reports, and artifacts.
- `catalog/catalog.json` — the canonical machine-readable catalog the app consumes.
- `recipes/<distro>/<release>/` — pinned build recipes, package lists, metadata, and
  source configuration.
- `scripts/` — build, normalize, archive, SBOM, validation, and release staging.
- `tests/` — schema, archive, metadata, license, and PRoot conformance tests.
- `.github/workflows/` — validation, build, and release workflows (no release without
  approval).
- `docs/` — build standard, testing levels, governance, licensing, release process, and
  the audit record.

Binaries live only in GitHub Releases. The repository contains no large archives and no
Git LFS objects unless a future justified case is approved.

### 8.2 LRS versioning and channels

- Spec version: independent semver, starting at `1.0.0`.
- Catalog schema: `lrs-catalog/1`.
- Recipe schema: `lrs-recipe/1`.
- Artifact compatibility levels:
  - `experimental`
  - `build-validated`
  - `linexa-compatible`
  - `device-verified`
- Channels: `experimental` and `stable`.
- A `stable` artifact must be at least `linexa-compatible`; a `device-verified` artifact
  records the device evidence.
- Deprecation is explicit: `deprecated: true`, `deprecated_at`, `replaced_by`, and a
  reason. Deprecated artifacts remain downloadable and checksum-addressable; the app can
  hide them from new installs without breaking existing workspaces.

### 8.3 Canonical catalog

Each artifact record includes:

- stable artifact ID, distro ID/name, release version/codename, architecture;
- channel and compatibility level;
- download URL, file name, format, size, SHA-256, uncompressed size;
- extraction metadata (`strip_components`, archive root);
- provenance: recipe path, build ID, build timestamp, source date epoch, debootstrap or
  equivalent tool version, package inventory hash, SBOM and license bundle URLs;
- Linexa contract: minimum app version, metadata path, verification status, evidence;
- deprecation/supersession;
- notes and checksum-required flag.

The app should fetch this catalog over HTTPS, verify its signature or pinned digest, cache
it, and fall back to a bundled snapshot when offline. It must never reinterpret a missing
checksum as “skip verification” and must never silently substitute an upstream URL when an
LRS artifact is unavailable.

### 8.4 Build pipeline

1. Validate the recipe and metadata.
2. Fetch pinned inputs (debootstrap version, keyring, snapshot or mirror, package list).
3. Stage 1: debootstrap `--foreign --variant=minbase`.
4. Stage 2: pristine upstream debootstrap under PRoot `--link2symlink -0`.
5. Configure neutral networking, hostname, apt sources, machine-id, and mount points.
6. Remove build-only files and APT state.
7. Normalize: remove host-path skeletons, resolve L2S chains, rewrite host-absolute
   symlinks to relative, break hardlinks, enforce account files, permissions, and
   runtime-owned path hygiene.
8. Install the curated `.linexa.yaml`.
9. Verify the tree: ELF architecture, package database, account files, no special files,
   no host paths.
10. Archive deterministically (sorted, GNU tar, clamped mtimes, ownership map).
11. Generate SHA-256, build report, package inventory, SPDX SBOM, and license bundle.
12. Run conformance tests, including a host PRoot smoke test.
13. Stage a release directory; do not upload.

### 8.5 Release process

- Tag format: `lrs-<version>` for spec/tooling, `artifact-<id>-<build>` for builds, or a
  single release per build batch with all artifacts and evidence attached.
- Each release includes the compressed artifact, `.sha256`, build report, package
  inventory, SPDX SBOM, license bundle, and test evidence.
- Release notes are player/user-facing: what changed, which distro/version, compatibility
  level, and known limitations.
- No release is published without explicit owner approval.
- A release is immutable. Fixes produce a new build ID and a new catalog entry.

### 8.6 App integration (later phase)

- Add an LRS catalog client with a pinned fallback snapshot.
- Replace the hardcoded `DistroCatalog` as the primary source, keeping the existing catalog
  as an offline fallback.
- Centralize `RootFsArchiveRequest` construction and map `arm64` → `arm64-v8a` only at the
  Android boundary.
- Verify the catalog digest/signature and each artifact SHA-256.
- Surface compatibility level and deprecation in the UI.
- Do not alter the existing extraction/fixup/activation pipeline; feed it LRS artifacts.
- Add tests for offline fallback, catalog tampering, missing checksums, architecture
  mapping, and deprecated entries.

---

## 9. Size and storage estimates

| Item | Estimate | Notes |
|---|---:|---|
| Debian 12/13 minbase compressed | 40–60 MB | `.tar.xz` or `.tar.zst`; existing Debian 13 zstd is 39.9 MB |
| Debian 12/13 uncompressed | 180–220 MB | existing Debian 13 tree is ~182 MB / 7,366 entries |
| Per-artifact release overhead | 1–10 MB | build report, inventory, SBOM, license bundle |
| Build workspace per distro | 0.5–1.5 GB | extracted tree + downloads + staging |
| Arch Linux ARM compressed | ~829 MB | under the 2 GiB asset cap; no chunking needed |
| GitHub release asset cap | < 2 GiB per file | 1,000 assets per release, no total cap |
| Repository size | < 10 MB | scripts, docs, schemas, recipes; no binaries |

The current device has ample free storage (173 GB available at audit time), but build
workspaces should be cleaned after each artifact and never committed.

---

## 10. Phased implementation plan and gates

### Phase 0 — Audit (this document)

**Exit:** baseline facts, risks, and design accepted.

### Phase 1 — Specification and scaffolding

**Work:** LRS spec, schemas, catalog, recipes, scripts, tests, governance, licensing,
workflows.

**Exit:** schemas validate; catalog and recipes lint; no binaries committed.

### Phase 2 — Debian ARM64 POC

**Work:** build Debian 12 (and optionally 13) from official sources; normalize; embed
metadata; archive; generate SBOM/licenses; produce build report.

**Exit:** `build-validated` evidence: deterministic archive, no L2S/host paths, valid
metadata, complete inventory, checksum, license bundle, archive verifier passes.

### Phase 3 — Host PRoot conformance

**Work:** extract under `proot --link2symlink`, run account/package/health checks, verify
the app’s boundary and fixup assumptions.

**Exit:** `linexa-compatible` evidence: PRoot smoke test passes; archive passes all
contract checks; evidence recorded.

### Phase 4 — Real Android device acceptance

**Work:** install the APK, point it at the staged artifact, run the unmodified download →
install → terminal → package-manager flow on a real ARM64 device.

**Exit:** `device-verified` evidence: screenshots/logs, device model/Android version,
install success, terminal command, `apt-get update`, reboot/relaunch persistence.

### Phase 5 — App integration

**Work:** LRS catalog client, identity centralization, architecture mapping, UI surfacing,
tests.

**Exit:** app builds; tests pass; offline fallback works; no verification downgrade.

### Phase 6 — Multi-distro expansion

**Work:** Ubuntu, Alpine, and (only after fixing the source/checksum) Fedora/Arch
recipes.

**Exit:** each artifact reaches at least `linexa-compatible`; device verification per
release or per supported device family.

### Phase 7 — Publication

**Work:** create the public repository, push, create the first release, attach artifacts.

**Exit:** explicit owner approval of owner, visibility, license, tag, and release notes.

---

## 11. Decisions requiring explicit approval

1. **Repository owner and name:** expected `ForExample25/linexa-rootfs`, but not created.
2. **Visibility:** public or private.
3. **Repository license:** recommendation Apache-2.0 for code and docs, with artifact
   licensing documented separately.
4. **First release tag and version:** recommendation `v0.1.0` / `artifact-debian-12-arm64-<build>`.
5. **Stable-channel threshold:** recommendation `linexa-compatible`, with
   `device-verified` required before promoting to stable.
6. **Debian default:** keep Debian 12 as the catalog default for now; publish Debian 13 as
   an additional artifact, not a replacement.
7. **Arch/Fedora handling:** deprecate Fedora 42 until a verified source exists; do not
   publish Arch until we can attach our own SHA-256 and a pinned build.
8. **Device test matrix:** at minimum one ARM64 Android device; document model, Android
   version, and app build.

Until these are approved, all work stays local. No remote creation, push, or release is
authorized by this audit.

---

## 12. Evidence index

| Evidence | Location / command |
|---|---|
| Linexa catalog | `app/src/main/java/com/fem/linexa/domain/distro/DistroManifest.kt` |
| Download identity / request | `app/src/main/java/com/fem/linexa/service/distro/RootFsDownloadStore.kt` |
| Download orchestration | `app/src/main/java/com/fem/linexa/service/distro/DownloadService.kt` |
| LinuxContainers resolver | `app/src/main/java/com/fem/linexa/service/distro/LinuxContainersResolver.kt` |
| Install orchestration | `app/src/main/java/com/fem/linexa/service/installer/InstallCoordinator.kt` |
| Staged installer | `app/src/main/java/com/fem/linexa/service/installer/StagedRootFsInstaller.kt` |
| Extractor | `app/src/main/java/com/fem/linexa/service/installer/RootfsExtractor.kt` |
| Fixups | `app/src/main/java/com/fem/linexa/service/installer/RootfsFixupService.kt` |
| Guest initialization | `app/src/main/java/com/fem/linexa/service/installer/GuestRootfsInitializer.kt` |
| Metadata precedence | `app/src/main/java/com/fem/linexa/service/rootfs/BundledRootfsMetadataProvider.kt` |
| Runtime architecture | `docs/architecture/RUNTIME_ARCHITECTURE.md` |
| Existing build | `projects/Rootfs/build.sh`, `archive-rootfs.py`, `BUILD.md` |
| Existing artifact | `projects/Rootfs/debian13-arm64-rootfs.tar.zst` (+ `.sha256`) |
| Upstream GitHub limits | GitHub Docs, “About releases”: < 2 GiB per asset, 1,000 assets/release |

### Reproduce the key local checks

```sh
# Archive contents and special entries
tar --zstd -tf debian13-arm64-rootfs.tar.zst | wc -l
tar --zstd -tf debian13-arm64-rootfs.tar.zst | grep -E '\.l2s|^\./data' || true
tar --zstd -tvf debian13-arm64-rootfs.tar.zst | awk '$1 ~ /^h/ {print}' || true

# Absolute host-path symlinks in the extracted tree
find debian13-arm64-rootfs -type l -lname '/data/data/*' -printf '%p -> %l\n'

# Package count and archive hash
grep -c '^Status: install ok installed' debian13-arm64-rootfs/var/lib/dpkg/status
sha256sum debian13-arm64-rootfs.tar.zst
```

---

## 13. Audit conclusion

Linexa does not need a new installer. It needs a trustworthy, versioned, machine-readable
supply of RootFS artifacts that the existing installer can consume without special cases.
The existing Debian 13 build proves the hard part — building a Debian ARM64 userspace
under PRoot on Android — and gives the producer system a working reference. With LRS, a
Debian 12 POC, deterministic normalization, provenance/SBOM/licensing, host PRoot tests,
and real-device acceptance, the project can move from a hardcoded catalog of upstream
tarballs to a controlled distribution channel without weakening any of the app’s current
security guarantees.
