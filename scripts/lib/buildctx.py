"""Shared build context for the linexa-rootfs builders.

Every distribution builder uses the same primitives here: pinned downloads,
safe tar extraction that never relies on host hardlinks (Android app storage
denies them), PRoot guest execution using the same command shape as Linexa,
base configuration, normalization, and evidence collection.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Iterable

from lrs import (
    DEFAULT_EPOCH,
    ROOT,
    die,
    dump_json,
    load_json,
    log,
    sha256_file,
)

HOST_MARKERS = (
    "/data/data/com.termux",
    "/data/user/0",
    "/system/bin",
    "/sdcard",
    "/storage/emulated",
)

PROOT_COMMON = [
    "--link2symlink",
    "-0",
    "--kill-on-exit",
    "--sysvipc",
    "--kernel-release=6.1.0-linexa",
]


def host_env() -> dict[str, str]:
    env = dict(os.environ)
    # Termux preloads libtermux-exec into every process; it must not leak into
    # the guest dynamic loader or every guest exec fails with ENOENT.
    env.pop("LD_PRELOAD", None)
    return env


class BuildContext:
    def __init__(
        self,
        recipe_path: Path,
        recipe: dict,
        work: Path,
        build_id: str,
        artifact_id: str,
        built_at: str,
        epoch: int,
    ) -> None:
        self.recipe_path = recipe_path.resolve()
        self.recipe_dir = self.recipe_path.parent
        self.recipe = recipe
        self.work = work.resolve()
        self.rootfs = self.work / "rootfs"
        self.evidence = self.work / "evidence"
        self.upstream = self.work / "upstream"
        self.staging = self.work / "staging"
        self.build_id = build_id
        self.artifact_id = artifact_id
        self.built_at = built_at
        self.epoch = epoch
        self.distro_id = str(recipe["distro"]["id"])
        self.distro_name = str(recipe["distro"].get("name", self.distro_id))
        self.version = str(recipe["distro"]["version"])
        self.codename = str(recipe["distro"].get("codename", ""))
        self.rolling = bool(recipe["distro"].get("rolling", False))
        self.arch = str(recipe["architecture"])
        self.builder_type = str(recipe["builder"]["type"])
        self.builder_version = str(recipe["builder"].get("version", ""))
        self.metadata_path = (self.recipe_dir / recipe["metadata"]).resolve()
        self.packages = self._package_manifest()
        self.sources: list[dict] = []
        self.package_manager: str = ""
        self.health_check: str = str(
            recipe.get("test_profile", {}).get("health_check", "")
        )
        self.notes: list[str] = []
        self.extra_tools: dict[str, str] = {}

    # ------------------------------------------------------------------ setup
    def _package_manifest(self) -> list[str]:
        path = self.recipe_dir / self.recipe["package_manifest"]
        if not path.is_file():
            die(f"package manifest not found: {path}")
        packages = []
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#"):
                packages.append(line)
        include = self.recipe["builder"].get("include")
        if include is not None and list(include) != packages:
            die(
                "recipe builder.include does not match package_manifest: "
                f"{list(include)} != {packages}"
            )
        return packages

    def prepare(self) -> None:
        if self.work.exists():
            die(
                f"refusing to overwrite existing build directory: {self.work}\n"
                "set a new LRS_BUILD_ID or remove it deliberately"
            )
        self.work.mkdir(parents=True)
        self.evidence.mkdir()
        self.upstream.mkdir()
        self.rootfs.mkdir()

    # ------------------------------------------------------------------- run
    def run(
        self,
        argv: list[str],
        *,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
        check: bool = True,
        capture: bool = False,
        log_path: Path | None = None,
        timeout: int | None = None,
    ) -> subprocess.CompletedProcess:
        log("+ " + " ".join(str(a) for a in argv))
        run_env = host_env()
        if env:
            run_env.update({k: str(v) for k, v in env.items()})
        if capture:
            result = subprocess.run(
                argv,
                cwd=str(cwd) if cwd else None,
                env=run_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout,
            )
            if log_path is not None:
                log_path.parent.mkdir(parents=True, exist_ok=True)
                log_path.write_bytes(
                    b"$ " + " ".join(argv).encode() + b"\n"
                    + result.stdout
                    + b"\n--- stderr ---\n"
                    + result.stderr
                )
            if check and result.returncode != 0:
                sys.stderr.write(result.stdout.decode("utf-8", "replace"))
                sys.stderr.write(result.stderr.decode("utf-8", "replace"))
                die(f"command failed ({result.returncode}): {' '.join(argv)}")
            return result
        if log_path is not None:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("ab") as handle:
                handle.write(b"$ " + " ".join(argv).encode() + b"\n")
                handle.flush()
                result = subprocess.run(
                    argv,
                    cwd=str(cwd) if cwd else None,
                    env=run_env,
                    stdout=handle,
                    stderr=subprocess.STDOUT,
                    timeout=timeout,
                )
            if check and result.returncode != 0:
                die(f"command failed ({result.returncode}): {' '.join(argv)}")
            return result
        result = subprocess.run(
            argv,
            cwd=str(cwd) if cwd else None,
            env=run_env,
            timeout=timeout,
        )
        if check and result.returncode != 0:
            die(f"command failed ({result.returncode}): {' '.join(argv)}")
        return result

    # -------------------------------------------------------------- download
    def download(
        self,
        url: str,
        name: str | None = None,
        *,
        sha256: str | None = None,
        md5_url: str | None = None,
        md5: str | None = None,
        optional: bool = False,
    ) -> Path:
        if not name:
            name = url.rstrip("/").rsplit("/", 1)[-1]
        dest = self.upstream / name
        expected = sha256.lower() if sha256 else None
        cache_dir = ROOT / "build" / ".downloads"
        cache_file = cache_dir / name
        if dest.is_file() and (not expected or sha256_file(dest) == expected):
            log(f"reuse verified download: {dest}")
        elif cache_file.is_file() and (not expected or sha256_file(cache_file) == expected):
            log(f"reuse cached download: {cache_file}")
            shutil.copy2(cache_file, dest)
            if expected and sha256_file(dest) != expected:
                dest.unlink(missing_ok=True)
                die(f"sha256 mismatch for cached {url}")
        else:
            self.run(
                [
                    "curl",
                    "-fL",
                    "--retry",
                    "5",
                    "--retry-all-errors",
                    "--retry-delay",
                    "2",
                    "-o",
                    str(dest),
                    url,
                ]
            )
            if expected:
                actual = sha256_file(dest)
                if actual != expected:
                    dest.unlink(missing_ok=True)
                    die(
                        f"sha256 mismatch for {url}: expected {expected}, got {actual}"
                    )
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
                if not cache_file.exists():
                    shutil.copy2(dest, cache_file)
            except OSError:
                pass
        actual_sha = sha256_file(dest)
        entry = {
            "url": url,
            "file": str(dest),
            "sha256": actual_sha,
            "bytes": dest.stat().st_size,
        }
        if md5_url:
            expected_md5 = md5
            if not expected_md5:
                md5_dest = self.upstream / (name + ".md5")
                if not md5_dest.is_file():
                    self.run(
                        [
                            "curl",
                            "-fL",
                            "--retry",
                            "5",
                            "--retry-all-errors",
                            "-o",
                            str(md5_dest),
                            md5_url,
                        ]
                    )
                text = md5_dest.read_text(encoding="utf-8", errors="replace")
                for line in text.splitlines():
                    line = line.strip()
                    if line and not line.startswith("#"):
                        token = line.split()[0].strip("*")
                        if len(token) == 32:
                            expected_md5 = token.lower()
                            break
                if expected_md5:
                    self.sources.append(
                        {
                            "url": md5_url,
                            "file": str(md5_dest),
                            "sha256": sha256_file(md5_dest),
                            "bytes": md5_dest.stat().st_size,
                        }
                    )
            if expected_md5:
                digest = hashlib.md5()
                with dest.open("rb") as handle:
                    for chunk in iter(lambda: handle.read(1 << 20), b""):
                        digest.update(chunk)
                if digest.hexdigest() != expected_md5:
                    die(
                        f"md5 mismatch for {url}: expected {expected_md5}, got {digest.hexdigest()}"
                    )
                entry["md5"] = expected_md5
        self.sources.append(entry)
        return dest

    # --------------------------------------------------------------- extract
    def extract_tar(
        self,
        archive: Path,
        dest: Path | None = None,
        *,
        compression: str = "r:*",
        strip_components: int = 0,
    ) -> None:
        dest = (dest or self.rootfs).resolve()
        dest.mkdir(parents=True, exist_ok=True)
        log(f"extract {archive} -> {dest}")
        deferred_links: list[tuple[Path, Path, tarfile.TarInfo]] = []
        dir_modes: list[tuple[Path, int]] = []
        try:
            tf = tarfile.open(archive, compression)
        except (tarfile.TarError, OSError) as exc:
            die(f"cannot open archive {archive}: {exc}")
        with tf:
            for member in tf:
                name = member.name
                while name.startswith("./"):
                    name = name[2:]
                name = name.lstrip("/")
                if not name or name == ".":
                    continue
                parts = [p for p in Path(name).parts if p not in ("", ".")]
                if any(p == ".." for p in parts):
                    die(f"unsafe archive member path: {member.name}")
                if strip_components:
                    if len(parts) <= strip_components:
                        continue
                    parts = parts[strip_components:]
                target = dest.joinpath(*parts)
                # Ensure parent is a real directory, not a symlink escaping dest.
                parent = target.parent
                parent.mkdir(parents=True, exist_ok=True)
                try:
                    target.relative_to(dest)
                except ValueError:
                    die(f"archive member escapes destination: {member.name}")
                if member.isdir():
                    if target.is_symlink() or target.is_file():
                        target.unlink()
                    target.mkdir(parents=True, exist_ok=True)
                    dir_modes.append((target, member.mode & 0o7777))
                elif member.issym():
                    if target.is_symlink() or target.exists():
                        if target.is_dir() and not target.is_symlink():
                            shutil.rmtree(target)
                        else:
                            target.unlink()
                    os.symlink(member.linkname, target)
                elif member.isreg():
                    if target.is_symlink() or target.exists():
                        if target.is_dir() and not target.is_symlink():
                            shutil.rmtree(target)
                        else:
                            target.unlink()
                    src = tf.extractfile(member)
                    if src is None:
                        die(f"cannot read member {member.name}")
                    with target.open("wb") as out:
                        shutil.copyfileobj(src, out, 1 << 20)
                    os.chmod(target, member.mode & 0o7777)
                    try:
                        os.utime(target, (member.mtime, member.mtime))
                    except OSError:
                        pass
                elif member.islnk():
                    # Android app-private storage denies hardlinks: materialize
                    # the linked content as an independent regular file.
                    link_name = member.linkname
                    while link_name.startswith("./"):
                        link_name = link_name[2:]
                    link_parts = [p for p in Path(link_name.lstrip("/")).parts if p not in ("", ".")]
                    if strip_components:
                        link_parts = link_parts[strip_components:]
                    link_target = dest.joinpath(*link_parts)
                    if link_target.is_file() and not link_target.is_symlink():
                        if target.is_symlink() or target.exists():
                            if target.is_dir() and not target.is_symlink():
                                shutil.rmtree(target)
                            else:
                                target.unlink()
                        shutil.copyfile(link_target, target)
                        os.chmod(target, member.mode & 0o7777)
                    else:
                        deferred_links.append((target, link_target, member))
                elif member.isfifo() or member.ischr() or member.isblk():
                    # Special files are never useful in a PRoot rootfs.
                    continue
                else:
                    continue
            for target, link_target, member in deferred_links:
                if link_target.is_file():
                    if target.is_symlink() or target.exists():
                        target.unlink()
                    shutil.copyfile(link_target, target)
                    os.chmod(target, member.mode & 0o7777)
                else:
                    log(f"warning: hardlink target missing for {member.name} -> {member.linkname}")
        for path, mode in reversed(dir_modes):
            try:
                os.chmod(path, mode)
            except OSError:
                pass

    def extract_oci_rootfs(self, oci_archive: Path) -> None:
        """Extract the single rootfs layer from an OCI image-layout tar.xz."""
        oci_dir = self.upstream / "oci"
        if oci_dir.exists():
            shutil.rmtree(oci_dir)
        oci_dir.mkdir(parents=True)
        self.extract_tar(oci_archive, oci_dir)
        layout = oci_dir / "oci-layout"
        index_path = oci_dir / "index.json"
        if not layout.is_file() or not index_path.is_file():
            die("not an OCI image layout: missing oci-layout or index.json")
        index = load_json(index_path)
        manifests = index.get("manifests") or []
        if not manifests:
            die("OCI index has no manifests")
        digest = manifests[0]["digest"]
        algo, hexdigest = digest.split(":", 1)
        if algo != "sha256":
            die(f"unsupported OCI digest: {digest}")
        manifest_path = oci_dir / "blobs" / "sha256" / hexdigest
        if not manifest_path.is_file():
            die(f"OCI manifest blob missing: {manifest_path}")
        manifest = load_json(manifest_path)
        layers = manifest.get("layers") or []
        if not layers:
            die("OCI manifest has no layers")
        for layer in layers:
            media = str(layer.get("mediaType", ""))
            if "tar" not in media:
                die(f"unsupported OCI layer media type: {media}")
            layer_digest = str(layer["digest"])
            l_algo, l_hex = layer_digest.split(":", 1)
            if l_algo != "sha256":
                die(f"unsupported OCI layer digest: {layer_digest}")
            blob = oci_dir / "blobs" / "sha256" / l_hex
            if not blob.is_file():
                die(f"OCI layer blob missing: {blob}")
            if sha256_file(blob) != l_hex:
                die(f"OCI layer digest mismatch: {blob}")
            self.extract_tar(blob, self.rootfs)
        # Drop the large OCI extraction skeleton; it is build-only state.
        shutil.rmtree(oci_dir, ignore_errors=True)

    # ---------------------------------------------------------------- guest
    def guest_argv(
        self,
        script: str,
        *,
        shell: str | None = None,
        env_extra: dict[str, str] | None = None,
        rootfs: Path | None = None,
    ) -> list[str]:
        rootfs = (rootfs or self.rootfs).resolve()
        shell = shell or (
            "/bin/sh"
            if os.path.lexists(rootfs / "bin/sh")
            else "/bin/bash"
        )
        (rootfs / "dev/shm").mkdir(parents=True, exist_ok=True)
        os.chmod(rootfs / "dev/shm", 0o1777)
        (rootfs / "run").mkdir(parents=True, exist_ok=True)
        proot = shutil.which("proot")
        if not proot:
            die("proot not found in PATH")
        env_vars = [
            "PATH=/usr/sbin:/usr/bin:/sbin:/bin",
            "HOME=/root",
            "TERM=xterm",
            "LC_ALL=C",
            "DEBIAN_FRONTEND=noninteractive",
        ]
        if env_extra:
            env_vars.extend(f"{k}={v}" for k, v in env_extra.items())
        argv = [
            proot,
            *PROOT_COMMON,
            "-r",
            str(rootfs),
            "-w",
            "/",
            "-b",
            "/dev",
            "-b",
            f"{rootfs}/dev/shm:/dev/shm",
            "-b",
            "/dev/urandom:/dev/random",
            "-b",
            "/proc",
            "-b",
            "/sys",
            "-b",
            f"{rootfs}/run:/run",
            "/usr/bin/env",
            "-i",
            *env_vars,
            shell,
            "-c",
            script,
        ]
        return argv

    def guest(
        self,
        script: str,
        *,
        shell: str | None = None,
        env_extra: dict[str, str] | None = None,
        check: bool = True,
        capture: bool = False,
        log_path: Path | None = None,
        timeout: int | None = None,
        rootfs: Path | None = None,
    ) -> subprocess.CompletedProcess:
        argv = self.guest_argv(
            script, shell=shell, env_extra=env_extra, rootfs=rootfs
        )
        return self.run(
            argv,
            check=check,
            capture=capture,
            log_path=log_path,
            timeout=timeout,
        )

    def guest_stdout(
        self,
        script: str,
        *,
        shell: str | None = None,
        env_extra: dict[str, str] | None = None,
        rootfs: Path | None = None,
    ) -> str:
        result = self.guest(
            script,
            shell=shell,
            env_extra=env_extra,
            check=True,
            capture=True,
            rootfs=rootfs,
        )
        return result.stdout.decode("utf-8", "replace")

    # ------------------------------------------------------------ host files
    def write(self, rel: str, content: str | bytes, mode: int = 0o644) -> None:
        path = self.rootfs / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink() or path.exists():
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                # Upstream images may ship read-only files (for example a
                # 0444 /etc/machine-id); unlink so a fresh writable inode is
                # created instead of failing to open the existing one.
                path.unlink()
        if isinstance(content, str):
            content = content.encode("utf-8")
        path.write_bytes(content)
        os.chmod(path, mode)

    def configure_base(self) -> None:
        for rel, mode in (
            ("tmp", 0o1777),
            ("var/tmp", 0o1777),
            ("proc", 0o755),
            ("sys", 0o755),
            ("dev", 0o755),
            ("run", 0o755),
            ("dev/shm", 0o1777),
            ("root", 0o700),
            ("home", 0o755),
        ):
            p = self.rootfs / rel
            if p.is_symlink():
                p.unlink()
            p.mkdir(parents=True, exist_ok=True)
            os.chmod(p, mode)
        self.write("etc/hostname", self.distro_id + "\n")
        self.write(
            "etc/hosts",
            "127.0.0.1\tlocalhost\n"
            "::1\t\tlocalhost ip6-localhost ip6-loopback\n",
        )
        # Always ship a regular resolv.conf. Fedora/Arch images ship a symlink
        # into /run/systemd/... which does not exist in a PRoot workspace until
        # Linexa's seed_resolv_conf step replaces it.
        resolv = self.rootfs / "etc/resolv.conf"
        if resolv.is_symlink() or resolv.exists():
            if resolv.is_dir() and not resolv.is_symlink():
                shutil.rmtree(resolv)
            else:
                resolv.unlink()
        self.write("etc/resolv.conf", "nameserver 1.1.1.1\nnameserver 8.8.8.8\n")
        machine_id = self.rootfs / "etc/machine-id"
        if machine_id.is_symlink():
            machine_id.unlink()
        if machine_id.exists() and machine_id.is_dir():
            shutil.rmtree(machine_id)
        self.write("etc/machine-id", b"")
        mtab = self.rootfs / "etc/mtab"
        if not mtab.exists() and not mtab.is_symlink():
            os.symlink("/proc/self/mounts", mtab)
        self.ensure_gshadow()

    def ensure_gshadow(self) -> None:
        gshadow = self.rootfs / "etc/gshadow"
        if gshadow.is_symlink():
            gshadow.unlink()
        if gshadow.is_file():
            return
        group = self.rootfs / "etc/group"
        lines = []
        if group.is_file() and not group.is_symlink():
            for raw in group.read_text(encoding="utf-8", errors="replace").splitlines():
                if not raw or raw.startswith("#"):
                    continue
                parts = raw.split(":")
                if len(parts) < 4:
                    continue
                name = parts[0]
                members = parts[3]
                lines.append(f"{name}:!::{members}")
        gshadow.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        os.chmod(gshadow, 0o600)

    # ------------------------------------------------------------ validation
    def check_elf(self) -> None:
        root = self.rootfs
        total = aarch64 = other = 0
        bad: list[str] = []
        for dirpath, dirnames, filenames in os.walk(root):
            for name in filenames:
                p = Path(dirpath) / name
                try:
                    st = p.lstat()
                except OSError:
                    continue
                if not stat.S_ISREG(st.st_mode) or st.st_size < 20:
                    continue
                try:
                    with p.open("rb") as handle:
                        head = handle.read(20)
                except OSError:
                    continue
                if head[:4] != b"\x7fELF":
                    continue
                total += 1
                machine = int.from_bytes(head[18:20], "little") if head[5] == 1 else -1
                if machine == 183:
                    aarch64 += 1
                else:
                    other += 1
                    bad.append(f"{p.relative_to(root)} machine={machine}")
        lines = [f"ELF total={total} aarch64={aarch64} other={other}"]
        lines += bad[:50]
        if other:
            (self.evidence / "elf-check.log").write_text(
                "\n".join(lines) + "\n", encoding="utf-8"
            )
            die("ELF architecture check failed; see evidence/elf-check.log")
        (self.evidence / "elf-check.log").write_text(
            "\n".join(lines + ["ELF_CHECK_OK"]) + "\n", encoding="utf-8"
        )
        log(f"ELF check: total={total} aarch64={aarch64} other=0")

    def normalize(self, *, reproducible_only: bool = False) -> None:
        script = Path(__file__).resolve().parents[1] / "normalize_rootfs.py"
        log_path = "reproducibility-cleanup.json" if reproducible_only else "normalize-report.json"
        argv = [
            sys.executable,
            str(script),
            str(self.rootfs),
            "--report",
            str(self.evidence / log_path),
        ]
        if reproducible_only:
            argv.append("--reproducible-cleanup-only")
        else:
            argv.extend(["--metadata", str(self.metadata_path)])
            for rel in self.recipe.get("normalization", {}).get("remove_empty_host_trees", []):
                argv.extend(["--remove-host-tree", rel])
            for rel in self.recipe.get("normalization", {}).get("extra_remove_paths", []):
                argv.extend(["--extra-remove", rel])
        self.run(argv)

    def write_pkgdb_check(self, label: str, output: str) -> None:
        (self.evidence / "pkgdb-check.log").write_text(
            f"manager: {label}\n{output}\nPKGDB_CHECK_OK\n", encoding="utf-8"
        )

    def save_json(self, name: str, data: dict) -> Path:
        path = self.evidence / name
        dump_json(path, data)
        return path
