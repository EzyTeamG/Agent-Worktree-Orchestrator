from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "worktree_slots.py"


class WorktreeSlotTests(unittest.TestCase):
    def registry(self, repo, *arguments):
        return subprocess.run(
            [sys.executable, "-B", SCRIPT, "--repo", repo, *arguments],
            capture_output=True,
            text=True,
            timeout=30,
        )

    def reserve(self, repo, task, path):
        return self.registry(
            repo, "reserve", task, "--path", path, "--role", "implementation", "--limit", "2"
        )

    def slots(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def git(self, *arguments):
        subprocess.run(["git", *arguments], capture_output=True, check=True, timeout=15)

    def test_linked_checkouts_share_the_last_slot_and_can_reuse_it(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            control = root / "control"
            first = root / "first"
            second = root / "second"
            self.git("init", "--quiet", "--template=", control)
            self.git(
                "-C", control,
                "-c", "user.name=Worktree Tests",
                "-c", "user.email=tests@example.test",
                "commit", "--quiet", "--allow-empty", "--no-gpg-sign", "-m", "Fixture",
            )
            for checkout in (first, second):
                self.git("-C", control, "worktree", "add", "--quiet", "--detach", checkout, "HEAD")

            occupied = root / "already-reserved"
            initial = self.slots(self.reserve(control, "pilot/existing", occupied))
            self.assertEqual(initial["active"], 1)
            for task, path in (("pilot/existing", first), ("pilot/duplicate-path", occupied)):
                with self.subTest(task=task, path=path.name):
                    result = self.reserve(first, task, path)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("already reserved", result.stderr)
            self.assertEqual(self.slots(self.registry(second, "list")), initial)

            start = Barrier(2)

            def compete(task, checkout):
                start.wait(timeout=10)
                return self.reserve(checkout, task, checkout)

            candidates = {"pilot/first": first, "pilot/second": second}
            with ThreadPoolExecutor(max_workers=2) as pool:
                pending = {
                    task: pool.submit(compete, task, checkout)
                    for task, checkout in candidates.items()
                }
                results = {task: future.result() for task, future in pending.items()}
            self.assertEqual(sorted(result.returncode for result in results.values()), [0, 1])
            winner = next(task for task, result in results.items() if result.returncode == 0)
            loser = next(task for task in results if task != winner)
            self.assertIn("Worktree capacity reached (2/2)", results[loser].stderr)

            full = self.slots(self.registry(first, "list"))
            self.assertEqual(full, self.slots(self.registry(second, "list")))
            self.assertEqual(full["active"], 2)
            self.assertEqual({slot["task"] for slot in full["slots"]}, {"pilot/existing", winner})

            unverified = self.registry(control, "release", winner)
            self.assertNotEqual(unverified.returncode, 0)
            self.assertIn("--verified-inactive", unverified.stderr)
            self.assertEqual(self.slots(self.registry(control, "list")), full)
            released = self.slots(self.registry(control, "release", winner, "--verified-inactive"))
            self.assertEqual(released, initial)

            final = self.slots(self.reserve(candidates[loser], loser, candidates[winner]))
            self.assertEqual(final["active"], 2)
            self.assertEqual(
                {slot["task"]: slot["path"] for slot in final["slots"]},
                {"pilot/existing": str(occupied), loser: str(candidates[winner])},
            )
