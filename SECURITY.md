# Security Policy

## Scope

This repository produces RootFS artifacts and catalogs for Linexa. Security-relevant
areas include:

- build scripts and supply-chain inputs,
- normalization and archive creation,
- catalog integrity and artifact checksums,
- metadata that could influence install or runtime behavior,
- SBOM and license evidence, and
- release staging and publication.

The Linexa app’s installer, extractor, fixup, boundary, and runtime code is out of scope
for this repository. Report app vulnerabilities to the Linexa maintainers through the
app’s own security process.

## Reporting a vulnerability

Do not open a public issue for a security problem. Contact the maintainer privately with:

- a description,
- affected artifact IDs, recipes, commits, or catalog entries,
- reproduction steps,
- impact, and
- any proposed fix.

Do not include secrets, tokens, private keys, or personal data.

## Artifact safety rules

An LRS artifact MUST NOT:

- contain host paths, L2S artifacts, hardlinks, device nodes, or special files,
- contain secrets, credentials, private keys, or shell history,
- weaken the app’s checksum, path, symlink, or account-file checks,
- require systemd, mounts, kernel modules, host root, or namespace creation,
- bake the `linexa` user, home, sudo bridge, or generation identity,
- embed unverified remote scripts or arbitrary root commands outside the documented
  metadata schema, or
- ship proprietary or unclear-license content.

## Supply chain

- Every artifact MUST have a SHA-256.
- The catalog MUST be treated as integrity-sensitive; verify its digest/signature.
- Build inputs SHOULD be pinned and their checksums recorded.
- A missing checksum is a hard failure. There are no waivers.
- A rebuild gets a new build ID; released bytes are immutable.

## Release compromise

If an artifact or catalog entry is suspected to be compromised:

1. Stop promoting it to `stable`.
2. Mark it deprecated or yank it from the stable channel.
3. Keep the release and evidence for audit.
4. Publish a security advisory with the affected SHA-256 and artifact IDs.
5. Publish a replacement artifact and catalog entry.
6. Notify the Linexa maintainers so the app can hide or warn.

## Supported versions

Only artifacts explicitly listed in `catalog/catalog.json` are supported. Experimental
artifacts have no security support guarantee.
