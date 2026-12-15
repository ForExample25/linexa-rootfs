# LRS Governance

## 1. Roles

| Role | Responsibility |
|---|---|
| Maintainer | Owns the repository, approves releases, resolves disputes, and guards the compatibility contract. |
| Recipe author | Maintains one or more recipes and their evidence. |
| Reviewer | Reviews schemas, recipes, normalization, and security impact. |
| Tester | Runs host PRoot and device acceptance and records evidence. |
| Consumer maintainer | Integrates the catalog into Linexa or another consumer. |

A single person may hold more than one role, but a release that changes the security
contract SHOULD have a second reviewer.

## 2. Decision rules

- The Linexa app’s behavior is authoritative for compatibility.
- The specification is amended when the app and spec disagree; the app is not weakened
  to match the spec.
- A checksum, path, architecture, or account-file rule cannot be waived by a recipe.
- A distribution recipe may be rejected even if it builds, if its licensing,
  provenance, or upstream stability is unacceptable.
- A release requires explicit maintainer approval of owner, visibility, tag, assets, and
  notes.

## 3. Compatibility claims

- `experimental`: the author may claim it freely, but it must be labeled.
- `build-validated`: requires the automated evidence in `docs/TESTING.md`.
- `linexa-compatible`: requires host PRoot evidence.
- `device-verified`: requires real-device evidence and a named app build.

Claims are audited against evidence. A false or unsupported claim is a release blocker.

## 4. Adding a distribution

1. Open a proposal describing the upstream, release model, license, package manager,
   expected size, and PRoot risks.
2. Add a recipe, package list, metadata, and normalization rules.
3. Build and pass `build-validated`.
4. Pass host PRoot tests.
5. Obtain device acceptance if claiming `device-verified`.
6. Add the catalog entry with provenance, SBOM, license bundle, and evidence.
7. Get maintainer approval before any publication.

## 5. Updating a distribution

- A point release is a new artifact and a new catalog entry.
- The old entry is deprecated, not deleted.
- A security update may be expedited, but evidence and deprecation rules still apply.
- A rolling distribution needs a pinned build and our own SHA-256; a floating `latest`
  URL is not a stable artifact.

## 6. Removing a distribution

- Mark the catalog entry deprecated with a reason and replacement.
- Keep the release and evidence for audit.
- Do not delete assets that existing workspaces may use.
- If removal is security-driven, follow `SECURITY.md`.

## 7. Third-party conformance

Third parties may submit recipes and evidence. The maintainer reviews:

- source legitimacy and redistribution rights,
- no vendor-image repackaging,
- no checksum waiver,
- no proprietary blobs,
- reproducibility,
- test evidence, and
- catalog schema compliance.

Conformance is a technical statement, not an endorsement or trademark license.

## 8. Changes to this repository

- Schema changes follow the versioning rules in the LRS spec.
- Security rules require a documented rationale and tests.
- Documentation changes that alter a contract require a spec or governance update.
- Release process changes require maintainer approval.

## 9. Conflict of interest

A contributor who works for a distribution vendor must disclose it when proposing that
distribution’s recipe. The disclosure does not disqualify the contribution, but it is
recorded in the proposal.

## 10. Appeals

A rejected recipe or compatibility claim may be appealed with new evidence. The
maintainer’s decision is final for this repository.
