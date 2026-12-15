# Linexa RootFS Standard (LRS) — Compatibility Specification

- **Specification version:** 1.0.0
- **Status:** Draft for implementation; not yet ratified by the Linexa maintainer.
- **Applies to:** RootFS artifacts, recipes, catalogs, build tooling, and app-side
  resolution intended for use with Linexa.
- **Normative language:** “MUST”, “MUST NOT”, “REQUIRED”, “SHOULD”, “SHOULD NOT”,
  “MAY”, and “OPTIONAL” are used as defined in RFC 2119.

This document is versioned independently of any distribution version, Linexa app
version, catalog schema version, or artifact build ID. A conforming implementation
MUST state which LRS version it targets.

---

## 1. Purpose and scope

LRS defines how a RootFS artifact is **built, identified, described, verified, and
consumed** by Linexa so that:

- the app can install a RootFS from a canonical machine-readable catalog instead of
  hardcoded URLs,
- every published artifact has an auditable origin, checksum, package inventory, SBOM,
  and license record,
- images respect PRoot’s constraints and Linexa’s runtime ownership of mounts, users,
  and initialization,
- compatibility is a measurable level with recorded evidence, not a marketing claim,
  and
- multiple distributions, releases, builds, and architectures can coexist without
  repository fragmentation.

### 1.1 In scope

- ARM64 (`aarch64`) Linux userspaces for Android ARM64 devices.
- Debian-family and non-Debian distributions that can run under PRoot.
- Archive formats and layouts accepted by the Linexa installer.
- Root-level `.linexa.yaml` metadata and its relationship to bundled app profiles.
- Catalog, recipe, build-report, and artifact schemas.
- Build, normalization, packaging, SBOM, licensing, testing, and release evidence.
- Third-party recipe contribution and conformance.

### 1.2 Out of scope

- 32-bit ARM, x86, x86_64, RISC-V, or other architectures in LRS 1.x. The schema is
  extensible, but no such artifact may be published as LRS 1.x conformant.
- Kernel images, bootloaders, device trees, kernel modules, or Android system images.
- systemd/OpenRC/sysvinit assumptions, mount privileges, loop devices, or namespace
  creation.
- Desktop, VNC, SSH, or application-layer configuration that Linexa owns.
- Host-side package installation or device flashing.
- A second installer, extractor, fixup pipeline, or runtime.

---

## 2. Normative references

- Linexa `docs/architecture/RUNTIME_ARCHITECTURE.md`
- Linexa `docs/ROOTFS_METADATA_SCHEMA.md`
- Linexa `DistroManifest.kt`, `RootFsDownloadStore.kt`, `RootFsArchiveDownloader.kt`,
  `StagedRootFsInstaller.kt`, `RootfsExtractor.kt`, `RootfsFixupService.kt`,
  `GuestRootfsInitializer.kt`, `ArchiveBoundaryAuditor.kt`,
  `ArchitectureCompatibility.kt`, and the integrity/generation models.
- `docs/LINEXA_ROOTFS_COMPATIBILITY_SPEC.md` (this document)
- `docs/BUILD_STANDARD.md`
- `docs/TESTING.md`
- `docs/LICENSING.md`
- `docs/RELEASE_PROCESS.md`
- JSON Schemas under `spec/`.

If the app and this specification disagree, the app’s behavior is authoritative for
compatibility, and this specification MUST be corrected. A producer MUST NOT rely on a
behavior that is not implemented by the app version it claims to support.

---

## 3. Terminology

| Term | Meaning |
|---|---|
| **Artifact** | One compressed RootFS archive and its evidence bundle. |
| **Distribution** | A Linux distribution family, e.g. Debian, Ubuntu, Alpine. |
| **Release** | A distribution version or codename, e.g. Debian 12 bookworm. |
| **Build** | One execution of a recipe producing one artifact. Identified by a build ID. |
| **Architecture** | LRS identifier `arm64`; Linux userspace `aarch64`; Android ABI `arm64-v8a`. |
| **Catalog** | The machine-readable list of artifacts and their metadata. |
| **Recipe** | The pinned instructions and inputs used to produce an artifact. |
| **Profile** | A `.linexa.yaml` metadata document and its install/runtime declarations. |
| **Compatibility level** | One of `experimental`, `build-validated`, `linexa-compatible`, `device-verified`. |
| **Channel** | `experimental` or `stable`. |
| **Evidence bundle** | Build report, package inventory, SBOM, license bundle, test logs, checksums. |
| **Producer** | The person or automation that builds and publishes an artifact. |
| **Consumer** | Linexa or another tool that reads the catalog and installs an artifact. |

