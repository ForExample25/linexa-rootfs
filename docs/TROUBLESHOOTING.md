# Troubleshooting

Failures you are likely to hit while building, validating, or publishing, and what
each one actually means. Every command here is offline unless stated.

## Validation

### `catalog validation failed … no dist/<entry>/artifact.json record`

`catalog/catalog.json` contains an entry whose `entry_id` has no directory.
Either the record directory is named after the **artifact id** instead of the entry id,
or the catalog was hand-edited.

```sh
ls -1 dist/
python3 scripts/generate_catalog.py      # regenerate from records
```

Record directories are `dist/<entry-id>/` (`debian-13-trixie`). Dated staging output
(`dist/<artifact-id>/`) is gitignored and is not a record.

### `catalog is out of date with dist/*/artifact.json`

You edited a record but did not regenerate. Run `scripts/generate_catalog.py` and
commit the result. Do not edit `catalog/catalog.json` directly.

### `duplicate entry_id` / `duplicate distribution release`

Two records claim the same selectable row or the same `(distro.id, release.version)`.
That is the exact condition that used to make Debian 12 hide Debian 13. Decide which
build is current, keep one record, and mark the other artifact `deprecated` in its
notes if it was published.

### `artifact.url … is a placeholder, not a published asset`

The record still carries an example URL. Set the real immutable release URL
(`…/releases/download/<tag>/<file>`), not `latest` and not a branch.

### `SHA256SUMS has no entry for '<file>'`

`dist/<entry>/SHA256SUMS` must list exactly the archive that `artifact.json` publishes.
Regenerate it from the real file:

```sh
cd dist/debian-13-trixie
sha256sum debian-13-trixie-arm64.tar.xz > SHA256SUMS
```

### `evidence source for '…archive-verify.json' not found`

`validate_artifact.py --evidence-dir` expects a real build directory with
`build-report.json`, `evidence/archive-verify.json`, `evidence/packages.json`,
`evidence/sbom.spdx.json`, and `evidence/licenses.tar.xz`. Point it at
`build/<artifact-id>/`, not at `dist/`.

### `MISMATCH` in `scripts/verify_checksums.sh`

The script resolves the archive by the **artifact id** from the record, so a mismatch
means the file at that path is genuinely different bytes — most often a rebuild in
place. Do not "fix" it by editing `SHA256SUMS`: either restore the original archive or
publish a new artifact id.

### `MISSING: <file>` when only a release has the archive

CI checkout has no binaries. Use `scripts/verify_checksums.sh --allow-missing`, which
skips absent files but still fails on a present file with the wrong digest. Never use
`--allow-missing` to hide a missing file on a release host.

## Build

### `debootstrap` fails on a missing suite

`builder.suite` must exist on the mirror. Debian publishes a suite before it publishes
an installer; a `forky` recipe written too early fails here. Pin to a released suite.

### package not found in `packages.txt`

The package does not exist in that suite (a common case: `fastfetch` before trixie).
Remove it or guard the feature with `command -v`. Never add a third-party repository to
make a package appear.

### archive is not byte-identical between two builds

Check, in order: `SOURCE_DATE_EPOCH` is set and identical; the mirror state is the same
(a moved mirror changes package versions); the archive step sorts entries and clamps
mtimes; `xz` threads are fixed at 1 (threaded `xz` output is not deterministic).

`scripts/compare_artifacts.py` distinguishes "same bytes", "same content, different
metadata", and "different content" — the middle case is almost always an mtime or
ordering bug, not a package change.

### `verify_archive.py` reports a host path

A file or symlink points into `/data/data/com.termux`, `/data/user/0`, or the build
tree. Add the marker to `normalization.host_path_markers` only if it is a legitimate
artifact of the build; otherwise remove whatever created it. Do not blanket-whitelist.

### PRoot smoke test fails while the archive looks fine

Usually `/bin/bash` or `/usr/bin/apt-get` is missing or not executable inside the
extracted tree, or `.linexa.yaml`'s health check references a binary the recipe did not
install. Reproduce with the same bind shape the app uses, not with your host's
`/proc`.

## Publishing

### `release <tag> already exists in <repo>; refusing to replace it`

By design. Published assets are immutable. To correct bytes, build a new artifact id
and publish a new tag; to correct metadata only, edit the record and regenerate the
catalog.

### `missing release notes: docs/releases/<tag>.md`

`publish_release.sh` requires the release to describe itself. Write
`docs/releases/lrs-YYYY.MM.DD.md` first, then publish.

### `gh` is not authenticated

`gh auth status` must show an account with push access to the repository. The script
does not read tokens from the environment and does not accept credentials on the
command line.

### The release is public but the app still shows old entries

1. Confirm the raw URL returns the new document:
   `curl -fsSL https://raw.githubusercontent.com/ForExample25/linexa-rootfs/main/catalog/catalog.json | head -c 400`
2. The app caches for 24 hours and backs off 15 minutes after a failure. Force a
   refresh, or clear app storage in a debug build.
3. Check `linexa.min_app_version`: an entry requiring a newer app is skipped silently.
4. Check `compatibility`: `experimental` and `build-validated` are intentionally hidden.
5. Check `draft` and `deprecated`: both are skipped.

### A published entry disappeared from the app

Most likely the cached catalog was replaced by one where the entry is draft,
deprecated, or below `min_app_version`. If the document is malformed as a whole, the
app keeps its last-known-good catalog instead — so a *disappearance* means the new
document parsed and genuinely omits the entry.

## Getting help

- Build and archive problems: [`BUILD_STANDARD.md`](BUILD_STANDARD.md)
- Catalog and app integration: [`APP_INTEGRATION.md`](APP_INTEGRATION.md),
  [`../standard/CATALOG_SCHEMA.md`](../standard/CATALOG_SCHEMA.md)
- Release procedure: [`RELEASE_PROCESS.md`](RELEASE_PROCESS.md),
  [`../standard/RELEASE_POLICY.md`](../standard/RELEASE_POLICY.md)
- Security reports: [`../SECURITY.md`](../SECURITY.md)
