# LRS Build Standard

This document defines how LRS artifacts are built. It complements
[`LINEXA_ROOTFS_COMPATIBILITY_SPEC.md`](LINEXA_ROOTFS_COMPATIBILITY_SPEC.md) and is
normative for producers.

## 1. Reference host

The reference build host is a non-root aarch64 Android/Termux or Linux environment:

| Tool | Minimum / reference | Notes |
|---|---|---|
| CPU | aarch64 | No cross-compilation for LRS 1.x |
| `proot` | Termux/Linux build with `--link2symlink` | Required for guest execution |
| `debootstrap` | 1.0.145 | Required only for Debian recipes; pinned in the recipe |
| `tar`, `xz`, `zstd`, `gzip`, `ar` | distribution versions | Archive/extraction/checksum tooling |
| `curl` | current | Downloads pinned sources into the build cache |
| `python3` | 3.11+ | Build, normalization, SBOM, validation |
| PyYAML, jsonschema | current | Recipe and schema handling |
| `sha256sum` | coreutils | Artifact checksums |
| Network | HTTPS/HTTP to the declared mirrors | Sources and mirrors recorded in the build report |

The build MUST NOT require host root, host mounts, host hardlinks, Docker, a VM, a Linux
namespace, or a kernel module. Android app-private storage denies hardlinks, so guest
stages use PRoot `--link2symlink` and normalization removes the resulting artifacts.
Each guest package manager runs inside PRoot using the distribution's own tools; the
host package manager is never used for guest packages. Fedora builds start from the
official Minimal Container OCI layer and run DNF5 inside the guest.

## 2. Repository and workspace layout

```
linexa-rootfs/
├── catalog/catalog.json
├── recipes/<distro>/<release>/
│   ├── recipe.yaml
│   ├── packages.txt
│   ├── linexa.yaml
│   └── sources.list            # Debian family where applicable
├── scripts/
├── spec/
├── tests/
├── docs/
├── build/            # ignored, disposable
└── dist/             # ignored, disposable release staging
```

Build output MUST go under `build/`. Release staging MUST go under `dist/`. Neither is
committed. The extracted tree, archive, checksum, evidence, and logs are all disposable
and reproducible from the recipe.

## 3. Recipe contract

A recipe is a YAML document validated against `spec/lrs-recipe.schema.json`. It MUST
declare at least:

```yaml
schema_version: lrs-recipe/1
id: debian-bookworm-arm64
distro:
  id: debian
  name: Debian GNU/Linux
  version: "12"
  codename: bookworm
  rolling: false
architecture: arm64
builder:
  type: debootstrap          # debootstrap | ubuntu-base | alpine | archlinux | fedora
  version: "1.0.145"
  suite: bookworm
  mirror: https://deb.debian.org/debian
  components: [main]
  variant: minbase
  include: [procps, adduser, ca-certificates, debian-archive-keyring]
package_manifest: packages.txt
metadata: linexa.yaml
normalization:
  host_path_markers: ["/data/data/com.termux", "/data/user/0"]
  remove_empty_host_trees: ["data"]
  rewrite_host_symlinks: true
  remove_l2s: true
  break_hardlinks: true
archive:
  format: tar.xz
  compression: {program: xz, level: 6, threads: 1}
output:
  name: debian-12-bookworm-arm64
  channel: experimental
license_policy:
  allowed_components: [main]
  block_non_free: true
```

The recipe MUST name the exact upstream release/source and package set. A floating
suite or `latest` URL is forbidden for a stable artifact. Builder-specific fields:

| `builder.type` | Required inputs | Notes |
|---|---|---|
| `debootstrap` | `suite`, `mirror`, `version`, `keyring_version`/`keyring_mirror` | Optional `debootstrap_url`/`debootstrap_sha256`; pinned keyring package; upstream debootstrap replaces the Termux script before stage 2 |
| `ubuntu-base` | `url`, `sha256`, `mirror`, `suites`, `security_suites`, `components` | Bootstraps over HTTP until `ca-certificates` is installed, then switches to HTTPS |
| `alpine` | `url`, `sha256`, `repositories` | Official minirootfs plus `apk add`; repositories pinned to release branch |
| `archlinux` | `url`, `md5_url`/`md5`, `mirrors`, `keep_packages` | Computes the pacman dependency closure of `keep_packages`, removes other base packages, upgrades, recomputes closure, patches `pacman.conf` for PRoot (`DownloadUser = root`, sandbox disabled) |
| `fedora` | `url`, `sha256` | Extracts the official Minimal Container OCI layer, installs `include` packages and upgrades with DNF5 |

## 4. Build stages

### 4.1 Stage 0 — Preflight

- Verify host architecture is aarch64.
- Verify required tools for the selected builder.
- Validate the recipe, package list, and metadata.
- Create a fresh workspace under `build/<artifact-id>/`.
- Record the recipe SHA-256, tool versions, start time, and source URLs.

### 4.2 Stage 1 — Native bootstrap

Each builder uses the distribution's native bootstrap path, not a generic rootfs hack:

