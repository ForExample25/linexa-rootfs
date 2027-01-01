# Debian GNU/Linux 12 (bookworm) — Linexa RootFS

Debian GNU/Linux 12 `bookworm`, ARM64, built by **Linexa** for
**Linexa Linux Workspace** under the Linexa RootFS Standard (LRS 1.0).

| Field | Value |
|---|---|
| Catalog entry | `debian-12-bookworm` |
| Artifact ID | `debian-12-bookworm-arm64-20270101-debian12-1` |
| Build ID | `20270101-debian12-1` |
| Upstream distribution | Debian GNU/Linux (Linexa is the packager, not the upstream publisher) |
| Distribution release | 12 |
| Codename | bookworm |
| Architecture | `arm64` (Linux userspace `aarch64`, Android ABI `arm64-v8a`) |
| Archive | `debian-12-bookworm-arm64.tar.xz` |
| Size | 29,069,884 bytes |
| Uncompressed (tar stream) | 148,203,520 bytes |
| Extracted (regular files) | 143,227,683 bytes |
| SHA-256 | `7f6fd2745be9b2bed01525649bb0c69ec6dcd4283b04d35b01e60e90a89190dd` |
| Packages | 94 |
| Metadata | `.linexa.yaml` (schema 2) |
| Compatibility | `linexa-compatible` (build- and host-PRoot-validated; **not** device-verified) |
| Channel | experimental |

## What this is

A minimal Debian GNU/Linux 12 ARM64 base userspace, normalized for PRoot on Android:

- built with the repository's pinned `recipes/debian/bookworm/recipe.yaml` recipe via `debootstrap`;
- package-manager database checked (`pkgdb`), all ELF files verified `EM_AARCH64`;
- no init system is required or started, and there is no kernel, desktop, or SSH host keys;
- `root` password locked; the embedded `.linexa.yaml` provides Linexa's profile and shortcuts;
- archive entries sorted with clamped mtimes (`SOURCE_DATE_EPOCH=1767225600`).

## Verification performed

- `scripts/verify_archive.py`: 0 errors, 0 warnings;
- 7,024 entries, 5,287 regular files, 804 directories, 933 symlinks;
- 721 ELF files, 721 `EM_AARCH64`;
- package database health check passed; host PRoot smoke test passed.

**Not performed:** an install through the Linexa Android app on a physical device.
This artifact is therefore `linexa-compatible`, not `device-verified`.

The archive itself is **not** committed. It is published as a GitHub Release asset:

`https://github.com/ForExample25/linexa-rootfs/releases/download/lrs-2027.01.01/debian-12-bookworm-arm64.tar.xz`
