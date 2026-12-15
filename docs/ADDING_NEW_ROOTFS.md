# Adding a RootFS artifact

This is the end-to-end path for a new distribution release. It is deliberately the
same path the two current artifacts took; there is no shortcut and no separate
publishing mechanism.

Worked example: adding Debian 14 `forky` after `lrs-2026.12.15`.

## 0. Before you start

- Pick a real upstream release. If the distro is not Debian, the recipe needs its own
  builder — `debootstrap` is not universal.
- Confirm ARM64 userspace availability from upstream.
- Read [`standard/LRS_STANDARD.md`](../standard/LRS_STANDARD.md) and
  [`standard/RELEASE_POLICY.md`](../standard/RELEASE_POLICY.md).

## 1. Write the recipe

```sh
mkdir -p recipes/debian/forky
cp recipes/debian/trixie/recipe.yaml recipes/debian/forky/recipe.yaml
cp recipes/debian/trixie/packages.txt recipes/debian/forky/packages.txt
cp recipes/debian/trixie/linexa.yaml recipes/debian/forky/linexa.yaml
```

Then edit all three:

- `recipe.yaml` — `id`, `distro.version`, `distro.codename`, `builder.suite`,
  `builder.keyring_version`, `output.name` (`debian-14-forky-arm64`), and
  `test_profile`.
- `packages.txt` — every package must exist in the new suite. Verify against the
  mirror, do not assume.
- `linexa.yaml` — `linexa.distro.version`, `linexa.distro.codename`, and
  `linexa.metadata.description`. Keep `linexa.distro.id: debian`: the family does not
  change between releases. Re-check every shortcut command; a command that is valid on
  trixie may not exist on forky (and vice versa).

```sh
python3 tests/run_tests.py        # recipe schema + package list validity
```

## 2. Build

```sh
scripts/build_debian.sh recipes/debian/forky/recipe.yaml
```

The build writes `build/debian-14-forky-arm64-<build-id>/` and performs normalization,
archiving, SBOM, license, package inventory, and PRoot smoke steps. It never uses host
root or hardlinks and it publishes nothing.

Two independent builds with the same mirror state must be byte-identical. Use
`scripts/compare_artifacts.py` to prove it.

## 3. Verify

```sh
python3 scripts/verify_archive.py --archive <build-dir>/debian-14-forky-arm64.tar.xz \
    --expect-distro debian --expect-release 14 --expect-arch arm64
```

Must report **0 errors, 0 warnings**. Warnings are not acceptable in a published
artifact; fix the recipe rather than annotating the warning.

## 4. Record it

```sh
scripts/update_catalog.py \
  --build-report <build-dir>/build-report.json \
  --artifact <build-dir>/debian-14-forky-arm64.tar.xz \
  --base-url https://github.com/ForExample25/linexa-rootfs/releases/download/lrs-YYYY.MM.DD \
  --entry-id debian-14-forky \
  --channel experimental \
  --compatibility linexa-compatible \
  --description "Debian 14 (forky) ARM64 base system for Linexa Linux Workspace." \
  --compatibility-notes "Build-, metadata-, and host PRoot-validated. Not device-verified." \
  --published
```

That writes `dist/debian-14-forky/artifact.json`. Then add the rest of the record by
hand, using `dist/debian-13-trixie/` as the template:

- `provenance.json` — build, contents, verification, license. Copy the same keys; the
  values must come from the real build report and evidence files.
- `SHA256SUMS` — one line: `<sha256>  <file_name>`.
- `README.md` — what it is, what was verified, and what was **not**.
- `dist/README.md` — no change needed; it describes the shape, not the entries.

```sh
python3 scripts/generate_catalog.py
python3 scripts/validate_catalog.py
python3 scripts/validate_artifact.py dist/debian-14-forky \
    --archive <build-dir>/debian-14-forky-arm64.tar.xz --evidence-dir <build-dir>
```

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

Commit and push `catalog/catalog.json` **after** the release is public, so the app
never reads a URL that 404s. Commit `dist/` records in the same commit.

```sh
git add catalog/catalog.json dist/debian-14-forky
git commit -m "catalog: add Debian 14 (forky)"
git push origin main
```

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
