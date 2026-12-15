# Catalog schema — `lrs-catalog/1`

The catalog is the single document a Linexa app fetches to learn which RootFS
artifacts exist. It is generated from [`../dist/<entry-id>/artifact.json`](../dist)
by [`../scripts/generate_catalog.py`](../scripts/generate_catalog.py) and validated
by [`../scripts/validate_catalog.py`](../scripts/validate_catalog.py).

- Executable shape: [`../spec/lrs-catalog.schema.json`](../spec/lrs-catalog.schema.json)
- Semantic rules: [`../scripts/lib/catalog_rules.py`](../scripts/lib/catalog_rules.py)
- Consumer contract: [`../docs/APP_INTEGRATION.md`](../docs/APP_INTEGRATION.md)

Stable URL: `https://raw.githubusercontent.com/ForExample25/linexa-rootfs/main/catalog/catalog.json`

## Document

| Field | Required | Meaning |
|---|---|---|
| `schema_version` | yes | exactly `lrs-catalog/1` |
| `catalog_version` | yes | dotted version of this document |
| `generated_at` | yes | RFC 3339 UTC timestamp |
| `spec_version` | no | LRS spec version the entries target |
| `notes` | no | human note |
| `artifacts` | yes | array of artifact entries |

## Artifact entry

Fields the app consumes are listed with the app value they become.

| Field | Required | Meaning |
|---|---|---|
| `entry_id` | recommended | **Unique selectable entry** (e.g. `debian-13-trixie`). Falls back to `distro.id` when absent, which preserves the behaviour of older catalogs. |
| `artifact_id` | yes | Unique build identity (e.g. `debian-13-trixie-arm64-20261211-debian13-repro-10`). |
| `distro.id` | yes | **Canonical distribution family** (e.g. `debian`). Never the selectable entry. |
| `distro.family` | optional | Must equal `distro.id` when present; makes the intent explicit. |
| `distro.name` | yes | Display name (`Debian GNU/Linux`). |
| `release.version` | yes | Upstream distribution release (`12`, `13`). |
| `release.codename` | recommended | `bookworm`, `trixie`. |
| `release.rolling` | no | default `false`. |
| `description` | recommended | One line shown before download. |
| `publisher` | recommended | `Linexa` — who built and published the artifact, never the upstream distribution. |
| `product` | optional | `Linexa Linux Workspace`. |
| `rootfs_standard` | optional | `LRS 1.0`. |
| `architecture` | yes | `arm64` only in LRS 1.x. |
| `channel` | yes | `experimental` or `stable`. |
| `compatibility` | yes | see [`COMPATIBILITY_LEVELS.md`](COMPATIBILITY_LEVELS.md). |
| `compatibility_notes` | recommended | What was and was not verified. |
| `draft` | no | default `false`; a draft is declared but never installable. |
| `deprecated` | yes | `true` requires `deprecated_at`, `replaced_by`, `notes`. |
| `published_at` | required unless draft | when the release asset became public. |
| `artifact.file_name` | yes | Safe file name; the URL must end with it. |
| `artifact.url` | yes | Immutable HTTPS release asset URL. |
| `artifact.format` | yes | `tar.xz`, `tar.zst`, `tar.gz`, or `tar`. |
| `artifact.size_bytes` | yes | Exact byte size, 1 … 2 GiB. Enforced during download. |
| `artifact.sha256` | yes | Lowercase 64-hex digest of the exact asset. |
| `artifact.uncompressed_size_bytes` | yes | Size of the uncompressed tar stream. |
| `artifact.strip_components` | yes | `0` — the app does not strip. |
| `artifact.archive_root` | yes | `.` or `./` — the app installs from the archive root. |
| `linexa.min_app_version` | yes | Dotted numeric; entries needing a newer app are skipped. |
| `linexa.metadata_path` | yes | `.linexa.yaml`. |
| `linexa.checksum_required` | yes | `true`. |
| `linexa.compatibility_report_url` | recommended | The `archive-verify.json` release asset. |
| `provenance.*` | yes | `recipe`, `build_id`, `built_at`, `builder`, `source_date_epoch`, `package_count`, `package_inventory_sha256`, `sbom_url`, `licenses_url`, `build_report_url`. |
| `source.*` | recommended | `kind`, upstream `urls`, `notes`. |
| `verified_devices` | when `device-verified` | Non-empty device evidence. |
| `supersedes` | optional | artifact ids this replaces. |
| `notes` | visible | Release note shown to the user. |

## Uniqueness

The following must be unique across the document: `entry_id`, `artifact_id`,
`artifact.file_name`, `artifact.url`, and `(distro.id, release.version)`.
Duplicates are rejected by `check_catalog()` and by the app parser's policy.

## Backward compatibility

`lrs-catalog/1` is additive. New optional fields (such as `entry_id`,
`description`, `publisher`, `product`, `rootfs_standard`, `compatibility_notes`,
`distro.family`) may appear at any time and consumers must ignore fields they do
not know. Removing a field, changing its meaning, or changing acceptance rules
requires a new `schema_version` and an app that understands both.

The Linexa app treats a document whose `schema_version` it does not recognise as
invalid **as a whole** and keeps its last-known-good catalog.
