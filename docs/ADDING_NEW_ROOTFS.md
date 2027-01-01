# Adding a RootFS artifact

This is the end-to-end path for a new distribution release. It is deliberately the
same path the six current artifacts took; there is no shortcut and no separate
publishing mechanism.

Worked examples: refreshing Debian 12/13, or adding Ubuntu 24.04, Alpine 3.25.1,
Arch Linux ARM rolling, or Fedora 45 in `lrs-2027.01.01`.

## 0. Before you start

- Pick a real upstream release. The unified builder knows five builder types:
  `debootstrap` (Debian), `ubuntu-base` (Ubuntu), `alpine` (Alpine minirootfs),
  `archlinux` (Arch Linux ARM rootfs), and `fedora` (Fedora Minimal Container OCI
  layer). A new distribution needs its own builder in `scripts/build_rootfs.py`.
- Confirm ARM64/aarch64 userspace availability from upstream.
- Read [`standard/LRS_STANDARD.md`](../standard/LRS_STANDARD.md) and
  [`standard/RELEASE_POLICY.md`](../standard/RELEASE_POLICY.md).

## 1. Write the recipe

Copy the closest existing recipe family:

```sh
# Debian example
mkdir -p recipes/debian/forky
cp recipes/debian/trixie/recipe.yaml recipes/debian/forky/recipe.yaml
cp recipes/debian/trixie/packages.txt recipes/debian/forky/packages.txt
cp recipes/debian/trixie/linexa.yaml recipes/debian/forky/linexa.yaml
```

Then edit all three:

- `recipe.yaml` — `id`, `distro.id`, `distro.version`, `distro.codename`,
  `builder.type` and its source/version/pinning fields, `output.name`
  (`<distro>-<release>-arm64`), and `test_profile`. Keep the builder's preflight
  checks facing the right mirror/checksum. For Debian also pin `builder.suite`,
  `builder.keyring_version`, and `builder.debootstrap_url`; for Ubuntu pin the
  base tarball SHA-256; for Alpine pin the minirootfs SHA-256; for Arch pin the
  rootfs URL and `keep_packages`; for Fedora pin the OCI digest.
- `packages.txt` — every package must exist in the new suite/repository. Verify
  against the mirror; do not assume. Additional packages are installed through the
  builder's `builder.include` list and recorded in this manifest.
- `linexa.yaml` — `linexa.distro.id`, name, version, metadata description, and
  shortcuts. Keep `linexa.distro.id` stable as the canonical family; a new release
  of the same distribution gets a new `entry_id`/artifact, never a new family id.
  Re-check every shortcut command against the new release.

```sh
python3 tests/run_tests.py        # recipe schema + package list validity
```

## 2. Build

```sh
# Debian convenience wrapper (delegates to the unified builder)
scripts/build_debian.sh recipes/debian/forky/recipe.yaml

# Unified builder for any recipe
python3 scripts/build_rootfs.py recipes/ubuntu/noble/recipe.yaml
python3 scripts/build_rootfs.py recipes/alpine/3.25/recipe.yaml
python3 scripts/build_rootfs.py recipes/archlinux/rolling/recipe.yaml
python3 scripts/build_rootfs.py recipes/fedora/45/recipe.yaml
```

The build writes `build/<artifact-id>/` and performs native bootstrap, neutral base
configuration, package-manager health checks, normalization, deterministic
archiving, SBOM, license, package inventory, archive verification, host PRoot smoke
tests, build report/manifest, and local release staging (`dist/<artifact-id>/`). It
never uses host root or hardlinks and it publishes nothing.

Two independent builds with the same mirror state should be compared with
`scripts/compare_artifacts.py` before claiming byte reproducibility. A single build
may be published with that limitation stated in the release notes.

## 3. Verify

```sh
python3 scripts/verify_archive.py <build-dir>/<output-name>.tar.xz \
    --expect-distro <distro.id> --expect-version <version> --expect-arch arm64 \
    --require-runtime-dirs
```

Must report **0 errors, 0 warnings**. Warnings are not acceptable in a published
artifact; fix the recipe rather than annotating the warning.

