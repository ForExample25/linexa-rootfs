# Alpine Linux 3.25.1 — Linexa RootFS

Alpine Linux 3.25.1, ARM64, built by **Linexa** for
**Linexa Linux Workspace** under the Linexa RootFS Standard (LRS 1.0).

| Field | Value |
|---|---|
| Catalog entry | `alpine-3.25.1` |
| Artifact ID | `alpine-3.25.1-arm64-20270101-alpine-1` |
| Build ID | `20270101-alpine-1` |
| Upstream distribution | Alpine Linux (Linexa is the packager, not the upstream publisher) |
| Distribution release | 3.25.1 |
| Codename | — |
| Architecture | `arm64` (Linux userspace `aarch64`, Android ABI `arm64-v8a`) |
| Archive | `alpine-3.25.1-arm64.tar.xz` |
| Size | 3,235,440 bytes |
| Uncompressed (tar stream) | 9,502,720 bytes |
| Extracted (regular files) | 8,988,321 bytes |
| SHA-256 | `18e3974fabcf9b7e0aeb00e971af7e48863fb136fc6e63df878c3abd0af211b6` |
| Packages | 17 |
| Metadata | `.linexa.yaml` (schema 2) |
| Compatibility | `linexa-compatible` (build- and host-PRoot-validated; **not** device-verified) |
| Channel | experimental |

## What this is

A minimal Alpine Linux 3.25.1 ARM64 base userspace, normalized for PRoot on Android:

- built with the repository's pinned `recipes/alpine/3.25/recipe.yaml` recipe via `alpine`;
- package-manager database checked (`pkgdb`), all ELF files verified `EM_AARCH64`;
- no init system is required or started, and there is no kernel, desktop, or SSH host keys;
- `root` password locked; the embedded `.linexa.yaml` provides Linexa's profile and shortcuts;
- archive entries sorted with clamped mtimes (`SOURCE_DATE_EPOCH=1767225600`).

## Verification performed

- `scripts/verify_archive.py`: 0 errors, 0 warnings;
- 887 entries, 211 regular files, 100 directories, 576 symlinks;
- 19 ELF files, 19 `EM_AARCH64`;
- package database health check passed; host PRoot smoke test passed.

**Not performed:** an install through the Linexa Android app on a physical device.
This artifact is therefore `linexa-compatible`, not `device-verified`.

The archive itself is **not** committed. It is published as a GitHub Release asset:

`https://github.com/ForExample25/linexa-rootfs/releases/download/lrs-2027.01.01/alpine-3.25.1-arm64.tar.xz`
