#!/usr/bin/env python3
"""Check the repository package with the real Codex app-server loader.

This reads and installs the package in a disposable profile without initiating OAuth.
"""
import argparse
import json
import os
from pathlib import Path
import queue
import subprocess
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]


def check(codex: str, root: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="hermetiq-codex-check-") as test_codex_home, \
            tempfile.TemporaryFile(mode="w+") as errors:
        process = subprocess.Popen(
            [codex, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=errors, text=True,
            env={**os.environ, "CODEX_HOME": test_codex_home},
        )
        messages = queue.Queue()

        def read_messages():
            for line in process.stdout:
                messages.put(json.loads(line))
            messages.put(None)

        reader = threading.Thread(target=read_messages, daemon=True)
        reader.start()

        def send(message):
            process.stdin.write(json.dumps(message) + "\n")
            process.stdin.flush()

        def response(request_id):
            while True:
                message = messages.get(timeout=30)
                if message is None:
                    errors.seek(0)
                    raise RuntimeError(f"Codex exited before replying: {errors.read()}")
                if message.get("id") == request_id:
                    if "error" in message:
                        raise RuntimeError(message["error"])
                    return message["result"]

        try:
            send({"id": 1, "method": "initialize", "params": {
                "clientInfo": {"name": "hermetiq-package-check", "version": "1.0"},
                "capabilities": {"experimentalApi": True},
            }})
            client = response(1)["userAgent"]
            send({"method": "initialized"})
            send({"id": 2, "method": "plugin/read", "params": {
                "pluginName": "hermetiq",
                "marketplacePath": str(root.resolve() / ".agents/plugins/marketplace.json"),
            }})
            plugin = response(2)["plugin"]
            if plugin["mcpServers"] != ["hermetiq"]:
                raise RuntimeError(f"Codex dropped the Hermetiq MCP connection: {plugin['mcpServers']}")
            skills = {skill["name"] for skill in plugin["skills"]}
            if skills != {"hermetiq:hermetiq", "hermetiq:on-prem-gke-install"}:
                raise RuntimeError(f"Codex did not load both packaged skills: {skills}")
            params = {
                "pluginName": "hermetiq",
                "marketplacePath": str(root.resolve() / ".agents/plugins/marketplace.json"),
            }
            send({"id": 3, "method": "plugin/install", "params": params})
            response(3)
            send({"id": 4, "method": "plugin/read", "params": params})
            installed = response(4)["plugin"]
            if not installed["summary"]["installed"] or installed["mcpServers"] != ["hermetiq"]:
                raise RuntimeError("Fresh Codex installation did not retain the MCP connection")
            print(f"PASS: Codex installs Hermetiq MCP and both skills ({client})")
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            reader.join(timeout=5)
            process.stdin.close()
            process.stdout.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", default="codex", help="Codex executable to inspect the package")
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository checkout to inspect")
    args = parser.parse_args()
    check(args.codex, args.root)
