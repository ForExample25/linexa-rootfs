# LRS Testing and Evidence

This document defines the test levels used by LRS. The levels match the compatibility
levels in the specification and MUST NOT be conflated.

## 1. Test levels

| Level | What it proves | What it does not prove |
|---|---|---|
| Build successful | The recipe ran and produced bytes. | That the bytes are safe or installable. |
| Automated conformance | The artifact matches schemas and static rules. | That PRoot can run it. |
| Host PRoot | The image boots under the same PRoot command shape as Linexa. | That the app installs it on Android. |
| Device acceptance | The unmodified app installs and runs it on a real device. | That other devices/app versions work. |

A release note MUST name the highest level actually reached. “Build successful” MUST NOT
be described as “works on Android”.

## 2. Automated conformance suite

Run:

```sh
python3 tests/run_tests.py
```

The suite MUST cover:

### 2.1 Schema and catalog

- `catalog/catalog.json` validates against `spec/lrs-catalog.schema.json`.
- Every recipe validates against `spec/lrs-recipe.schema.json`.
- Artifact IDs are unique and URL-safe.
- Every artifact has a 64-hex SHA-256, a size, an HTTPS URL, and a known format.
- Stable artifacts are at least `linexa-compatible`.
- Deprecated entries have `deprecated_at`, `replaced_by`, and notes.
- No artifact uses a floating `latest` URL.
- Architecture is `arm64`; no `arm64-v8a` in catalog identity fields.

### 2.2 Archive inspection

- All entry names are relative and `./`-prefixed.
- No `..`, absolute names, or duplicate normalized paths.
- No `.l2s.*`, `data/data/`, `/system/bin`, `/sdcard`, or build-host paths.
- No hardlink, device, FIFO, or socket entries.
- `/etc/passwd`, `/etc/shadow`, `/etc/group`, `/etc/gshadow` are regular files.
- `/tmp` is a directory mode 1777; `/proc`, `/sys`, `/dev`, `/run`, `/dev/shm` are empty
  directories or absent.
- Symlink targets do not escape the guest or point to host paths.
- `.linexa.yaml` is present and valid.
- The uncompressed size is within the configured limit.
- The compressed size is under 2 GiB.

### 2.3 Metadata

- Parses under the app’s schema.
- Declares `distro.id`, `distro.name`, and `architecture: arm64`.
- Does not declare forbidden runtime-owned state.
- Does not bake a `linexa` account or home.
- Health check is present and executable.
- If the full bundled profile is embedded, it matches the app asset’s structure and
  semantics (version/codename fields may differ).

### 2.4 Package database and inventory

- Debian/Ubuntu: `dpkg --audit` is clean; `apt-get check` exits 0.
- Alpine: `apk info` succeeds; `apk-tools`, `busybox`, and the CA bundle are present.
- Arch Linux ARM: `pacman -Q` succeeds and `pacman -Dk` reports no dependency errors.
- Fedora: `rpm --verifydb` succeeds and `rpm -q rpm dnf5 bash coreutils` finds the manager and base tools.
- Every package in `packages.json` exists in the package database.
- Every installed package appears in the inventory.
- The SBOM package list matches the inventory.
- No package from an unapproved component.
- No obviously proprietary package.

### 2.5 ELF architecture

- Every ELF file is `EM_AARCH64`.
- No 32-bit ARM or x86 ELF files.
- The check records the number of ELF files scanned and any non-ELF executables.

### 2.6 License bundle

- The license bundle exists and is non-empty.
- Every package has a copyright/license reference or an explicit `NOASSERTION`.
- Common license texts are included.
- The bundle’s index matches the package inventory.

### 2.7 Determinism and reproducibility

Two levels of claim, never conflated:

- **Content-reproducible** — a clean rebuild produces the same file bytes; tar
  headers, ordering, and compression are identical, so the SHA-256 matches.
- **Content-identical** — the compressed bytes or tar headers differ, but every
  extracted path and every regular file's SHA-256 match.

Compare two archives with:

```sh
scripts/compare_artifacts.py build/<first>/<name>.tar.xz build/<second>/<name>.tar.xz \
  --json evidence/reproducibility.json
```

The tool exits 0 only for byte-identical archives. When they differ it classifies
the difference as `metadata` (tar headers/mtime/mode/order) or `content` (a file's
bytes changed), and lists the first differing members. Exit status 1 with
`same extracted content` is content-identical, not reproducible; a `content`
difference means the build inputs changed (for example, a mirror re-published a
package) and must be explained in the evidence report.

A reproducibility claim MUST name the exact recipe, build environment, mirror
state, and `SOURCE_DATE_EPOCH` used for both builds.

## 3. Host PRoot suite

Run:

```sh
tests/proot_smoke.sh build/<artifact>/rootfs build/<artifact>/evidence/proot-smoke.log
```

The test MUST use the app’s launch shape, including the guest-owned `/dev/shm`
and `/run` binds after the whole-`/dev` bind, and MUST clear Termux’s
`LD_PRELOAD` exec shim before starting PRoot:

```sh
env -u LD_PRELOAD proot --link2symlink -0 --kill-on-exit --sysvipc \
  --kernel-release=6.1.0-linexa -r "$ROOTFS" -w / \
  -b /dev -b "$ROOTFS/dev/shm:/dev/shm" -b /dev/urandom:/dev/random \
  -b /proc -b /sys -b "$ROOTFS/run:/run" \
  /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root TERM=xterm \
  /bin/sh -c '<checks>'
```

