# Debian 12 (bookworm) — Linexa RootFS

Debian 12 `bookworm`, ARM64, built by **Linexa** for **Linexa Linux Workspace** under
the Linexa RootFS Standard (LRS 1.0).

| Field | Value |
|---|---|
| Catalog entry | `debian-12-bookworm` |
| Artifact ID | `debian-12-bookworm-arm64-20261211-debian12-repro-6` |
| Build ID | `20261211-debian12-repro-6` |
| Upstream distribution | Debian (Linexa is the packager, not the Debian publisher) |
| Distribution release | 12 |
| Codename | bookworm |
| Architecture | `arm64` (Linux userspace `aarch64`, Android ABI `arm64-v8a`) |
| Archive | `debian-12-bookworm-arm64.tar.xz` |
| Size | 36,888,720 bytes |
| Uncompressed (tar stream) | 178,124,800 bytes |
| SHA-256 | `8bdd9fb0937e7b0dc8f79b4a83e035119c14d802ad22ae2843036a41e17e6dd5` |
| Packages | 98 |
| Metadata | `.linexa.yaml` (schema 2) |
| Compatibility | `linexa-compatible` (build-validated; **not** device-verified) |
| Channel | experimental |

## What this is

A reproducible Debian 12 ARM64 base userspace, normalized for PRoot on Android:

- `debootstrap --variant=minbase` plus a small, declared package set;
- no init system, no kernel modules, no SSH host keys, no desktop;
- `root` password locked;
- Linexa's `linexa` account/home and shortcut profile supplied by the embedded
  `.linexa.yaml` (Linexa's generic Debian profile);
- deterministic archive (sorted entries, clamped mtimes,
  `SOURCE_DATE_EPOCH=1767225600`) that reproduces byte-for-byte.

## Verification performed

`scripts/verify_archive.py` reported **0 errors, 0 warnings**:

- archive readable with `xz -t` and full tar walk;
- 8,368 entries, 6,501 regular files, 825 directories, 1,042 symlinks;
- 723 ELF files, all `EM_AARCH64`;
- `.linexa.yaml` present at archive root and valid (schema 2, `distro.id: debian`,
  `release: 12`, `architecture: arm64`);
- `dpkg --audit` clean, `apt-get check` clean;
- PRoot smoke test passed;
- no Termux/Android host paths, build directories, device nodes, or secrets;
- archive root is `./` and `strip_components` is `0`, matching the Linexa
  extractor's expectations.

**Not performed:** an install through the Linexa Android app on a physical device.
This artifact is therefore `linexa-compatible`, not `device-verified`.

## Files in this directory

| File | Meaning |
|---|---|
| `artifact.json` | the catalog entry for this artifact (source of truth) |
| `provenance.json` | build, content, verification, and license provenance |
| `SHA256SUMS` | checksum of the published archive |
| `README.md` | this document |

The archive itself is **not** committed. It is published as a GitHub Release asset:

`https://github.com/ForExample25/linexa-rootfs/releases/download/lrs-2026.12.15/debian-12-bookworm-arm64.tar.xz`

## Verify a download

```sh
curl -LO https://github.com/ForExample25/linexa-rootfs/releases/download/lrs-2026.12.15/debian-12-bookworm-arm64.tar.xz
printf '%s  %s\n' \
  8bdd9fb0937e7b0dc8f79b4a83e035119c14d802ad22ae2843036a41e17e6dd5 \
  debian-12-bookworm-arm64.tar.xz | sha256sum -c -
xz -t debian-12-bookworm-arm64.tar.xz
```

A matching SHA-256 proves the bytes match this published record. It does not by
itself prove who published the record; see [`../../SECURITY.md`](../../SECURITY.md).
