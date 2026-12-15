# LRS Build Standard

This document defines how LRS artifacts are built. It complements
[`LINEXA_ROOTFS_COMPATIBILITY_SPEC.md`](LINEXA_ROOTFS_COMPATIBILITY_SPEC.md) and is
normative for producers.

## 1. Reference host

The reference build host is a non-root aarch64 Android/Termux environment:

| Tool | Minimum / reference | Notes |
|---|---|---|
| CPU | aarch64 | No cross-compilation for LRS 1.x |
| `debootstrap` | 1.0.145 | The Termux package; pinned in the recipe |
| `proot` | Termux build with `--link2symlink` | Required for stage 2 |
| `tar` | GNU tar | GNU format for determinism |
| `xz` | 5.x | Deterministic single-thread mode |
| `zstd` | 1.5.x | Optional |
| `python3` | 3.11+ | Build, normalization, SBOM, validation |
| `sha256sum` | coreutils | Artifact checksums |
| Network | HTTPS/HTTP to the declared mirror | Recorded in the build report |

The build MUST NOT require host root, host mounts, host hardlinks, Docker, a VM, a Linux
namespace, or a kernel module. Android app-private storage denies hardlinks, so stage 2
uses PRoot `--link2symlink` and normalization removes the resulting artifacts.

## 2. Repository and workspace layout

```
linexa-rootfs/
├── catalog/catalog.json
├── recipes/<distro>/<release>/
│   ├── recipe.yaml
│   ├── packages.txt
│   ├── linexa.yaml
│   └── sources.list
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
architecture: arm64
builder:
  type: debootstrap
  version: "1.0.145"
  suite: bookworm
  mirror: https://deb.debian.org/debian
  components: [main]
  variant: minbase
  include: [procps, kmod, locales, adduser, ca-certificates, debian-archive-keyring]
package_manifest: packages.txt
metadata: linexa.yaml
normalization:
  host_path_markers: ["/data/data/com.termux"]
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

The recipe MUST name the exact suite and package set. A floating suite or `latest` URL is
forbidden for a stable artifact.

## 4. Build stages

### 4.1 Stage 0 — Preflight

- Verify host architecture is aarch64.
- Verify tools and versions.
- Validate the recipe, package list, and metadata.
- Create a fresh workspace under `build/<artifact-id>/`.
- Record the recipe SHA-256, tool versions, start time, and source URLs.

### 4.2 Stage 1 — Foreign debootstrap

```sh
debootstrap \
  --arch=arm64 \
  --foreign \
  --variant=minbase \
  --merged-usr \
  --keyring=<extracted debian-archive-keyring.gpg> \
  --include=<recipe include list> \
  <suite> <rootfs> <mirror>
