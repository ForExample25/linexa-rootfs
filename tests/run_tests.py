#!/usr/bin/env python3
"""LRS conformance tests.

Runs without optional dependencies where possible. When jsonschema is installed it
also validates the JSON Schemas; PyYAML is required for recipes and metadata.
"""
from __future__ import annotations

import json
import io
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
from lrs import load_json, load_yaml, sha256_file  # noqa: E402
from catalog_rules import (  # noqa: E402
    check_artifact,
    check_catalog,
    check_dist_records_match_catalog,
    is_placeholder_url,
)

SPEC = ROOT / "spec"
DIST = ROOT / "dist"

RELEASE_TAG_RE = re.compile(r"/releases/download/([^/]+)/([^/]+)$")


def make_tmpdir() -> Path:
    """Create a test temp directory that also works on Android/Termux.

    ``TMPDIR`` may be unset, stale, or non-writable. Try it, then the platform
    temp directory, and fall back to the repository-local build directory.
    """
    candidates = [os.environ.get("TMPDIR"), tempfile.gettempdir(), str(ROOT / "build" / "tmp")]
    for candidate in candidates:
        if not candidate:
            continue
        try:
            Path(candidate).mkdir(parents=True, exist_ok=True)
            return Path(tempfile.mkdtemp(prefix="lrs-test-", dir=candidate))
        except OSError:
            continue
    raise RuntimeError("no writable temporary directory")


def validate_schema(instance, schema_name: str) -> list[str]:
    try:
        import jsonschema
    except ImportError:
        return []
    schema = load_json(SPEC / schema_name)
    validator = jsonschema.Draft202012Validator(schema)
    return [
        f"{'/'.join(str(p) for p in err.path) or '<root>'}: {err.message}"
        for err in sorted(validator.iter_errors(instance), key=lambda e: list(e.path))
    ]


class SchemaTests(unittest.TestCase):
    def test_schemas_parse(self):
        for path in sorted(SPEC.glob("*.json")):
            with self.subTest(path=path.name):
                load_json(path)

    def test_catalog_validates(self):
        catalog = load_json(ROOT / "catalog/catalog.json")
        errors = validate_schema(catalog, "lrs-catalog.schema.json")
        self.assertEqual(errors, [], "\n".join(errors))

    def test_recipes_validate(self):
        for recipe_path in sorted((ROOT / "recipes").rglob("recipe.yaml")):
            with self.subTest(recipe=str(recipe_path.relative_to(ROOT))):
                recipe = load_yaml(recipe_path)
                errors = validate_schema(recipe, "lrs-recipe.schema.json")
                self.assertEqual(errors, [], "\n".join(errors))
                self.assertEqual(recipe["architecture"], "arm64")
                packages = []
                for line in (recipe_path.parent / recipe["package_manifest"]).read_text().splitlines():
                    line = line.strip()
                    if line and not line.startswith("#"):
                        packages.append(line)
                self.assertEqual(recipe["builder"]["include"], packages)
                self.assertTrue((recipe_path.parent / recipe["metadata"]).is_file())

    def test_catalog_rules(self):
        catalog = load_json(ROOT / "catalog/catalog.json")
        seen = set()

        def version_tuple(value: str) -> tuple[int, ...]:
            return tuple(int(part) if part.isdigit() else -1 for part in value.split("."))

        supported_app_version = version_tuple("0.2.0")
        for artifact in catalog.get("artifacts", []):
            aid = artifact["artifact_id"]
            self.assertNotIn(aid, seen)
            seen.add(aid)
            self.assertEqual(artifact["architecture"], "arm64")
            self.assertTrue(artifact["artifact"]["url"].startswith("https://"))
            self.assertRegex(artifact["artifact"]["sha256"], r"^[a-f0-9]{64}$")
            self.assertLess(artifact["artifact"]["size_bytes"], 2 * 1024**3)
            self.assertNotIn("arm64-v8a", json.dumps(artifact))
            # Extraction semantics the current app applies. An artifact that
            # needs a different shape must not be published as installable.
            self.assertIn(artifact["artifact"]["format"], ("tar.xz", "tar.zst"))
            self.assertEqual(artifact["artifact"]["strip_components"], 0)
            self.assertIn(artifact["artifact"]["archive_root"], (".", "./"))
            declaration = artifact["linexa"]
            self.assertTrue(declaration["checksum_required"])
            self.assertEqual(declaration["metadata_path"], ".linexa.yaml")
            version = version_tuple(declaration["min_app_version"])
            width = max(len(version), len(supported_app_version))
            padded = version + (-1,) * (width - len(version))
            supported = supported_app_version + (-1,) * (width - len(supported_app_version))
            self.assertLessEqual(
                padded,
                supported,
                f"{aid} requires a newer app than docs/APP_INTEGRATION.md documents",
            )
            if artifact["channel"] == "stable":
                self.assertIn(artifact["compatibility"], ("linexa-compatible", "device-verified"))
                self.assertFalse(artifact["deprecated"])
            if artifact["compatibility"] == "device-verified":
                self.assertTrue(artifact["verified_devices"])
            if artifact["deprecated"]:
                self.assertIn("deprecated_at", artifact)
                self.assertIn("replaced_by", artifact)

    def test_metadata_files_parse(self):
        for metadata_path in sorted((ROOT / "recipes").rglob("linexa.yaml")):
            with self.subTest(metadata=str(metadata_path.relative_to(ROOT))):
                doc = load_yaml(metadata_path)
                self.assertIsInstance(doc, dict)
                linexa = doc.get("linexa")
                self.assertIsInstance(linexa, dict)
                self.assertIn(linexa.get("schema_version"), (1, 2))
                self.assertEqual(linexa.get("architecture"), "arm64")
                self.assertEqual(
                    metadata_path.parent.parent.name,
                    linexa["distro"]["id"],
                    "recipe directory must match distro.id",
                )


