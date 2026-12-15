# Contributing to linexa-rootfs

## Before you start

- Read the [LRS specification](docs/LINEXA_ROOTFS_COMPATIBILITY_SPEC.md), the
  [build standard](docs/BUILD_STANDARD.md), and the [testing rules](docs/TESTING.md).
- Check the [audit](docs/audit/2026-12-10-baseline-audit.md) for current gaps.
- Do not submit proprietary packages, vendor blobs, unclear-license content, or a
  checksum waiver.
- Do not publish releases, create remotes, or push without maintainer approval.

## What to contribute

Good contributions:

- a new recipe for a distribution that can run under PRoot,
- a fix to an existing recipe or normalization rule,
- a schema improvement with tests,
- a security or reproducibility fix,
- an archive verifier or conformance test,
- documentation that makes a contract clearer, or
- device acceptance evidence for an existing artifact.

Bad contributions:

- a repackaged vendor rootfs presented as a build,
- a floating `latest` URL for a stable artifact,
- a disabled or weakened check to make CI green,
- an image that requires systemd, mounts, kernel modules, or host root,
- a proprietary package without written redistribution approval, or
- a pre-created `linexa` account, home, sudo bridge, or generation identity.

## Recipe checklist

- [ ] Recipe validates against `spec/lrs-recipe.schema.json`.
- [ ] Distro, release, codename, and architecture are explicit.
- [ ] Builder version and source mirror are pinned.
- [ ] Package list is explicit and from approved components.
- [ ] `.linexa.yaml` is valid and does not declare runtime-owned state.
- [ ] Normalization rules cover host paths, L2S, hardlinks, and special files.
- [ ] Archive format and compression settings are deterministic.
- [ ] License policy is stated.
- [ ] Tests are added or updated.
- [ ] Evidence requirements are met for the claimed compatibility level.

## Development workflow

```sh
python3 tests/run_tests.py
```

For a build:

```sh
scripts/build_debian.sh recipes/debian/bookworm/recipe.yaml
```

The build is intentionally non-destructive and writes only to `build/` and `dist/`.
Neither directory is committed.

## Pull requests

A pull request should include:

- what changed and why,
- the exact test commands and results,
- the compatibility level claimed and its evidence,
- any new known limitations,
- confirmation that no proprietary or unclear-license content was added, and
- confirmation that no secret or credential is included.

## Commit style

Use short, imperative subjects, for example:

```
debian: normalize l2s chains before archiving
spec: require a checksum for every artifact
```

Keep unrelated changes in separate commits.

## Licensing

By contributing, you agree that your contribution is licensed under Apache-2.0 and that
you have the right to submit it. See [docs/LICENSING.md](docs/LICENSING.md).