---

## 4. Versioning

### 4.1 Independent versions

LRS uses independent semantic versions for:

- the **specification** (`1.0.0`),
- the **catalog schema** (`lrs-catalog/1`),
- the **recipe schema** (`lrs-recipe/1`),
- the **build report schema** (`lrs-build-report/1`),
- each **artifact** (`artifact_id` plus `build_id`), and
- each **distribution release** (vendor version/codename).

A change to a distribution version MUST NOT change the LRS specification version. A
change to the specification MUST NOT force a catalog-wide artifact rebuild unless the
compatibility contract changes.

### 4.2 Compatibility of schemas

- Adding an optional field is a minor schema change.
- Removing or renaming a field, changing its meaning, or making an optional field
  required is a major schema change.
- Consumers MUST ignore unknown fields in objects they read.
- Producers MUST NOT reuse a field name with a different meaning.

### 4.3 Artifact identity

An artifact’s stable identity is:

```
<distro_id>-<release>-<architecture>-<build_id>
```

Example: `debian-12-bookworm-arm64-20261210T120000Z-1`.

The artifact ID MUST be unique across the catalog. Rebuilding the same recipe produces a
new `build_id` and therefore a new artifact ID. The SHA-256 is the content identity; the
artifact ID is the catalog identity.

---

## 5. Compatibility levels

Compatibility is cumulative. Each level includes the requirements of the levels before
it.

### 5.1 `experimental`

- A recipe and an artifact exist.
- The archive may be incomplete or under active development.
- The producer MUST NOT present it as installable in the stable channel.
- The catalog entry MUST set `channel: experimental` and `compatibility: experimental`.
- The app MUST show a warning and SHOULD hide it from ordinary users by default.

### 5.2 `build-validated`

Requires all of:

- a successful reproducible build from a recipe in the repository,
- a SHA-256 checksum,
- a build report with resolved package versions and source URLs,
- a package inventory and SPDX SBOM,
- a license bundle or documented license-preservation method,
- a successful archive inspection (no host paths, L2S artifacts, hardlinks, device
  nodes, or forbidden special files),
- valid root-level `.linexa.yaml`,
- a package database consistent with the inventory, and
- a passing schema and metadata validation suite.

A `build-validated` artifact has not necessarily been installed through Linexa.

### 5.3 `linexa-compatible`

Requires all of `build-validated` plus:

- successful extraction under host PRoot using the same command shape as Linexa,
- a passing PRoot smoke test (shell, package manager, account files, health check),
- confirmation that the image tolerates Linexa’s DNS and account fixups,
- confirmation that runtime-owned paths are absent or safe,
- confirmation that no image content assumes systemd, init, mounts, or kernel modules,
- a recorded compatibility report naming the Linexa app version and extractor
  assumptions, and
- a catalog entry with `compatibility: linexa-compatible`.

This is the minimum level for the `stable` channel.

### 5.4 `device-verified`

Requires all of `linexa-compatible` plus:

- installation on a real ARM64 Android device through an unmodified Linexa build,
- a successful download, checksum verification, extraction, fixup, activation, and
  first terminal launch,
- a successful package-manager operation (for example `apt-get update`) or an
  explicitly documented offline equivalent,
- a successful relaunch after app restart or device reboot,
- recorded evidence: device model, Android version, Linexa version/build, app logs,
  screenshots, and the command outputs, and
- a catalog entry with `compatibility: device-verified` and a non-empty
  `verified_devices` list.

