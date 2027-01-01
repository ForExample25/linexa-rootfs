#!/usr/bin/env python3
"""Build one ARM64 Linexa RootFS artifact from a pinned recipe.

The builder is distribution-aware but shares one pipeline for every artifact:
bootstrap via the distribution's native tooling, base configuration, package
manager health checks, normalization, deterministic archiving, package
inventory/SBOM/licenses, archive verification, host PRoot smoke tests, build
report, manifest, and local release staging. It never publishes anything.

Supported builder types:
  debootstrap   Debian (official debootstrap two-stage build)
  ubuntu-base   Ubuntu (official Ubuntu Base rootfs + APT)
  alpine        Alpine Linux (official minirootfs + apk)
  archlinux     Arch Linux ARM (official ALARM rootfs + pacman, minimized)
  fedora        Fedora (official Minimal Container OCI layer + DNF5)
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from buildctx import BuildContext  # noqa: E402
from lrs import (  # noqa: E402
    DEFAULT_EPOCH,
    ROOT,
    die,
    dump_json,
    load_json,
    load_yaml,
    log,
    parse_packages,
    sha256_file,
    tool_version,
)

SCRIPTS = Path(__file__).resolve().parent


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def clean_build_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip()).strip("-") or "1"


# --------------------------------------------------------------------------
# Debian (debootstrap)
# --------------------------------------------------------------------------
def bootstrap_debootstrap(ctx: BuildContext) -> None:
    b = ctx.recipe["builder"]
    if b.get("type") != "debootstrap":
        die("bootstrap_debootstrap requires builder.type=debootstrap")
    suite = str(b["suite"])
    mirror = str(b["mirror"]).rstrip("/")
    components = list(b.get("components") or ["main"])
    variant = str(b.get("variant") or "minbase")
    keyring_package = str(b.get("keyring_package") or "debian-archive-keyring")
    keyring_version = str(b.get("keyring_version") or "")
    keyring_mirror = str(b.get("keyring_mirror") or mirror).rstrip("/")
    debootstrap_version = str(b.get("version") or "1.0.145")
    guard = os.environ.get("LRS_DEBOOTSTRAP_GUARD")
    if guard:
        log(f"debootstrap guard: {guard}")

    for tool in ("debootstrap", "proot", "tar", "xz", "curl", "sha256sum", "ar"):
        if not shutil.which(tool):
            die(f"missing required build tool: {tool}")

    ctx.extra_tools["debootstrap"] = tool_version("debootstrap")

    # --- pinned keyring package -------------------------------------------
    if not keyring_version:
        listing = ctx.guest_stdout  # noqa: F841 - keep linter quiet
        result = ctx.run(
            ["curl", "-fsSL", f"{keyring_mirror}/pool/main/{keyring_package[0]}/{keyring_package}/"],
            check=False,
            capture=True,
        )
        if result.returncode == 0:
            candidates = re.findall(
                rf"{re.escape(keyring_package)}_[^\"]*_all\.deb", result.stdout.decode("utf-8", "replace")
            )
            if candidates:
                keyring_version = candidates[-1].split("_")[-2]
    if not keyring_version:
        die("could not determine keyring package version")
    keyring_deb_name = f"{keyring_package}_{keyring_version}_all.deb"
    keyring_url = f"{keyring_mirror}/pool/main/{keyring_package[0]}/{keyring_package}/{keyring_deb_name}"
    keyring_deb = ctx.download(keyring_url, keyring_deb_name)
    keyring_dir = ctx.upstream / "keyring"
    keyring_dir.mkdir(parents=True, exist_ok=True)
    ctx.run(["ar", "x", str(keyring_deb)], cwd=keyring_dir)
    data_tars = sorted(keyring_dir.glob("data.tar.*"))
    if not data_tars:
        die(f"no data.tar.* in {keyring_deb}")
    ctx.extract_tar(data_tars[0], keyring_dir)
    keyring_candidates = sorted((keyring_dir / "usr/share/keyrings").glob("*.gpg"))
    preferred = [
        p for p in keyring_candidates if "archive-keyring.gpg" in p.name and "removed" not in p.name
    ]
    if not preferred:
        preferred = [p for p in keyring_candidates if "removed" not in p.name]
    if not preferred:
        die("could not locate archive keyring in keyring package")
    keyring = preferred[0]

    # --- pinned upstream debootstrap --------------------------------------
    debootstrap_tarball_name = f"debootstrap_{debootstrap_version}.tar.gz"
    debootstrap_url = (
        str(b["debootstrap_url"])
        if b.get("debootstrap_url")
        else f"https://deb.debian.org/debian/pool/main/d/debootstrap/{debootstrap_tarball_name}"
    )
    debootstrap_tgz = ctx.download(debootstrap_url, debootstrap_tarball_name)
    upstream_dir = ctx.upstream / "debootstrap-src"
    if upstream_dir.exists():
        shutil.rmtree(upstream_dir)
    upstream_dir.mkdir()
    ctx.extract_tar(debootstrap_tgz, upstream_dir, compression="r:gz")
    upstream_script = upstream_dir / "debootstrap" / "debootstrap"
    if not upstream_script.is_file():
        # Some tarballs extract directly into the destination.
        candidates = list(upstream_dir.rglob("debootstrap"))
        if not candidates:
            die("upstream debootstrap script missing")
        upstream_script = candidates[0]
        upstream_dir = upstream_script.parent

    # --- stage one ---------------------------------------------------------
    log("== stage 1: debootstrap --foreign ==")
    ctx.run(
        [
            "debootstrap",
            "--arch=arm64",
            "--foreign",
            f"--variant={variant}",
            "--merged-usr",
            f"--keyring={keyring}",
            f"--include={','.join(ctx.packages)}",
            suite,
            str(ctx.rootfs),
            mirror,
        ]
    )

    # --- stage two under PRoot --------------------------------------------
    log("== stage 2: debootstrap second stage under PRoot ==")
    # Stage one wrote the target's debootstrap metadata (suite, arch, variant,
    # required, base, suite-script, mirror) into rootfs/debootstrap. Keep those
    # files; only overlay the pinned upstream debootstrap script, functions and
    # suite scripts so second stage matches the recorded recipe version.
    deb_dir = ctx.rootfs / "debootstrap"
    if not deb_dir.is_dir():
        die(f"stage 1 did not populate /debootstrap in rootfs: {deb_dir}")
    shutil.copy2(upstream_script, deb_dir / "debootstrap")
    upstream_root = upstream_script.parent
    functions = upstream_root / "functions"
    if not functions.is_file():
        die(f"upstream debootstrap functions missing: {functions}")
    shutil.copy2(functions, deb_dir / "functions")
    scripts_src = upstream_root / "scripts"
    if not scripts_src.is_dir():
        die(f"upstream debootstrap scripts missing: {scripts_src}")
    scripts_dst = deb_dir / "scripts"
    if scripts_dst.exists():
        shutil.rmtree(scripts_dst)
    shutil.copytree(scripts_src, scripts_dst)
    os.chmod(deb_dir / "debootstrap", 0o755)
    (ctx.rootfs / "var/lib/dpkg/status").write_text("", encoding="utf-8")
    for old in (ctx.rootfs / "var/lib/dpkg/updates").glob("*"):
        if old.is_file():
            old.unlink()
    (ctx.rootfs / "var/lib/dpkg/status-new").unlink(missing_ok=True)

    # Document/translation exclusions for packages installed by second stage.
    exclude_dir = ctx.rootfs / "etc/dpkg/dpkg.cfg.d"
    exclude_dir.mkdir(parents=True, exist_ok=True)
    (exclude_dir / "99-lrs-excludes").write_text(
        "path-exclude=/usr/share/doc/*\n"
        "path-include=/usr/share/doc/*/copyright\n"
        "path-exclude=/usr/share/man/*\n"
        "path-exclude=/usr/share/locale/*\n"
        "path-exclude=/usr/share/info/*\n",
        encoding="utf-8",
    )
    ctx.guest(
        "/bin/sh /debootstrap/debootstrap --second-stage",
        env_extra={"DEBIAN_FRONTEND": "noninteractive"},
        log_path=ctx.evidence / "debootstrap-second-stage.log",
        timeout=7200,
    )

    ctx.configure_base()
    # Neutral portable sources, release-pinned.
    security_mirror = str(
        b.get("security_mirror") or "https://security.debian.org/debian-security"
    ).rstrip("/")
    sources = [f"deb {mirror} {suite} {' '.join(components)}"]
    if not suite.endswith("-security"):
        sources.append(
            f"deb {security_mirror} {suite}-security {' '.join(components)}"
        )
    ctx.write("etc/apt/sources.list", "\n".join(sources) + "\n")
    # Make sure the machine has a default locale without the locales package.
    ctx.write("etc/default/locale", "LANG=C.UTF-8\n")

    ctx.guest(
        "apt-get -o APT::Sandbox::User=root update -qq && "
        "apt-get -o APT::Sandbox::User=root check",
        log_path=ctx.evidence / "apt-check.log",
        timeout=1800,
    )
    ctx.package_manager = "apt"
    ctx.health_check = ctx.health_check or "test -x /bin/bash && test -x /usr/bin/apt-get"


# --------------------------------------------------------------------------
# Ubuntu (official Ubuntu Base rootfs + APT)
# --------------------------------------------------------------------------
def write_ubuntu_sources(ctx: BuildContext, scheme: str) -> None:
    b = ctx.recipe["builder"]
    mirror = str(b["mirror"]).rstrip("/")
    if mirror.startswith("http://"):
        mirror = scheme + "://" + mirror[len("http://"):]
    elif mirror.startswith("https://"):
        mirror = scheme + "://" + mirror[len("https://"):]
    suites = list(b.get("suites") or [])
    codename = ctx.codename
    if not suites:
        suites = [codename, f"{codename}-updates", f"{codename}-backports"]
    security_suites = list(b.get("security_suites") or [f"{codename}-security"])
    components = " ".join(b.get("components") or ["main", "universe"])
    keyring = "/usr/share/keyrings/ubuntu-archive-keyring.gpg"
    content = (
        "Types: deb\n"
        f"URIs: {mirror}\n"
        f"Suites: {' '.join(suites)}\n"
        f"Components: {components}\n"
        f"Signed-By: {keyring}\n\n"
        "Types: deb\n"
        f"URIs: {mirror}\n"
        f"Suites: {' '.join(security_suites)}\n"
        f"Components: {components}\n"
        f"Signed-By: {keyring}\n"
    )
    ctx.write("etc/apt/sources.list.d/ubuntu.sources", content)
    ctx.write("etc/apt/sources.list", "# Managed by linexa-rootfs; see ubuntu.sources\n")


def bootstrap_ubuntu_base(ctx: BuildContext) -> None:
    b = ctx.recipe["builder"]
    url = str(b["url"])
    sha = str(b.get("sha256") or "")
    archive = ctx.download(url, sha256=sha or None)
    ctx.extract_tar(archive)
    ctx.configure_base()

    exclude_dir = ctx.rootfs / "etc/dpkg/dpkg.cfg.d"
    exclude_dir.mkdir(parents=True, exist_ok=True)
    (exclude_dir / "99-lrs-excludes").write_text(
        "path-exclude=/usr/share/doc/*\n"
        "path-include=/usr/share/doc/*/copyright\n"
        "path-exclude=/usr/share/man/*\n"
        "path-exclude=/usr/share/locale/*\n"
        "path-exclude=/usr/share/info/*\n",
        encoding="utf-8",
    )

    apt = ["apt-get", "-o", "APT::Sandbox::User=root"]
    # Initial bootstrap uses HTTP because the base image does not ship
    # ca-certificates yet; after installing it we switch to HTTPS and verify.
    write_ubuntu_sources(ctx, "http")
    ctx.guest(
        " && ".join(
            [
                "apt-get -o APT::Sandbox::User=root update -qq",
                "DEBIAN_FRONTEND=noninteractive apt-get -o APT::Sandbox::User=root install -y --no-install-recommends "
                + " ".join(ctx.packages),
                "DEBIAN_FRONTEND=noninteractive apt-get -o APT::Sandbox::User=root -y --no-install-recommends upgrade",
            ]
        ),
        log_path=ctx.evidence / "apt-install.log",
        timeout=3600,
    )
    write_ubuntu_sources(ctx, "https")
    ctx.guest(
        "apt-get -o APT::Sandbox::User=root update -qq && "
        "apt-get -o APT::Sandbox::User=root check",
        log_path=ctx.evidence / "apt-check.log",
        timeout=1800,
    )
    ctx.guest(
        "apt-get -o APT::Sandbox::User=root clean && "
        "rm -rf /var/lib/apt/lists/* /var/cache/apt/* /var/log/apt/*",
        check=False,
    )
    ctx.package_manager = "apt"
    ctx.write("etc/default/locale", "LANG=C.UTF-8\n")
    ctx.health_check = ctx.health_check or "test -x /bin/bash && test -x /usr/bin/apt-get"


# --------------------------------------------------------------------------
# Alpine Linux (official minirootfs + apk)
# --------------------------------------------------------------------------
def bootstrap_alpine(ctx: BuildContext) -> None:
    b = ctx.recipe["builder"]
    url = str(b["url"])
    sha = str(b.get("sha256") or "")
    archive = ctx.download(url, sha256=sha or None)
    ctx.extract_tar(archive)
    ctx.configure_base()
    repositories = b.get("repositories") or []
    if not repositories:
        die("alpine recipe requires builder.repositories")
    ctx.write("etc/apk/repositories", "\n".join(str(r) for r in repositories) + "\n")
    commands = ["apk update"]
    if ctx.packages:
        commands.append(
            "apk add --no-cache --no-progress " + " ".join(ctx.packages)
        )
    commands.append("apk info >/dev/null")
    ctx.guest(
        " && ".join(commands),
        log_path=ctx.evidence / "apk-install.log",
        timeout=1800,
    )
    ctx.guest("rm -rf /var/cache/apk/*", check=False)
    ctx.package_manager = "apk"
    ctx.health_check = ctx.health_check or "test -x /bin/sh && test -x /sbin/apk"


# --------------------------------------------------------------------------
# Arch Linux ARM (official rootfs + pacman, minimized)
# --------------------------------------------------------------------------
def parse_pacman_db(rootfs: Path) -> tuple[dict[str, list[str]], dict[str, set[str]], dict[str, str]]:
    local = rootfs / "var/lib/pacman/local"
    deps: dict[str, list[str]] = {}
    provides: dict[str, set[str]] = {}
    versions: dict[str, str] = {}
    if not local.is_dir():
        die("pacman local database not found")
    for entry in sorted(local.iterdir()):
        desc = entry / "desc"
        if not entry.is_dir() or not desc.is_file():
            continue

        def section(key: str) -> list[str]:
            text = desc.read_text(encoding="utf-8", errors="replace")
            match = re.search(rf"%{key}%\n(.*?)(?:\n\n|\Z)", text, re.S)
            if not match:
                return []
            return [line.strip() for line in match.group(1).splitlines() if line.strip()]

        names = section("NAME")
        if not names:
            continue
        name = names[0]
        versions[name] = (section("VERSION") or [""])[0]
        deps[name] = [re.split(r"[<>=]", value)[0] for value in section("DEPENDS")]
        provides.setdefault(name, set()).add(name)
        for value in section("PROVIDES"):
            provides.setdefault(re.split(r"[<>=]", value)[0], set()).add(name)
    return deps, provides, versions


def pacman_closure(
    rootfs: Path, keep: list[str]
) -> tuple[set[str], list[str]]:
    deps, provides, _ = parse_pacman_db(rootfs)
    missing = [name for name in keep if name not in deps]
    needed: set[str] = set()
    stack = [name for name in keep if name in deps]
    while stack:
        name = stack.pop()
        if name in needed:
            continue
        needed.add(name)
        for dep in deps.get(name, []):
            if dep in needed:
                continue
            if dep in deps:
                stack.append(dep)
            elif provides.get(dep):
                stack.append(sorted(provides[dep])[0])
            else:
                die(f"unresolved pacman dependency: {name} -> {dep}")
    return needed, missing


def patch_pacman_conf(ctx: BuildContext) -> None:
    conf = ctx.rootfs / "etc/pacman.conf"
    if not conf.is_file():
        die("Arch rootfs has no /etc/pacman.conf")
    text = conf.read_text(encoding="utf-8", errors="replace")
    # Linexa/PRoot compatibility: pacman 7's alpm user + Landlock sandbox are
    # not available inside PRoot. The distribution's own configuration surface
    # is the documented opt-out.
    text = re.sub(
        r"(?m)^DownloadUser\s*=.*$", "DownloadUser = root", text
    )
    if not re.search(r"(?m)^DownloadUser\s*=", text):
        text = text.replace("[options]\n", "[options]\nDownloadUser = root\n", 1)
    for option in ("DisableSandboxFilesystem", "DisableSandboxSyscalls"):
        if not re.search(rf"(?m)^{option}\b", text):
            text = text.replace(
                "[options]\n", f"[options]\n{option}\n", 1
            )
    conf.write_text(text, encoding="utf-8")


def bootstrap_archlinux(ctx: BuildContext) -> None:
    b = ctx.recipe["builder"]
    url = str(b["url"])
    archive = ctx.download(
        url,
        sha256=str(b.get("sha256") or "") or None,
        md5_url=b.get("md5_url"),
        md5=b.get("md5"),
    )
    ctx.extract_tar(archive, compression="r:gz")
    ctx.configure_base()
    mirrors = b.get("mirrors") or [
        "https://fl.us.mirror.archlinuxarm.org/$arch/$repo"
    ]
    ctx.write(
        "etc/pacman.d/mirrorlist",
        "".join(f"Server = {str(m).rstrip('/')}\n" for m in mirrors),
    )
    patch_pacman_conf(ctx)

    log("== Arch: initialize pacman keyring ==")
    ctx.guest(
        "pacman-key --init && pacman-key --populate archlinuxarm",
        log_path=ctx.evidence / "pacman-keyring.log",
        timeout=1800,
    )

    keep = list(b.get("keep_packages") or [])
    if not keep:
        die("archlinux recipe requires builder.keep_packages")
    needed, missing = pacman_closure(ctx.rootfs, keep)
    if missing:
        die(f"keep_packages not installed in the base rootfs: {', '.join(missing)}")
    deps, _, _ = parse_pacman_db(ctx.rootfs)
    remove = sorted(set(deps) - needed)
    if remove:
        log(f"== Arch: removing {len(remove)} non-essential packages ==")
        ctx.guest(
            "pacman -Rn --noconfirm " + " ".join(remove),
            log_path=ctx.evidence / "pacman-minimize.log",
            timeout=1800,
        )

    log("== Arch: upgrade remaining packages ==")
    ctx.guest(
        "pacman --noconfirm -Syu",
        log_path=ctx.evidence / "pacman-upgrade.log",
        timeout=3600,
    )

    # The upgrade may have pulled in new dependencies; recompute the closure so
    # no unexpected package survives.
    needed2, missing2 = pacman_closure(ctx.rootfs, keep)
    if missing2:
        die(f"keep_packages vanished after upgrade: {', '.join(missing2)}")
    deps2, _, _ = parse_pacman_db(ctx.rootfs)
    remove2 = sorted(set(deps2) - needed2)
    if remove2:
        ctx.guest(
            "pacman -Rn --noconfirm " + " ".join(remove2),
            log_path=ctx.evidence / "pacman-minimize-after-upgrade.log",
            timeout=1800,
        )

    ctx.guest("pacman -Scc --noconfirm >/dev/null 2>&1 || true", check=False)
    ctx.guest(
        "rm -rf /var/cache/pacman/pkg/* /var/lib/pacman/sync/*",
        check=False,
    )
    ctx.package_manager = "pacman"
    ctx.health_check = ctx.health_check or "test -x /usr/bin/bash && test -x /usr/bin/pacman"


# --------------------------------------------------------------------------
# Fedora (official Minimal Container OCI layer + DNF5)
# --------------------------------------------------------------------------
def bootstrap_fedora(ctx: BuildContext) -> None:
    b = ctx.recipe["builder"]
    url = str(b["url"])
    sha = str(b.get("sha256") or "")
    archive = ctx.download(url, sha256=sha or None)
    ctx.extract_oci_rootfs(archive)
    ctx.configure_base()
    commands = []
    if ctx.packages:
        commands.append(
            "dnf -y --setopt=install_weak_deps=False install " + " ".join(ctx.packages)
        )
    commands.append(
        "dnf -y --refresh --setopt=install_weak_deps=False upgrade"
    )
    ctx.guest(
        " && ".join(commands),
        log_path=ctx.evidence / "dnf-install.log",
        timeout=3600,
    )
    ctx.guest(
        "dnf clean all && rm -rf /var/cache/dnf/* /var/cache/libdnf5/* /var/log/dnf* /var/log/hawkey*",
        check=False,
    )
    ctx.package_manager = "dnf"
    ctx.health_check = ctx.health_check or "test -x /usr/bin/bash && test -x /usr/bin/dnf"


# --------------------------------------------------------------------------
# Package database checks + evidence
# --------------------------------------------------------------------------
def check_pkgdb(ctx: BuildContext) -> None:
    if ctx.package_manager == "apt":
        result = ctx.guest(
            "set -eu; "
            "test \"$(dpkg --print-architecture)\" = \"arm64\"; "
            "audit=\"$(dpkg --audit)\"; "
            "if [ -n \"$audit\" ]; then echo \"$audit\" >&2; exit 1; fi; "
            "apt-get -o APT::Sandbox::User=root check; "
            "echo APT_OK",
            capture=True,
            log_path=ctx.evidence / "apt-check.log",
        )
        (ctx.evidence / "dpkg-audit.log").write_text("", encoding="utf-8")
        ctx.write_pkgdb_check("apt/dpkg", result.stdout.decode("utf-8", "replace"))
        ctx.guest(
            "dpkg-query -W -f='${db:Status-Abbrev}\\t${Package}\\t${Version}\\n'",
            capture=True,
        )
    elif ctx.package_manager == "apk":
        result = ctx.guest(
            "set -eu; "
            "apk --version; "
            "apk info >/dev/null; "
            "apk info -e apk-tools busybox alpine-baselayout >/dev/null; "
            "if [ -f /etc/ssl/certs/ca-certificates.crt ]; then :; fi; "
            "echo APK_OK",
            capture=True,
        )
        ctx.write_pkgdb_check("apk", result.stdout.decode("utf-8", "replace"))
    elif ctx.package_manager == "pacman":
        result = ctx.guest(
            "set -eu; "
            "pacman --version | head -1; "
            "pacman -Q >/dev/null; "
            "pacman -Dk; "
            "echo PACMAN_OK",
            capture=True,
            log_path=ctx.evidence / "pacman-check.log",
        )
        ctx.write_pkgdb_check("pacman", result.stdout.decode("utf-8", "replace"))
    elif ctx.package_manager == "dnf":
        result = ctx.guest(
            "set -eu; "
            "rpm -qa >/dev/null; "
            "rpm --verifydb; "
            "rpm -q rpm dnf5 bash coreutils >/dev/null; "
            "dnf --version | head -1; "
            "echo RPM_OK",
            capture=True,
            log_path=ctx.evidence / "rpm-check.log",
        )
        ctx.write_pkgdb_check("rpm/dnf5", result.stdout.decode("utf-8", "replace"))
        query = ctx.guest_stdout(
            "rpm -qa --qf '%{NAME}\\t%{EPOCHNUM}\\t%{VERSION}\\t%{RELEASE}\\t%{ARCH}\\t%{SIZE}\\t%{LICENSE}\\t%{URL}\\t%{SUMMARY}\\n'"
        )
        (ctx.evidence / "rpm-packages.tsv").write_text(query, encoding="utf-8")
    else:
        die(f"unknown package manager: {ctx.package_manager}")


# --------------------------------------------------------------------------
# Main pipeline
# --------------------------------------------------------------------------
def make_manifest(ctx: BuildContext, report: dict) -> None:
    packages_path = ctx.evidence / "packages.json"
    packages_doc = load_json(packages_path) if packages_path.is_file() else {}
    packages = packages_doc.get("packages", [])
    verify_path = ctx.evidence / "archive-verify.json"
    verify = load_json(verify_path) if verify_path.is_file() else {}
    archive_path = Path(report["artifact"]["file_name"])
    manifest = {
        "schema_version": "lrs-manifest/1",
        "artifact_id": report["artifact_id"],
        "build_id": report["build_id"],
        "built_at": report["built_at"],
        "git_commit": report.get("git_commit", ""),
        "distro": report["distro"],
        "architecture": report["architecture"],
        "recipe": report["recipe"],
        "recipe_sha256": report["recipe_sha256"],
        "package_manager": ctx.package_manager,
        "package_count": report["packages"]["count"],
        "packages_sha256": sha256_file(packages_path) if packages_path.is_file() else "",
        "compressed_size_bytes": report["artifact"]["size_bytes"],
        "uncompressed_size_bytes": report["artifact"]["uncompressed_size_bytes"],
        "extracted_size_bytes": report["artifact"].get("extracted_size_bytes", 0),
        "archive": {
            "file_name": report["artifact"]["file_name"],
            "format": report["artifact"]["format"],
            "sha256": report["artifact"]["sha256"],
            "size_bytes": report["artifact"]["size_bytes"],
        },
        "sha256": report["artifact"]["sha256"],
        "packages": [
            {
                "name": p.get("name", ""),
                "version": p.get("version", ""),
                "architecture": p.get("architecture", ""),
            }
            for p in packages
        ],
        "verification": report["verification"],
        "notes": report.get("notes", ""),
    }
    dump_json(ctx.work / "manifest.json", manifest)
    ctx.save_json("manifest.json", manifest)


def run_pipeline(recipe_path: Path, build_id: str, keep_tree: bool) -> None:
    if not recipe_path.is_file():
        die(f"recipe not found: {recipe_path}")
    recipe = load_yaml(recipe_path)
    if recipe.get("schema_version") != "lrs-recipe/1":
        die(f"unsupported recipe schema: {recipe.get('schema_version')}")
    if recipe.get("architecture") != "arm64":
        die("recipe architecture must be arm64")
    if os.uname().machine not in ("aarch64", "arm64"):
        die("host must be aarch64")

    build_id = clean_build_id(build_id)
    built_at = utc_now()
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH") or DEFAULT_EPOCH)
    artifact_id = f"{recipe['output']['name']}-{build_id}"
    work = ROOT / "build" / artifact_id
    ctx = BuildContext(
        recipe_path=recipe_path,
        recipe=recipe,
        work=work,
        build_id=build_id,
        artifact_id=artifact_id,
        built_at=built_at,
        epoch=epoch,
    )
    if not ctx.metadata_path.is_file():
        die(f"metadata file not found: {ctx.metadata_path}")
    if not (ROOT / "build") in work.parents:
        die(f"unsafe work path: {work}")

    print("== LRS rootfs build ==")
    print(f"artifact: {artifact_id}")
    print(f"recipe:   {recipe_path.relative_to(ROOT)}")
    print(f"distro:   {ctx.distro_id} {ctx.version} {ctx.codename}".rstrip())
    print(f"work:     {work}")
    ctx.prepare()

    builder_type = ctx.builder_type
    dispatch = {
        "debootstrap": bootstrap_debootstrap,
        "ubuntu-base": bootstrap_ubuntu_base,
        "alpine": bootstrap_alpine,
        "archlinux": bootstrap_archlinux,
        "fedora": bootstrap_fedora,
    }
    if builder_type not in dispatch:
        die(f"unsupported builder.type: {builder_type}")
    dispatch[builder_type](ctx)

    # Re-apply neutral base configuration after package installs, then run the
    # package database checks while the build guest is still available.
    ctx.configure_base()
    check_pkgdb(ctx)

    # Normalization happens after guest checks so every side effect (logs,
    # caches, L2S links, temporary files) is removed before archiving.
    log("== normalize ==")
    ctx.normalize()
    log("== ELF architecture check ==")
    ctx.check_elf()

    log("== archive ==")
    fmt = str(recipe["archive"]["format"])
    suffix = {
        "tar.xz": ".tar.xz",
        "tar.zst": ".tar.zst",
        "tar.gz": ".tar.gz",
        "tar": ".tar",
    }[fmt]
    artifact = ctx.work / f"{recipe['output']['name']}{suffix}"
    ctx.run(
        [
            sys.executable,
            str(SCRIPTS / "archive_rootfs.py"),
            str(ctx.rootfs),
            str(artifact),
            "--format",
            fmt,
            "--epoch",
            str(epoch),
            "--report",
            str(ctx.evidence / "archive-report.json"),
        ]
    )
    artifact_sha = sha256_file(artifact)
    (artifact.parent / (artifact.name + ".sha256")).write_text(
        f"{artifact_sha}  {artifact.name}\n", encoding="utf-8"
    )

    log("== inventory, SBOM, licenses ==")
    sbom_args = [
        sys.executable,
        str(SCRIPTS / "generate_sbom.py"),
        str(ctx.rootfs),
        "--out",
        str(ctx.evidence),
        "--artifact-id",
        artifact_id,
        "--artifact-sha256",
        artifact_sha,
        "--built-at",
        built_at,
        "--epoch",
        str(epoch),
        "--distro",
        ctx.distro_id,
    ]
    rpm_evidence = ctx.evidence / "rpm-packages.tsv"
    if rpm_evidence.is_file():
        sbom_args += ["--rpm-query", str(rpm_evidence)]
    if ctx.package_manager != "apt":
        sbom_args.append("--allow-missing-copyright")
    ctx.run(sbom_args)

    log("== archive verification ==")
    ctx.run(
        [
            sys.executable,
            str(SCRIPTS / "verify_archive.py"),
            str(artifact),
            "--sha256",
            artifact_sha,
            "--expect-distro",
            ctx.distro_id,
            "--expect-version",
            ctx.version,
            "--require-runtime-dirs",
            "--json",
            str(ctx.evidence / "archive-verify.json"),
        ]
    )

    log("== host PRoot smoke test (extracted archive) ==")
    if ctx.staging.exists():
        shutil.rmtree(ctx.staging)
    ctx.staging.mkdir(parents=True)
    ctx.run(
        [
            "proot",
            "--link2symlink",
            "tar",
            "-xf",
            str(artifact),
            "-C",
            str(ctx.staging),
            "--delay-directory-restore",
            "--preserve-permissions",
        ]
    )
    ctx.run(
        [
            "sh",
            str(ROOT / "tests" / "proot_smoke.sh"),
            str(ctx.staging),
            str(ctx.evidence / "proot-smoke.log"),
            ctx.distro_id,
            ctx.version,
        ]
    )

    log("== build report ==")
    report_args = [
        sys.executable,
        str(SCRIPTS / "make_build_report.py"),
        "--work",
        str(ctx.work),
        "--artifact",
        str(artifact),
        "--artifact-id",
        artifact_id,
        "--build-id",
        build_id,
        "--built-at",
        built_at,
        "--recipe",
        str(recipe_path.resolve().relative_to(ROOT)),
        "--recipe-sha256",
        sha256_file(recipe_path),
        "--epoch",
        str(epoch),
        "--distro-id",
        ctx.distro_id,
        "--distro-name",
        ctx.distro_name,
        "--distro-version",
        ctx.version,
        "--codename",
        ctx.codename,
        "--compatibility",
        str(recipe.get("test_profile", {}).get("minimum_compatibility", "linexa-compatible")),
        "--builder-type",
        builder_type,
        "--builder-version",
        ctx.builder_version,
    ]
    if ctx.rolling:
        report_args.append("--rolling")
    for source in ctx.sources:
        file_part = source.get("file", "")
        report_args.extend(["--source", f"{source['url']}={file_part}"])
    for key, value in ctx.extra_tools.items():
        report_args.extend(["--tool", f"{key}={value}"])
    ctx.run(report_args)

    report = load_json(ctx.work / "build-report.json")
    make_manifest(ctx, report)

    log("== stage release (local only) ==")
    ctx.run(
        [
            "sh",
            str(SCRIPTS / "stage_release.sh"),
            "--artifact-id",
            artifact_id,
            "--build-dir",
            str(ctx.work),
            "--artifact",
            str(artifact),
            "--out",
            str(ROOT / "dist"),
        ]
    )

    if not keep_tree:
        shutil.rmtree(ctx.rootfs, ignore_errors=True)
        if not ctx.staging.exists():
            pass
        shutil.rmtree(ctx.staging, ignore_errors=True)

    print("done:")
    print(f"  evidence: {ctx.evidence}")
    print(f"  staging:  {ROOT / 'dist' / artifact_id}")
    print(f"  artifact: {artifact}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recipe", type=Path)
    parser.add_argument("--build-id", default=os.environ.get("LRS_BUILD_ID", ""))
    parser.add_argument("--keep-tree", action="store_true", default=os.environ.get("KEEP_TREE") == "1")
    args = parser.parse_args()
    if not args.build_id:
        args.build_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-1"
    run_pipeline(args.recipe.resolve(), args.build_id, args.keep_tree)


if __name__ == "__main__":
    main()
