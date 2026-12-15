# Compatibility levels

Four levels, increasing. Each level includes everything below it. The catalog's
`compatibility` field carries exactly one of these strings, and the app only offers
`linexa-compatible` and `device-verified`.

Normative definition: [`../docs/LINEXA_ROOTFS_COMPATIBILITY_SPEC.md`](../docs/LINEXA_ROOTFS_COMPATIBILITY_SPEC.md).

| Level | App offers it | Requires | Evidence |
|---|---|---|---|
| `experimental` | no | the archive exists | none |
| `build-validated` | no | reproducible build + archive, metadata, ELF, package, SBOM and license checks pass | `archive-verify.json`, `build-report.json`, `packages.json`, `sbom.spdx.json`, `licenses.tar.xz` |
| `linexa-compatible` | yes | above + host PRoot extraction and smoke test using Linexa's command shape | `archive-verify.json` `proot: pass`, `evidence/proot-smoke.log` |
| `device-verified` | yes | above + a recorded install through an unmodified Linexa build on a physical device | `verified_devices` entry with device, app version, date, and run record |

## What each gate actually proves

**`build-validated`** — the bytes are what the recipe says. Two independent builds with
the same recipe and mirror state produce identical archives. The archive contains no
host paths, `.l2s.*` entries, hardlinks, device nodes, or secrets. Every ELF object is
`EM_AARCH64`. `dpkg --audit` and `apt-get check` are clean. The SBOM and license bundle
match the installed package set.

**`linexa-compatible`** — the archive can be extracted and used the way Linexa extracts
and uses it: `tar.xz`, archive root `./`, `strip_components == 0`, `.linexa.yaml` at the
root, `/bin/bash` and `/usr/bin/apt-get` executable inside PRoot, and a smoke command
succeeds. It uses the same bind shape the app uses, but on the build host.

**`device-verified`** — an actual Android device downloaded the artifact through the
app, passed SHA-256, extracted it, ran the fixup and runtime verifier, finalized the
workspace, and launched a shell. This is the only level that covers Android-specific
behavior: SELinux, storage layout, PRoot under the app's `untrusted_app` domain, and
kernel restrictions.

`linexa-compatible` deliberately does **not** imply `device-verified`. PRoot on a Linux
build host and PRoot inside an Android app are different environments; claiming device
verification without a device run would be a false statement about the artifact.

## Rules

1. A level is only claimed when its evidence exists at publication time. An artifact's
   `verification` block in `provenance.json` records `pass`, `fail`, or `not-run` per
   gate, and `device` is `not-run` unless a real run is recorded.
2. Downgrading is allowed and expected: if a later check fails, the catalog entry's
   level drops and the old claim is corrected in the same commit.
3. `device-verified` requires a non-empty `verified_devices` array in the catalog entry.
   `check_artifact()` rejects a `device-verified` entry without one.
4. The app treats `experimental` and `build-validated` as "exists, not offerable". They
   appear in this repository's catalog so the build is discoverable, but the picker
   hides them.
5. No level permits weakening SHA-256 verification, archive safety, or the app's
   sandbox, host-root, permission, or PAM behavior.

## Current state — `lrs-2026.12.15`

| Entry | Level | Device |
|---|---|---|
| `debian-12-bookworm` | `linexa-compatible` | not run |
| `debian-13-trixie` | `linexa-compatible` | not run |

The device gate for these artifacts is tracked in
[`../docs/DEVICE_ACCEPTANCE.md`](../docs/DEVICE_ACCEPTANCE.md). Raising either entry to
`device-verified` requires appending the run record, updating `provenance.json` and
`artifact.json`, and regenerating the catalog — no rebuild.