A device-verified claim is specific to the recorded device/app build. It MUST NOT be
generalized to other devices or app versions without new evidence.

---

## 6. Artifact requirements

### 6.1 Architecture

- LRS identifier: `arm64`.
- Linux userspace: `aarch64`.
- Android ABI: `arm64-v8a`.
- The artifact MUST contain only `aarch64` ELF binaries for executable content.
- The producer MUST verify the ELF class/machine of every ELF file and record the result
  in the build report.
- The app MUST map `arm64` to `arm64-v8a` only at the Android boundary; the artifact
  identity and catalog MUST use `arm64`.
- An artifact for any other architecture MUST NOT be published under LRS 1.x.

### 6.2 Archive format

- Default: `tar.xz`.
- Allowed: `tar.zst`, `tar.gz`, plain `tar`.
- Not allowed for new LRS artifacts: ZIP, 7z, rar, or self-extracting formats.
- Every entry name MUST be relative and MUST begin with `./` (for example
  `./etc/passwd`).
- The archive MUST have no wrapper directory. `strip_components` MUST be `0`.
- The archive MUST be a regular file, not a sparse file that extracts unpredictably.
- The compressed artifact MUST be smaller than 2 GiB (GitHub’s per-release-asset limit)
  and SHOULD be smaller than 1 GiB for practicality.
- The uncompressed size MUST be recorded and MUST remain within the app’s configured
  limit.

### 6.3 Checksums

- Every artifact MUST publish a SHA-256 digest.
- The digest MUST be computed over the exact compressed bytes.
- The catalog entry MUST include the digest, file name, and byte size.
- A missing digest is a hard failure. LRS does not permit checksum waivers.
- The producer SHOULD also publish the SHA-256 of the uncompressed tar stream and the
  package inventory for independent verification.

### 6.4 Root layout

The artifact MUST contain a complete Linux root filesystem at the archive root,
including at least:

```
./bin -> usr/bin
./etc/
./home/
./lib -> usr/lib
./opt/
./root/
./sbin -> usr/sbin
./srv/
./tmp/          (mode 1777, empty)
./usr/
./var/
./.linexa.yaml  (regular file)
```

The following paths are runtime-owned and MUST be empty directories or absent:

- `./proc/`
- `./sys/`
- `./dev/`
- `./run/`
- `./dev/shm/`
- `./tmp/`

`./dev` MUST NOT contain device nodes, and `./run`/`./dev/shm`/`./tmp` MUST NOT contain
runtime state.

### 6.5 Metadata

- A regular root-level `./.linexa.yaml` is REQUIRED for a `linexa-compatible` artifact.
- It MUST parse under Linexa’s supported schema (`schema_version` 1 or 2).
- It MUST declare `distro.id`, `distro.name`, and `architecture`.
- `architecture` MUST be `arm64`.
- It SHOULD declare the package manager, environment shell, home, health check, and
  presentation.
- It MUST NOT declare the `linexa` account, `/home/linexa` contents, generation
  identity, runtime bind mounts, `/tmp` provisioning, `/dev/shm` provisioning, `/run`
  provisioning, or sudo bridge installation that the app owns.
- It MUST NOT contain arbitrary root command strings outside the documented schema
  fields.
- Any `init` commands MUST be idempotent, non-interactive, and safe without systemd,
  mounts, kernel modules, network, or root privileges beyond PRoot’s emulation.
- Because native metadata replaces the app’s bundled profile, a producer that wants the
  bundled profile’s behavior MUST embed the full curated profile, not a partial file.
- The metadata file MUST NOT declare a desktop session or package manager that the
  image does not contain.

### 6.6 Accounts and authentication files

- `./etc/passwd`, `./etc/shadow`, `./etc/group`, and `./etc/gshadow` MUST be regular
  files, not symlinks.
- They MAY be mode `0000` or `0600`/`0640`; the app repairs permissions before editing.
- The image MUST NOT contain a pre-created `linexa` account or `/home/linexa` content.
- The image MUST tolerate the app appending its own identity entries and creating the
  `linexa` account.
