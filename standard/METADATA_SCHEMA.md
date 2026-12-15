# RootFS metadata — `.linexa.yaml`

Every LRS artifact carries a `.linexa.yaml` at the **archive root**. The Linexa app
reads it after extraction and uses it to build the workspace (user, home, shell,
shortcuts, health check). This document is the contract between the archive in this
repository and that parser.

- Producer side: [`../recipes/debian/bookworm/linexa.yaml`](../recipes/debian/bookworm/linexa.yaml),
  [`../recipes/debian/trixie/linexa.yaml`](../recipes/debian/trixie/linexa.yaml)
- Consumer side: app `RootFsMetadataParser`, `BundledRootfsMetadataProvider`
- Catalog linkage: `linexa.metadata_path` must be `.linexa.yaml`,
  `linexa.checksum_required` must be `true`

## Precedence (app side, do not reorder)

1. Archive-carried native `.linexa.yaml` / `linexa.yaml` / `config.yaml`
2. Bundled version-specific profile (`debian-13.linexa.yaml`)
3. Bundled generic `debian.linexa.yaml`
4. Archive-carried legacy `.tiny.yaml` (compatibility only)
5. Signal-based detection

An LRS artifact **must** hit rule 1. Rules 2–5 exist for third-party tarballs the app
also knows how to install; they must never silently stand in for a missing
`.linexa.yaml` in an artifact published from this repository.

## `schema_version`

Current version is **2**. Schema 1 archives are still readable, but no artifact here
ships one. A change that removes a field, changes a field's meaning, or adds a
required field increments the version; additive optional fields do not.

## Fields an LRS artifact sets

| Path | Type | Notes |
|---|---|---|
| `linexa.schema_version` | int | `2` |
| `linexa.distro.id` | string | Canonical family: `debian`. **Must equal** the catalog's `distro.id`. |
| `linexa.distro.name` | string | `Debian` |
| `linexa.distro.version` | string | Quoted string: `"12"`, `"13"`. Must equal `release.version`. |
| `linexa.distro.codename` | string | `bookworm`, `trixie`. Must equal `release.codename`. |
| `linexa.architecture` | string | `arm64` — LRS 1.x is ARM64 only. |
| `linexa.rootfs.type` | string | `base` |
| `linexa.rootfs.compressed_format` | string | Matches the archive format (`tar.xz`). |
| `linexa.desktop.enabled` | bool | `false`; a desktop is installed by the user, not shipped. |
| `linexa.package_manager.type` | string | `apt` — selects a compiled-in provider; arbitrary command strings are rejected. |
| `linexa.environment.shell` | string | `/bin/bash` |
| `linexa.environment.shell_args` | list | `["--login"]` |
| `linexa.environment.user` | string | `linexa` |
| `linexa.environment.home` | string | `/home/linexa` |
| `linexa.environment.variables` | map | e.g. `LINEXA_WORKSPACE: /home/linexa` |
| `linexa.workspace.directory` | string | `/home/linexa` (documentation only in current app builds) |
| `linexa.shell_config.aliases` | map | `ll`, `la`, `l`, `ls`, `grep` |
| `linexa.init.post_install` | list | Idempotent `mkdir -p` for `projects`, `scripts`, `bin` |
| `linexa.init.first_boot` | list | One-shot, `|| true`-guarded `sudo` install |
| `linexa.health_check.command` | string | `test -x /bin/bash && test -x /usr/bin/apt-get` |
| `linexa.metadata.display_name` | string | `Debian` |
| `linexa.metadata.description` | string | Must name the upstream release and say Linexa built it. |
| `linexa.shortcuts` | list | Schema 2 tree; see below. |

## Shortcuts (schema 2)

A node is a **group** when it has `children:` and a **leaf** when it has `command:`.

| Key | Applies to | Meaning |
|---|---|---|
| `id` | both | Unique, kebab-case, stable across releases |
| `label` | both | Display text |
| `description` | both | Optional one-liner |
| `children` | group | Nested entries |
| `command` | leaf | The command the Commands tab runs |
| `action` | leaf | Optional: `install`, `remove`, `update`, `launch`, `check` |
| `as_root` | leaf | Optional: run through the emulated-root queue |

Rules an artifact must follow:

- Only commands valid for **that** Debian release. A package that does not exist on
  bookworm is never offered as if it did; if a command needs to degrade gracefully it
  must probe (`command -v … || fallback`).
- `apt-get`, never bare `apt`; `-y` on every operation; no interactive prompts.
- Every `install` leaf has a matching `remove` leaf where Debian supports removal.
- No `sudo` in artifact commands: app-initiated operations use Linexa's package queue,
  and `sudo` is only the user's convenience bridge.
- PEP 668: Python installs go through a `venv`, never system-wide `pip`.
- No hardcoded host paths, device paths, IPs, or credentials.

## What `.linexa.yaml` must never declare

The app owns these and an artifact cannot override them:

- the existence of `/etc/shadow`, PAM configuration, or a passwordless `su`;
- the `linexa` account's UID/GID or the shape of `/etc/passwd` (the app reconciles it);
- bind mounts, DNS, `/tmp`, `/dev/shm`, `/run`, `/proc`;
- workspace identity, generation ids, install/uninstall commands from the catalog;
- any network endpoint the app uses for downloads or checksums.

An artifact that declares one of these is rejected in review, not repaired in the app.

## Validation

```sh
python3 scripts/verify_archive.py --archive <artifact>.tar.xz \
    --expect-distro debian --expect-release 13 --expect-arch arm64
```

The verifier checks presence, YAML validity, schema version, the distro/release/
architecture values, and that no host paths leaked into the archive. It does not
execute anything from the file.
