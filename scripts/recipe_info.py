#!/usr/bin/env python3
"""Print recipe fields as shell assignments for build_debian.sh."""
from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from lrs import ROOT, die, load_yaml, parse_packages  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("recipe", type=Path)
    args = parser.parse_args()

    recipe = load_yaml(args.recipe)
    if recipe.get("schema_version") != "lrs-recipe/1":
        die(f"unsupported recipe schema: {recipe.get('schema_version')}")
    if recipe.get("builder", {}).get("type") != "debootstrap":
        die("recipe builder must be debootstrap")

    packages_path = args.recipe.parent / recipe["package_manifest"]
    packages = parse_packages(packages_path)
    include = recipe["builder"].get("include") or packages
    if list(include) != packages:
        die(
            "recipe builder.include does not match package_manifest: "
            f"{include} != {packages}"
        )

    metadata = args.recipe.parent / recipe["metadata"]
    values = {
        "RECIPE_ID": recipe["id"],
        "DISTRO_ID": recipe["distro"]["id"],
        "DISTRO_NAME": recipe["distro"]["name"],
        "DISTRO_VERSION": recipe["distro"]["version"],
        "CODENAME": recipe["distro"].get("codename", ""),
        "LRS_ARCH": recipe["architecture"],
        "BUILDER_VERSION": recipe["builder"]["version"],
        "SUITE": recipe["builder"]["suite"],
        "MIRROR": recipe["builder"]["mirror"],
        "VARIANT": recipe["builder"]["variant"],
        "PACKAGES": ",".join(packages),
        "KEYRING_PACKAGE": recipe["builder"].get("keyring_package", "debian-archive-keyring"),
        "KEYRING_VERSION": recipe["builder"].get("keyring_version", ""),
        "METADATA_PATH": str(metadata.resolve()),
        "ARCHIVE_FORMAT": recipe["archive"]["format"],
        "COMPRESSION_PROGRAM": recipe["archive"]["compression"]["program"],
        "COMPRESSION_LEVEL": str(recipe["archive"]["compression"]["level"]),
        "OUTPUT_NAME": recipe["output"]["name"],
        "OUTPUT_CHANNEL": recipe["output"]["channel"],
        "MIN_COMPAT": recipe["test_profile"]["minimum_compatibility"],
        "HEALTH_CHECK": recipe["test_profile"].get("health_check", ""),
        "RECIPE_REL": str(args.recipe.resolve().relative_to(ROOT)),
        "EXTRA_REMOVE": " ".join(recipe["normalization"].get("extra_remove_paths", [])),
    }
    for key, value in values.items():
        print(f"{key}={shlex.quote(str(value))}")


if __name__ == "__main__":
    main()
