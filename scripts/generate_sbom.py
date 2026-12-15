#!/usr/bin/env python3
"""Generate a package inventory, SPDX SBOM, and license bundle from dpkg status."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from lrs import (  # noqa: E402
    DEFAULT_EPOCH,
    die,
    dump_json,
    human_size,
    log,
    sha256_file,
    sorted_walk,
)


def parse_status(path: Path) -> list[dict]:
    packages: list[dict] = []
    current: dict[str, str] = {}
    last_key: str | None = None
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw.strip():
            if current:
                packages.append(current)
                current = {}
                last_key = None
            continue
        if raw[0] in " \t" and last_key:
            current[last_key] += "\n" + raw.strip()
            continue
        if ":" not in raw:
            continue
        key, value = raw.split(":", 1)
        last_key = key.strip()
        current[last_key] = value.strip()
    if current:
        packages.append(current)
    return [p for p in packages if p.get("Status") == "install ok installed"]


def license_from_copyright(root: Path, pkg: str) -> tuple[list[str], Path | None]:
    doc = root / "usr/share/doc" / pkg / "copyright"
    if not doc.exists():
        return [], None
    try:
        text = doc.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [], doc
    licenses = []
    for match in re.finditer(r"^License:\s*(.+)$", text, re.MULTILINE):
        value = match.group(1).strip()
        if value and value not in licenses:
            licenses.append(value)
    return licenses, doc


def package_record(raw: dict, root: Path) -> tuple[dict, Path | None]:
    pkg = raw.get("Package", "")
    licenses, copyright_path = license_from_copyright(root, pkg)
    record = {
        "name": pkg,
        "version": raw.get("Version", ""),
        "architecture": raw.get("Architecture", "arm64"),
        "status": raw.get("Status", ""),
        "maintainer": raw.get("Maintainer", ""),
        "section": raw.get("Section", ""),
        "priority": raw.get("Priority", ""),
        "essential": raw.get("Essential", "no"),
        "installed_size_kib": int(raw.get("Installed-Size", "0") or 0),
        "homepage": raw.get("Homepage", ""),
        "description": raw.get("Description", "").splitlines()[0] if raw.get("Description") else "",
        "source": raw.get("Source", ""),
        "depends": raw.get("Depends", ""),
        "pre_depends": raw.get("Pre-Depends", ""),
        "recommends": raw.get("Recommends", ""),
        "suggests": raw.get("Suggests", ""),
        "provides": raw.get("Provides", ""),
        "replaces": raw.get("Replaces", ""),
        "conflicts": raw.get("Conflicts", ""),
        "breaks": raw.get("Breaks", ""),
        "licenses": licenses,
        "license_expression": " AND ".join(licenses) if licenses else "NOASSERTION",
        "copyright_file": str(copyright_path.relative_to(root)) if copyright_path else None,
    }
    return record, copyright_path


def sanitize(name: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-")
    return clean or "package"


def build_sbom(
    artifact_id: str,
    artifact_sha256: str,
    built_at: str,
    packages: list[dict],
) -> dict:
    spdx_packages = []
    relationships = []
    for index, pkg in enumerate(packages):
        spdx_id = f"SPDXRef-Package-{index}-{sanitize(pkg['name'])}"
        purl = (
            "pkg:deb/debian/"
            + urllib.parse.quote(pkg["name"], safe="")
            + "@"
            + urllib.parse.quote(pkg["version"], safe="")
            + "?arch="
            + urllib.parse.quote(pkg["architecture"], safe="")
        )
        spdx_packages.append(
            {
                "SPDXID": spdx_id,
                "name": pkg["name"],
                "versionInfo": pkg["version"],
                "supplier": "Organization: Debian",
                "downloadLocation": "NOASSERTION",
                "filesAnalyzed": False,
                "licenseConcluded": "NOASSERTION",
                "licenseDeclared": pkg["license_expression"],
                "copyrightText": "NOASSERTION",
                "externalRefs": [
                    {
                        "referenceCategory": "PACKAGE-MANAGER",
                        "referenceType": "purl",
                        "referenceLocator": purl,
                    }
                ],
            }
        )
        relationships.append(
            {
                "spdxElementId": "SPDXRef-DOCUMENT",
                "relationshipType": "DESCRIBES",
                "relatedSpdxElement": spdx_id,
            }
        )
    return {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": f"{artifact_id}",
        "documentNamespace": f"https://linexa.dev/spdx/{artifact_id}",
        "creationInfo": {
            "created": built_at,
            "creators": ["Tool: linexa-rootfs-sbomgen"],
            "comment": "Package inventory generated from the installed dpkg status database.",
        },
        "packages": spdx_packages,
        "relationships": relationships,
        "annotations": [
            {
                "annotationDate": built_at,
                "annotationType": "OTHER",
                "annotator": "Tool: linexa-rootfs-sbomgen",
                "comment": f"Artifact SHA-256: {artifact_sha256}",
            }
        ],
    }


def copy_license_bundle(root: Path, out_dir: Path, packages: list[dict], epoch: int) -> dict:
    licenses_dir = out_dir / "licenses"
    if licenses_dir.exists():
        shutil.rmtree(licenses_dir)
    licenses_dir.mkdir(parents=True)
    index: dict[str, dict] = {}
    missing: list[str] = []
    for pkg in packages:
        rel = pkg.get("copyright_file")
        if not rel:
            missing.append(pkg["name"])
            index[pkg["name"]] = {"license_files": [], "licenses": pkg["licenses"]}
            continue
        src = root / rel
        dest = licenses_dir / f"{sanitize(pkg['name'])}.copyright"
        try:
            shutil.copyfile(src, dest)
            os.chmod(dest, 0o644)
            index[pkg["name"]] = {
                "license_files": [dest.name],
                "licenses": pkg["licenses"],
            }
        except OSError as exc:
            missing.append(pkg["name"])
            index[pkg["name"]] = {"license_files": [], "licenses": pkg["licenses"], "error": str(exc)}

    common_src = root / "usr/share/common-licenses"
    common = []
    if common_src.is_dir():
        common_dir = licenses_dir / "common"
        common_dir.mkdir()
        for child in sorted(common_src.iterdir()):
            if child.is_file():
                shutil.copyfile(child, common_dir / child.name)
                common.append(child.name)

    dump_json(licenses_dir / "INDEX.json", {
        "packages": index,
        "missing_copyright": missing,
        "common_licenses": common,
    })

    archive = out_dir / "licenses.tar.xz"
    if archive.exists():
        archive.unlink()
    with tempfile.NamedTemporaryFile(prefix="lrs-licenses-", suffix=".tar", dir=str(out_dir), delete=False) as handle:
        tar_path = Path(handle.name)
    try:
        with tarfile.open(tar_path, "w", format=tarfile.GNU_FORMAT) as tf:
            for dirpath, dirnames, filenames in sorted_walk(licenses_dir):
                dirnames.sort()
                filenames.sort()
                for name in dirnames + filenames:
                    p = Path(dirpath) / name
                    st = p.lstat()
                    rel = p.relative_to(licenses_dir).as_posix()
                    ti = tarfile.TarInfo("./" + rel)
                    ti.uid = 0
                    ti.gid = 0
                    ti.uname = "root"
                    ti.gname = "root"
                    ti.mtime = epoch
                    if stat.S_ISDIR(st.st_mode):
                        ti.type = tarfile.DIRTYPE
                        ti.mode = 0o755
                        ti.size = 0
                        tf.addfile(ti)
                    elif stat.S_ISLNK(st.st_mode):
                        ti.type = tarfile.SYMTYPE
                        ti.mode = 0o777
                        ti.linkname = os.readlink(p)
                        tf.addfile(ti)
                    elif stat.S_ISREG(st.st_mode):
                        ti.type = tarfile.REGTYPE
                        ti.mode = st.st_mode & 0o777
                        ti.size = st.st_size
                        with p.open("rb") as handle:
                            tf.addfile(ti, handle)
        with archive.open("wb") as out:
            result = subprocess.run(
                ["xz", "-6", "-T1", "--check=crc64", "-c", str(tar_path)],
                stdout=out,
                stderr=subprocess.PIPE,
            )
        if result.returncode != 0:
            die("license bundle compression failed")
    finally:
        try:
            tar_path.unlink()
        except FileNotFoundError:
            pass
    return {
        "archive": archive.name,
        "sha256": sha256_file(archive),
        "size_bytes": archive.stat().st_size,
        "missing_copyright": missing,
        "common_licenses": common,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate LRS package inventory and SBOM")
    parser.add_argument("rootfs", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--artifact-id", required=True)
    parser.add_argument("--artifact-sha256", required=True)
    parser.add_argument("--built-at", required=True)
    parser.add_argument("--epoch", type=int, default=DEFAULT_EPOCH)
    parser.add_argument("--allow-missing-copyright", action="store_true")
    args = parser.parse_args()

    root = args.rootfs.resolve()
    status = root / "var/lib/dpkg/status"
    if not status.is_file():
        die(f"dpkg status not found: {status}")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    raw_packages = parse_status(status)
    records = []
    for raw in raw_packages:
        record, _ = package_record(raw, root)
        records.append(record)
    records.sort(key=lambda p: p["name"])

    inventory = {
        "artifact_id": args.artifact_id,
        "artifact_sha256": args.artifact_sha256,
        "generated_at": args.built_at,
        "package_count": len(records),
        "packages": records,
    }
    dump_json(out / "packages.json", inventory)

    sbom = build_sbom(args.artifact_id, args.artifact_sha256, args.built_at, records)
    dump_json(out / "sbom.spdx.json", sbom)

    bundle = copy_license_bundle(root, out, records, args.epoch)
    if bundle["missing_copyright"] and not args.allow_missing_copyright:
        die(
            "packages without a copyright/license file: "
            + ", ".join(bundle["missing_copyright"])
        )

    summary = {
        "package_count": len(records),
        "packages_sha256": sha256_file(out / "packages.json"),
        "sbom_sha256": sha256_file(out / "sbom.spdx.json"),
        "license_bundle": bundle,
    }
    dump_json(out / "inventory-summary.json", summary)
    log(
        f"inventory: {len(records)} packages; "
        f"SBOM {human_size((out / 'sbom.spdx.json').stat().st_size)}; "
        f"licenses {human_size(bundle['size_bytes'])}"
        + (f"; MISSING COPYRIGHT: {', '.join(bundle['missing_copyright'])}" if bundle["missing_copyright"] else "")
    )


if __name__ == "__main__":
    main()