```

- Extract the keyring from the official `debian-archive-keyring` package.
- Pin the keyring package version when the recipe requires byte reproducibility.
- Do not use the host’s package manager inside the guest.

### 4.3 Stage 2 — Second stage under PRoot

- Replace the guest’s Termux-patched debootstrap with the pristine upstream
  `debootstrap_<version>` script, functions, and scripts.
- Clear `var/lib/dpkg/status` and `var/lib/dpkg/updates/*` so the upstream second stage
  starts clean.
- Run:

```sh
env -u LD_PRELOAD proot --link2symlink -0 -r "$ROOTFS" -w / \
  -b /dev -b /proc -b /sys \
  /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root TERM=xterm \
  DEBIAN_FRONTEND=noninteractive \
  /bin/sh /debootstrap/debootstrap --second-stage
```

- `-0` is required for dpkg’s chown/mknod emulation.
- `--link2symlink` is required because the host filesystem denies hardlinks.
- `env -u LD_PRELOAD` is required on Termux: the host’s exec shim is invalid
  inside the guest and otherwise makes the guest dynamic loader fail.
- The script is interpreted by the guest shell directly; do not rely on shebang
  resolution outside the guest.

### 4.4 Stage 3 — Configuration

Apply neutral, portable configuration:

- `/etc/hostname`: the distribution’s generic name, never the device name.
- `/etc/hosts`: localhost entries only.
- `/etc/resolv.conf`: a regular file with public resolvers, or absent. The app replaces
  it at install time.
- `/etc/apt/sources.list` (or equivalent): HTTPS where supported, release-pinned.
- `/etc/machine-id`: empty.
- `/etc/mtab`: symlink to `/proc/self/mounts` for Debian-family images.
- `/tmp`: directory mode 1777.
- `/proc`, `/sys`, `/dev`, `/run`, `/dev/shm`: empty directories.
- Remove `debootstrap/`, APT lists, archives, logs, and temporary files.
- Do not create `linexa`, `/home/linexa`, or any runtime state.

### 4.5 Stage 4 — Normalization

Run `scripts/normalize_rootfs.py`. It MUST:

1. Remove empty build-host skeletons such as `data/data/com.termux/...` when they match
   the recipe’s markers.
2. Resolve L2S chains:
   - find symlinks whose name or target contains `.l2s.`,
   - resolve the final regular target,
   - choose the public canonical path,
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
    `var/cache/apt/pkgcache.bin`, `var/cache/apt/srcpkgcache.bin`, and
    `var/cache/ldconfig/aux-cache`.
12. Set every `etc/shadow` “last change” day field to `0`. The base image has no
    password aging and all base accounts are locked; the field otherwise records the
    build date and breaks reproducibility.
13. Fail on any remaining forbidden path.

Because guest checks such as `apt-get check` run after normalization and recreate
`var/cache/apt/*.bin`, the build MUST run `normalize_rootfs.py
--reproducible-cleanup-only` as the last mutation before archiving. This keeps one
implementation of the cleanup rules and guarantees the archive matches the recipe’s
reproducible output.

Normalization is not allowed to hide a build error. If a symlink chain or hardlink cannot
be resolved safely, the build fails.

### 4.6 Stage 5 — Archive

Use `scripts/archive_rootfs.py`:

- sorted entries,
- `./` prefix,
- GNU tar format,
- uid 0 and the recipe’s group exceptions,
- mtimes clamped to `SOURCE_DATE_EPOCH` (default `2026-01-01T00:00:00Z`),
- no device nodes,
- hardlinks materialized as regular files,
- deterministic compression (single-thread xz by default),
- SHA-256 of the compressed bytes.

The archive MUST be written outside the rootfs tree.

### 4.7 Stage 6 — Evidence

Generate:

- `build-report.json`,
- `packages.json`,
- `sbom.spdx.json`,
- `licenses.tar.xz` or `licenses/` plus an index,
- `SHA256SUMS`,
- `evidence/proot-smoke.log` (for `linexa-compatible`),
- `evidence/archive-verify.log`,
- `evidence/elf-check.log`.

The release is not complete until every evidence file is present and referenced by the
catalog entry.

## 5. Determinism rules

- Use a fixed `SOURCE_DATE_EPOCH` for a release line, or record the chosen epoch in the
  build report.
- Sort all archive entries.
- Do not embed wall-clock timestamps in generated files. Use the build timestamp only in
  the build report, not in the artifact.
- Use `xz -6 -T1` or `zstd -19 -T1`; do not use multi-threaded compression for a stable
  artifact unless the build report proves byte-identical output.
- Record compressor name/version and settings.
- Record the SHA-256 of every downloaded input.
- Prefer a Debian snapshot for byte-level reproducibility; if not used, record resolved
  package versions and the mirror state.

## 6. Ownership map

The default is uid 0 / gid 0. Debian-family exceptions are listed in
`scripts/lib/ownership.py` and MUST be recorded in the build report:

| Path | gid | group | mode override |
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
  "builder": {"name": "linexa-rootfs-ci", "host_arch": "aarch64"},
  "tools": {"debootstrap": "1.0.145", "proot": "5.4.0", "xz": "5.6.2", "python": "3.12"},
  "distro": {"id": "debian", "version": "12", "codename": "bookworm"},
  "architecture": "arm64",
  "sources": [{"url": "…", "sha256": "…", "bytes": 123}],
  "packages": {"count": 88, "inventory_sha256": "…"},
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
