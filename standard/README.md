# Linexa RootFS Standard — normative documents

This directory is the index of what is **normative** for a Linexa RootFS (LRS)
artifact. It does not restate the specifications; it names the document that owns
each rule, so there is exactly one place to change.

| Topic | Normative document | Also expressed as |
|---|---|---|
| What an LRS artifact is; versioning; compatibility levels | [`../docs/LINEXA_ROOTFS_COMPATIBILITY_SPEC.md`](../docs/LINEXA_ROOTFS_COMPATIBILITY_SPEC.md) | [`COMPATIBILITY_LEVELS.md`](COMPATIBILITY_LEVELS.md) (summary) |
| How an artifact is built, normalized, archived, and evidenced | [`../docs/BUILD_STANDARD.md`](../docs/BUILD_STANDARD.md) | [`../recipes/debian/`](../recipes/debian) |
| How an artifact is released and published | [`../docs/RELEASE_PROCESS.md`](../docs/RELEASE_PROCESS.md) | [`RELEASE_POLICY.md`](RELEASE_POLICY.md) (summary) |
| The `.linexa.yaml` a Linexa-built artifact carries | [`METADATA_SCHEMA.md`](METADATA_SCHEMA.md) | app `RootFsMetadataParser` |
| The machine-readable catalog the app fetches | [`CATALOG_SCHEMA.md`](CATALOG_SCHEMA.md) | [`../spec/lrs-catalog.schema.json`](../spec/lrs-catalog.schema.json) |
| How a consumer verifies and installs an artifact | [`../docs/APP_INTEGRATION.md`](../docs/APP_INTEGRATION.md) | app `LrsCatalogParser` |

## Rule hierarchy

1. The JSON Schemas in [`../spec/`](../spec) are executable and must accept every
   published document.
2. `scripts/lib/catalog_rules.py` adds the semantic rules a schema cannot express;
   it mirrors the Android parser's acceptance policy.
3. The documents above explain and justify those rules.
4. This index has no rules of its own. If it disagrees with a document it names,
   the named document wins and this index is wrong.

## Stable identifiers (do not confuse these)

| Identifier | Value | Where it lives |
|---|---|---|
| Linux userspace architecture | `aarch64` | inside the rootfs (`uname -m`, ELF headers) |
| Android ABI | `arm64-v8a` | the app/NDK boundary |
| LRS artifact architecture | `arm64` | catalog `architecture`, build report |
| Catalog entry id | e.g. `debian-13-trixie` | catalog `entry_id`, `dist/<entry-id>/` |
| Canonical distribution family | e.g. `debian` | catalog `distro.id` |
| Artifact id | e.g. `debian-13-trixie-arm64-20270101-debian13-1` | catalog `artifact_id` |
| Build id | e.g. `20270101-debian13-1` | catalog `provenance.build_id` |
| Distribution release | e.g. `13` / `trixie`, `3.25.1`, `rolling`, `45`, `24.04` / `noble` | catalog `release.version` / `release.codename` |
| Release tag | e.g. `lrs-2027.01.01` | GitHub Release tag and asset URLs |

Entries sharing a `distro.id` family (Debian 12 and Debian 13) remain independent
selectable rows because they differ by `entry_id`. Different families use their own
`distro.id` (`alpine`, `archlinux`, `debian`, `fedora`, `ubuntu`) and coexist in the
same catalog.
