#!/usr/bin/env python3
"""Verify the full and Claude Directory skills against the publisher's checksum."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
FULL = Path("plugins/hermetiq/skills/hermetiq")
DIRECTORY = Path("marketplace/claude-cloud/skills/hermetiq")


def unique_keys(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("duplicate SOURCE field")
    return values


def check(root: Path) -> None:
    # Check the path components too. Checking just the leaves would allow an
    # entire skills directory to point outside the repository.
    files = []
    for base in (FULL, DIRECTORY):
        for component in (*reversed(base.parents), base):
            path = root / component
            if path.is_symlink() or not path.is_dir():
                raise ValueError(f"expected a regular directory at {component}")
        expected = {"SKILL.md"}
        if base == FULL:
            expected.update({"SOURCE", "references"})
        if {entry.name for entry in (root / base).iterdir()} != expected:
            raise ValueError(f"missing or unexpected files in {base}")
        files.append(base / "SKILL.md")

    references = root / FULL / "references"
    if references.is_symlink() or not references.is_dir():
        raise ValueError("expected a regular references directory")
    entries = list(references.iterdir())
    if not entries or any(
        not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*\.md", path.name)
        for path in entries
    ):
        raise ValueError("expected Markdown files in references")
    files.extend(path.relative_to(root) for path in entries)
    for relative in [*files, FULL / "SOURCE"]:
        path = root / relative
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"expected a regular file at {relative}")

    source = json.loads(
        (root / FULL / "SOURCE").read_text(encoding="utf-8"),
        object_pairs_hook=unique_keys,
    )
    if not isinstance(source, dict) or source.keys() != {"revision", "sha256"}:
        raise ValueError("SOURCE must contain only revision and sha256")
    for field, length in (("revision", 40), ("sha256", 64)):
        value = source[field]
        if not isinstance(value, str) or not re.fullmatch(rf"[0-9a-f]{{{length}}}", value):
            raise ValueError(f"invalid {field} in SOURCE")

    bundle = hashlib.sha256()
    for relative in sorted(files, key=Path.as_posix):
        digest = hashlib.sha256((root / relative).read_bytes()).hexdigest()
        bundle.update(f"{digest}  {relative.as_posix()}\n".encode())
    if bundle.hexdigest() != source["sha256"]:
        raise ValueError("published skill checksum differs from SOURCE")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="plugin checkout or archive")
    args = parser.parse_args()
    try:
        check(args.root)
    except (OSError, ValueError) as error:
        print(
            f"error: {error}. Edit the upstream Hermetiq skill source and republish both bundles.",
            file=sys.stderr,
        )
        return 1
    print("Both skill bundles match SOURCE.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