- A locked root password is acceptable.
- `./etc/resolv.conf` MAY be a regular file or absent; the app replaces it. It MUST NOT
  be a symlink into a runtime directory that does not exist at install time.
- `./etc/machine-id` MUST be empty or absent.
- `./etc/hostname` and `./etc/hosts` SHOULD be neutral and MUST NOT contain a host
  device name, user name, or build-host path.

### 6.7 Links and special files

- Absolute symlinks whose targets are guest paths are allowed, but the producer SHOULD
  convert safe absolute targets to relative targets when doing so is semantically
  identical.
- A symlink target MUST NOT point outside the guest root or into a build-host path.
- The archive MUST NOT contain `.l2s.*` entries or any PRoot `--link2symlink` artifact.
- The archive MUST NOT contain hardlink entries. Hardlinked content MUST be materialized
  as regular files.
- The archive MUST NOT contain block devices, character devices, FIFOs, sockets, or
  other special files.
- The archive MUST NOT contain `..` path segments, absolute entry names, or duplicate
  entries that resolve to the same path.

### 6.8 Ownership and permissions

- All entries MUST be owned by uid 0 by default.
- Debian-family groups for shadow/utmp/tty/mail files MUST be preserved where the
  distribution requires them; the build report MUST list the exceptions.
- Modes MUST be preserved for regular files and directories, including `1777` for
  `/tmp` and `/var/tmp`.
- Setuid/setgid bits MAY be preserved from the distribution. Under PRoot they are not a
  privilege boundary; LRS documents this rather than stripping them.
- File capabilities and extended attributes are not preserved by the LRS tar writer and
  MUST NOT be required for correctness under PRoot.
- `/root` SHOULD be `0700`; `/home` SHOULD be `0755`.

### 6.9 Content hygiene

The artifact MUST NOT contain:

- `/data/data/...` or any Android app-private path,
- `/system/bin`, `/sdcard`, `/storage`, or other Android host paths,
- the build host’s home directory or user name,
- SSH host keys, authorized keys, shell history, editor history, or credentials,
- APT lists, downloaded `.deb` files, build logs, or debootstrap state,
- a non-empty `/var/log` or `/tmp`,
- a populated `/root` home,
- a real `/etc/machine-id`,
- package-manager lock files or PID files,
- a custom `/etc/fstab` that assumes mounts, or
- a custom init system or service that starts at boot.

A text scan for host-path markers MUST run during validation. Known upstream
false positives (for example Debian’s Perl `Cwd.pm` reference to `/system/bin/sh`) MUST
be recorded in the build report rather than silently ignored.

### 6.10 Package manager

- The image MUST contain a working package manager consistent with its metadata:
  - Debian/Ubuntu: `apt-get`, `dpkg`, `dpkg-query` usable under PRoot.
  - Alpine: `apk`.
  - Arch: `pacman`.
  - Fedora: `dnf` or the declared provider.
- The package database MUST be internally consistent (`dpkg --audit` clean for Debian;
  equivalent checks for other managers).
- The image SHOULD include `ca-certificates` and a working HTTPS package source for the
  release.
- The package sources SHOULD use HTTPS where the distribution supports it.

### 6.11 Init, mounts, and kernel

- The image MUST NOT require an init system to boot under PRoot.
- The image MUST NOT require a kernel module, a mount, a loop device, a namespace, or a
  device node to reach a usable shell.
- The image MAY include init-system packages, but they MUST be inert at install time and
  MUST NOT be declared as required runtime behavior.
- `/etc/fstab` SHOULD be a neutral template or absent.
- `/etc/mtab` SHOULD point to `/proc/self/mounts`.

### 6.12 Networking

- The image MUST NOT bake a device-specific DNS server as a requirement.
- `/etc/resolv.conf` is replaced by the app; the image MUST tolerate replacement.
- The image SHOULD include CA certificates and correct package-source URLs.
- The image MUST NOT require a network at first boot to reach a shell.

### 6.13 Security

- The image MUST NOT contain secrets, tokens, passwords, private keys, or signing keys.
- The image MUST NOT contain a setuid root shell or a pre-authorized sudoers entry for
  an unprivileged account.
