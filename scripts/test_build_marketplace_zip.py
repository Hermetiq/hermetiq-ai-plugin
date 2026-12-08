import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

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
                self.assertFalse(any("evals/" in name or ".codex-plugin/" in name or name.startswith((".claude-plugin/", ".cursor-plugin/")) for name in names))
                mcp = json.loads(archive.read("mcp.json"))
                server = mcp["mcpServers"]["hermetiq"]
                self.assertEqual(server["type"], "streamable-http")
                self.assertEqual(server["extensions"]["com.openai"]["auth"]["client"]["mode"], "dcr")
                self.assertIsNone(archive.testzip())


if __name__ == "__main__":
    unittest.main()
