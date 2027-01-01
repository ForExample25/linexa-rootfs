#!/usr/bin/env python3
"""Generate an LRS package inventory, SPDX SBOM, and license bundle.

Reads the rootfs's native package database:

  * Debian/Ubuntu: /var/lib/dpkg/status
  * Alpine:        /lib/apk/db/installed
  * Arch Linux:    /var/lib/pacman/local/*/desc
  * Fedora/RPM:    --rpm-query TSV captured from `rpm -qa --qf`

The script never needs the network and never modifies the rootfs.
"""
from __future__ import annotations

import argparse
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

SUPPLIERS = {
    "debian": ("Organization: Debian", "deb", "debian"),
    "ubuntu": ("Organization: Ubuntu", "deb", "ubuntu"),
    "alpine": ("Organization: Alpine Linux", "apk", "alpine"),
    "archlinux": ("Organization: Arch Linux ARM", "alpm", "arch"),
    "fedora": ("Organization: Fedora Project", "rpm", "fedora"),
}


def sanitize(name: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-")
    return clean or "package"


# --------------------------------------------------------------------------
# Debian / Ubuntu (dpkg)
# --------------------------------------------------------------------------
def parse_dpkg_status(path: Path) -> list[dict]:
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


def dpkg_record(raw: dict, root: Path) -> dict:
    pkg = raw.get("Package", "")
    copyright_rel = f"usr/share/doc/{pkg}/copyright"
    copyright_path = root / copyright_rel
    licenses: list[str] = []
    if copyright_path.is_file():
        try:
            text = copyright_path.read_text(encoding="utf-8", errors="replace")
            for match in re.finditer(r"^License:\s*(.+)$", text, re.MULTILINE):
                value = match.group(1).strip()
                if value and value not in licenses:
                    licenses.append(value)
        except OSError:
            pass
    else:
        copyright_path = None
    return {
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
        "license_files": [str(copyright_path.relative_to(root))] if copyright_path else [],
    }


def collect_dpkg(root: Path) -> list[dict]:
    status = root / "var/lib/dpkg/status"
    raw_packages = parse_dpkg_status(status)
    return sorted((dpkg_record(raw, root) for raw in raw_packages), key=lambda p: p["name"])


# --------------------------------------------------------------------------
# Alpine (apk database)
# --------------------------------------------------------------------------
def collect_apk(root: Path) -> list[dict]:
    db = root / "lib/apk/db/installed"
    if not db.is_file():
        die(f"apk database not found: {db}")
    packages: list[dict] = []
    current: dict[str, str] = {}

    def flush() -> None:
        if not current.get("P"):
            current.clear()
            return
        name = current["P"]
        size = int(current.get("I", "0") or 0)
        # Alpine's L: field is already an SPDX-style expression
        # (for example "MIT AND BSD-2-Clause AND GPL-2.0-or-later").
        # Keep the normalized expression verbatim for licenseDeclared and
        # split only on operators/commas for the per-package license list so
        # operator words are never mistaken for license identifiers.
        raw_license = current.get("L", "").strip()
        licenses = [
            part.strip()
            for part in re.split(r"\s+(?:AND|OR|WITH)\s+|,\s*", raw_license)
            if part.strip()
        ]
        license_expression = " ".join(raw_license.split()) if raw_license else "NOASSERTION"
        record = {
            "name": name,
            "version": current.get("V", ""),
            "architecture": current.get("A", "aarch64"),
            "status": "installed",
            "maintainer": current.get("m", ""),
            "section": "alpine",
            "priority": "base",
            "essential": "yes" if name in ("alpine-baselayout", "apk-tools", "musl", "busybox") else "no",
            "installed_size_kib": max(size // 1024, 0),
            "homepage": current.get("U", ""),
            "description": current.get("T", ""),
            "source": current.get("o", ""),
            "depends": current.get("D", ""),
            "pre_depends": "",
            "recommends": "",
            "suggests": "",
            "provides": current.get("p", ""),
            "replaces": "",
            "conflicts": "",
            "breaks": "",
            "licenses": licenses,
            "license_expression": license_expression,
            "copyright_file": None,
            "license_files": [],
            "origin": current.get("o", ""),
            "checksum": current.get("C", ""),
        }
        packages.append(record)
        current.clear()

    for raw in db.read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw.strip():
            continue
        if raw.startswith("P:") and current.get("P"):
            flush()
        if len(raw) >= 2 and raw[1] == ":":
            current[raw[0]] = raw[2:]
    flush()

    # Include any license files shipped under /usr/share/licenses.
    for record in packages:
        files = license_files_for(root, record["name"])
        record["license_files"] = files
        if files:
            record["copyright_file"] = files[0]
    return sorted(packages, key=lambda p: p["name"])


# --------------------------------------------------------------------------
# Arch Linux ARM (pacman local database)
# --------------------------------------------------------------------------
def pacman_section(text: str, key: str) -> list[str]:
    match = re.search(rf"%{key}%\n(.*?)(?:\n\n|\Z)", text, re.S)
    if not match:
        return []
    return [line.strip() for line in match.group(1).splitlines() if line.strip()]


def collect_pacman(root: Path) -> list[dict]:
    local = root / "var/lib/pacman/local"
    if not local.is_dir():
        die(f"pacman local database not found: {local}")
    packages: list[dict] = []
    for entry in sorted(local.iterdir()):
        desc = entry / "desc"
        if not entry.is_dir() or not desc.is_file():
            continue
        text = desc.read_text(encoding="utf-8", errors="replace")
        names = pacman_section(text, "NAME")
        if not names:
            continue
        name = names[0]
        size = int((pacman_section(text, "SIZE") or ["0"])[0] or 0)
        licenses = pacman_section(text, "LICENSE")
        files = license_files_for(root, name)
        packages.append(
            {
                "name": name,
                "version": (pacman_section(text, "VERSION") or [""])[0],
                "architecture": (pacman_section(text, "ARCH") or ["aarch64"])[0],
                "status": "installed",
                "maintainer": (pacman_section(text, "PACKAGER") or [""])[0],
                "section": "arch",
                "priority": "base",
                "essential": "yes" if name == "pacman" else "no",
                "installed_size_kib": max(size // 1024, 0),
                "homepage": (pacman_section(text, "URL") or [""])[0],
                "description": (pacman_section(text, "DESC") or [""])[0],
                "source": "",
                "depends": " ".join(pacman_section(text, "DEPENDS")),
                "pre_depends": "",
                "recommends": "",
                "suggests": "",
                "provides": " ".join(pacman_section(text, "PROVIDES")),
                "replaces": "",
                "conflicts": "",
                "breaks": "",
                "licenses": licenses,
                "license_expression": " AND ".join(licenses) if licenses else "NOASSERTION",
                "copyright_file": files[0] if files else None,
                "license_files": files,
            }
        )
    return sorted(packages, key=lambda p: p["name"])


# --------------------------------------------------------------------------
# Fedora/RPM (query TSV captured during the build)
# --------------------------------------------------------------------------
def collect_rpm(root: Path, query_file: Path) -> list[dict]:
    if not query_file.is_file():
        die(f"rpm query file not found: {query_file}")
    packages: list[dict] = []
    for raw in query_file.read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw.strip():
            continue
        fields = raw.split("\t")
        if len(fields) < 6:
            continue
        while len(fields) < 9:
            fields.append("")
        name, epoch, version, release, arch, size, license_text, url, summary = fields[:9]
        evr = f"{version}-{release}"
        if epoch and epoch != "0":
            evr = f"{epoch}:{evr}"
        licenses = [
            part.strip()
            for part in re.split(r"\s+and\s+|\s+AND\s+|,\s*", license_text)
            if part.strip()
        ]
        files = license_files_for(root, name)
        packages.append(
            {
                "name": name,
                "version": evr,
                "architecture": arch or "aarch64",
                "status": "installed",
                "maintainer": "",
                "section": "rpm",
                "priority": "base",
                "essential": "yes" if name in ("rpm", "dnf5", "glibc", "bash") else "no",
                "installed_size_kib": max(int(size or 0) // 1024, 0),
                "homepage": url,
                "description": summary,
                "source": "",
                "depends": "",
                "pre_depends": "",
                "recommends": "",
                "suggests": "",
                "provides": "",
                "replaces": "",
                "conflicts": "",
                "breaks": "",
                "licenses": licenses,
                "license_expression": " AND ".join(licenses) if licenses else "NOASSERTION",
                "copyright_file": files[0] if files else None,
                "license_files": files,
            }
        )
    return sorted(packages, key=lambda p: p["name"])


# --------------------------------------------------------------------------
# License files / bundle
# --------------------------------------------------------------------------
def license_files_for(root: Path, pkg: str) -> list[str]:
    found: list[str] = []
    for base in (root / "usr/share/licenses" / pkg, root / "usr/share/doc" / pkg):
        if base.is_dir() and not base.is_symlink():
            for dirpath, dirnames, filenames in sorted_walk(base):
                for name in sorted(filenames):
                    path = Path(dirpath) / name
                    # Follow symlinks that resolve to regular files (for
                    # example Debian's openssl copyright symlink).
                    if path.is_file():
                        found.append(path.relative_to(root).as_posix())
    # A few RPMs store a single file at /usr/share/licenses/<pkg> (not a dir).
    single = root / "usr/share/licenses" / pkg
    if single.is_file():
        found.append(single.relative_to(root).as_posix())
    return sorted(set(found))


def bundle_license_files(
    root: Path, out_dir: Path, packages: list[dict], epoch: int, kind: str
) -> dict:
    licenses_dir = out_dir / "licenses"
    if licenses_dir.exists():
        shutil.rmtree(licenses_dir)
    licenses_dir.mkdir(parents=True)
    index: dict[str, dict] = {}
    missing: list[str] = []
    for pkg in packages:
        name = pkg["name"]
        files = list(pkg.get("license_files") or [])
        copied: list[str] = []
        for rel in files:
            src = root / rel
            # Dereference symlinked license/copyright files; broken links and
            # directories are skipped and reported as missing below.
            if not src.is_file():
                continue
            safe_pkg = sanitize(name)
            sub = "copyright" if kind == "dpkg" else "licenses"
            rel_inside = src.relative_to(root / "usr/share" / sub / name) if (root / "usr/share" / sub / name) in src.parents else Path(src.name)
            dest_rel = Path(safe_pkg) / rel_inside
            dest = licenses_dir / dest_rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copyfile(src, dest)
                os.chmod(dest, 0o644)
                copied.append(dest_rel.as_posix())
            except OSError:
                pass
        if not copied:
            missing.append(name)
        index[name] = {
            "license_files": copied,
            "licenses": pkg.get("licenses", []),
        }

    common = []
    for rel in ("usr/share/common-licenses", "usr/share/licenses/common"):
        common_src = root / rel
        if common_src.is_dir() and not common_src.is_symlink():
            common_dir = licenses_dir / "common"
            common_dir.mkdir(exist_ok=True)
            for child in sorted(common_src.iterdir()):
                if child.is_file() and not child.is_symlink():
                    shutil.copyfile(child, common_dir / child.name)
                    if child.name not in common:
                        common.append(child.name)

    dump_json(
        licenses_dir / "INDEX.json",
        {
            "packages": index,
            "missing_copyright": missing,
            "missing_license_files": missing if kind != "dpkg" else [],
            "common_licenses": common,
            "package_manager": kind,
        },
    )

    archive = out_dir / "licenses.tar.xz"
    if archive.exists():
        archive.unlink()
    with tempfile.NamedTemporaryFile(
        prefix="lrs-licenses-", suffix=".tar", dir=str(out_dir), delete=False
    ) as handle:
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


# --------------------------------------------------------------------------
# SBOM
# --------------------------------------------------------------------------
def build_sbom(
    artifact_id: str,
    artifact_sha256: str,
    built_at: str,
    packages: list[dict],
    distro: str,
    kind: str,
) -> dict:
    supplier, purl_type, namespace = SUPPLIERS.get(
        distro, ("Organization: Unknown", "generic", distro)
    )
    spdx_packages = []
    relationships = []
    for index, pkg in enumerate(packages):
        spdx_id = f"SPDXRef-Package-{index}-{sanitize(pkg['name'])}"
        purl = (
            f"pkg:{purl_type}/{namespace}/"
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
                "supplier": supplier,
                "downloadLocation": pkg.get("homepage") or "NOASSERTION",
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
            "comment": f"Package inventory generated from the installed {kind} database.",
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate LRS package inventory and SBOM")
    parser.add_argument("rootfs", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--artifact-id", required=True)
    parser.add_argument("--artifact-sha256", required=True)
    parser.add_argument("--built-at", required=True)
    parser.add_argument("--epoch", type=int, default=DEFAULT_EPOCH)
    parser.add_argument("--distro", default="")
    parser.add_argument("--rpm-query", type=Path, default=None)
    parser.add_argument("--allow-missing-copyright", action="store_true")
    args = parser.parse_args()

    root = args.rootfs.resolve()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    if (root / "var/lib/dpkg/status").is_file():
        kind = "dpkg"
        packages = collect_dpkg(root)
    elif (root / "lib/apk/db/installed").is_file():
        kind = "apk"
        packages = collect_apk(root)
    elif (root / "var/lib/pacman/local").is_dir():
        kind = "pacman"
        packages = collect_pacman(root)
    elif args.rpm_query is not None:
        kind = "rpm"
        packages = collect_rpm(root, args.rpm_query)
    else:
        die("could not detect a supported package database in the rootfs")

    distro = args.distro.strip().lower()
    if not distro:
        if kind == "dpkg":
            os_release = root / "usr/lib/os-release"
            if not os_release.is_file():
                os_release = root / "etc/os-release"
            text = os_release.read_text(encoding="utf-8", errors="replace") if os_release.is_file() else ""
            distro = "ubuntu" if re.search(r"(?m)^ID=ubuntu$", text) else "debian"
        elif kind == "apk":
            distro = "alpine"
        elif kind == "pacman":
            distro = "archlinux"
        elif kind == "rpm":
            distro = "fedora"

    inventory = {
        "artifact_id": args.artifact_id,
        "artifact_sha256": args.artifact_sha256,
        "generated_at": args.built_at,
        "distro": distro,
        "package_manager": kind,
        "package_count": len(packages),
        "packages": packages,
    }
    dump_json(out / "packages.json", inventory)

    sbom = build_sbom(
        args.artifact_id, args.artifact_sha256, args.built_at, packages, distro, kind
    )
    dump_json(out / "sbom.spdx.json", sbom)

    bundle = bundle_license_files(root, out, packages, args.epoch, kind)
    if kind == "dpkg" and bundle["missing_copyright"] and not args.allow_missing_copyright:
        die(
            "packages without a copyright/license file: "
            + ", ".join(bundle["missing_copyright"])
        )

    summary = {
        "package_count": len(packages),
        "packages_sha256": sha256_file(out / "packages.json"),
        "sbom_sha256": sha256_file(out / "sbom.spdx.json"),
        "license_bundle": bundle,
    }
    dump_json(out / "inventory-summary.json", summary)
    log(
        f"inventory: {len(packages)} packages ({kind}); "
        f"SBOM {human_size((out / 'sbom.spdx.json').stat().st_size)}; "
        f"licenses {human_size(bundle['size_bytes'])}"
        + (
            f"; packages without separate license files: {len(bundle['missing_copyright'])}"
            if bundle["missing_copyright"]
            else ""
        )
    )


if __name__ == "__main__":
    main()