- The image MUST NOT weaken the app’s path, symlink, account-file, or checksum checks.
- The image MUST NOT ship a custom `sudo` wrapper that bypasses Linexa’s bridge.
- The image MUST NOT declare metadata that causes the app to skip validation.

---

## 7. Catalog requirements

### 7.1 Canonical catalog

- The repository MUST contain `catalog/catalog.json`.
- The catalog MUST be machine-readable JSON and MUST validate against
  `spec/lrs-catalog.schema.json`.
- The app MUST consume this catalog (directly or via a bundled snapshot) instead of
  scattered hardcoded URLs.
- The catalog MUST be the single source of truth for artifact identity, download URL,
  checksum, size, architecture, channel, compatibility, and provenance.
- A catalog MAY contain multiple distributions, releases, builds, and architectures.
- The catalog MUST NOT contain a checksumless artifact.

### 7.2 Required artifact fields

Each artifact record MUST include:

- `artifact_id` — stable, unique, lowercase, URL-safe;
- `distro` — `{id, name}`;
- `release` — `{version, codename?, rolling?}`;
- `architecture` — `arm64`;
- `channel` — `experimental` or `stable`;
- `compatibility` — one of the four levels;
- `artifact` — `{file_name, url, format, size_bytes, sha256, uncompressed_size_bytes,
  strip_components, archive_root}`;
- `linexa` — `{min_app_version, metadata_path, checksum_required}`;
- `provenance` — `{recipe, build_id, built_at, source_date_epoch, builder, package_count,
  package_inventory_sha256, sbom_url, licenses_url, build_report_url}`;
- `published_at` — required for published records; a `draft: true` record omits it;
- `deprecated` — boolean;
- `notes` — human-readable string.

A record MAY include `verified_devices`, `supersedes`, `deprecated_at`, `replaced_by`,
`source`, `signature`, and `extraction` details. A record with `draft: true` is not
installable: consumers MUST hide it, and no draft may be served from a public catalog
URL.

### 7.3 URLs

- Download and evidence URLs MUST use HTTPS.
- URLs MUST be immutable: a released artifact URL MUST NOT be overwritten with different
  bytes. A rebuild gets a new URL and a new artifact ID.
- GitHub Releases are the default host. The producer MUST verify that each asset is
  under 2 GiB and that the release has no more than 1,000 assets.
- The catalog MUST NOT use a floating `latest` URL for a stable artifact.
- A deprecated artifact MAY remain downloadable; its URL MUST remain valid for existing
  workspaces.

### 7.4 Channels

- `experimental` artifacts MAY change or disappear.
- `stable` artifacts MUST be immutable, checksum-verified, and at least
  `linexa-compatible`.
- A stable artifact MUST NOT be replaced in place. A fix produces a new artifact and a
  catalog update that deprecates the old one.
- The app SHOULD default to `stable` for new installs and MAY offer an opt-in
  experimental channel.

### 7.5 Deprecation

A deprecated artifact MUST set:

```json
{
  "deprecated": true,
  "deprecated_at": "2026-12-10T00:00:00Z",
  "replaced_by": "debian-12-bookworm-arm64-...",
  "notes": "Reason and migration guidance."
}
```

Deprecation MUST NOT delete the artifact or its evidence. Existing installed
workspaces keep working. The app SHOULD hide deprecated artifacts from new installs and
SHOULD show the replacement.

### 7.6 Catalog signature and integrity

- The catalog SHOULD be signed or published with a detached digest that the app pins or
  verifies.
- If signing is not available, the app MUST pin the catalog’s SHA-256 in a release and
  verify it before use.
- The app MUST verify each artifact’s SHA-256 before installation.
- The app MUST NOT fall back to an unverified upstream URL when an LRS artifact is
  unavailable. It MAY use a bundled, pinned fallback catalog.

---

## 8. Recipe requirements

A recipe MUST be a machine-readable document validated against
`spec/lrs-recipe.schema.json`, plus any referenced package list and metadata file.

It MUST declare:

