import importlib.util
import json
import shutil
from pathlib import Path
import tempfile
import unittest
import zipfile
from copy import deepcopy

SPEC = importlib.util.spec_from_file_location("marketplace_zip", Path(__file__).with_name("build-marketplace-zip.py"))
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class MarketplacePackageTest(unittest.TestCase):
    def test_submission_has_complete_skills_and_oauth_without_other_hosts(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "hermetiq.zip"
            MODULE.build(output)
            with zipfile.ZipFile(output) as archive:
                names = archive.namelist()
                self.assertIn("plugin.json", names)
                self.assertIn("skills/hermetiq/SKILL.md", names)
                self.assertIn("skills/on-prem-gke-install/SKILL.md", names)
                self.assertIn("assets/icon.png", names)
                self.assertFalse(any("evals/" in name or name.startswith((".claude-plugin/", ".cursor-plugin/")) for name in names))
                mcp = json.loads(archive.read("mcp.json"))
                server = mcp["mcpServers"]["hermetiq"]
                self.assertEqual(server["type"], "streamable-http")
                self.assertEqual(server["extensions"]["com.openai"]["auth"]["client"]["mode"], "dcr")
                auth = server["extensions"]["com.openai"]["auth"]
                self.assertEqual(auth["authorizationUrl"], "https://auth.hermetiq.io/authorize")
                self.assertEqual(auth["tokenUrl"], "https://login.cloud.hermetiq.io/v1/oauth2/token")
                self.assertEqual(auth["registrationUrl"], "https://login.cloud.hermetiq.io/v1/oauth2/register")
                self.assertIsNone(archive.testzip())

    def test_incomplete_or_insecure_oauth_fails_before_upload(self):
        current = json.loads((MODULE.ROOT / "marketplace/openai/mcp.json").read_text())
        for field in ("authorizationUrl", "tokenUrl", "registrationUrl"):
            for value in (None, "http://example.invalid/oauth"):
                with self.subTest(field=field, value=value):
                    mcp = deepcopy(current)
                    auth = mcp["mcpServers"]["hermetiq"]["extensions"]["com.openai"]["auth"]
                    if value is None:
                        auth.pop(field)
                    else:
                        auth[field] = value
                    with self.assertRaisesRegex(ValueError, field):
                        MODULE.validate_oauth(mcp)

    def test_repository_catalog_resolves_a_complete_portable_plugin(self):
        root = MODULE.ROOT
        catalog = json.loads((root / ".agents/plugins/marketplace.json").read_text())
        entry, = catalog["plugins"]
        self.assertEqual(entry["policy"]["authentication"], "ON_INSTALL")
        package = root / entry["source"]["path"]
        manifest = json.loads((package / "plugin.json").read_text())
        self.assertEqual(entry["name"], manifest["name"])
        self.assertTrue((package / "skills/hermetiq/SKILL.md").is_file())
        self.assertTrue((package / "skills/on-prem-gke-install/SKILL.md").is_file())
        self.assertEqual((package / "plugin.json").read_bytes(),
                         (root / "marketplace/openai/plugin.json").read_bytes())
        mcp = json.loads((package / "mcp.json").read_text())
        server, = mcp["mcpServers"].values()
        self.assertEqual(server, {
            "type": "streamable-http",
            "url": "https://mcp.cloud-usc1.hermetiq.io",
        })

    def test_sync_preserves_submission_oauth_and_repairs_repo_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(MODULE.ROOT / "marketplace/openai", root / "marketplace/openai")
            shutil.copytree(MODULE.ROOT / "plugins/hermetiq", root / "plugins/hermetiq")
            source = root / "marketplace/openai/mcp.json"
            original = source.read_bytes()
            runtime = root / "plugins/hermetiq/mcp.json"
            # Reproduce the broken package: submission-only extensions copied
            # into the runtime cause Codex to silently omit the MCP connection.
            runtime.write_bytes(original)
            with self.assertRaisesRegex(ValueError, "Stale repository mcp.json"):
                MODULE.build(root / "package.zip", root)
            MODULE.sync_repo_package(root)
            self.assertNotIn("extensions", json.loads(runtime.read_text())["mcpServers"]["hermetiq"])
            self.assertEqual(source.read_bytes(), original)
            MODULE.build(root / "package.zip", root)
            with zipfile.ZipFile(root / "package.zip") as archive:
                self.assertEqual(archive.read("mcp.json"), original)
            generated = runtime.read_bytes()
            MODULE.sync_repo_package(root)
            self.assertEqual(runtime.read_bytes(), generated)

    def test_stale_repository_entry_point_rejects_the_package(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("marketplace/openai/plugin.json", "marketplace/openai/mcp.json",
                         "plugins/hermetiq/.claude-plugin/plugin.json",
                         "plugins/hermetiq/plugin.json", "plugins/hermetiq/mcp.json"):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((MODULE.ROOT / name).read_bytes())
            (root / "plugins/hermetiq/mcp.json").write_text("{}\n")
            with self.assertRaisesRegex(ValueError, "Stale repository mcp.json"):
                MODULE.build(root / "package.zip", root)


if __name__ == "__main__":
    unittest.main()
