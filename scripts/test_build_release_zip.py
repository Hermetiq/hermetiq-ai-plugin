#!/usr/bin/env python3

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[1]


class ReleaseZipTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="hermetiq-release-test-")
        self.addCleanup(temporary.cleanup)
        self.sandbox = Path(temporary.name)
        self.root = self.sandbox / "repository"
        for name in ("plugins", "marketplace", ".claude-plugin", ".cursor-plugin", "scripts"):
            shutil.copytree(REPO_ROOT / name, self.root / name, symlinks=True)
        self.manifest = self.root / "plugins/hermetiq/.claude-plugin/plugin.json"
        self.tag = "v" + json.loads(self.manifest.read_text())["version"]
        self.skill = self.root / "plugins/hermetiq/skills/hermetiq"
        self.stage = self.root / "tmp" / f"release-{self.tag}"
        self.archive = self.stage / f"hermetiq-ai-plugin-{self.tag}.zip"
        self.latest = self.stage / "hermetiq-ai-plugin-latest.zip"
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Release Test")
        self.git("config", "user.email", "release-test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.commit()
        # No test may create a real release.
        self.gh_log = self.sandbox / "gh-arguments"
        gh = self.sandbox / "gh"
        gh.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$GH_LOG"\n')
        gh.chmod(0o755)

    def git(self, *args):
        return subprocess.run(
            ["git", "--no-optional-locks", *args], cwd=self.root, check=True,
            capture_output=True, text=True,
        ).stdout.strip()

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-m", "fixture")

    def build(self, *args, error=None):
        result = subprocess.run(
            [str(self.root / "scripts/build-release-zip.sh"), *args],
            cwd=self.sandbox, text=True, capture_output=True,
            env={**os.environ, "PATH": f"{self.sandbox}:{os.environ['PATH']}",
                 "GH_LOG": str(self.gh_log)},
        )
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_builds_one_manual_skill_from_the_committed_version(self):
        self.manifest.write_text("{}")
        (self.skill / "SKILL.md").write_text("unstaged")
        self.build()
        self.assertEqual(set(self.stage.glob("*.zip")), {self.archive, self.latest})
        self.assertEqual(self.latest.read_bytes(), self.archive.read_bytes())
        with zipfile.ZipFile(self.archive) as archive:
            expected = {"hermetiq/SKILL.md"} | {
                f"hermetiq/references/{path.name}" for path in (self.skill / "references").glob("*.md")
            }
            self.assertEqual(set(archive.namelist()), expected)
            self.assertNotEqual(archive.read("hermetiq/SKILL.md"), b"unstaged")
        self.assertFalse(self.gh_log.exists())
        self.assertEqual(self.git("tag"), "")

    def test_publish_tags_exact_packaged_commit_and_creates_release(self):
        remote = self.sandbox / "origin.git"
        self.git("init", "--bare", str(remote))
        self.git("remote", "add", "origin", str(remote))
        self.build("--publish")
        self.assertEqual(
            self.git("--git-dir", str(remote), "rev-parse", f"refs/tags/{self.tag}"),
            self.git("rev-parse", "HEAD"),
        )
        self.assertEqual(
            self.gh_log.read_text().splitlines(),
            ["release", "create", self.tag, str(self.archive), str(self.latest), "--verify-tag", "--generate-notes"],
        )

    def test_publish_refuses_to_move_an_existing_tag(self):
        remote = self.sandbox / "origin.git"
        self.git("init", "--bare", str(remote))
        self.git("remote", "add", "origin", str(remote))
        original = self.git("rev-parse", "HEAD")
        self.git("push", "origin", f"HEAD:refs/tags/{self.tag}")
        self.git("commit", "--allow-empty", "-m", "different snapshot")
        self.build("--publish", error="rejected")
        self.assertEqual(
            self.git("--git-dir", str(remote), "rev-parse", f"refs/tags/{self.tag}"),
            original,
        )
        self.assertFalse(self.gh_log.exists())

    def test_rejects_wrong_tag_before_writing_or_publishing(self):
        sentinel = self.sandbox / "plugins/must-survive.txt"
        sentinel.parent.mkdir()
        sentinel.write_text("keep me")
        for requested in ("x/../../../plugins", "v0.0.0-mismatch"):
            self.build("--publish", requested, error="valid release tag")
            self.assertEqual(sentinel.read_text(), "keep me")
            self.assertFalse(self.gh_log.exists())
            self.assertFalse((self.root / "tmp").exists())

    def test_rejects_disagreeing_manifests(self):
        self.manifest.write_text('{"version":"0.0.0-mismatch"}')
        self.commit()
        self.build(error="must match")

    def test_rejects_committed_edit_even_if_working_tree_restored(self):
        path = self.root / "marketplace/claude-cloud/skills/hermetiq/SKILL.md"
        original = path.read_bytes()
        path.write_text("changed")
        self.commit()
        path.write_bytes(original)
        self.build(error="checksum differs")

    def test_rejects_symlinked_stage_and_tmp_root(self):
        for path, target, message in (
            (self.stage, self.sandbox / "outside", "stage path is a symlink"),
            (self.stage, self.root / "tmp/sibling", "stage path is a symlink"),
            (self.archive, self.sandbox / "other", "regular archive path"),
            (self.latest, self.sandbox / "alias-target", "regular archive path"),
            (self.root / "tmp", self.sandbox / "outside-tmp", "tmp root is a symlink"),
        ):
            with self.subTest(path=path, target=target):
                target.mkdir(parents=True)
                sentinel = target / "must-survive"
                sentinel.write_text("keep me")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.symlink_to(target, target_is_directory=True)
                self.build(self.tag, error=message)
                self.assertEqual(sentinel.read_text(), "keep me")
                path.unlink()
                if (self.root / "tmp").exists():
                    shutil.rmtree(self.root / "tmp")

    def test_release_ignores_untracked_and_rejects_tracked_symlinks(self):
        external = self.sandbox / "external.txt"
        external.write_text("must-not-enter-release-archive")
        symlink = self.skill / "references/external.md"
        symlink.symlink_to(external)
        self.build(self.tag)
        with zipfile.ZipFile(self.archive) as archive:
            self.assertNotIn("hermetiq/references/external.md", archive.namelist())
        self.git("add", str(symlink))
        self.git("commit", "-m", "track unsafe symlink")
        self.build(self.tag, error="must not contain tracked symlinks")
        self.assertEqual(external.read_text(), "must-not-enter-release-archive")


if __name__ == "__main__":
    unittest.main()