- recipe schema version and recipe ID;
- distribution ID, name, version, codename, and rolling flag;
- architecture `arm64`;
- builder type and version (for example debootstrap 1.0.145);
- source mirror(s), suite, components, and snapshot timestamp when used;
- package set or package list path;
- variant (for example `minbase`);
- metadata path;
- normalization rules and known exceptions;
- archive format and compression level;
- output artifact naming;
- expected package count or size range;
- license policy and allowed repositories;
- test profile (minimum compatibility level).

A recipe MUST NOT:

- download and repackage a vendor rootfs tarball while claiming to have built it,
- use a floating `latest` URL for a stable artifact,
- include proprietary packages without an explicit redistribution approval,
- rely on host hardlinks, host root, or host mounts,
- use `sudo`, `systemd-nspawn`, `chroot`, Docker, or a VM that is unavailable on the
  supported build host, or
- silently skip checksum or signature verification.

---

## 9. Build and reproducibility

### 9.1 Build host

The reference build host is a non-root aarch64 Android/Termux environment with:

- `debootstrap`,
- `proot` with `--link2symlink`,
- `tar`, `xz`, `zstd`, `gzip`,
- Python 3.11+,
- `sha256sum`, and
- network access to the declared sources.

The build MUST NOT require host root, host mounts, host hardlinks, or a Linux kernel
feature that Android denies.

### 9.2 Determinism

- Entries MUST be sorted by path.
- The tar format MUST be GNU tar.
- mtimes MUST be clamped to `SOURCE_DATE_EPOCH` (default `2026-01-01T00:00:00Z`).
- Ownership MUST be normalized.
- Compression MUST use deterministic settings and a single worker where the compressor
  is not guaranteed deterministic across thread counts.
- The build report MUST record the compressor name/version and settings.
- A rebuild with the same recipe, same resolved inputs, and same epoch SHOULD produce a
  byte-identical archive. If it does not, the build report MUST explain why.
- The build SHOULD record the SHA-256 of every downloaded input and every installed
  package version.

### 9.3 Pinning

- The recipe MUST pin the suite and package set.
- The recipe SHOULD pin a Debian snapshot timestamp (or equivalent) for byte-level
  reproducibility.
- If a snapshot is not used, the build report MUST record the resolved package versions
  and the mirror state so the build can be reconstructed approximately.
- A stable artifact MUST have a recorded `source_date_epoch` and build timestamp.

### 9.4 Normalization

Before archiving, the build MUST:

- remove host-path skeletons,
- resolve and remove L2S chains,
- rewrite host-absolute symlinks to relative or guest-absolute targets,
- break hardlinks into regular files,
- reject device nodes and special files,
- enforce account-file regularity,
- clear machine-id, logs, tmp, apt state, and debootstrap state,
- set the neutral hostname/hosts/resolv.conf policy,
- install the curated `.linexa.yaml`,
- verify aarch64 ELF content, and
- verify the package database.

### 9.5 Evidence

The build MUST produce:

- the compressed artifact,
- its SHA-256,
- a build report (JSON),
- a package inventory (JSON),
- an SPDX SBOM (JSON),
- a license bundle or a documented in-image license-preservation record,
- a file inventory or manifest,
- validation logs, and
- a PRoot smoke-test log for `linexa-compatible`.

---

## 10. SBOM and licensing

### 10.1 Package inventory

The inventory MUST list every installed package with:

- name,
- version,
- architecture,
- status,
- maintainer,
- section/priority,
- installed size,
- homepage (if declared),
- dependencies (if declared), and
- license expression or `NOASSERTION` with the copyright-file path.

### 10.2 SPDX SBOM

The SBOM MUST be SPDX 2.3 JSON (or a later version with a documented mapping) and MUST
include:

- document name, namespace, creation info, and creators;
- one package per installed package;
- SPDX IDs, names, versions, download location (`NOASSERTION` when not redistributable),
  license concluded/declared, copyright text, and external references (purl);
- a `DESCRIBES` relationship from the document to each package; and
- the artifact’s SHA-256 as an external reference or annotation.