- **Debian (`debootstrap`)** — download and verify the pinned keyring package and
  upstream debootstrap tarball; run `debootstrap --arch=arm64 --foreign`; run the
  upstream second stage under PRoot (`-0`, `--link2symlink`, `env -u LD_PRELOAD`);
  preserve stage-1 `/debootstrap` metadata and overlay the pinned upstream scripts.
  Apply neutral configuration, install packages, update APT sources to HTTPS with
  `main` only, and clean APT lists/caches.
- **Ubuntu (`ubuntu-base`)** — download the pinned Ubuntu Base tarball and verify its
  SHA-256; extract; configure neutral base; install declared packages and upgrade over
  HTTP until `ca-certificates` is present; rewrite sources to HTTPS and run
  `apt-get check`.
- **Alpine (`alpine`)** — download and verify the pinned minirootfs tarball; extract;
  write the pinned repositories file; run `apk update` and install declared packages
  (`ca-certificates`).
- **Arch Linux ARM (`archlinux`)** — download the official ALARM rootfs (MD5
  verification when configured); initialize/populate the pacman keyring; compute the
  dependency closure of `keep_packages`; remove non-closure packages; run
  `pacman -Syu`; recompute and enforce the closure; patch `pacman.conf` only through
  supported options needed for PRoot; clean pacman caches and sync DBs.
- **Fedora (`fedora`)** — download and verify the pinned Fedora Minimal Container OCI
  archive; extract the rootfs layer safely (including whiteouts); install declared
  packages and upgrade with DNF5; clean caches and logs.

### 4.3 Stage 2 — Base configuration

Apply neutral, portable configuration (`BuildContext.configure_base`):

- `/etc/hostname`: the distribution's generic name, never the device name.
- `/etc/hosts`: localhost entries only.
- `/etc/resolv.conf`: a regular file with public resolvers, or absent. The app replaces
  it at install time.
- Package-manager sources: HTTPS where supported, release-pinned, and restricted to the
  recipe's allowed components.
- `/etc/machine-id`: empty.
- `/tmp`: directory mode 1777; `/root` 0700; `/home` 0755.
- `/proc`, `/sys`, `/dev`, `/run`, `/dev/shm`: empty directories.
- Remove build caches, logs, and temporary files.
- Do not create `linexa`, `/home/linexa`, or any runtime state.

### 4.4 Stage 3 — Package database and manager checks

Run checks inside the guest before normalization: `dpkg --audit` and `apt-get check`
(Debian/Ubuntu), `apk info` (Alpine), `pacman -Dk` (Arch), and `rpm --verifydb` plus
`dnf --version` (Fedora). Collect package inventories as JSON (and RPM metadata for
Fedora) and fail on any inconsistency.

### 4.5 Stage 4 — Normalization

Run `scripts/normalize_rootfs.py`. It MUST:

1. Remove empty build-host skeletons such as `data/data/com.termux/...` when they match
   the recipe’s markers.
2. Resolve L2S chains:
   - find symlinks whose name or target contains `.l2s.`,
   - resolve the final regular target,
   - choose the public canonical path (prefer the original basename for RPM hardlink
     artifacts, avoid `.build-id` metadata aliases),
   - rename the payload to the canonical path,
   - replace other public links with relative symlinks,
   - remove the `.l2s.*` entries.
3. Rewrite symlinks whose target is an absolute path under the build root to relative
   targets.
4. Reject or remove symlinks whose targets point to build-host paths outside the root.
5. Break hardlinks by copying content.
6. Verify account files are regular.
7. Remove device nodes, FIFOs, sockets, and other special files.
8. Clear `/tmp`, `/var/tmp`, `/var/log`, `/root`, and `/home` contents.
9. Enforce `/tmp` and `/var/tmp` mode 1777, `/root` 0700, `/home` 0755.
10. Install the curated `.linexa.yaml`.
11. Remove build-time caches that change independently of package versions:
    APT/DNF/pacman/apk caches, package-manager sync/history files, and
    `var/cache/ldconfig/aux-cache`.
12. Set every `etc/shadow` “last change” day field to `0`. The base image has no
    password aging and all base accounts are locked; the field otherwise records the
    build date and breaks reproducibility.
13. Fail on any remaining forbidden path.

Because guest checks run after normalization and can recreate caches/logs, the build
MUST run `normalize_rootfs.py --reproducible-cleanup-only` as the last mutation before
archiving. This keeps one implementation of the cleanup rules and guarantees the
archive matches the recipe’s reproducible output.

Normalization is not allowed to hide a build error. If a symlink chain or hardlink cannot
be resolved safely, the build fails.

### 4.6 Stage 5 — Archive

Use `scripts/archive_rootfs.py`:

- sorted entries,
- `./` prefix,
- GNU tar format,
- uid 0 and the recipe’s group exceptions resolved from the rootfs's own `/etc/group`,
- mtimes clamped to `SOURCE_DATE_EPOCH` (default `2026-01-01T00:00:00Z`),
- no device nodes,
- hardlinks materialized as regular files,
- deterministic compression (single-thread xz level 6 by default),
- SHA-256 of the compressed bytes.

