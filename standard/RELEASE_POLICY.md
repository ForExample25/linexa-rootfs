# Release policy

How an artifact becomes public, and what stays true afterwards.

Normative process: [`../docs/RELEASE_PROCESS.md`](../docs/RELEASE_PROCESS.md).
This page is the policy summary the catalog and the tooling enforce.

## Immutability

A published release asset is **never replaced**. `artifact.url` points at
`https://github.com/<owner>/linexa-rootfs/releases/download/<tag>/<asset>`, and a tag
that has been published is not moved, edited, or force-pushed.

If bytes must change, that is a **new artifact id** and a **new tag**:

| Change | Allowed action |
|---|---|
| rebuild same recipe, new build id | new artifact id, new entry record, new release |
| recipe change | new build id and new artifact id |
| metadata-only catalog fix (description, notes, compatibility downgrade) | edit `dist/<entry>/artifact.json`, regenerate `catalog.json`, no new release |
| wrongly published bytes | publish a corrected artifact, mark the old entry `deprecated: true` with `replaced_by` |

`publish_release.sh` refuses to touch a tag that already exists, so the only way to
change published bytes is to create a new release deliberately.

## Tags

`lrs-YYYY.MM.DD` — the **publication** date, not the build date and not any single
distribution release. One tag may carry several artifacts (this release carries six,
across five distribution families). A tag is created once, with `--publish` or as a
draft followed by an explicit publish step.

The release tag, the build id, the artifact id, the distribution release, and the
catalog entry id are distinct and never substitute for each other:

| | Example |
|---|---|
| Distribution release | `13` / `trixie` (or `rolling`, `45`, `3.25.1`, `24.04` / `noble`) |
| Build id | `20270101-debian13-1` |
| Artifact id | `debian-13-trixie-arm64-20270101-debian13-1` |
| Catalog entry id | `debian-13-trixie` |
| Release tag | `lrs-2027.01.01` |

## Catalog publication

`catalog/catalog.json` is generated, committed, and served from `main`:

```
https://raw.githubusercontent.com/ForExample25/linexa-rootfs/main/catalog/catalog.json
```

- The app fetches that stable URL. The catalog is *not* a release asset, so a catalog
  correction (a compatibility downgrade, a deprecation) does not require a new release
  and does not break a cached URL.
- Every `artifact.url` it lists is immutable, so a moved catalog can never point at
  changed bytes under an unchanged digest.
- The catalog is validated on every commit:
  `python3 scripts/validate_catalog.py` and `python3 tests/run_tests.py`.

Because the catalog is mutable while the assets are not, a downgrade is always
possible: removing an entry or lowering `compatibility` immediately stops the app
offering it. **Raising** a level requires evidence.

## Drafts and deprecation

- `draft: true` — declared but never installable. Useful while a release is staged.
  A draft must not be listed with a public asset URL that 404s; the app skips it.
- `deprecated: true` — still resolvable for an existing workspace, no longer offered
  for new installs. Requires `deprecated_at`, `replaced_by`, and `notes`.
- Removing an entry from the catalog entirely is a last resort: existing workspaces
  keep working (the archive is already installed), but a reinstall cannot resolve the
  id. Prefer deprecation.

## What a release must contain

Per artifact, name-prefixed by the archive stem so several artifacts coexist:

```
<stem>.tar.xz              the archive
<stem>.archive-verify.json verification report
<stem>.build-report.json   build inputs and outputs
<stem>.manifest.json       package manifest and archive identity
<stem>.packages.json       installed package inventory
<stem>.sbom.spdx.json      SPDX SBOM
<stem>.licenses.tar.xz     license texts
```

Plus one release-level `SHA256SUMS` covering every uploaded file.

`publish_release.sh` assembles exactly this set, re-verifies each archive's size and
digest against the catalog, and refuses to publish if anything is missing or differs.

## Approval and freeze

The 2026 Linexa development freeze recorded in
[`../../Linexa/docs/roadmap/DEVELOPMENT_FREEZE.md`](../../Linexa/docs/roadmap/DEVELOPMENT_FREEZE.md)
ended on 2026-12-27. Distribution changes during that freeze required a recorded
owner-approved exception (the prior `lrs-2026.12.15` release used `EX-2026-12-15-1`).
The `lrs-2027.01.01` release was produced after the freeze ended, with explicit
maintainer authorization for the release.

Publishing always needs an explicit human decision. No CI job publishes on its own:
the workflows in `.github/workflows/` validate and stage, and publication is a local,
reviewed command.
