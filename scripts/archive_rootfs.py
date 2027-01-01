#!/usr/bin/env python3
"""Create a deterministic LRS tar archive.

The tree is expected to be already normalized. This writer:
  * emits entries in sorted order with a ./ prefix,
  * uses GNU tar format and fixed ownership (with Debian group exceptions),
  * clamps mtimes to SOURCE_DATE_EPOCH,
  * writes hardlinked content as independent regular files,
  * rejects device/FIFO/socket entries, and
  * compresses with a deterministic single-threaded setting.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from lrs import DEFAULT_EPOCH, die, dump_json, human_size, log, sha256_file  # noqa: E402
from ownership import load_ownership  # noqa: E402

FORMAT_TO_PROGRAM = {
    "tar.xz": "xz",
    "tar.zst": "zstd",
    "tar.gz": "gzip",
    "tar": "none",
}


def collect(root: Path, excludes: list[str]) -> list[str]:
    entries: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        filenames.sort()
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        for name in dirnames + filenames:
            rel = name if rel_dir == "." else f"{rel_dir}/{name}"
            if any(rel == e or rel.startswith(e.rstrip("/") + "/") for e in excludes):
                continue
            entries.append(rel)
    entries.sort()
    return entries


def write_tar(root: Path, tar_path: Path, epoch: int, excludes: list[str]) -> dict:
    count = 0
    file_bytes = 0
    ownership = load_ownership(root)
    with tarfile.open(tar_path, mode="w", format=tarfile.GNU_FORMAT) as tf:
        for rel in collect(root, excludes):
            full = root / rel
            st = full.lstat()
            uid, gid, uname, gname, mode_override = ownership.for_path(rel)
            ti = tarfile.TarInfo("./" + rel)
            ti.uid = uid
            ti.gid = gid
            ti.uname = uname
            ti.gname = gname
            ti.mtime = int(min(st.st_mtime, epoch))
            if stat.S_ISLNK(st.st_mode):
                ti.type = tarfile.SYMTYPE
                ti.mode = 0o777
                ti.linkname = os.readlink(full)
                ti.size = 0
                tf.addfile(ti)
            elif stat.S_ISDIR(st.st_mode):
                ti.type = tarfile.DIRTYPE
                ti.mode = (mode_override if mode_override is not None else st.st_mode) & 0o7777
                ti.size = 0
                tf.addfile(ti)
            elif stat.S_ISREG(st.st_mode):
                ti.type = tarfile.REGTYPE
                ti.mode = (mode_override if mode_override is not None else st.st_mode) & 0o7777
                ti.size = st.st_size
                # Host builds run unprivileged on Android/Termux, where root-owned
                # mode-0000 files (e.g. Fedora etc/shadow) cannot be opened by the
                # owner. Temporarily grant owner-read while streaming, then restore
                # the exact host mode so later normalization/verification stays
                # faithful to the image.
                restore_mode = None
                host_mode = stat.S_IMODE(st.st_mode)
                if not (host_mode & stat.S_IRUSR):
                    restore_mode = host_mode
                    os.chmod(full, host_mode | stat.S_IRUSR)
                try:
                    with full.open("rb") as handle:
                        tf.addfile(ti, handle)
                finally:
                    if restore_mode is not None:
                        try:
                            os.chmod(full, restore_mode)
                        except OSError:
                            pass
                file_bytes += st.st_size
            else:
                die(f"special file not allowed in archive: {rel} ({stat.S_IFMT(st.st_mode):o})")
            count += 1
    return {"entries": count, "file_bytes": file_bytes}


def compress(tar_path: Path, output: Path, fmt: str) -> None:
    program = FORMAT_TO_PROGRAM[fmt]
    if program == "none":
        shutil.copyfile(tar_path, output)
        return
    if program == "xz":
        argv = ["xz", "-6", "-T1", "--check=crc64", "-c", str(tar_path)]
    elif program == "zstd":
        argv = ["zstd", "-19", "-T1", "-q", "-c", str(tar_path)]
    elif program == "gzip":
        argv = ["gzip", "-9n", "-c", str(tar_path)]
    else:  # pragma: no cover
        die(f"unsupported compressor: {program}")
    with output.open("wb") as out:
        result = subprocess.run(argv, stdout=out, stderr=subprocess.PIPE)
    if result.returncode != 0:
        sys.stderr.write(result.stderr.decode("utf-8", "replace"))
        die(f"compression failed: {' '.join(argv)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a deterministic LRS archive")
    parser.add_argument("rootfs", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--format", default="tar.xz", choices=sorted(FORMAT_TO_PROGRAM))
    parser.add_argument("--epoch", type=int, default=DEFAULT_EPOCH)
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    root = args.rootfs.resolve()
    if not root.is_dir():
        die(f"not a directory: {root}")
    output = args.output.resolve()
    if output.exists():
        die(f"refusing to overwrite existing archive: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile(
        prefix="lrs-tar-", suffix=".tar", dir=str(output.parent), delete=False
    ) as handle:
        tar_path = Path(handle.name)
    try:
        info = write_tar(root, tar_path, args.epoch, args.exclude)
        tar_bytes = tar_path.stat().st_size
        compress(tar_path, output, args.format)
    finally:
        try:
            tar_path.unlink()
        except FileNotFoundError:
            pass

    info.update(
        {
            "rootfs": str(root),
            "output": str(output),
            "format": args.format,
            "epoch": args.epoch,
            "size_bytes": output.stat().st_size,
            "sha256": sha256_file(output),
            "uncompressed_tar_bytes": tar_bytes,
            "file_bytes": info["file_bytes"],
        }
    )
    if args.report:
        dump_json(args.report, info)
    log(
        f"archive: {output} ({human_size(info['size_bytes'])}, "
        f"{info['entries']} entries, sha256 {info['sha256']})"
    )


if __name__ == "__main__":
    main()
