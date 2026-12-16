#!/usr/bin/env python3

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
DIFF = REPO_ROOT / "scripts" / "diff-live-mcp-catalog.py"

CATALOG = {
    "server": "hermetiq",
    "version": "1.0.0",
    "tools": [{
        "name": "get_builds",
        "description": "List builds.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "pipeline": {
                    "type": "string",
                    "description": "optional CI pipeline slug filter (e.g. build-and-test)",
                },
            },
        },
        "outputSchema": {"type": "object", "properties": {"builds": {"type": "array"}}},
        "annotations": {"readOnlyHint": True},
    }],
    "prompts": [{"name": "analyze_build", "arguments": [{"name": "build_id"}]}],
    "resources": [{"uri": "guide://storage", "name": "storage"}],
    "resource_templates": [{"uriTemplate": "schema://{service}", "name": "schema"}],
}
EXTRA_TOOL = {
    "name": "check_health",
    "description": "Run a health check and save the result as a shared record.",
    "inputSchema": {
        "type": "object",
        "properties": {
            "request_key": {"type": "string", "description": "unique key for this check"},
        },
    },
}
GO_SOURCE = '''
const toolCheckHealth = "check_health"
type input struct {
	RequestKey string `json:"request_key" jsonschema:"unique key for this check"`
}
var description = "Run a health check and save " +
	"the result as a shared record."
'''


class LiveCatalogDiffTest(unittest.TestCase):
    def run_diff(self, live: dict, *extra: str, source: str | None = None):
        with tempfile.TemporaryDirectory(prefix="hermetiq-live-diff-") as directory:
            root = Path(directory)
            (root / "live.json").write_text(json.dumps(live), encoding="utf-8")
            (root / "catalog.json").write_text(json.dumps(CATALOG), encoding="utf-8")
            command = [
                sys.executable, str(DIFF),
                "--live-catalog", str(root / "live.json"),
                "--server-catalog", str(root / "catalog.json"),
                *extra,
            ]
            if source is not None:
                (root / "tools.go").write_text(source, encoding="utf-8")
                command += ["--server-source", str(root / "tools.go")]
            return subprocess.run(command, capture_output=True, text=True)

    def test_identical_lists_pass(self) -> None:
        live = copy.deepcopy(CATALOG)
        live["resourceTemplates"] = live.pop("resource_templates")
        result = self.run_diff(live)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("tools: 1 live, 1 in the catalog, 1 identical, 0 live only", result.stdout)
        self.assertIn("resource_templates: 1 live, 1 in the catalog, 1 identical", result.stdout)
        self.assertIn("PASS", result.stdout)

    def test_every_compared_field_is_reported_by_path(self) -> None:
        live = copy.deepcopy(CATALOG)
        tool = live["tools"][0]
        tool["description"] = "List recent builds."
        tool["inputSchema"]["properties"]["limit"] = {"type": "integer"}
        del tool["outputSchema"]["properties"]["builds"]
        tool["annotations"]["readOnlyHint"] = False
        live["prompts"][0]["arguments"].append({"name": "branch"})
        result = self.run_diff(live)
        self.assertEqual(result.returncode, 1)
        self.assertIn("tools get_builds.description: live 'List recent builds.'", result.stderr)
        self.assertIn(
            "tools get_builds.inputSchema.properties.limit: missing from the catalog",
            result.stderr,
        )
        self.assertIn(
            "tools get_builds.outputSchema.properties.builds: missing from the live server",
            result.stderr,
        )
        self.assertIn("tools get_builds.annotations.readOnlyHint", result.stderr)
        self.assertIn("prompts analyze_build.arguments: 2 live entries, 1 in the catalog", result.stderr)

    def test_missing_and_unexpected_entries_fail(self) -> None:
        live = copy.deepcopy(CATALOG)
        live["tools"] = []
        live["prompts"].append({"name": "new_prompt"})
        result = self.run_diff(live)
        self.assertEqual(result.returncode, 1)
        self.assertIn("tools get_builds: in the catalog but not on the live server", result.stderr)
        self.assertIn("prompts new_prompt: on the live server but not in the catalog", result.stderr)

    def test_live_only_tools_are_checked_against_server_source(self) -> None:
        live = copy.deepcopy(CATALOG)
        live["tools"].append(copy.deepcopy(EXTRA_TOOL))

        unchecked = self.run_diff(live)
        self.assertEqual(unchecked.returncode, 0, unchecked.stderr)
        self.assertIn("were not compared", unchecked.stdout)
        self.assertIn("check_health", unchecked.stdout)

        matching = self.run_diff(live, source=GO_SOURCE)
        self.assertEqual(matching.returncode, 0, matching.stderr)
        self.assertNotIn("were not compared", matching.stdout)

        live["tools"][1]["description"] = "Run a health check."
        live["tools"][1]["inputSchema"]["properties"]["pool"] = {"type": "string"}
        drifted = self.run_diff(live, source=GO_SOURCE)
        self.assertEqual(drifted.returncode, 1)
        self.assertIn("tools check_health: description differs from the server source", drifted.stderr)
        self.assertIn("tools check_health: parameter pool is not in the server source", drifted.stderr)

    def test_neutral_ci_examples_compare_a_live_export_with_the_fixture(self) -> None:
        live = copy.deepcopy(CATALOG)
        live["tools"][0]["inputSchema"]["properties"]["pipeline"]["description"] = (
            "optional CI pipeline slug filter (e.g. internal-builds)"
        )
        self.assertEqual(self.run_diff(live).returncode, 1)
        result = self.run_diff(live, "--neutral-ci-examples")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_unreadable_input_is_a_usage_error(self) -> None:
        result = subprocess.run(
            [sys.executable, str(DIFF), "--live-catalog", "/nonexistent/live.json",
             "--server-catalog", "/nonexistent/catalog.json"],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read", result.stderr)


if __name__ == "__main__":
    unittest.main()
