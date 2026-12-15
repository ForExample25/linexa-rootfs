#!/usr/bin/env python3
"""Compare two LRS archives for byte-level and content-level reproducibility.

Byte-identical archives are the strongest claim. When the compressed bytes
differ, this tool separates the two ways that can happen:

  - `metadata`: tar header fields differ (mtime, mode, ordering, uid/gid), while
    every file's contents are the same;
  - `content`: at least one regular file's bytes differ (for example, a package
    the mirror re-published between builds).

It is read-only and never extracts into a writable directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from lrs import die, dump_json, human_size, sha256_file  # noqa: E402

MAX_REPORTED = 20


def member_fingerprint(member: tarfile.TarInfo) -> dict:
    """Every tar header field that affects extracted state."""
    return {
        "type": member.type.decode("latin-1") if isinstance(member.type, bytes) else str(member.type),
        "mode": member.mode,
        "uid": member.uid,
        "gid": member.gid,
        "uname": member.uname,
        "gname": member.gname,
        "size": member.size,
        "mtime": member.mtime,
        "linkname": member.linkname,
    }


def scan(path: Path) -> dict:
    """Return per-member fingerprints plus a content hash for regular files."""
    entries: dict[str, dict] = {}
    order: list[str] = []
    with tarfile.open(path, "r:*") as archive:
        for member in archive:
            name = member.name
            order.append(name)
            fingerprint = member_fingerprint(member)
            if member.isfile():
                digest = hashlib.sha256()
                stream = archive.extractfile(member)
                if stream is None:
                    die(f"could not read {name} from {path}")
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
                fingerprint["sha256"] = digest.hexdigest()
            entries[name] = fingerprint
    return {"entries": entries, "order": order}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    parser.add_argument("--json", type=Path, help="write the full comparison report here")
    args = parser.parse_args()

    for path in (args.left, args.right):
        if not path.is_file():
            die(f"not a file: {path}")

    left_bytes = sha256_file(args.left)
    right_bytes = sha256_file(args.right)
    report: dict = {
        "left": {
            "path": str(args.left),
            "size": args.left.stat().st_size,
            "sha256": left_bytes,
        },
        "right": {
            "path": str(args.right),
            "size": args.right.stat().st_size,
            "sha256": right_bytes,
        },
        "byte_identical": left_bytes == right_bytes,
        "content_identical": None,
        "metadata_differences": [],
        "content_differences": [],
        "only_in_left": [],
        "only_in_right": [],
        "order_differences": [],
    }

    print(f"left : {args.left} ({human_size(args.left.stat().st_size)}, sha256 {left_bytes})")
    print(f"right: {args.right} ({human_size(args.right.stat().st_size)}, sha256 {right_bytes})")

    if report["byte_identical"]:
        report["content_identical"] = True
        print("RESULT: byte-identical archives")
    else:
        left = scan(args.left)
        right = scan(args.right)
        for name in sorted(set(left["entries"]) - set(right["entries"])):
            report["only_in_left"].append(name)
        for name in sorted(set(right["entries"]) - set(left["entries"])):
            report["only_in_right"].append(name)
        for name in sorted(set(left["entries"]) & set(right["entries"])):
            a = left["entries"][name]
            b = right["entries"][name]
            if a.get("sha256") != b.get("sha256"):
                report["content_differences"].append(
                    {"name": name, "left_sha256": a.get("sha256"), "right_sha256": b.get("sha256")}
                )
            elif a != b:
                changed = {key: {"left": a[key], "right": b[key]} for key in a if a[key] != b[key]}
                report["metadata_differences"].append({"name": name, "fields": changed})
        if left["order"] != right["order"]:
            limit = min(len(left["order"]), len(right["order"]))
            for index in range(limit):
                if left["order"][index] != right["order"][index]:
                    report["order_differences"].append(
                        {
                            "index": index,
                            "left": left["order"][index],
                            "right": right["order"][index],
                        }
                    )
                    break

        report["content_identical"] = (
            not report["content_differences"]
            and not report["only_in_left"]
            and not report["only_in_right"]
        )
        print(f"members only in left : {len(report['only_in_left'])}")
        print(f"members only in right: {len(report['only_in_right'])}")
        print(f"content differences  : {len(report['content_differences'])}")
        print(f"metadata differences : {len(report['metadata_differences'])}")
        print(f"member order differs : {bool(report['order_differences'])}")
        for item in report["content_differences"][:MAX_REPORTED]:
            print(f"  content {item['name']}")
        for item in report["metadata_differences"][:MAX_REPORTED]:
            print(f"  metadata {item['name']}: {sorted(item['fields'])}")
        print(
            "RESULT: "
            + (
                "same extracted content, different archive bytes/headers"
                if report["content_identical"]
                else "different extracted content"
            )
        )

    if args.json:
        dump_json(args.json, report)
        print(f"report: {args.json}")

    sys.exit(0 if report["byte_identical"] else 1)


if __name__ == "__main__":
    main()
