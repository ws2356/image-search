#!/usr/bin/env python3
"""Bump SnapGet Android and iOS versions without coupling their version histories."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ANDROID_MANIFEST = ROOT / "apps/mobile/src/manifest.json"
IOS_PROJECT = ROOT / "native/ios/SnapGet.xcodeproj/project.pbxproj"
IOS_GENERATOR = ROOT / "scripts/ios-project.py"
VERSION_RE = re.compile(r"^([0-9]+)\.([0-9]+)\.([0-9]+)$")


def bump_semver(version: str, part: str) -> str:
    match = VERSION_RE.fullmatch(version)
    if not match:
        raise ValueError(f"Unsupported version '{version}'; expected X.Y.Z.")

    major, minor, patch = map(int, match.groups())
    if part == "major":
        major, minor, patch = major + 1, 0, 0
    elif part == "minor":
        minor, patch = minor + 1, 0
    else:
        patch += 1
    return f"{major}.{minor}.{patch}"


def next_build(value: object, label: str) -> str:
    text = str(value)
    if not text.isdigit():
        raise ValueError(f"Unsupported {label} '{text}'; expected a non-negative integer.")
    return str(int(text) + 1)


def update_android(part: str) -> tuple[str, str]:
    manifest = json.loads(ANDROID_MANIFEST.read_text(encoding="utf-8"))
    old_version = manifest.get("versionName")
    old_build = manifest.get("versionCode")
    if not isinstance(old_version, str):
        raise ValueError("Android manifest versionName must be a string.")
    version = bump_semver(old_version, part)
    build = next_build(old_build, "Android versionCode")

    manifest["versionName"] = version
    manifest["versionCode"] = build
    ANDROID_MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return version, build


def read_unique_pbx_value(content: str, key: str) -> str:
    values = re.findall(rf'"{re.escape(key)}"\s*=\s*"([^"]+)"\s*;', content)
    unique = set(values)
    if len(unique) != 1:
        raise ValueError(f"Expected one consistent {key} in {IOS_PROJECT}; found {sorted(unique)}.")
    return values[0]


def replace_pbx_value(content: str, key: str, value: str) -> str:
    updated, count = re.subn(
        rf'("{re.escape(key)}"\s*=\s*")[^"]+("\s*;)',
        rf"\g<1>{value}\g<2>",
        content,
    )
    if count == 0:
        raise ValueError(f"Could not update {key} in {IOS_PROJECT}.")
    return updated


def update_ios(part: str) -> tuple[str, str]:
    project = IOS_PROJECT.read_text(encoding="utf-8")
    old_version = read_unique_pbx_value(project, "MARKETING_VERSION")
    old_build = read_unique_pbx_value(project, "CURRENT_PROJECT_VERSION")
    version = bump_semver(old_version, part)
    build = next_build(old_build, "iOS CURRENT_PROJECT_VERSION")

    generator = IOS_GENERATOR.read_text(encoding="utf-8")
    version_pattern = r'("MARKETING_VERSION":\s*")[^"]+(")'
    build_pattern = r'("CURRENT_PROJECT_VERSION":\s*")[^"]+(")'
    updated_generator, version_count = re.subn(
        version_pattern, rf"\g<1>{version}\g<2>", generator
    )
    updated_generator, build_count = re.subn(
        build_pattern, rf"\g<1>{build}\g<2>", updated_generator
    )
    if version_count != 1 or build_count != 1:
        raise ValueError(
            f"Expected one iOS version/build setting in {IOS_GENERATOR}; "
            f"found {version_count} version and {build_count} build settings."
        )

    project = replace_pbx_value(project, "MARKETING_VERSION", version)
    project = replace_pbx_value(project, "CURRENT_PROJECT_VERSION", build)
    IOS_PROJECT.write_text(project, encoding="utf-8")
    IOS_GENERATOR.write_text(updated_generator, encoding="utf-8")
    return version, build


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Bump SnapGet semantic version and build number."
    )
    version_group = parser.add_mutually_exclusive_group(required=True)
    for part in ("major", "minor", "patch"):
        version_group.add_argument(f"--{part}", dest="part", action="store_const", const=part)
    parser.add_argument(
        "--platform",
        choices=("all", "android", "ios"),
        default="all",
        help="Platform to bump; each platform uses its own current version (default: all).",
    )
    parser.add_argument(
        "--no-commit",
        action="store_true",
        help="Update version files without creating a git commit.",
    )
    args = parser.parse_args()

    try:
        changed: list[Path] = []
        results: list[tuple[str, str, str]] = []
        if args.platform in ("all", "android"):
            version, build = update_android(args.part)
            changed.append(ANDROID_MANIFEST)
            results.append(("Android", version, build))
        if args.platform in ("all", "ios"):
            version, build = update_ios(args.part)
            changed.extend((IOS_PROJECT, IOS_GENERATOR))
            results.append(("iOS", version, build))
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    for platform, version, build in results:
        print(f"{platform}: {version} (build {build})")

    no_commit = args.no_commit or os.environ.get("NO_COMMIT") == "1"
    if no_commit:
        print("Version files updated without committing.")
        return 0

    relative_paths = [str(path.relative_to(ROOT)) for path in changed]
    try:
        subprocess.run(["git", "add", "--", *relative_paths], cwd=ROOT, check=True)
        message = "Bump SnapGet " + " and ".join(name.lower() for name, _, _ in results)
        detail = ", ".join(f"{name} {version} (build {build})" for name, version, build in results)
        subprocess.run(
            ["git", "commit", "-m", f"{message}: {detail} [LLM(s): gpt-6]", "--", *relative_paths],
            cwd=ROOT,
            check=True,
        )
    except subprocess.CalledProcessError as error:
        print(f"Error: git command failed with exit code {error.returncode}.", file=sys.stderr)
        return error.returncode or 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