Checks:

- `/bin/sh -c 'echo ok'` prints `ok`.
- `/etc/os-release` identifies the expected distribution and version.
- Debian/Ubuntu: `dpkg --print-architecture` is `arm64`, `dpkg --audit` is empty,
  and `apt-get check` exits 0.
- Alpine: `apk --version`, `apk info`, and presence of `apk-tools`, `busybox`, and
  `ca-certificates.crt`.
- Arch Linux ARM: `pacman --version`, `pacman -Q`, `pacman -Dk`, and presence of
  the CA bundle.
- Fedora: `dnf --version`, `rpm -qa`, `rpm --verifydb`, and presence of the CA
  bundle.
- `/etc/passwd`, `/etc/shadow`, `/etc/group`, `/etc/gshadow` are regular and readable.
- The declared health check exits 0.
- No `linexa` account exists before the app creates it.
- No host path is visible in `/etc`, `/usr`, or `/var`.
- `find / -xdev -name '.l2s.*'` finds nothing.
- The image can run without init, mounts, or kernel modules.
- `/tmp` is writable and `/root` is writable by the emulated guest root.

Record stdout, stderr, exit codes, and the artifact SHA-256 in
`evidence/proot-smoke.log`.

### 3.1 Optional functional package-manager check

For extra host validation, `tests/functional_pm.py` bootstraps network access under
PRoot and installs/removes a small package for each distribution:

| Case | Operation |
|---|---|
| `alpine` | `apk update`, add/remove `tzdata` |
| `archlinux` | `pacman -Sy`, install/remove `less` |
| `debian12`, `debian13`, `ubuntu` | `apt-get update`, install/remove `hello` |
| `fedora` | `dnf install/remove less` |

```sh
python3 tests/functional_pm.py                 # all cases under build/*/staging
python3 tests/functional_pm.py debian12 fedora # selected cases
```

It mutates only the disposable extracted staging tree, writes
`build/functional-pm-<case>.log`, and must end with `PM_FUNCTIONAL_OK`. This is host
PRoot evidence, not device acceptance, and it is not part of the published archive.

## 4. Archive extraction test

The PRoot suite MUST extract the compressed artifact, not just inspect the source tree:

```sh
mkdir -p "$STAGING"
env -u LD_PRELOAD proot --link2symlink tar -xf "$ARCHIVE" -C "$STAGING" \
  --delay-directory-restore --preserve-permissions
```

Then run the same checks against `$STAGING`. This catches compression, ownership, symlink,
and tar-order defects that a tree-only test would miss.

## 5. Device acceptance protocol

This level cannot be automated from this repository alone. A tester MUST:

1. Record the artifact ID, SHA-256, Linexa app version/commit, device model, Android
   version, and date.
2. Install the app build and clear any previous workspace for the same distro.
3. Add the artifact through the normal catalog/download path (or a test catalog pointing
   at the staged release URL).
4. Verify the download completes and the checksum passes.
5. Verify installation reaches the terminal without an error.
6. Run `cat /etc/os-release`, `uname -m`, and the health check.
7. Run `apt-get update` (or the distro’s equivalent) and install one small package.
8. Close the app, reopen it, and start the workspace again.
9. Reboot the device and repeat step 8.
10. Capture screenshots and logs, including the workspace ID and artifact SHA-256.

A `device-verified` catalog entry MUST link to this evidence.

The full field-by-field checklist, commands, and evidence filenames are in
[`DEVICE_ACCEPTANCE.md`](DEVICE_ACCEPTANCE.md). Section 5 above is the summary; the
runbook is normative for what a `device-verified` claim must contain.

## 6. Evidence layout

```
dist/<artifact-id>/
├── <artifact>.tar.xz
├── <artifact>.tar.xz.sha256
├── build-report.json
├── manifest.json
├── packages.json
├── sbom.spdx.json
├── licenses.tar.xz
├── inventory-summary.json
├── SHA256SUMS
└── evidence/
    ├── archive-report.json
    ├── archive-verify.json
    ├── normalize-report.json
    ├── apt-check.log / dpkg-audit.log (Debian/Ubuntu)
    ├── apk-install.log (Alpine)
    ├── pacman-keyring.log / pacman-minimize.log / pacman-upgrade.log (Arch)
    ├── dnf-install.log (Fedora)
    ├── pkgdb-check.log
    ├── elf-check.log
    ├── proot-smoke.log
    ├── reproducibility-cleanup.json
    └── device-acceptance.md
```

Only the release maintainer moves this directory into a GitHub Release, after approval.

## 7. CI expectations

The repository’s validation workflow MUST run on every pull request:

- schema validation,
- catalog lint,
- recipe lint,
- Python unit tests,
- archive verifier tests against fixtures,
- metadata tests.

The build workflow is manual for release candidates, runs on an aarch64 runner, and
MUST NOT publish without an approval gate. A CI build that only produces bytes is
`build-validated` at best; it is not `linexa-compatible` or `device-verified`.

## 8. Reporting failures

A failed test MUST fail the build. Do not:

- delete a failing fixture,
- weaken a rule to make a test pass,
- mark a checksum optional,
- skip architecture checks, or
- claim device acceptance from an emulator or a host PRoot run.
