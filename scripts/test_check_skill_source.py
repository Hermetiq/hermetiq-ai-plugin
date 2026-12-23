"""Exercise the public skill checksum format independently of the publisher."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CHECKER = Path(__file__).with_name("check-skill-source.py").resolve()
FULL = Path("plugins/hermetiq/skills/hermetiq")
DIRECTORY = Path("marketplace/claude-cloud/skills/hermetiq")


class SkillSourceTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / FULL / "SOURCE"
        # The order is by repository-relative path across both bundles.
        lines = []
        for path, data in (
            (DIRECTORY / "SKILL.md", b"cloud\n"),
            (FULL / "SKILL.md", b"plugin\n"),
            (FULL / "references/REFERENCE.md", b"reference\r\n"),
            (FULL / "references/change-impact.md", b"other\n"),
        ):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_bytes(data)
            lines.append(f"{hashlib.sha256(data).hexdigest()}  {path.as_posix()}\n")
        self.record = {
            "revision": "a" * 40,
            "sha256": hashlib.sha256("".join(lines).encode()).hexdigest(),
        }
        self.source.write_text(json.dumps(self.record))

    def verify(self, valid=False):
        result = subprocess.run(
            [sys.executable, str(CHECKER), "--root", str(self.root)],
            capture_output=True, text=True,
        )
        if valid:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("upstream Hermetiq skill source", result.stderr)

    def test_accepts_both_skills_with_the_expected_checksum(self):
        self.verify(valid=True)

    def test_hand_edits_and_missing_content_fail(self):
        for name in (FULL / "SKILL.md", FULL / "references/REFERENCE.md", DIRECTORY / "SKILL.md"):
            with self.subTest(path=name):
                path = self.root / name
                original = path.read_bytes()
                path.write_bytes(original + b"extra")
                self.verify()
                path.unlink()
                self.verify()
                path.write_bytes(original)

    def test_rejects_unpublished_content(self):
        for name in (
            FULL / "README.md", FULL / "references/extra.md",
            FULL / "references/secret.txt", DIRECTORY / "README.md",
        ):
            with self.subTest(path=name):
                path = self.root / name
                path.write_text("extra")
                self.verify()
                path.unlink()
        (self.root / FULL / "evals").mkdir()
        self.verify()

    def test_rejects_symlinks_even_when_bytes_match(self):
        for name in (
            FULL / "SOURCE", FULL / "SKILL.md", FULL / "references",
            FULL / "references/REFERENCE.md", DIRECTORY / "SKILL.md",
            DIRECTORY, FULL.parent, Path("marketplace"),
        ):
            with self.subTest(path=name):
                path = self.root / name
                moved = path.rename(self.root / "relocated")
                path.symlink_to(moved, target_is_directory=moved.is_dir())
                self.verify()
                path.unlink()
                moved.rename(path)

    def test_requires_a_strict_source_record(self):
        self.source.unlink()
        self.verify()
        for raw in (
            "{", "[]", "{}", json.dumps({**self.record, "extra": True}),
            json.dumps({**self.record, "revision": "A" * 40}),
            json.dumps({**self.record, "revision": "a" * 39}),
            json.dumps({**self.record, "sha256": 42}),
            json.dumps({**self.record, "sha256": "f" * 64}),
            '{"revision":"other",' + json.dumps(self.record)[1:],
        ):
            with self.subTest(raw=raw):
                self.source.write_text(raw)
                self.verify()


if __name__ == "__main__":
    unittest.main()
