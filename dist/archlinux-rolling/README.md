# Arch Linux ARM rolling — Linexa RootFS

Arch Linux ARM rolling, ARM64, built by **Linexa** for
**Linexa Linux Workspace** under the Linexa RootFS Standard (LRS 1.0).

| Field | Value |
|---|---|
| Catalog entry | `archlinux-rolling` |
| Artifact ID | `archlinux-rolling-arm64-20270101-arch-1` |
| Build ID | `20270101-arch-1` |
| Upstream distribution | Arch Linux ARM (Linexa is the packager, not the upstream publisher) |
| Distribution release | rolling |
| Codename | — |
| Architecture | `arm64` (Linux userspace `aarch64`, Android ABI `arm64-v8a`) |
| Archive | `archlinux-rolling-arm64.tar.xz` |
| Size | 70,660,276 bytes |
| Uncompressed (tar stream) | 443,289,600 bytes |
| Extracted (regular files) | 434,871,712 bytes |
| SHA-256 | `5adfdc4878b1321bf2a4b12e1cf727054ce0c6363645ce77d1fc481d56cec7bf` |
| Packages | 114 |
| Metadata | `.linexa.yaml` (schema 2) |
| Compatibility | `linexa-compatible` (build- and host-PRoot-validated; **not** device-verified) |
| Channel | experimental |

## What this is

A minimal Arch Linux ARM rolling ARM64 base userspace, normalized for PRoot on Android:

- built with the repository's pinned `recipes/archlinux/rolling/recipe.yaml` recipe via `archlinux`;
- package-manager database checked (`pkgdb`), all ELF files verified `EM_AARCH64`;
- no init system is required or started, and there is no kernel, desktop, or SSH host keys;
- `root` password locked; the embedded `.linexa.yaml` provides Linexa's profile and shortcuts;
- archive entries sorted with clamped mtimes (`SOURCE_DATE_EPOCH=1767225600`).

## Verification performed

- `scripts/verify_archive.py`: 0 errors, 0 warnings;
- 11,783 entries, 9,129 regular files, 688 directories, 1,966 symlinks;
- 1,416 ELF files, 1,416 `EM_AARCH64`;
- package database health check passed; host PRoot smoke test passed.

**Not performed:** an install through the Linexa Android app on a physical device.
This artifact is therefore `linexa-compatible`, not `device-verified`.

The archive itself is **not** committed. It is published as a GitHub Release asset:

`https://github.com/ForExample25/linexa-rootfs/releases/download/lrs-2027.01.01/archlinux-rolling-arm64.tar.xz`
