#!/usr/bin/env python3
"""Build the OpenAI submission ZIP from the shared plugin and host metadata."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def build(output: Path, root: Path = ROOT) -> None:
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/check-skill-source.py"), "--root", str(root)],
        check=True,
    )
    shared = root / "plugins/hermetiq"
    metadata = root / "marketplace/openai"
    manifest = json.loads((metadata / "plugin.json").read_text())
    runtime = json.loads((shared / ".claude-plugin/plugin.json").read_text())
    if manifest["version"] != runtime["version"]:
        raise ValueError("OpenAI and Claude plugin versions must match")
    files = {}
    for name in ("plugin.json", "mcp.json"):
        files[name] = metadata / name
    for name in ("LICENSE", "README.md"):
        files[name] = shared / name
    for directory in ("skills/hermetiq", "assets"):
        for path in sorted((shared / directory).rglob("*")):
            if path.is_symlink():
                raise ValueError(f"Package contains a symlink: {path}")
            if path.is_file() and path.name != "SOURCE":
                files[path.relative_to(shared).as_posix()] = path
    for key in ("logo", "composerIcon"):
        name = manifest["extensions"]["com.openai"]["interface"][key].removeprefix("./")
        if name not in files:
            raise ValueError(f"Missing packaged icon: {name}")
    output = output.resolve()
    if output == (shared / "skills/hermetiq/SOURCE").resolve() or output in (
        path.resolve() for path in files.values()
    ):
        raise ValueError("Output must not overwrite a source file")
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, path in sorted(files.items()):
            if path.is_symlink():
                raise ValueError(f"Package contains a symlink: {path}")
            archive.writestr(name, path.read_bytes())
    print(f"Built {output.name}: {len(files)} files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    build(parser.parse_args().output)
