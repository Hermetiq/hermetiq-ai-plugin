#!/usr/bin/env python3

from __future__ import annotations

import gzip
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SYNC = REPO_ROOT / "scripts" / "sync-mcp-catalog.py"


class CatalogSyncTest(unittest.TestCase):
    def test_public_export_preserves_contract_and_verifiable_provenance(self) -> None:
        description = "optional CI pipeline slug filter (e.g. internal-builds)"
        server = {
            "server": "hermetiq",
            "version": "1.0.0",
            "tools": [{
                "name": "get_builds",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "pipeline": {
                            "type": "string",
                            "description": description,
                            "enum": ["internal-builds", description],
                        },
                        "step": {
                            "type": "string",
                            "description": "optional CI step key filter (e.g. internal-step)",
                            "enum": ["internal-step"],
                        },
                    },
                },
            }],
        }
        with tempfile.TemporaryDirectory(prefix="hermetiq-catalog-sync-") as directory:
            root = Path(directory)
            source = root / "export.json"
            compact = root / "compact.json"
            bundled = root / "server.json.gz"
            provenance_path = root / "provenance.json"
            source.write_text(json.dumps(server, indent=2), encoding="utf-8")
            compact.write_text(json.dumps({
                "allowlist": {"externalMcpTools": ["external_tool"]}
            }), encoding="utf-8")
            command = [
                sys.executable, str(SYNC),
                "--server-catalog", str(source),
                "--source-revision", "release-revision",
                "--output", str(compact),
                "--server-output", str(bundled),
                "--provenance-output", str(provenance_path),
            ]
            subprocess.run(command, check=True, capture_output=True, text=True)
            bundled_bytes = bundled.read_bytes()
            public_bytes = gzip.decompress(bundled_bytes)
            public = json.loads(public_bytes)
            provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
            snapshot = json.loads(compact.read_text(encoding="utf-8"))

            expected = json.loads(json.dumps(server))
            expected["tools"][0]["inputSchema"]["properties"]["pipeline"]["description"] = (
                "optional CI pipeline slug filter (e.g. build-and-test)"
            )
            expected["tools"][0]["inputSchema"]["properties"]["step"]["description"] = (
                "optional CI step key filter (e.g. integration-tests)"
            )
            self.assertEqual(public, expected)
            self.assertEqual(provenance["sha256"], hashlib.sha256(public_bytes).hexdigest())
            self.assertEqual(provenance["sourceRevision"], "release-revision")
            self.assertEqual(snapshot["sourceRevision"], provenance["sourceRevision"])
            self.assertEqual(snapshot["source"], provenance["source"])
            self.assertEqual(snapshot["tools"], ["get_builds"])
            self.assertEqual(snapshot["allowlist"]["externalMcpTools"], ["external_tool"])

            subprocess.run(command, check=True, capture_output=True, text=True)
            self.assertEqual(bundled.read_bytes(), bundled_bytes)


if __name__ == "__main__":
    unittest.main()