The unified builder already runs the extracted-archive PRoot smoke test and writes
`evidence/proot-smoke.log`. For extra host validation, the optional functional
package-manager test installs and removes a small package under PRoot for each
staged tree:

```sh
python3 tests/functional_pm.py --rootfs <build-dir>/staging <case>
```

## 4. Record it

```sh
python3 scripts/update_catalog.py \
  --build-report <build-dir>/build-report.json \
  --artifact <build-dir>/<output-name>.tar.xz \
  --build-dir <build-dir> \
  --base-url https://github.com/ForExample25/linexa-rootfs/releases/download/lrs-YYYY.MM.DD \
  --entry-id <distro>-<release>[-<codename>] \
  --channel experimental \
  --compatibility linexa-compatible \
  --description "<Distribution> <Version> ARM64 minimal base system for Linexa Linux Workspace." \
  --compatibility-notes "Build-validated Linexa RootFS: archive structure, .linexa.yaml metadata, ELF machine type, package database, and host PRoot smoke checks pass with zero errors and zero warnings. No Android device acceptance run has been recorded, so this entry is not device-verified." \
  --notes "<what changed, source caveat, reproducibility claim if any>" \
  --published
```

That writes `dist/<entry-id>/artifact.json`, `provenance.json`, `SHA256SUMS`, and
`README.md` from the real build report and evidence files. `--source-kind`,
`--source-notes`, `--reproducible`, and `--reproducibility-note` can be passed when
the defaults do not describe the build. `dist/README.md` needs no change; it
describes the shape, not the entries. If the entry already exists, the previous
artifact id is recorded automatically under `supersedes`.

```sh
python3 scripts/generate_catalog.py --catalog-version <x.y.z> --generated-at <UTC>
python3 scripts/generate_catalog.py --check
python3 scripts/validate_catalog.py
python3 scripts/validate_artifact.py dist/<entry-id> \
    --archive <build-dir>/<output-name>.tar.xz --evidence-dir <build-dir>
python3 tests/run_tests.py
```

The current publication contract keeps every published entry on one immutable
release tag (`lrs-YYYY.MM.DD`). If an existing entry is rebuilt, update all entries
that move to the new tag in the same release batch.

## 5. Publish

```sh
# 1. Stage and check, upload nothing
scripts/publish_release.sh --tag lrs-YYYY.MM.DD --repo ForExample25/linexa-rootfs --dry-run

# 2. Inspect build/release/lrs-YYYY.MM.DD/ — archives, evidence, SHA256SUMS
# 3. Upload as a draft
scripts/publish_release.sh --tag lrs-YYYY.MM.DD --repo ForExample25/linexa-rootfs

# 4. Review the draft on GitHub, then publish it
gh release edit lrs-YYYY.MM.DD --repo ForExample25/linexa-rootfs --draft=false
```

Write `docs/releases/lrs-YYYY.MM.DD.md` first; `publish_release.sh` refuses to run
without it. Commit and push `catalog/catalog.json` and `dist/` records; the catalog
points only at immutable tag URLs.

## 6. Confirm what the app sees

```sh
curl -fsSL https://raw.githubusercontent.com/ForExample25/linexa-rootfs/main/catalog/catalog.json \
  | python3 -c 'import json,sys; [print(a["entry_id"], a["release"]["version"], a["compatibility"]) for a in json.load(sys.stdin)["artifacts"]]'
```

Then in the app: refresh the catalog (or wait for the 24-hour refresh) and confirm the
new row appears next to the existing ones — not instead of them. Distros that share a
`distro.id` family must remain independently selectable because they differ by
`entry_id`.

## 7. After publication, if something is wrong

| Problem | Fix |
|---|---|
| wrong description/notes | edit `dist/<entry>/artifact.json`, regenerate, commit. No new release. |
| compatibility must be lowered | same, plus update `provenance.json`. No new release. |
| artifact bytes are wrong | build and publish a **new** artifact id; mark the old entry `deprecated: true` with `replaced_by`. |
| entry must disappear | deprecate it. Deleting it breaks reinstall for anyone who installed it. |

Never delete or replace a published release asset, and never point `artifact.url` at a
`latest` alias.
