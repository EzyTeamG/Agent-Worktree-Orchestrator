import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from awo import __version__, environments


class Environments(unittest.TestCase):
    def test_runtime_gaps_do_not_disable_local_control(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            nested = root / "sub"
            nested.mkdir()
            before = set(root.rglob("*"))
            result = subprocess.check_output([
                sys.executable, "-B", "-m", "awo", "cto", "environments", "--repo", str(nested),
                "--tool", "python3", "--runtime-tools", '{"git":false,"awo":false,"extra":null}'
            ], text=True)
            self.assertEqual(before, set(root.rglob("*")))
            info = json.loads(result)
            self.assertEqual(info["active_awo"], __version__)
            self.assertEqual(info["checkout"]["root"], str(root))
            self.assertTrue(info["checkout"]["tools"]["git"])
            self.assertFalse(info["runtime"]["tools"]["git"])
            self.assertIsNone(info["runtime"]["tools"]["python3"])
            self.assertEqual(info["runtime"]["source"], "reported")
            self.assertEqual(info["checkout"]["status"], "worktree")

    def test_reports_missing_git_or_read_only_worktree_without_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch("shutil.which", return_value=None):
                result = environments.inspect(root, [], None)
                self.assertEqual(result["checkout"]["status"], "git_unavailable")
                self.assertIsNone(result["runtime"]["tools"]["git"])
            self.assertEqual(environments.inspect(root, [], None)["checkout"]["status"], "worktree_unconfirmed")
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            with patch.object(environments.os, "access", return_value=False), patch("shutil.which", return_value="git"):
                self.assertEqual(environments.inspect(root, [], None)["checkout"]["status"], "read_only")

    def test_rejects_commands_paths_or_non_boolean_reports(self):
        for report in [[], {"cc": 1}, {"a": "true"}, {"a --b": True}, {"../a": False}, {"a|b": None}]:
            with self.assertRaises(ValueError):
                environments.inspect(Path("."), [], report)
        with self.assertRaises(ValueError):
            environments.inspect(Path("."), ["curl -v"], None)