class PublicationRecordTests(unittest.TestCase):
    """Pins the published records, the generated catalog, and the release shape."""

    def setUp(self):
        self.catalog = load_json(ROOT / "catalog/catalog.json")
        self.records = {
            path.parent.name: load_json(path)
            for path in sorted(DIST.glob("*/artifact.json"))
        }

    def test_every_record_passes_the_catalog_rules(self):
        self.assertTrue(self.records, "no dist/<entry>/artifact.json records found")
        for entry, record in self.records.items():
            with self.subTest(entry=entry):
                problems = check_artifact(record, expected_entry=entry)
                self.assertEqual(problems, [], "\n".join(problems))

    def test_catalog_passes_semantic_rules_and_matches_records(self):
        problems = check_catalog(self.catalog)
        problems += check_dist_records_match_catalog(DIST, self.catalog)
        self.assertEqual(problems, [], "\n".join(problems))

    def test_catalog_is_exactly_what_the_generator_writes(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/generate_catalog.py"), "--check"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_two_debian_releases_are_independent_entries_in_one_family(self):
        entries = {record["entry_id"]: record for record in self.catalog["artifacts"]}
        self.assertIn("debian-12-bookworm", entries)
        self.assertIn("debian-13-trixie", entries)
        self.assertEqual(entries["debian-12-bookworm"]["distro"]["id"], "debian")
        self.assertEqual(entries["debian-13-trixie"]["distro"]["id"], "debian")
        self.assertNotEqual(
            entries["debian-12-bookworm"]["artifact"]["url"],
            entries["debian-13-trixie"]["artifact"]["url"],
        )
        self.assertNotEqual(
            entries["debian-12-bookworm"]["artifact_id"],
            entries["debian-13-trixie"]["artifact_id"],
        )

    def test_every_url_is_an_immutable_release_asset(self):
        tags = set()
        for record in self.catalog["artifacts"]:
            with self.subTest(entry=record.get("entry_id")):
                url = record["artifact"]["url"]
                self.assertTrue(url.startswith("https://github.com/"), url)
                self.assertFalse(is_placeholder_url(url), url)
                match = RELEASE_TAG_RE.search(url)
                self.assertIsNotNone(match, f"{url} is not a /releases/download/<tag>/<asset> URL")
                tag, asset = match.groups()
                self.assertEqual(asset, record["artifact"]["file_name"])
                self.assertRegex(tag, r"^lrs-[0-9]{4}\.[0-9]{2}\.[0-9]{2}$")
                tags.add(tag)
                for key in ("build_report_url", "sbom_url", "licenses_url"):
                    evidence_url = record["provenance"][key]
                    self.assertIn(f"/releases/download/{tag}/", evidence_url)
                    self.assertFalse(is_placeholder_url(evidence_url))
        self.assertEqual(len(tags), 1, f"entries point at several releases: {sorted(tags)}")

    def test_provenance_record_agrees_with_the_catalog_entry(self):
        for entry, record in self.records.items():
            with self.subTest(entry=entry):
                provenance = load_json(DIST / entry / "provenance.json")
                self.assertEqual(provenance["entry_id"], record["entry_id"])
                self.assertEqual(provenance["artifact_id"], record["artifact_id"])
                self.assertEqual(
                    provenance["artifact"]["sha256"], record["artifact"]["sha256"]
                )
                self.assertEqual(
                    provenance["artifact"]["size_bytes"], record["artifact"]["size_bytes"]
                )
                self.assertEqual(
                    provenance["build"]["build_id"], record["provenance"]["build_id"]
                )
                self.assertEqual(provenance["verification"]["device"], "not-run")
                self.assertEqual(
                    record["compatibility"],
                    "linexa-compatible",
                    "only a recorded device run may raise this to device-verified",
                )
                self.assertEqual(record["verified_devices"], [])

    def test_published_checksums_match_the_catalog(self):
        for entry, record in self.records.items():
            with self.subTest(entry=entry):
                sums = {}
                for line in (DIST / entry / "SHA256SUMS").read_text().splitlines():
                    digest, _, name = line.partition("  ")
                    if name:
                        sums[name] = digest
                file_name = record["artifact"]["file_name"]
                self.assertEqual(list(sums), [file_name])
                self.assertEqual(sums[file_name], record["artifact"]["sha256"])

    def test_placeholder_urls_and_duplicate_entries_are_rejected(self):
        record = json.loads(json.dumps(self.records["debian-12-bookworm"]))
        record["artifact"]["url"] = "https://example.invalid/debian-12-bookworm-arm64.tar.xz"
        problems = check_artifact(record)
        self.assertTrue(any("placeholder" in problem for problem in problems), problems)

        duplicate = json.loads(json.dumps(self.catalog))
        duplicate["artifacts"].append(json.loads(json.dumps(duplicate["artifacts"][0])))
        problems = check_catalog(duplicate)
        self.assertTrue(any("duplicate entry_id" in problem for problem in problems), problems)
        self.assertTrue(
            any("duplicate distribution release" in problem for problem in problems), problems
        )

    def test_an_entry_without_a_published_at_is_rejected(self):
        record = json.loads(json.dumps(self.records["debian-13-trixie"]))
        record.pop("published_at")
        problems = check_artifact(record)
        self.assertTrue(any("published_at" in problem for problem in problems), problems)


class ToolingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = make_tmpdir()
        self.root = self.tmp / "rootfs"
        self._make_fixture(self.root)
        self.metadata = self.tmp / "linexa.yaml"
        self.metadata.write_text(
            "linexa:\n"
            "  schema_version: 2\n"
            "  distro:\n"
            "    id: debian\n"
            "    name: Debian GNU/Linux\n"
            "    version: \"12\"\n"
            "    codename: bookworm\n"
            "  architecture: arm64\n"
            "  package_manager:\n"
            "    type: apt\n"
            "  health_check:\n"
            "    command: test -x /bin/sh\n"
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def _make_fixture(root: Path):
        for rel in ("etc", "usr/bin", "home", "root", "var/lib/dpkg", "var/log", "proc", "sys", "dev/shm", "run", "tmp"):
            (root / rel).mkdir(parents=True, exist_ok=True)
        (root / "usr/bin/sh").write_text("#!/bin/sh\n")
        os.chmod(root / "usr/bin/sh", 0o755)
        os.symlink("usr/bin", root / "bin")
        for rel in ("etc/passwd", "etc/shadow", "etc/group", "etc/gshadow"):
            (root / rel).write_text("")
        (root / "etc/machine-id").write_text("")
        (root / "var/lib/dpkg/status").write_text("")
        os.chmod(root / "tmp", 0o1777)
        (root / "usr/bin/.l2s.foo0001.0001").write_text("payload")
        os.symlink("/data/data/com.termux/files/home/projects/Rootfs/rootfs/usr/bin/.l2s.foo0001.0001", root / "usr/bin/.l2s.foo0001")
        os.symlink("/data/data/com.termux/files/home/projects/Rootfs/rootfs/usr/bin/.l2s.foo0001", root / "usr/bin/foo")
        os.symlink("/data/data/com.termux/files/home/projects/Rootfs/rootfs/usr/bin/.l2s.foo0001", root / "usr/bin/foo5.0")
        (root / "data/data/com.termux/files/home").mkdir(parents=True, exist_ok=True)

    def test_verifier_rejects_bad_runtime_layout(self):
        # /dev/shm must not be a file, and .linexa.yaml must not be a symlink.
        shutil.rmtree(self.root / "dev/shm")
        (self.root / "dev/shm").write_text("not a directory")
        (self.root / ".linexa.yaml").symlink_to("etc/passwd")

        archive = self.tmp / "bad-layout.tar.xz"
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/archive_rootfs.py"),
                str(self.root),
                str(archive),
                "--format",
                "tar.xz",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/verify_archive.py"),
                str(archive),
                "--require-runtime-dirs",
            ],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("/dev/shm", result.stderr)
        self.assertIn(".linexa.yaml", result.stderr)
        self.assertIn("expected a regular file", result.stderr)

    def test_normalize_and_archive(self):
        norm = self.tmp / "normalize.json"
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/normalize_rootfs.py"),
                str(self.root),
                "--metadata",
                str(self.metadata),
                "--remove-host-tree",
                "data",
                "--report",
                str(norm),
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertFalse((self.root / "data").exists())
        self.assertFalse((self.root / "usr/bin/.l2s.foo0001").exists())
        self.assertFalse((self.root / "usr/bin/.l2s.foo0001.0001").exists())
        self.assertTrue((self.root / "usr/bin/foo5.0").is_file())
        self.assertTrue((self.root / "usr/bin/foo").is_symlink())
        self.assertTrue((self.root / ".linexa.yaml").is_file())
        self.assertEqual(os.stat(self.root / "tmp").st_mode & 0o7777, 0o1777)

        archive = self.tmp / "fixture.tar.xz"
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/archive_rootfs.py"),
                str(self.root),
                str(archive),
                "--format",
                "tar.xz",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertTrue(archive.is_file())

        verify = self.tmp / "verify.json"
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/verify_archive.py"),
                str(archive),
                "--sha256",
                sha256_file(archive),
                "--expect-distro",
                "debian",
                "--expect-version",
                "12",
                "--json",
                str(verify),
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        report = load_json(verify)
        self.assertTrue(report["ok"])
        self.assertEqual(report["metadata"]["architecture"], "arm64")

    def test_normalize_removes_build_time_state(self):
        (self.root / "etc/shadow").write_text(
            "root:*:20797:0:99999:7:::\n"
            "daemon:*:20797:0:99999:7:::\n"
        )
        (self.root / "var/cache/apt").mkdir(parents=True, exist_ok=True)
        (self.root / "var/cache/apt/pkgcache.bin").write_bytes(b"volatile")
        (self.root / "var/cache/ldconfig").mkdir(parents=True, exist_ok=True)
        (self.root / "var/cache/ldconfig/aux-cache").write_bytes(b"volatile")

        report_path = self.tmp / "normalize-repro.json"
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/normalize_rootfs.py"),
                str(self.root),
                "--metadata",
                str(self.metadata),
                "--remove-host-tree",
                "data",
                "--report",
                str(report_path),
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertFalse((self.root / "var/cache/apt/pkgcache.bin").exists())
        self.assertFalse((self.root / "var/cache/ldconfig/aux-cache").exists())
        shadow = (self.root / "etc/shadow").read_text().splitlines()
        self.assertTrue(shadow)
        for line in shadow:
            self.assertEqual(line.split(":")[2], "0", line)
        report = load_json(report_path)
        self.assertEqual(report["shadow_dates_normalized"], 2)
        self.assertIn("var/cache/apt/pkgcache.bin", report["cache_files_removed"])
        self.assertIn("var/cache/ldconfig/aux-cache", report["cache_files_removed"])

        # Guest checks after full normalization can recreate the caches; the
        # final pre-archive pass must remove them again.
        (self.root / "var/cache/apt/pkgcache.bin").write_bytes(b"volatile again")
        (self.root / "etc/shadow").write_text("root:*:20798:0:99999:7:::\n")
        final_report = self.tmp / "final-cleanup.json"
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/normalize_rootfs.py"),
                str(self.root),
                "--reproducible-cleanup-only",
                "--report",
                str(final_report),
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertFalse((self.root / "var/cache/apt/pkgcache.bin").exists())
        self.assertEqual(
            (self.root / "etc/shadow").read_text().splitlines()[0].split(":")[2], "0"
        )
        self.assertEqual(load_json(final_report)["shadow_dates_normalized"], 1)

    @staticmethod
    def _write_archive(path: Path, payload: bytes, mtime: int = 1767225600):
        with tarfile.open(path, "w") as archive:
            info = tarfile.TarInfo("./usr/bin/sh")
            info.size = len(payload)
            info.mode = 0o755
            info.mtime = mtime
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            archive.addfile(info, io.BytesIO(payload))

    def _compare(self, left: Path, right: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts/compare_artifacts.py"), str(left), str(right)],
            capture_output=True,
            text=True,
        )

    def test_compare_artifacts_classifies_differences(self):
        same_a = self.tmp / "same-a.tar"
        same_b = self.tmp / "same-b.tar"
        self._write_archive(same_a, b"#!/bin/sh\n")
        self._write_archive(same_b, b"#!/bin/sh\n")
        result = self._compare(same_a, same_b)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("byte-identical", result.stdout)

        # Different tar header, same file contents: reproducible content, not bytes.
        metadata_b = self.tmp / "metadata-b.tar"
        self._write_archive(metadata_b, b"#!/bin/sh\n", mtime=1767225601)
        result = self._compare(same_a, metadata_b)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("same extracted content", result.stdout)

        # Different file contents: neither byte- nor content-reproducible.
        content_b = self.tmp / "content-b.tar"
        self._write_archive(content_b, b"#!/bin/sh\necho hi\n")
        result = self._compare(same_a, content_b)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("different extracted content", result.stdout)
        self.assertIn("./usr/bin/sh", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
