# Fedora Linux 45 — Linexa RootFS

Fedora Linux 45, ARM64, built by **Linexa** for
**Linexa Linux Workspace** under the Linexa RootFS Standard (LRS 1.0).

| Field | Value |
|---|---|
| Catalog entry | `fedora-45` |
| Artifact ID | `fedora-45-arm64-20270101-fedora-1` |
| Build ID | `20270101-fedora-1` |
| Upstream distribution | Fedora Linux (Linexa is the packager, not the upstream publisher) |
| Distribution release | 45 |
| Codename | — |
| Architecture | `arm64` (Linux userspace `aarch64`, Android ABI `arm64-v8a`) |
| Archive | `fedora-45-arm64.tar.xz` |
| Size | 27,835,512 bytes |
| Uncompressed (tar stream) | 115,496,960 bytes |
| Extracted (regular files) | 113,374,926 bytes |
| SHA-256 | `f0bb480cacc5aff98adfded5730012ce8b3da083d1034d0045026863e546c6eb` |
| Packages | 112 |
| Metadata | `.linexa.yaml` (schema 2) |
| Compatibility | `linexa-compatible` (build- and host-PRoot-validated; **not** device-verified) |
| Channel | experimental |

## What this is

A minimal Fedora Linux 45 ARM64 base userspace, normalized for PRoot on Android:

- built with the repository's pinned `recipes/fedora/45/recipe.yaml` recipe via `fedora`;
- package-manager database checked (`pkgdb`), all ELF files verified `EM_AARCH64`;
- no init system is required or started, and there is no kernel, desktop, or SSH host keys;
- `root` password locked; the embedded `.linexa.yaml` provides Linexa's profile and shortcuts;
- archive entries sorted with clamped mtimes (`SOURCE_DATE_EPOCH=1767225600`).

## Verification performed

- `scripts/verify_archive.py`: 0 errors, 0 warnings;
- 3,435 entries, 1,380 regular files, 759 directories, 1,296 symlinks;
- 393 ELF files, 393 `EM_AARCH64`;
- package database health check passed; host PRoot smoke test passed.

**Not performed:** an install through the Linexa Android app on a physical device.
This artifact is therefore `linexa-compatible`, not `device-verified`.

The archive itself is **not** committed. It is published as a GitHub Release asset:

`https://github.com/ForExample25/linexa-rootfs/releases/download/lrs-2027.01.01/fedora-45-arm64.tar.xz`
