# `dist/` — published artifact records

`dist/` contains the **tracked, lightweight publication record** for every artifact
that has been published, one directory per catalog entry:

```
dist/
├── debian-12-bookworm/
│   ├── artifact.json      # the catalog entry (source of truth)
│   ├── provenance.json    # build/content/verification/license provenance
│   ├── SHA256SUMS         # checksum of the published archive
│   └── README.md          # what the artifact is and how to verify it
├── debian-13-trixie/
├── ubuntu-24.04-noble/
├── alpine-3.25.1/
├── archlinux-rolling/
├── fedora-45/
└── ...
```

The directory name is the **catalog entry id** (`debian-13-trixie`), which is stable
for the life of that entry. It is *not* the artifact id: a new build of the same
distribution replaces `artifact.json` in place and gets a new
`dist/<entry>/SHA256SUMS`, so the app keeps offering one row per distribution release.

## Binaries never live here

Archives (`.tar.xz`, `.tar.zst`, …) are **never committed**. They are uploaded to the
GitHub Release named by `artifact.json → artifact.url`, and `.gitignore` excludes them.

Local staging output written by `scripts/stage_release.sh` uses a *dated* directory
name (`dist/<artifact-id>/`, e.g.
`dist/debian-13-trixie-arm64-20261211-debian13-repro-10/`) and is ignored by
`.gitignore`. It holds copies of the archive and its evidence for upload; it is never
part of the repository content.

## Regenerating the catalog

`catalog/catalog.json` is generated from these records:

```sh
python3 scripts/generate_catalog.py          # rewrite catalog/catalog.json
python3 scripts/generate_catalog.py --check  # fail if it is out of date
```

Editing `catalog/catalog.json` by hand is not supported: the generator and the
validation suite treat `dist/*/artifact.json` as the source of truth.
