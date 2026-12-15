# Third-Party Notices — Repository Tooling

This file covers the **repository’s own** build and validation tooling. It does not
cover the Linux distributions inside released artifacts; those notices are in each
release’s license bundle and SBOM.

## Runtime dependencies

The scripts target Python 3.11+ and use only the Python standard library. They invoke
the following system tools when building:

- GNU tar
- xz-utils
- zstd (optional)
- gzip
- debootstrap
- proot
- dpkg / apt (on Debian-family guests)
- coreutils (`sha256sum`, `sort`, `find`, `cp`, `mv`, `rm`)
- curl (to fetch pinned inputs)

These tools are provided by the build host or the guest distribution and are not vendored
in this repository.

## Python packages

No third-party Python packages are required. If optional validation extras are installed
locally (for example `jsonschema`), they are development conveniences, not runtime
dependencies.

## JSON Schemas and documentation

The schemas and documentation are original work licensed under Apache-2.0. They reference
public specifications (JSON Schema, SPDX, RFC 2119) by name; no specification text is
vendored.

## Distribution trademarks

Distribution names and logos are trademarks of their respective owners. Their use in the
catalog is for identification only and does not imply endorsement.
