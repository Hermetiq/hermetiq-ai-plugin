import importlib.util
import json
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
import zipfile

SPEC = importlib.util.spec_from_file_location("marketplace_zip", Path(__file__).with_name("build-marketplace-zip.py"))
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class MarketplacePackageTest(unittest.TestCase):
    def assert_build_rejects(self, mcp, message):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("marketplace/openai/plugin.json",
                         "plugins/hermetiq/.claude-plugin/plugin.json"):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((MODULE.ROOT / name).read_bytes())
            (root / "marketplace/openai/mcp.json").write_text(json.dumps(mcp))
            output = root / "hermetiq.zip"
            with self.assertRaisesRegex(ValueError, message):
                MODULE.build(output, root)
            self.assertFalse(output.exists())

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
                self.assertFalse(any("evals/" in name or ".codex-plugin/" in name or name.startswith((".claude-plugin/", ".cursor-plugin/")) for name in names))
                mcp = json.loads(archive.read("mcp.json"))
                server = mcp["mcpServers"]["hermetiq"]
                self.assertEqual(server["type"], "streamable-http")
                self.assertEqual(server["extensions"]["com.openai"]["auth"]["client"]["mode"], "dcr")
                auth = server["extensions"]["com.openai"]["auth"]
                self.assertEqual(auth["authorizationUrl"], "https://auth.hermetiq.io/authorize")
                self.assertEqual(auth["tokenUrl"], "https://login.cloud.hermetiq.io/v1/oauth2/token")
                self.assertEqual(auth["registrationUrl"], "https://login.cloud.hermetiq.io/v1/oauth2/register")
                self.assertEqual(auth["baseScopes"], ["openid", "email", "profile"])
                self.assertIsNone(archive.testzip())

    def test_incomplete_or_insecure_oauth_fails_before_upload(self):
        current = json.loads((MODULE.ROOT / "marketplace/openai/mcp.json").read_text())
        for field in ("authorizationUrl", "tokenUrl", "registrationUrl"):
            for value in (None, "http://example.invalid/oauth", "https:///oauth", "https://user:password@example.invalid/oauth"):
                with self.subTest(field=field, value=value):
                    mcp = deepcopy(current)
                    auth = mcp["mcpServers"]["hermetiq"]["extensions"]["com.openai"]["auth"]
                    if value is None:
                        auth.pop(field)
                    else:
                        auth[field] = value
                    self.assert_build_rejects(mcp, field)

    def test_submission_requires_oauth_with_dynamic_registration(self):
        current = json.loads((MODULE.ROOT / "marketplace/openai/mcp.json").read_text())
        for field, value in (("type", "none"), ("client", {"mode": "static"})):
            with self.subTest(field=field):
                mcp = deepcopy(current)
                mcp["mcpServers"]["hermetiq"]["extensions"]["com.openai"]["auth"][field] = value
                self.assert_build_rejects(mcp, "dynamic registration")


if __name__ == "__main__":
    unittest.main()
