#!/usr/bin/env python3
"""Build the OpenAI submission ZIP from the shared plugin and host metadata."""
import argparse
import json
from pathlib import Path
import zipfile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def validate_oauth(mcp: dict) -> None:
    """Catch incomplete public-submission settings before the portal upload."""
    auth = mcp["mcpServers"]["hermetiq"]["extensions"]["com.openai"]["auth"]
    if auth.get("type") != "oauth" or auth.get("client") != {"mode": "dcr"}:
        raise ValueError("Hermetiq Cloud requires OAuth with dynamic registration")
    for field in ("authorizationUrl", "tokenUrl", "registrationUrl"):
        url = urlsplit(auth.get(field, ""))
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            raise ValueError(f"OAuth {field} must be a public HTTPS endpoint")


def repo_package_files(root: Path) -> dict[str, bytes]:
    """Generate Codex runtime files separately from submission-only OAuth metadata."""
    metadata = root / "marketplace/openai"
    mcp = json.loads((metadata / "mcp.json").read_text())
    # Codex rejects server-level extensions and drops the entire connection.
    # Repository installs use the server's standard OAuth discovery instead;
    # the public submission ZIP still needs the explicit OpenAI auth settings.
    for server in mcp["mcpServers"].values():
        server.pop("extensions", None)
    return {
        "plugin.json": (metadata / "plugin.json").read_bytes(),
        "mcp.json": (json.dumps(mcp, indent=2) + "\n").encode(),
    }


def sync_repo_package(root: Path = ROOT) -> None:
    """Generate the portable entry points beside the shared skills/assets."""
    for name, content in repo_package_files(root).items():
        (root / "plugins/hermetiq" / name).write_bytes(content)


def build(output: Path, root: Path = ROOT) -> None:
    shared = root / "plugins/hermetiq"
    metadata = root / "marketplace/openai"
    manifest = json.loads((metadata / "plugin.json").read_text())
    runtime = json.loads((shared / ".claude-plugin/plugin.json").read_text())
    if manifest["version"] != runtime["version"]:
        raise ValueError("OpenAI and Claude plugin versions must match")
    validate_oauth(json.loads((metadata / "mcp.json").read_text()))
    files = {}
    for name, content in repo_package_files(root).items():
        if (shared / name).read_bytes() != content:
            raise ValueError(f"Stale repository {name}; run --sync-repo-package")
        files[name] = metadata / name
    for name in ("LICENSE", "README.md"):
        files[name] = shared / name
    for directory in ("skills", "assets"):
        for path in sorted((shared / directory).rglob("*")):
            if path.is_symlink():
                raise ValueError(f"Package contains a symlink: {path}")
            if path.is_file() and not {"evals", "__pycache__"}.intersection(path.parts):
                files[path.relative_to(shared).as_posix()] = path
    for key in ("logo", "composerIcon"):
        name = manifest["extensions"]["com.openai"]["interface"][key].removeprefix("./")
        if name not in files:
            raise ValueError(f"Missing packaged icon: {name}")
    output = output.resolve()
    if output in (path.resolve() for path in files.values()):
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
    parser.add_argument("--sync-repo-package", action="store_true",
                        help="Refresh repository plugin entry points from OpenAI metadata")
    args = parser.parse_args()
    if args.sync_repo_package:
        sync_repo_package()
    build(args.output)
