#!/usr/bin/env python3
"""Change the image in exactly one Taskflow Kustomize overlay."""

import argparse
import re
from pathlib import Path

IMAGE_FIELDS = re.compile(
    r"(?m)(?<=^  - name: taskflow\n)"
    r"    newName: (?P<name>[^\s]+)\n"
    r"    (?P<key>newTag|digest): (?P<version>[^\s]+)$"
)
GHCR = re.compile(r"ghcr\.io/[a-z0-9_.-]+/[a-z0-9_.-]+@sha256:[a-f0-9]{64}")
LOCAL_TAG = re.compile(r"taskflow:demo-[a-f0-9]{64}")


def image_match(root, environment):
    path = root / "gitops" / "overlays" / environment / "kustomization.yaml"
    content = path.read_text()
    matches = list(IMAGE_FIELDS.finditer(content))
    if len(matches) != 1:
        raise SystemExit(f"Expected exactly one Taskflow image in {path}")
    return path, content, matches[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "operation", choices=["staging", "production", "demo", "read-staging"]
    )
    parser.add_argument("image", nargs="?")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    if args.operation == "read-staging":
        _, _, match = image_match(args.root, "staging")
        delimiter = "@" if match["key"] == "digest" else ":"
        print(f"{match['name']}{delimiter}{match['version']}")
        return
    if args.operation == "demo":
        if not args.image or not LOCAL_TAG.fullmatch(args.image):
            parser.error("Expected taskflow:demo-<64-character Docker image ID>")
        name, version = args.image.split(":")
        environment, key = "staging", "newTag"
    else:
        if not args.image or not GHCR.fullmatch(args.image):
            parser.error("Expected an immutable ghcr.io/OWNER/IMAGE@sha256:... reference")
        name, version = args.image.split("@")
        environment, key = args.operation, "digest"
        if environment == "production":
            _, _, staged = image_match(args.root, "staging")
            if staged["key"] != "digest" or (name, version) != (
                staged["name"],
                staged["version"],
            ):
                parser.error(
                    "Production promotion must match the currently staged image digest"
                )
    path, content, match = image_match(args.root, environment)
    replacement = f"    newName: {name}\n    {key}: {version}"
    path.write_text(content[: match.start()] + replacement + content[match.end() :])


if __name__ == "__main__":
    main()
