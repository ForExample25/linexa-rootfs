# LRS Release Process

## 1. Principles

- Releases are immutable. A rebuild gets a new build ID and a new artifact.
- Binaries live in GitHub Releases, never in Git history.
- The catalog is the source of truth for artifact identity and download metadata.
- No release is published without explicit maintainer approval.
- A release note states the highest compatibility level actually evidenced.

## 2. Versioning

| Thing | Format | Example |
|---|---|---|
| Specification | semver | `1.0.0` |
| Catalog schema | `lrs-catalog/<major>` | `lrs-catalog/1` |
| Recipe schema | `lrs-recipe/<major>` | `lrs-recipe/1` |
| Artifact ID | `<distro>-<release>-<arch>-<build>` | `debian-12-bookworm-arm64-20270101-debian12-1` |
| Git tag (tooling/docs) | `v<semver>` | `v0.1.0` |
| Release tag (artifact batch) | `lrs-YYYY.MM.DD` | `lrs-2027.01.01` |

The specification version and artifact versions are independent. A distribution point
release does not bump the spec.

## 3. Channels

- `experimental`: may change, may be removed, visible with a warning.
- `stable`: immutable, checksum-verified, at least `linexa-compatible`.
- `device-verified` artifacts may be promoted to stable only with recorded device
  evidence.
- A stable artifact MUST NOT be replaced in place. Deprecate it and publish a new one.

## 4. Pre-release checklist

### 4.1 Build

- [ ] Recipe validates.
- [ ] Inputs are pinned or recorded.
- [ ] Build succeeds from a clean workspace.
- [ ] Normalization removes L2S, host paths, hardlinks, and special files.
- [ ] `.linexa.yaml` validates and matches the architecture.
- [ ] Package database is clean.
- [ ] ELF files are aarch64.
- [ ] Archive is deterministic for the recorded inputs.
- [ ] Reproducibility claim matches the evidence (two clean builds byte-identical,
      content-identical, or explicitly not claimed for a single live-mirror build).
- [ ] SHA-256 is computed.

### 4.2 Evidence

- [ ] `build-report.json` is complete.
- [ ] `packages.json` matches the package database.
- [ ] `sbom.spdx.json` matches the inventory.
- [ ] `licenses.tar.xz` or index is present.
- [ ] Archive verifier passes.
- [ ] PRoot smoke test passes (for `linexa-compatible`).
- [ ] Package-manager check passes (`dpkg/apt`, `apk`, `pacman`, or `rpm/dnf5`);
      optional host functional install/remove check passes.
- [ ] Device acceptance is recorded (for `device-verified`).

### 4.3 Catalog

- [ ] Entry validates against the schema.
- [ ] Artifact ID is unique.
- [ ] URL is HTTPS and immutable.
- [ ] SHA-256 and size are correct.
- [ ] Architecture is `arm64`.
- [ ] Channel and compatibility are correct.
- [ ] Provenance URLs resolve.
- [ ] Deprecation/replacement is set for superseded artifacts.
- [ ] No checksum waiver.
- [ ] All entries being published in one batch point at the same immutable release
      tag, and every evidence URL (`manifest_url`, `sbom_url`, `licenses_url`,
      `build_report_url`, `compatibility_report_url`) exists as a release asset.

## 5. Release staging

```sh
scripts/stage_release.sh \
  --artifact-id debian-12-bookworm-arm64-20261210T120000Z-1 \
  --build-dir build/debian-12-bookworm-arm64-20261210T120000Z-1 \
  --out dist/
```

The script MUST:

- copy the artifact, checksum, build report, inventory, SBOM, license bundle, and test
  evidence into `dist/<artifact-id>/`,
- verify every SHA-256,
- verify each asset is under 2 GiB,
- generate `SHA256SUMS`, and
- refuse to upload anything.

## 6. Publishing (requires approval)

`scripts/publish_release.sh` stages every catalog entry into `build/release/<tag>/`,
copies flat name-prefixed evidence assets, recomputes a release-level `SHA256SUMS`,
and verifies every archive size and SHA-256 against the catalog before upload. It
requires `docs/releases/<tag>.md` and refuses to replace an existing release.

1. Maintainer approves owner, repository visibility, release tag, artifact IDs, and
   release notes.
2. Create the GitHub release as a **draft**.
3. Upload assets.
4. Verify the uploaded SHA-256 and size against the staged files.
5. Publish the release.
6. Update `catalog/catalog.json` with the final URLs (if the tag was not known at build
   time) and commit.
7. Verify the catalog entry against the live asset.
8. Announce with the compatibility level and limitations.

No step may be automated to skip the approval gate.

## 7. GitHub limits

- Maximum 2 GiB per release asset.
- Up to 1,000 assets per release.
- No total release-size limit.
- Do not use Git LFS for artifacts unless a future, documented decision approves it.

All current LRS artifacts are expected to be far below 2 GiB. If an artifact approaches
the limit, reduce the package set or choose a better compressor; do not invent chunking
or an alternate host without approval.

## 8. Release notes template

```markdown
# <Distro> <Version> for Linexa (<arch>)

- Artifact: `<artifact-id>`
- SHA-256: `<digest>`
- Compatibility: `build-validated` | `linexa-compatible` | `device-verified`
- Channel: `experimental` | `stable`
- Built from: `<recipe>`
- Packages: `<count>` (<inventory link>)
- SBOM: `<link>`
- Licenses: `<link>`

## What this is
A minimal <distro> <version> userspace for Linexa on ARM64 Android.

## Verification
<what was tested, on which app version/device>

## Known limitations
<PRoot limits, missing services, source caveats>

## Third-party licenses
This artifact contains packages under their own licenses. See the license bundle and SBOM.
```

## 9. Rollback and yanking

- Do not delete a published asset that existing workspaces may use.
- Mark the catalog entry `deprecated: true`, set `replaced_by`, and add a note.
- If an artifact is unsafe, remove it from the stable channel immediately, keep the
  release and evidence for audit, and publish a security advisory.
- A yanked artifact MUST remain identifiable by SHA-256 so incident response can detect
  it.

## 10. Reproducibility record

For every release, record:

- recipe commit,
- tool versions,
- source URLs and resolved package versions,
- `SOURCE_DATE_EPOCH`,
- compressor and settings,
- artifact SHA-256,
- build host architecture,
- known nondeterminism, and
- the exact test commands.

Run `scripts/compare_artifacts.py <first>.tar.xz <second>.tar.xz --json
evidence/reproducibility.json` on a clean rebuild and attach the report. State which
claim the evidence supports: byte-identical, content-identical, or neither.