### 10.3 License preservation

- The image SHOULD retain `/usr/share/doc/<package>/copyright` files from the
  distribution.
- The release MUST include a license bundle containing the copyright files and common
  license texts, or a machine-readable index that points to them inside the image.
- The producer MUST review the package set for redistribution restrictions.
- Packages with unclear or proprietary redistribution terms MUST block publication.
- The repository’s own code/docs license MUST NOT be presented as the license of the
  distribution packages.

### 10.4 Notices

The release notes MUST identify the distribution, version, architecture, and the fact
that the artifact contains third-party packages under their own licenses. The full
license bundle is the authoritative notice set.

---

## 11. Verification and evidence

### 11.1 Automated checks (all levels)

- JSON Schema validation for catalog, recipe, and build report.
- Artifact SHA-256 and size verification.
- Tar entry safety: relative names, no traversal, no duplicates, no special files, no
  hardlinks, no L2S entries, no host paths.
- Metadata validation: parse, schema, architecture match, forbidden fields.
- Account-file regularity.
- Symlink target safety.
- ELF architecture check.
- Package database consistency.
- Inventory/SBOM consistency.
- License bundle presence.
- Runtime-owned path hygiene.

### 11.2 Host PRoot checks (`linexa-compatible`)

- Extract with the same `proot --link2symlink tar` shape as the app.
- Run `/bin/sh -c '...'` under PRoot with the app’s bind set.
- Verify `dpkg --audit` (or equivalent) is clean.
- Verify the package manager can run `--version` and `check`.
- Verify `/etc/passwd`, `/etc/shadow`, `/etc/group`, `/etc/gshadow` are readable after
  fixup.
- Verify the health-check command exits 0.
- Verify no host path leaks into the guest.
- Verify the image can be launched without an init system.

### 11.3 Device checks (`device-verified`)

- Install through the unmodified Linexa pipeline.
- Record the artifact ID, SHA-256, app version, device model, Android version, and
  timestamps.
- Complete the full download → verify → extract → fixup → activate → terminal flow.
- Run a package-manager operation and the declared health check.
- Restart the app and/or device and verify the workspace still starts.
- Capture logs and screenshots.

### 11.4 Evidence retention

- Evidence MUST be attached to the release or stored in a stable, immutable location.
- Test logs MUST identify the exact artifact SHA-256 and the test environment.
- A compatibility claim without evidence is invalid.

---

## 12. Third-party recipes and conformance

### 12.1 Contribution

A third-party producer MAY submit:

- a recipe,
- a package list,
- a `.linexa.yaml`,
- a build report template,
- test evidence, and
- a catalog entry proposal.

The Linexa maintainer reviews for:

- source legitimacy and redistribution rights,
- no vendor-image repackaging,
- no checksum waiver,
- no hidden binary blobs,
- no proprietary packages,
- no security rule relaxation,
- reproducibility, and
- device evidence.

### 12.2 Conformance claim

A third-party artifact MAY claim LRS conformance only if:

- it validates against the published schemas,
- it passes the published conformance tests,
- its evidence is public and reproducible,
- its compatibility level is accurate, and
- it uses the LRS catalog fields without private extensions that change semantics.

### 12.3 No endorsement by omission

A catalog entry or a passing test does not imply that the Linexa maintainer endorses
the distribution’s upstream project. The catalog records provenance; it does not transfer
trademark rights or warranty.

---

## 13. App integration contract

The app MUST:

- fetch or bundle the LRS catalog,
- verify the catalog digest/signature,
- resolve artifact identity and architecture explicitly,
- verify the artifact SHA-256 before install,
- preserve the existing extraction, fixup, boundary, staging, and activation pipeline,
- show compatibility level, channel, and deprecation state,
- keep a bundled fallback catalog for offline use, and
- never silently downgrade verification or substitute an upstream URL.

The app MUST NOT:

- use `arm64-v8a` as the Linux artifact identity,
- construct the same archive request in multiple inconsistent places,
- treat a missing checksum as “skip”,
- install a `stable` artifact below `linexa-compatible`,
- ignore deprecation, or
- bypass metadata precedence rules.

