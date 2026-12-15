# Debian 13 (trixie) — Linexa RootFS

Debian 13 `trixie`, ARM64, built by **Linexa** for **Linexa Linux Workspace** under
the Linexa RootFS Standard (LRS 1.0).

| Field | Value |
|---|---|
| Catalog entry | `debian-13-trixie` |
| Artifact ID | `debian-13-trixie-arm64-20261211-debian13-repro-10` |
| Build ID | `20261211-debian13-repro-10` |
| Upstream distribution | Debian (Linexa is the packager, not the Debian publisher) |
| Distribution release | 13 |
| Codename | trixie |
| Architecture | `arm64` (Linux userspace `aarch64`, Android ABI `arm64-v8a`) |
| Archive | `debian-13-trixie-arm64.tar.xz` |
| Size | 36,655,644 bytes |
| Uncompressed (tar stream) | 175,523,840 bytes |
| SHA-256 | `6d7e93f24d45fde0e74d0b7e0bc850a4de7079b1e8feef918d5c16e46a11e52a` |
| Packages | 88 |
| Metadata | `.linexa.yaml` (schema 2) |
| Compatibility | `linexa-compatible` (build-validated; **not** device-verified) |
| Channel | experimental |

## What this is

A reproducible Debian 13 ARM64 base userspace, normalized for PRoot on Android:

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
- 7,368 entries, 5,797 regular files, 796 directories, 775 symlinks;
- 678 ELF files, all `EM_AARCH64`;
- `.linexa.yaml` present at archive root and valid (schema 2, `distro.id: debian`,
  `release: 13`, `architecture: arm64`);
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

`https://github.com/ForExample25/linexa-rootfs/releases/download/lrs-2026.12.15/debian-13-trixie-arm64.tar.xz`

## Verify a download

```sh
curl -LO https://github.com/ForExample25/linexa-rootfs/releases/download/lrs-2026.12.15/debian-13-trixie-arm64.tar.xz
printf '%s  %s\n' \
  6d7e93f24d45fde0e74d0b7e0bc850a4de7079b1e8feef918d5c16e46a11e52a \
  debian-13-trixie-arm64.tar.xz | sha256sum -c -
xz -t debian-13-trixie-arm64.tar.xz
```

A matching SHA-256 proves the bytes match this published record. It does not by
itself prove who published the record; see [`../../SECURITY.md`](../../SECURITY.md).
