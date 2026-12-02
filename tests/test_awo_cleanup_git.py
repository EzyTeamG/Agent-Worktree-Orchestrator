import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from awo import git, lifecycle


class SafeCheckoutTests(unittest.TestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.repo = self.workspace / "repo"
        self.repo.mkdir()
        self.enterContext(patch.dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull))
        git.output(self.repo, "init", "-q")
        git.output(self.repo, "config", "user.name", "AWO cleanup fixture")
        git.output(self.repo, "config", "user.email", "cleanup@example.invalid")
        (self.repo / "tracked.txt").write_text("baseline\n", encoding="utf-8")
        (self.repo / ".gitignore").write_text("cache/\n", encoding="utf-8")
        git.output(self.repo, "add", "--", "tracked.txt", ".gitignore")
        git.output(self.repo, "commit", "-qm", "Baseline")
        self.sha = git.head(self.repo)
        self.branch = "awo/example/task"
        self.checkout = self.workspace / "checkout"
        git.ensure_checkout(self.repo, self.checkout, self.sha, self.branch)
        self.identity = git.checkout_identity(self.checkout)

    def test_registered_clean_checkout_can_be_removed_without_deleting_branch(self):
        self.assertIsNone(lifecycle.safe_checkout(self.repo, self.checkout, self.identity, self.sha, self.branch))
        git.remove_checkout(self.repo, self.checkout)
        self.assertFalse(self.checkout.exists())
        self.assertEqual(git.ref_value(self.repo, self.branch), self.sha)

    def test_clean_detached_qa_checkout_requires_exact_revision(self):
        qa = self.workspace / "qa"
        git.ensure_checkout(self.repo, qa, self.sha)
        identity = git.checkout_identity(qa)
        self.assertIsNone(lifecycle.safe_checkout(self.repo, qa, identity, self.sha))
        self.assertIn("different branch or commit", lifecycle.safe_checkout(self.repo, qa, identity, "0" * len(self.sha)))
        self.assertIn("different branch or commit", lifecycle.safe_checkout(self.repo, qa, identity, self.sha, self.branch))

    def test_refuses_locked_unowned_symlink_and_caller_checkouts(self):
        self.assertIn("ownership", lifecycle.safe_checkout(self.repo, self.checkout, None, self.sha, self.branch))
        self.assertIn("in use by this command", lifecycle.safe_checkout(self.checkout, self.checkout, self.identity, self.sha, self.branch))
        alias = self.workspace / "alias"
        alias.symlink_to(self.checkout, target_is_directory=True)
        self.assertIn("not canonical", lifecycle.safe_checkout(self.repo, alias, self.identity, self.sha, self.branch))
        with self.assertRaisesRegex(RuntimeError, "not canonical"):
            git.checkout_identity(alias)
        self.assertIn("identity has changed", lifecycle.safe_checkout(
            self.repo, self.checkout, {**self.identity, "inode": self.identity["inode"] + 1}, self.sha, self.branch,
        ))
        git.output(self.repo, "worktree", "lock", "--reason", "fixture lock", str(self.checkout))
        self.assertIn("locked", lifecycle.safe_checkout(self.repo, self.checkout, self.identity, self.sha, self.branch))

    def test_retains_untracked_ignored_and_index_masked_data(self):
        for relative in ("notes.txt", "cache/user-data.txt"):
            with self.subTest(relative=relative):
                file = self.checkout / relative
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text("preserve me\n", encoding="utf-8")
                reason = lifecycle.safe_checkout(self.repo, self.checkout, self.identity, self.sha, self.branch)
                self.assertIn("untracked, or ignored", reason)
                self.assertTrue(file.exists())
                file.unlink()

        git.output(self.checkout, "update-index", "--assume-unchanged", "tracked.txt")
        (self.checkout / "tracked.txt").write_text("masked change\n", encoding="utf-8")
        self.assertEqual(git.status(self.checkout), b"")
        self.assertIn("Index flags", lifecycle.safe_checkout(self.repo, self.checkout, self.identity, self.sha, self.branch))

    def test_retains_files_inside_a_submodule_path(self):
        git.output(self.checkout, "update-index", "--add", "--cacheinfo", f"160000,{self.sha},module")
        git.output(self.checkout, "commit", "-qm", "Register submodule checkout path")
        sha = git.head(self.checkout)
        folder = self.checkout / "module"
        folder.mkdir()
        (folder / "local.txt").write_text("preserve me\n", encoding="utf-8")
        self.assertIn("submodule data", lifecycle.safe_checkout(self.repo, self.checkout, self.identity, sha, self.branch))

    def test_retirement_preserves_late_writes_through_an_existing_directory_descriptor(self):
        self.assertIsNone(lifecycle.safe_checkout(self.repo, self.checkout, self.identity, self.sha, self.branch))
        directory = os.open(self.checkout, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, directory)
        os.mkdir("cache", dir_fd=directory)
        late_file = "cache/late-data.txt"
        with os.fdopen(os.open(late_file, os.O_CREAT | os.O_WRONLY, 0o600, dir_fd=directory), "w") as stream:
            stream.write("before retirement\n")

        retained = lifecycle.retire_checkout(self.repo, self.checkout, self.identity)

        with os.fdopen(os.open(late_file, os.O_APPEND | os.O_WRONLY, dir_fd=directory), "a") as stream:
            stream.write("after retirement\n")
        self.assertEqual((retained / late_file).read_text(encoding="utf-8"), "before retirement\nafter retirement\n")
        self.assertEqual(lifecycle.retained_checkout(self.checkout, self.identity), retained)
        self.assertFalse(self.checkout.exists())
        self.assertEqual(tuple(git.worktrees(self.repo)), (self.repo,))
        self.assertEqual(git.ref_value(self.repo, self.branch), self.sha)

    def test_retired_files_do_not_open_a_later_worktree_that_reuses_git_metadata(self):
        pointer = (self.checkout / ".git").read_bytes()
        retained = lifecycle.retire_checkout(self.repo, self.checkout, self.identity)
        marker = retained.parent / "git-pointer"
        self.assertEqual(marker.read_bytes(), pointer)

        replacement = self.workspace / "next-job" / self.checkout.name
        git.ensure_checkout(self.repo, replacement, self.sha, "awo/next/task")
        self.assertEqual(git.checkout_identity(replacement)["git_dir"], self.identity["git_dir"])
        self.assertNotEqual(git.execute(retained, "rev-parse", "--git-dir", check=False).returncode, 0)

        # Simulate an archive created by a preview that left the original pointer in place.
        marker.rename(retained / ".git")
        self.assertEqual(lifecycle.retire_checkout(self.repo, self.checkout, self.identity), retained)
        self.assertFalse((retained / ".git").exists())
        self.assertEqual(marker.read_bytes(), pointer)
        self.assertNotEqual(git.execute(retained, "rev-parse", "--git-dir", check=False).returncode, 0)
        self.assertIn(replacement, git.worktrees(self.repo))
        self.assertEqual(git.output(replacement, "symbolic-ref", "--short", "HEAD"), "awo/next/task")

    def test_retries_after_archive_move_before_git_unregister(self):
        with patch.object(git, "remove_checkout", side_effect=RuntimeError("injected interruption")):
            with self.assertRaisesRegex(RuntimeError, "injected interruption"):
                lifecycle.retire_checkout(self.repo, self.checkout, self.identity)
        retained = lifecycle.retained_checkout(self.checkout, self.identity)
        self.assertIsNotNone(retained)
        self.assertFalse((retained / ".git").exists())
        self.assertTrue((retained.parent / "git-pointer").is_file())
        self.assertEqual(len(git.worktrees(self.repo)), 2)
        self.assertEqual(lifecycle.retire_checkout(self.repo, self.checkout, self.identity), retained)
        self.assertEqual(lifecycle.retire_checkout(self.repo, self.checkout, self.identity), retained)
        self.assertEqual(tuple(git.worktrees(self.repo)), (self.repo,))

    def test_retries_after_git_relocation_before_archive_move(self):
        relocate = git.move_checkout

        def interrupt(*args):
            relocate(*args)
            raise RuntimeError("injected interruption")

        with patch.object(git, "move_checkout", side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError, "injected interruption"):
                lifecycle.retire_checkout(self.repo, self.checkout, self.identity)
        self.assertTrue(lifecycle.retirement_started(self.checkout, self.identity))
        self.assertIsNone(lifecycle.retained_checkout(self.checkout, self.identity))
        self.assertIsNotNone(lifecycle.retire_checkout(self.repo, self.checkout, self.identity))
        self.assertEqual(tuple(git.worktrees(self.repo)), (self.repo,))

    def test_retries_after_detaching_metadata_before_archive_move(self):
        folder, registered, retained = lifecycle._retirement_paths(self.checkout)
        rename = Path.rename

        def interrupt(source, target):
            if source == registered and target == retained:
                raise RuntimeError("injected interruption")
            return rename(source, target)

        with patch.object(Path, "rename", interrupt):
            with self.assertRaisesRegex(RuntimeError, "injected interruption"):
                lifecycle.retire_checkout(self.repo, self.checkout, self.identity)
        self.assertTrue((folder / "git-pointer").is_file())
        self.assertFalse((registered / ".git").exists())
        git.output(self.repo, "worktree", "prune", "--expire=now")
        replacement = self.workspace / "next-job" / self.checkout.name
        git.ensure_checkout(self.repo, replacement, self.sha, "awo/next/task")
        self.assertEqual(git.checkout_identity(replacement)["git_dir"], self.identity["git_dir"])
        self.assertNotEqual(git.execute(registered, "rev-parse", "--git-dir", check=False).returncode, 0)

        self.assertEqual(lifecycle.retire_checkout(self.repo, self.checkout, self.identity), retained)
        self.assertNotEqual(git.execute(retained, "rev-parse", "--git-dir", check=False).returncode, 0)
        self.assertEqual(set(git.worktrees(self.repo)), {self.repo, replacement})

    def test_retirement_refuses_a_symlinked_archive_location(self):
        foreign = self.workspace / "foreign"
        foreign.mkdir()
        archive = self.checkout.parent / ".awo-retained"
        archive.symlink_to(foreign, target_is_directory=True)
        with self.assertRaisesRegex(RuntimeError, "private directory"):
            lifecycle.retire_checkout(self.repo, self.checkout, self.identity)
        self.assertTrue(self.checkout.is_dir())
        self.assertEqual(list(foreign.iterdir()), [])

    @unittest.skipUnless(sys.platform == "linux", "The working-directory probe needs Linux procfs")
    def test_detects_a_local_process_in_a_checkout_subdirectory(self):
        directory = self.checkout / "nested"
        directory.mkdir()
        with subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.stdin.read()"],
            cwd=directory, stdin=subprocess.PIPE,
        ) as process:
            try:
                self.assertTrue(lifecycle.checkout_in_use(self.checkout))
                self.assertFalse(lifecycle.checkout_in_use(self.repo))
                process.communicate(timeout=5)
            finally:
                if process.poll() is None:
                    process.kill()
        self.assertFalse(lifecycle.checkout_in_use(self.checkout))
