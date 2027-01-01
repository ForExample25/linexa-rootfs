# Licensing and Redistribution

## 1. Repository license

The LRS tooling, schemas, documentation, and recipes in this repository are licensed
under the **Apache License 2.0** unless a file states otherwise. See `LICENSE`.

**Status:** this is the provisional choice for the local tree. The final repository
license, owner, and visibility require explicit maintainer approval before the
repository is created or published; an approved change here overrides this file.

This license covers the repository’s original work. It does **not** relicense the Linux
distributions, packages, firmware, fonts, icons, or other third-party content contained
in a RootFS artifact.

## 2. Artifact licensing

A RootFS artifact is an aggregation of third-party packages. Each package remains under
its own license. The producer MUST:

- preserve the distribution’s copyright and license files in the image where the
  distribution provides them,
- generate a package inventory with license references,
- generate an SPDX SBOM,
- include a license bundle (or a documented index to the in-image files), and
- block publication when redistribution terms are unclear.

The release notes MUST state that the artifact contains third-party packages under their
own licenses and point to the license bundle and SBOM.

## 3. Source policy

For LRS 1.x:

- Debian-family artifacts are built from the distribution’s official archive,
  `main`/DFSG-free components only. Non-free, contrib, firmware, and vendor repositories
  are forbidden unless a future policy explicitly approves them.
- Ubuntu artifacts use the official Ubuntu Base or archive and `main`/`universe` as
  approved by the recipe.
- Alpine artifacts use the official Alpine repositories and the community/main
  components declared by the recipe.
- Arch Linux ARM and Fedora artifacts build from the official Arch Linux ARM rootfs /
  Fedora Minimal Container image and the distributions' official repositories, with the
  package set limited by the recipe. Before publication their per-package license
  metadata (pacman `%LICENSE%` / RPM `LICENSE`) is captured in `packages.json` and
  `sbom.spdx.json`, and `licenses.tar.xz` carries the available license files; a review
  in `lrs-2027.01.01` found zero `NOASSERTION` license declarations for the 114 Arch
  and 112 Fedora packages. Any future package with unclear or missing license metadata
  must be resolved before publication.
- Repackaging a vendor’s prebuilt rootfs while claiming to have built it is forbidden.
  If a recipe starts from a vendor tarball, the provenance MUST say so and the license
  review MUST cover the vendor’s terms. The `lrs-2027.01.01` records declare the actual
  builder paths (`vendor-tarball` where a pinned upstream rootfs/OCI image was the
  starting point) and note that Linexa is the packager, not the upstream publisher.

## 4. Redistribution blockers

An artifact MUST NOT be published if it contains:

- proprietary packages without written redistribution permission,
- vendor blobs with unclear terms,
- firmware or microcode with restrictive redistribution terms,
- packages whose license requires a click-through or registration,
- cryptographic keys, certificates, or credentials that are not public, or
- content that is illegal to redistribute in the project’s jurisdiction.

When in doubt, block the artifact and ask the maintainer.

## 5. License inventory

`packages.json` MUST record for each package:

- name, version, architecture,
- installed size,
- declared license expression or `NOASSERTION`,
- copyright-file path, and
- source package/repository when known.

`sbom.spdx.json` MUST use SPDX 2.3 (or later with a documented mapping) and include
`licenseDeclared`, `licenseConcluded`, `copyrightText`, and a purl external reference.

## 6. License bundle

The release SHOULD include `licenses.tar.xz` containing:

- every `/usr/share/doc/<pkg>/copyright` file from the image,
- the distribution’s common license texts (for example
  `/usr/share/common-licenses/`), and
- an `INDEX.json` mapping packages to files.

If the bundle would be unreasonably large, the release MAY instead include an index and
a documented path inside the image. The index and image MUST be sufficient to retrieve
every notice.

## 7. Notices file

The repository SHOULD include a `THIRD_PARTY_NOTICES.md` for its own dependencies
(Python standard library only, shell tools invoked at build time). The artifact’s
notices are the distribution’s own copyright files and the license bundle, not the
repository’s notices file.

## 8. Trademarks

Distribution names and logos are trademarks of their respective owners. The catalog uses
names for identification only. LRS conformance does not imply endorsement, sponsorship,
or affiliation.

## 9. Contribution licensing

By contributing a recipe or code to this repository, a contributor agrees that the
contribution is licensed under Apache-2.0 and that they have the right to submit it.
A contributor MUST NOT submit proprietary packages, vendor blobs, or content they cannot
redistribute.

## 10. Release checklist

- [ ] Package set is from approved components.
- [ ] Inventory and SBOM are complete.
- [ ] License bundle or index is present.
- [ ] No proprietary or unclear package remains.
- [ ] Release notes name the third-party nature of the artifact.
- [ ] The repository license is not presented as the artifact’s license.
- [ ] Any vendor tarball provenance is disclosed.