---

## 14. Change control

- LRS changes are proposed by pull request with a rationale and migration notes.
- A major spec change requires a new catalog schema major version and an app migration
  plan.
- A minor spec change requires updated schemas, tests, and documentation.
- A patch change requires documentation and test updates but no schema change.
- A distribution release update is an artifact/catalog change, not a spec change.
- Security fixes may be expedited, but the evidence and deprecation rules still apply.

---

## Appendix A — Architecture mapping

| Context | Value |
|---|---|
| LRS artifact | `arm64` |
| Linux userspace | `aarch64` |
| ELF machine | `EM_AARCH64` (183) |
| Android ABI | `arm64-v8a` |
| App compatibility gate | rejects known non-ARM64 |
| GitHub asset | architecture-independent bytes |

The app MUST map `arm64` → `arm64-v8a` at the Android boundary and MUST NOT persist
`arm64-v8a` in the catalog or artifact identity.

## Appendix B — Forbidden and required paths

| Path | Requirement |
|---|---|
| `./.linexa.yaml` | Required regular file for `linexa-compatible` |
| `./etc/passwd` | Regular file |
| `./etc/shadow` | Regular file |
| `./etc/group` | Regular file |
| `./etc/gshadow` | Regular file |
| `./etc/machine-id` | Empty or absent |
| `./etc/resolv.conf` | Regular file or absent; never a runtime-dir symlink |
| `./etc/mtab` | Symlink to `/proc/self/mounts` (recommended) |
| `./tmp` | Directory, mode 1777, empty |
| `./proc`, `./sys`, `./dev`, `./run`, `./dev/shm` | Empty directories or absent |
| `./data/data/...` | Forbidden |
| `./.l2s.*` | Forbidden |
| Hardlink entries | Forbidden |
| Device/FIFO/socket entries | Forbidden |
| `./home/linexa` | Forbidden (runtime-owned) |
| `./root/.bash_history` | Forbidden |
| `./var/lib/apt/lists/*` | Forbidden |
| `./var/cache/apt/archives/*` | Forbidden |
| `./debootstrap/` | Forbidden |
| Populated `./var/log` | Forbidden |
| `./etc/ssh/ssh_host_*` | Forbidden |

## Appendix C — Metadata field restrictions

Allowed top-level keys (schema 1/2):

- `linexa.schema_version`
- `linexa.distro`
- `linexa.architecture`
- `linexa.rootfs`
- `linexa.desktop`
- `linexa.package_manager`
- `linexa.environment`
- `linexa.workspace`
- `linexa.shell_config`
- `linexa.init`
- `linexa.health_check`
- `linexa.metadata`
- `linexa.shortcuts`

Forbidden content:

- pre-created `linexa` account or home,
- generation identity,
- bind mounts or mount commands,
- custom `sudo` bridge that bypasses the app,
- arbitrary package-manager command templates outside the compiled providers,
- network-required first-boot commands that block reaching a shell,
- systemd/init enablement,
- device-specific hostnames, DNS servers, or credentials,
- shortcuts that download and execute unsigned remote scripts.

## Appendix D — Conformance checklist

- [ ] Recipe validates and pins inputs.
- [ ] Build runs without host root, mounts, or hardlinks.
- [ ] Tree normalization removes L2S, host paths, special files, and secrets.
- [ ] `.linexa.yaml` validates and matches the artifact architecture.
- [ ] Account files are regular.
- [ ] Runtime-owned paths are empty or absent.
- [ ] Package database is clean.
- [ ] ELF files are aarch64.
- [ ] Archive is deterministic and under 2 GiB.
- [ ] SHA-256 is published.
- [ ] Build report, inventory, SBOM, and license bundle exist.
- [ ] Archive verifier passes.
- [ ] PRoot smoke test passes.
- [ ] Catalog entry validates and is immutable.
- [ ] Compatibility level matches the evidence.
- [ ] Device acceptance is recorded for `device-verified`.
- [ ] Deprecation and replacement fields are correct.
