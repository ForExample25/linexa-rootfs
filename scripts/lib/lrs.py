"""Shared helpers for the linexa-rootfs tooling.

Only the Python standard library is required at runtime. PyYAML and jsonschema are
optional conveniences used by the validation scripts when installed.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterable, Iterator

ROOT = Path(__file__).resolve().parents[2]
SPEC_DIR = ROOT / "spec"
CATALOG_DIR = ROOT / "catalog"
RECIPES_DIR = ROOT / "recipes"
DEFAULT_EPOCH = 1767225600  # 2026-01-01T00:00:00Z
EM_AARCH64 = 183
EM_ARM = 40
EM_X86_64 = 62
EM_386 = 3
EM_RISCV = 243

ARCH_LINUX = "aarch64"
ARCH_LRS = "arm64"
ARCH_ANDROID = "arm64-v8a"


def log(message: str) -> None:
    print(message, flush=True)


def die(message: str, code: int = 1) -> "NoReturn":
    print(f"error: {message}", file=sys.stderr, flush=True)
    raise SystemExit(code)


def load_yaml(path: Path) -> Any:
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - environment dependent
        die(f"PyYAML is required to read {path}: {exc}")
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def dump_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(obj, handle, indent=2, sort_keys=True, ensure_ascii=False)
        handle.write("\n")
    tmp.replace(path)


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def sha256_file(path: Path, chunk_size: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def human_size(value: int) -> str:
    units = ["B", "KiB", "MiB", "GiB", "TiB"]
    size = float(value)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{value} B"


def run(
    argv: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    check: bool = True,
    capture: bool = False,
    input_bytes: bytes | None = None,
) -> subprocess.CompletedProcess:
    log("+ " + " ".join(argv))
    result = subprocess.run(
        argv,
        cwd=str(cwd) if cwd else None,
        env=env,
        input=input_bytes,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )
    if check and result.returncode != 0:
        if capture and result.stderr:
            sys.stderr.write(result.stderr.decode("utf-8", "replace"))
        die(f"command failed ({result.returncode}): {' '.join(argv)}")
    return result


def parse_packages(path: Path) -> list[str]:
    packages: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        packages.append(line)
    return packages


def sorted_walk(root: Path) -> Iterator[tuple[Path, list[str], list[str]]]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        filenames.sort()
        yield Path(dirpath), dirnames, filenames


def relative_to_root(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def is_elf(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return handle.read(4) == b"\x7fELF"
    except OSError:
        return False


def elf_machine(path: Path) -> int | None:
    """Return e_machine for a little-endian ELF file, or None."""
    try:
        with path.open("rb") as handle:
            header = handle.read(20)
    except OSError:
        return None
    if len(header) < 20 or header[:4] != b"\x7fELF":
        return None
    if header[5] != 1:  # ELFDATA2LSB
        return None
    return int.from_bytes(header[18:20], "little")


def elf_machine_name(machine: int | None) -> str:
    return {
        EM_AARCH64: "aarch64",
        EM_ARM: "arm",
        EM_X86_64: "x86_64",
        EM_386: "i386",
        EM_RISCV: "riscv",
    }.get(machine, f"unknown({machine})")


def regular_file(path: Path) -> bool:
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except OSError:
        return False


def is_symlink(path: Path) -> bool:
    try:
        return stat.S_ISLNK(path.lstat().st_mode)
    except OSError:
        return False


def is_dir(path: Path) -> bool:
    try:
        return stat.S_ISDIR(path.lstat().st_mode)
    except OSError:
        return False


def remove_path(path: Path) -> None:
    """Remove a file, symlink, or directory tree without following symlinks."""
    try:
        st = path.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISDIR(st.st_mode):
        shutil.rmtree(path)
    else:
        path.unlink()


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def temp_dir(prefix: str = "lrs-") -> Path:
    """Create a temporary directory on Termux, Linux, or macOS."""
    candidates = [
        os.environ.get("TMPDIR"),
        tempfile.gettempdir(),
        str(ROOT / "build" / "tmp"),
    ]
    for candidate in candidates:
        if not candidate:
            continue
        try:
            base = Path(candidate)
            base.mkdir(parents=True, exist_ok=True)
            return Path(tempfile.mkdtemp(prefix=prefix, dir=str(base)))
        except OSError:
            continue
    raise RuntimeError("no writable temporary directory")


def tool_version(command: str) -> str:
    exe = shutil.which(command)
    if not exe:
        return "missing"
    try:
        result = subprocess.run(
            [exe, "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=15,
        )
        first = result.stdout.decode("utf-8", "replace").splitlines()
        return first[0].strip() if first else "unknown"
    except Exception:
        return "unknown"


def architecture_check(machine: int | None) -> str:
    return elf_machine_name(machine)


def json_schema_validate(instance: Any, schema_path: Path) -> list[str]:
    """Validate with jsonschema when available; otherwise return [].

    The repository's own validator in tests/run_tests.py performs the focused
    checks that must work without optional dependencies.
    """
    try:
        import jsonschema
    except ImportError:
        return []
    schema = load_json(schema_path)
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(instance), key=lambda e: list(e.path))
    return [
        f"{'/'.join(str(p) for p in err.path) or '<root>'}: {err.message}"
        for err in errors
    ]


def host_path_markers() -> tuple[str, ...]:
    return (
        "/data/data/com.termux",
        "/data/user/0",
        "/system/bin",
        "/sdcard",
        "/storage/emulated",
    )
