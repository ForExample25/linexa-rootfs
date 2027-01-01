# Ubuntu 24.04 (noble) — Linexa RootFS

Ubuntu 24.04 `noble`, ARM64, built by **Linexa** for
**Linexa Linux Workspace** under the Linexa RootFS Standard (LRS 1.0).

| Field | Value |
|---|---|
| Catalog entry | `ubuntu-24.04-noble` |
| Artifact ID | `ubuntu-24.04-arm64-20270101-ubuntu-1` |
| Build ID | `20270101-ubuntu-1` |
| Upstream distribution | Ubuntu (Linexa is the packager, not the upstream publisher) |
| Distribution release | 24.04 |
| Codename | noble |
| Architecture | `arm64` (Linux userspace `aarch64`, Android ABI `arm64-v8a`) |
| Archive | `ubuntu-24.04-arm64.tar.xz` |
| Size | 18,307,152 bytes |
| Uncompressed (tar stream) | 105,400,320 bytes |
| Extracted (regular files) | 102,712,068 bytes |
| SHA-256 | `3b337a3872f3dc55298d011d5ac8236a7396e39553270adc2cedd2ec3110fdb4` |
| Packages | 93 |
| Metadata | `.linexa.yaml` (schema 2) |
| Compatibility | `linexa-compatible` (build- and host-PRoot-validated; **not** device-verified) |
| Channel | experimental |

## What this is

A minimal Ubuntu 24.04 ARM64 base userspace, normalized for PRoot on Android:

- built with the repository's pinned `recipes/ubuntu/noble/recipe.yaml` recipe via `ubuntu-base`;
- package-manager database checked (`pkgdb`), all ELF files verified `EM_AARCH64`;
- no init system is required or started, and there is no kernel, desktop, or SSH host keys;
- `root` password locked; the embedded `.linexa.yaml` provides Linexa's profile and shortcuts;
- archive entries sorted with clamped mtimes (`SOURCE_DATE_EPOCH=1767225600`).

## Verification performed

- `scripts/verify_archive.py`: 0 errors, 0 warnings;
- 3,794 entries, 2,702 regular files, 666 directories, 426 symlinks;
- 723 ELF files, 723 `EM_AARCH64`;
- package database health check passed; host PRoot smoke test passed.

**Not performed:** an install through the Linexa Android app on a physical device.
This artifact is therefore `linexa-compatible`, not `device-verified`.

The archive itself is **not** committed. It is published as a GitHub Release asset:

`https://github.com/ForExample25/linexa-rootfs/releases/download/lrs-2027.01.01/ubuntu-24.04-arm64.tar.xz`