The archive MUST be written outside the rootfs tree.

### 4.7 Stage 6 — Evidence

The unified pipeline generates/stages:

- `build-report.json` and `manifest.json`,
- `packages.json` plus package-manager inventory/check logs,
- `sbom.spdx.json` (SPDX JSON; `dpkg`, `rpm`, `apk`, `pacman` inventories),
- `licenses.tar.xz` plus inventory summary,
- `evidence/archive-report.json` and `evidence/archive-verify.json`,
- `evidence/elf-check.log`, `evidence/normalize-report.json`,
- `evidence/proot-smoke.log` (extracted archive under host PRoot),
- `SHA256SUMS` in the local staging directory.

The release is not complete until every evidence file is present and referenced by the
catalog entry. Host PRoot smoke tests are not device acceptance.

## 5. Determinism rules

- Use a fixed `SOURCE_DATE_EPOCH` for a release line, or record the chosen epoch in the
  build report (`lrs-2027.01.01` uses `1767225600`).
- Sort all archive entries.
- Do not embed wall-clock timestamps in generated files. Use the build timestamp only in
  the build report/evidence, not in the artifact.
- Use `xz -6 -T1` or `zstd -19 -T1`; do not use multi-threaded compression for a stable
  artifact unless the build report proves byte-identical output.
- Record compressor name/version and settings.
- Record the SHA-256 (and MD5 where upstream publishes only MD5) of every downloaded
  input.
- Prefer snapshot mirrors for byte-level reproducibility; if not used, record resolved
  package versions and the mirror state. Rolling Arch and live Ubuntu/Fedora/Alpine
  repositories cannot promise byte reproducibility across time; a release without two
  clean comparisons states that explicitly instead of claiming reproducibility.

## 6. Ownership map

The default is uid 0 / gid 0. Group exceptions are listed in
`scripts/lib/ownership.py`; group ids are resolved from each rootfs's own `/etc/group`
(Alpine, Arch, Debian, Fedora, and Ubuntu do not all use the same gids), with the
historical Debian values as fixture fallback. These exceptions MUST be recorded in the
build report/ownership map:

| Path | fallback gid | group | mode override |
|---|---:|---|---|
| `etc/shadow` | 42 | shadow | — |
| `etc/gshadow` | 42 | shadow | — |
| `usr/bin/chage` | 42 | shadow | — |
| `usr/bin/expiry` | 42 | shadow | — |
| `usr/sbin/unix_chkpwd` | 42 | shadow | — |
| `usr/bin/wall` | 5 | tty | — |
| `usr/bin/write` | 5 | tty | — |
| `var/spool/mail` | 8 | mail | — |
| `var/log/lastlog` | 43 | utmp | 0664 |
| `var/log/wtmp` | 43 | utmp | 0664 |
| `var/log/btmp` | 43 | utmp | 0660 |

New exceptions require a test and a documentation update.

## 7. Failure policy

The build MUST fail, not warn, when:

- a source checksum or signature does not verify,
- the package database is inconsistent,
- an ELF file is not aarch64,
- a forbidden path or special file remains,
- `.linexa.yaml` is invalid or declares the wrong architecture,
- account files are symlinks,
- an L2S chain cannot be resolved,
- the archive contains host paths or a device node,
- the SBOM or license bundle cannot be generated, or
- the PRoot smoke test fails (for `linexa-compatible`).

## 8. Build report shape

See `spec/lrs-build-report.schema.json`. At minimum:

```json
{
  "schema_version": "lrs-build-report/1",
  "artifact_id": "debian-12-bookworm-arm64-20261210T120000Z-1",
  "recipe": "recipes/debian/bookworm/recipe.yaml",
  "recipe_sha256": "…",
  "build_id": "20261210T120000Z-1",
  "built_at": "2026-12-10T12:00:00Z",
  "source_date_epoch": 1767225600,
  "builder": {"name": "linexa-rootfs", "type": "debootstrap", "host_arch": "aarch64"},
  "tools": {"debootstrap": "1.0.145", "proot": "5.4.0", "xz": "5.6.2", "python": "3.12"},
  "distro": {"id": "debian", "version": "12", "codename": "bookworm"},
  "architecture": "arm64",
  "sources": [{"url": "…", "sha256": "…", "bytes": 123}],
  "packages": {"count": 94, "inventory_sha256": "…"},
  "artifact": {"file_name": "…", "sha256": "…", "size_bytes": 123, "uncompressed_size_bytes": 456},
  "normalization": {"l2s_removed": 6, "host_trees_removed": 1, "hardlinks_broken": 0},
  "verification": {"archive": "pass", "metadata": "pass", "elf": "pass", "pkgdb": "pass", "proot": "pass"},
  "compatibility": "linexa-compatible",
  "notes": "Known upstream false positives: …"
}
```

## 9. Cleanup

- Remove `build/<artifact-id>/rootfs` after the evidence is archived unless a developer
  explicitly keeps it for debugging.
- Never commit extracted trees, archives, or downloaded packages.
- The release staging directory may be kept locally for device testing, but it is not
  part of the repository.
