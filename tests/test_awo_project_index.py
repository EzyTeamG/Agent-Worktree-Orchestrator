import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from awo import project_index


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


class ProjectIndexTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name).resolve()
        git(self.repo, "init", "-q")
        git(
            self.repo,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "initial",
        )

    def file(self, name, body=""):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        return path

    def cli(self, *args):
        result = subprocess.run(
            [sys.executable, "-m", "awo", *args, "--repo", str(self.repo)],
            text=True,
            capture_output=True,
            check=True,
        )
        return json.loads(result.stdout)

    def test_bootstrap_preserves_existing_docs(self):
        readme = self.file("README.md", "existing instructions")
        outcome = self.cli("cto", "init", "--goal", "Build the project")
        self.assertEqual(outcome["created"], ["AGENTS.md"])
        self.assertEqual(readme.read_text(), "existing instructions")
        self.assertEqual(self.cli("cto", "init")["created"], [])
        (self.repo / "README.md").unlink()
        outcome = self.cli("cto", "init", "--goal", "Deliver the checkpoint")
        self.assertEqual(outcome["created"], ["README.md"])
        self.assertIn("Deliver the checkpoint", readme.read_text())

    def test_unborn_checkout(self):
        fresh = self.repo / "new-project"
        fresh.mkdir()
        self.repo = fresh
        git(self.repo, "init", "-q")
        self.file("app.py")
        result = self.cli("cto", "init")
        self.assertIsNone(result["inventory"]["head"])
        self.assertEqual(result["created"], ["README.md", "AGENTS.md"])
        git(self.repo, "add", ".")
        git(
            self.repo,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "initial",
        )
        self.assertTrue(self.cli("memory", "paths")["inventory"]["head"])

    def test_refresh_on_same_head_and_page_by_scope(self):
        (self.repo / "framework/empty").mkdir(parents=True)
        old = self.file("framework/old.py")
        self.file("framework/نموذج.py")
        self.file("framework_alt/other.py")
        initial = self.cli("cto", "init")
        old.unlink()
        self.file("framework/new.py")
        first = self.cli("memory", "paths", "--prefix", "framework", "--limit", "2")
        self.assertEqual(first["inventory"]["head"], initial["inventory"]["head"])
        self.assertEqual(
            (first["inventory"]["added"], first["inventory"]["removed"]), (1, 1)
        )
        self.assertEqual(
            [item["path"] for item in first["paths"]], ["framework", "framework/empty"]
        )
        second = self.cli(
            "memory", "paths", "--prefix", "framework", "--after", first["next_after"]
        )
        self.assertEqual(
            [item["path"] for item in second["paths"]],
            ["framework/new.py", "framework/نموذج.py"],
        )

    def test_filters_and_database_coexistence(self):
        self.file(".gitignore", "generated/\n")
        self.file("generated/a.txt")
        self.file(".env.local", "test secret")
        self.file("node_modules/lib.js")
        self.file("checkpoints/shard_0.pt")
        self.file("framework/config.py")
        os.symlink("/tmp", self.repo / "link")
        project_index.init(self.repo)
        records = project_index.list_paths(self.repo)["paths"]
        paths = {row["path"]: row["kind"] for row in records}
        self.assertEqual(paths["link"], "symlink")
        self.assertEqual(paths["checkpoints/shard_0.pt"], "file")
        self.assertFalse(
            {".env.local", "generated", "generated/a.txt", "node_modules", ".awo"}
            & paths.keys()
        )
        with sqlite3.connect(self.repo / ".awo/memory/project.sqlite3") as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertIn(
                (b"framework/config.py", "file"),
                db.execute("SELECT path, kind FROM project_paths").fetchall(),
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM decisions").fetchone()[0], 0
            )
