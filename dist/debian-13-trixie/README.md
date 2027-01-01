# Debian GNU/Linux 13 (trixie) — Linexa RootFS

Debian GNU/Linux 13 `trixie`, ARM64, built by **Linexa** for
**Linexa Linux Workspace** under the Linexa RootFS Standard (LRS 1.0).

| Field | Value |
|---|---|
| Catalog entry | `debian-13-trixie` |
| Artifact ID | `debian-13-trixie-arm64-20270101-debian13-1` |
| Build ID | `20270101-debian13-1` |
| Upstream distribution | Debian GNU/Linux (Linexa is the packager, not the upstream publisher) |
| Distribution release | 13 |
| Codename | trixie |
| Architecture | `arm64` (Linux userspace `aarch64`, Android ABI `arm64-v8a`) |
| Archive | `debian-13-trixie-arm64.tar.xz` |
| Size | 28,693,972 bytes |
| Uncompressed (tar stream) | 144,824,320 bytes |
| Extracted (regular files) | 140,558,316 bytes |
| SHA-256 | `717f49befd02b4337376dc48ae273cf16ca9c0f9d9fb92276efb315aa5ea8f3d` |
| Packages | 84 |
| Metadata | `.linexa.yaml` (schema 2) |
| Compatibility | `linexa-compatible` (build- and host-PRoot-validated; **not** device-verified) |
| Channel | experimental |

## What this is

A minimal Debian GNU/Linux 13 ARM64 base userspace, normalized for PRoot on Android:

- built with the repository's pinned `recipes/debian/trixie/recipe.yaml` recipe via `debootstrap`;
- package-manager database checked (`pkgdb`), all ELF files verified `EM_AARCH64`;
- no init system is required or started, and there is no kernel, desktop, or SSH host keys;
- `root` password locked; the embedded `.linexa.yaml` provides Linexa's profile and shortcuts;
- archive entries sorted with clamped mtimes (`SOURCE_DATE_EPOCH=1767225600`).

## Verification performed

- `scripts/verify_archive.py`: 0 errors, 0 warnings;
- 5,842 entries, 4,471 regular files, 769 directories, 602 symlinks;
- 676 ELF files, 676 `EM_AARCH64`;
- package database health check passed; host PRoot smoke test passed.

**Not performed:** an install through the Linexa Android app on a physical device.
This artifact is therefore `linexa-compatible`, not `device-verified`.

The archive itself is **not** committed. It is published as a GitHub Release asset:

`https://github.com/ForExample25/linexa-rootfs/releases/download/lrs-2027.01.01/debian-13-trixie-arm64.tar.xz`
