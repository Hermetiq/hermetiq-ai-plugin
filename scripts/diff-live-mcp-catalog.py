#!/usr/bin/env python3
"""Compare a live MCP server's lists with a server catalog export.

The live export is one JSON object holding the results of the server's
tools/list, prompts/list, resources/list and resources/templates/list calls
under the keys tools, prompts, resources and resource_templates.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any


SCRIPTS = Path(__file__).resolve().parent
KINDS = (
    ("tools", "name"),
    ("prompts", "name"),
    ("resources", "uri"),
    ("resource_templates", "uriTemplate"),
)
MAX_DETAILS = 12


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-catalog", type=Path, required=True)
    parser.add_argument(
        "--server-catalog",
        type=Path,
        required=True,
        help="uncompressed server catalog export, or the expanded bundled fixture",
    )
    parser.add_argument(
        "--server-source",
        type=Path,
        action="append",
        default=[],
        help=(
            "server source file that registers tools the catalog leaves out; "
            "repeat for several files"
        ),
    )
    parser.add_argument(
        "--neutral-ci-examples",
        action="store_true",
        help=(
            "apply the sync script's neutral CI examples to the live export, "
            "to compare it with the bundled fixture"
        ),
    )
    return parser.parse_args()


def public_catalog_bytes(data: bytes) -> bytes:
    spec = importlib.util.spec_from_file_location(
        "sync_mcp_catalog", SCRIPTS / "sync-mcp-catalog.py"
    )
    if spec is None or spec.loader is None:
        raise ValueError("cannot load scripts/sync-mcp-catalog.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.public_catalog_bytes(data)


def load_json(path: Path, neutral: bool = False) -> dict[str, Any]:
    try:
        data = path.read_bytes()
        if neutral:
            data = public_catalog_bytes(data)
        value = json.loads(data)
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot read {path}: {error}") from error
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return value


def entries(document: dict[str, Any], kind: str, key: str) -> dict[str, Any]:
    values = document.get(kind)
    if values is None and kind == "resource_templates":
        values = document.get("resourceTemplates")
    return {entry[key]: entry for entry in values or []}


def differences(live: Any, source: Any, path: str = "") -> list[str]:
    """Name every leaf at which the two values differ."""
    if isinstance(live, dict) and isinstance(source, dict):
        found: list[str] = []
        for key in sorted(set(live) | set(source)):
            if key not in live:
                found.append(f"{path}.{key}: missing from the live server")
            elif key not in source:
                found.append(f"{path}.{key}: missing from the catalog")
            else:
                found.extend(differences(live[key], source[key], f"{path}.{key}"))
        return found
    if isinstance(live, list) and isinstance(source, list):
        if len(live) != len(source):
            return [f"{path}: {len(live)} live entries, {len(source)} in the catalog"]
        return [
            item
            for index, pair in enumerate(zip(live, source))
            for item in differences(pair[0], pair[1], f"{path}[{index}]")
        ]
    if live == source:
        return []
    return [f"{path}: live {str(live)[:160]!r}, catalog {str(source)[:160]!r}"]


def source_differences(tool: dict[str, Any], source: str, joined: str) -> list[str]:
    """Check one tool the catalog leaves out against the server source text."""
    found = []
    if f'"{tool["name"]}"' not in source:
        found.append("name is not registered in the server source")
    if tool.get("description", "") not in joined:
        found.append("description differs from the server source")
    properties = (tool.get("inputSchema") or {}).get("properties") or {}
    for name, schema in sorted(properties.items()):
        if f'json:"{name}' not in source:
            found.append(f"parameter {name} is not in the server source")
        description = schema.get("description")
        if description and description not in joined:
            found.append(f"parameter {name} description differs from the server source")
    return found


def main() -> int:
    args = parse_args()
    try:
        live = load_json(args.live_catalog, neutral=args.neutral_ci_examples)
        catalog = load_json(args.server_catalog)
        source = "\n".join(
            path.read_text(encoding="utf-8") for path in args.server_source
        )
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    # Go splits long descriptions across adjacent string literals.
    joined = re.sub(r'"\s*\+\s*"', "", source)

    errors: list[str] = []
    unchecked: list[str] = []
    for kind, key in KINDS:
        live_entries = entries(live, kind, key)
        catalog_entries = entries(catalog, kind, key)
        identical = 0
        for name in sorted(set(live_entries) & set(catalog_entries)):
            found = differences(live_entries[name], catalog_entries[name])
            if not found:
                identical += 1
                continue
            errors.extend(f"{kind} {name}{item}" for item in found[:MAX_DETAILS])
            if len(found) > MAX_DETAILS:
                errors.append(
                    f"{kind} {name}: {len(found) - MAX_DETAILS} more differences"
                )
        for name in sorted(set(catalog_entries) - set(live_entries)):
            errors.append(f"{kind} {name}: in the catalog but not on the live server")
        live_only = sorted(set(live_entries) - set(catalog_entries))
        for name in live_only:
            if kind != "tools":
                errors.append(f"{kind} {name}: on the live server but not in the catalog")
            elif not args.server_source:
                unchecked.append(name)
            else:
                errors.extend(
                    f"tools {name}: {item}"
                    for item in source_differences(live_entries[name], source, joined)
                )
        print(
            f"{kind}: {len(live_entries)} live, {len(catalog_entries)} in the catalog, "
            f"{identical} identical, {len(live_only)} live only"
        )

    if unchecked:
        print(
            "NOTE: live tools outside the catalog were not compared; pass "
            f"--server-source to check them: {', '.join(unchecked)}"
        )
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("PASS: every catalog entry matches the live server")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
