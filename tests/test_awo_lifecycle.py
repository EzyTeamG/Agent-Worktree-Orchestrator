import json
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from awo import engine, git
from awo.execution import native
from awo.store import RunStore, public_report

import test_awo_engine as fixtures


@unittest.skipUnless(native.supported(), "Native execution requires Linux process supervision")
class WorktreeLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.repo = self.fixture.repo
        self.git = self.fixture.git

    def plan(self, *, final_files=("first.txt",), provider="codex"):
        task = self.fixture.task("first", "EMP-008", provider=provider)
        return self.fixture.plan("lifecycle", [task], final_files=final_files)

    def run_plan(self, plan=None, **kwargs):
        return engine.run(self.repo, plan or self.plan(), self.fixture.config, **kwargs)

    def assert_refs_preserved(self, result):
        task = result["tasks"]["first"]
        self.assertEqual(self.git("rev-parse", task["branch"]), task["result_sha"])
        self.assertEqual(self.git("rev-parse", result["candidate_branch"]), result["candidate_sha"])
        self.assertEqual(self.git("rev-parse", "HEAD"), self.fixture.base)
        self.assertEqual(self.git("show", f"{result['candidate_sha']}:first.txt"), "codex completed first")

    def assert_no_active_reservations(self):
        self.assertEqual(git.reservation(self.repo, "list")["slots"], [])

    def test_accepted_run_removes_owned_worktrees_but_keeps_commits_and_qa_evidence(self):
        self.git("worktree", "add", "--detach", self.fixture.root / "foreign", self.fixture.base)
        foreign = self.fixture.root / "foreign"
        worktree_paths = set(git.worktrees(self.repo))

        result = self.run_plan()

        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual(set(git.worktrees(self.repo)), worktree_paths)
        self.assertTrue(foreign.is_dir())
        self.assertEqual(set(result["cleanup"]), {"first", "qa-checkout"})
        for checkout in result["cleanup"].values():
            self.assertEqual(checkout["status"], "removed", checkout)
            self.assertFalse(Path(checkout["path"]).exists())
            self.assertTrue(Path(checkout["retained_path"]).is_dir())
        self.assert_refs_preserved(result)
        self.assert_no_active_reservations()
        final = result["checks"][f"final/{result['candidate_sha']}"]
        self.assertEqual(final["status"], "passed")
        self.assertTrue((Path(final["results"][0]["job"]) / "receipt.json").is_file())
        self.assertEqual(engine.cleanup(self.repo, "lifecycle")["cleanup"], result["cleanup"])

    def test_cleanup_preserves_an_ignored_file_written_after_preflight(self):
        exclude = self.repo / ".git" / "info" / "exclude"
        with exclude.open("a", encoding="utf-8") as output:
            output.write("\nlate.local\n")
        retire = engine.lifecycle.retire_checkout

        def late_write(repo, path, identity):
            (path / "late.local").write_text("preserve late write", encoding="utf-8")
            return retire(repo, path, identity)

        with patch.object(engine.lifecycle, "retire_checkout", side_effect=late_write):
            result = self.run_plan()

        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual(len(git.worktrees(self.repo)), 1)
        for checkout in result["cleanup"].values():
            self.assertEqual(checkout["status"], "removed", checkout)
            self.assertEqual((Path(checkout["retained_path"]) / "late.local").read_text(), "preserve late write")

    def test_rejected_final_check_does_not_remove_worker_or_qa_checkouts(self):
        result = self.run_plan(self.plan(final_files=("missing.txt",)))

        self.assertEqual(result["status"], "failed", result)
        self.assertEqual(result["tasks"]["first"]["status"], "integrated")
        final = result["checks"][f"final/{result['candidate_sha']}"]
        self.assertEqual(final["status"], "failed")
        self.assertTrue(Path(final["checkout"]).is_dir())
        self.assertTrue(Path(result["tasks"]["first"]["worktree"]).is_dir())
        with self.assertRaisesRegex(ValueError, "accepted run"):
            engine.cleanup(self.repo, "lifecycle", dry_run=True)
        self.assertEqual(len(git.worktrees(self.repo)), 3)

    def test_opted_in_worker_retires_before_final_qa_and_keeps_recovery_after_failure(self):
        plan = self.plan(final_files=("missing.txt",))
        plan["tasks"][0]["retire_after_integration"] = True
        plan["tasks"][0]["checks"] = [self.fixture.check("worker", "first.txt")]
        plan["final_checks"][0].append("--wait-for-release")
        started = self.fixture.fixtures / "final.starts"
        release = self.fixture.fixtures / "final.release"

        with self.fixture.background_run(plan) as supervisor:
            try:
                deadline = time.monotonic() + 8
                while not started.exists():
                    self.assertIsNone(supervisor.poll(), "Supervisor stopped before final QA")
                    self.assertLess(time.monotonic(), deadline, "Final check did not reach its gate")
                    time.sleep(0.025)

                state = engine.status(self.repo, "lifecycle")
                task = state["tasks"]["first"]
                checkout = Path(task["worktree"])
                retirement = state["cleanup"]["first"]
                self.assertEqual(task["status"], "integrated")
                self.assertEqual(retirement["status"], "removed")
                self.assertEqual(retirement["phase"], "integration")
                self.assertFalse(checkout.exists())
                registered = git.worktrees(self.repo)
                self.assertNotIn(checkout, registered)
                final = state["checks"][f"final/{state['candidate_sha']}"]
                self.assertEqual(final["status"], "running")
                self.assertIn(Path(final["checkout"]), registered)
                task_check = state["checks"][f"task/first/{task['result_sha']}"]
                self.assertEqual(task_check["status"], "passed")
                self.assertTrue((Path(task_check["results"][0]["job"]) / "receipt.json").is_file())
                self.assert_refs_preserved(state)
            finally:
                release.touch()
            output, error = supervisor.communicate(timeout=10)

        self.assertEqual(supervisor.returncode, 0, error)
        result = json.loads(output)
        self.assertEqual(result["status"], "failed", result)
        self.assertEqual(result["cleanup"]["first"], retirement)
        archived_file = Path(retirement["retained_path"]) / "first.txt"
        self.assertEqual(archived_file.read_text(encoding="utf-8"), "codex completed first\n")
        final = result["checks"][f"final/{result['candidate_sha']}"]
        self.assertEqual(final["status"], "failed")
        self.assertTrue(Path(final["checkout"]).is_dir())
        self.assert_no_active_reservations()

    def test_opted_in_worker_retains_checkout_with_ignored_local_data(self):
        exclude = self.repo / ".git" / "info" / "exclude"
        with exclude.open("a", encoding="utf-8") as output:
            output.write("\nlocal.cache\n")
        provider = self.fixture.fixtures / "fake-codex"
        code = provider.read_text(encoding="utf-8")
        code = code.replace(
            "Path(f'{task}.txt').write_text",
            "Path('local.cache').write_text('preserve this', encoding='utf-8')\n"
            "Path(f'{task}.txt').write_text",
        )
        provider.write_text(code, encoding="utf-8")
        plan = self.plan(final_files=("missing.txt",))
        plan["tasks"][0]["retire_after_integration"] = True

        result = self.run_plan(plan)

        self.assertEqual(result["status"], "failed", result)
        self.assertEqual(result["tasks"]["first"]["status"], "integrated")
        checkout = result["cleanup"]["first"]
        self.assertEqual(checkout["status"], "retained")
        self.assertEqual(checkout["phase"], "integration")
        self.assertIn("ignored files", checkout["reason"])
        path = Path(checkout["path"])
        self.assertIn(path, git.worktrees(self.repo))
        self.assertEqual((path / "local.cache").read_text(encoding="utf-8"), "preserve this")
        self.assert_refs_preserved(result)
        self.assert_no_active_reservations()

    def test_cleanup_does_not_release_a_conflicting_reservation(self):
        with patch.object(engine, "_after_acceptance", side_effect=lambda _store, state, _repo: public_report(state)):
            result = self.run_plan()
        foreign = self.fixture.root / "foreign"
        git.reservation(self.repo, "reserve", "lifecycle/cleanup/first", "--path", str(foreign),
                        "--role", "qa", "--limit", str(result["worktree_limit"]))

        result = engine.cleanup(self.repo, "lifecycle")

        self.assertEqual(result["cleanup"]["first"]["status"], "retained")
        self.assertEqual(git.reservation(self.repo, "list")["slots"], [
            {"task": "lifecycle/cleanup/first", "path": str(foreign), "role": "qa"},
        ])

    def test_ignored_local_data_is_preserved_and_a_cleanup_preview_can_be_retried(self):
        exclude = self.repo / ".git" / "info" / "exclude"
        with exclude.open("a", encoding="utf-8") as output:
            output.write("\nlocal.cache\n")
        provider = self.fixture.fixtures / "fake-codex"
        code = provider.read_text(encoding="utf-8").replace(
            "print(json.dumps(completed), flush=True)",
            "Path('local.cache').write_text('preserve this', encoding='utf-8')\n"
            "print(json.dumps(completed), flush=True)",
        )
        provider.write_text(code, encoding="utf-8")

        result = self.run_plan()

        self.assertEqual(result["status"], "accepted", result)
        checkout = result["cleanup"]["first"]
        self.assertEqual(checkout["status"], "retained", checkout)
        self.assertIn("ignored files", checkout["reason"])
        ignored_file = Path(checkout["path"]) / "local.cache"
        self.assertEqual(ignored_file.read_text(), "preserve this")
        self.assertEqual(result["cleanup"]["qa-checkout"]["status"], "removed")

        git.reservation(self.repo, "reserve", "lifecycle/cleanup/first", "--path", str(ignored_file.parent),
                        "--role", "implementation", "--limit", str(result["worktree_limit"]))
        retained = engine.cleanup(self.repo, "lifecycle")
        self.assertEqual(retained["cleanup"]["first"], checkout)
        self.assertEqual(ignored_file.read_text(), "preserve this")
        self.assert_no_active_reservations()

        ignored_file.unlink()
        recorded = engine.status(self.repo, "lifecycle")
        preview = engine.cleanup(self.repo, "lifecycle", dry_run=True)
        self.assertTrue(preview["dry_run"])
        self.assertEqual(preview["cleanup"]["first"]["status"], "eligible")
        self.assertTrue(Path(checkout["path"]).is_dir())
        self.assertEqual(engine.status(self.repo, "lifecycle"), recorded)

        retry = engine.cleanup(self.repo, "lifecycle")
        self.assertEqual(retry["cleanup"]["first"]["status"], "removed")
        self.assertFalse(Path(checkout["path"]).exists())
        self.assert_no_active_reservations()
        self.assert_refs_preserved(retry)

    def test_checkout_remains_available_for_process_and_is_removed_after_it_exits(self):
        plan = self.plan()
        plan["final_checks"][0].append("--wait-for-release")
        started = self.fixture.fixtures / "final.starts"
        release = self.fixture.fixtures / "final.release"
        with self.fixture.background_run(plan) as supervisor:
            try:
                deadline = time.monotonic() + 8
                while not started.exists():
                    self.assertIsNone(supervisor.poll(), "Supervisor stopped before final QA")
                    self.assertLess(time.monotonic(), deadline, "Final check did not reach its gate")
                    time.sleep(0.025)
                state = engine.status(self.repo, "lifecycle")
                path = Path(state["tasks"]["first"]["worktree"])
                with subprocess.Popen(
                    [sys.executable, "-c", "import sys; sys.stdin.read()"],
                    cwd=path, stdin=subprocess.PIPE,
                ) as user_process:
                    try:
                        release.touch()
                        output, error = supervisor.communicate(timeout=10)
                        self.assertEqual(supervisor.returncode, 0, error)
                        result = json.loads(output)
                        self.assertEqual(result["status"], "accepted", result)
                        checkout = result["cleanup"]["first"]
                        self.assertEqual(checkout["status"], "retained", checkout)
                        self.assertIn("local process", checkout["reason"])
                        self.assertTrue(path.is_dir())
                    finally:
                        user_process.communicate(timeout=5)
            finally:
                release.touch()

        result = engine.cleanup(self.repo, "lifecycle")
        self.assertEqual(result["cleanup"]["first"]["status"], "removed")
        self.assertFalse(path.exists())
        self.assert_no_active_reservations()

    def test_accepted_legacy_checkout_without_recorded_identity_is_retained(self):
        with patch.object(engine, "_after_acceptance", side_effect=lambda _store, state, _repo: public_report(state)):
            result = self.run_plan()
        self.assertEqual(result["status"], "accepted", result)
        _, common = git.layout(self.repo)
        store = RunStore(common, "lifecycle")
        with store.supervisor():
            state = store.load()
            del state["checkout_identities"]
            store.save(state)

        legacy = engine.cleanup(self.repo, "lifecycle")
        self.assertEqual(set(legacy["cleanup"]), {"first", "qa-checkout"})
        for checkout in legacy["cleanup"].values():
            self.assertEqual(checkout["status"], "retained", checkout)
            self.assertIn("verified checkout identity", checkout["reason"])
            self.assertTrue(Path(checkout["path"]).is_dir())
        self.assert_no_active_reservations()

    def test_unverified_cto_and_non_native_backend_cannot_launch_full_access_workers(self):
        with patch("awo.worker_permissions.verified_full_access", return_value=False):
            with self.assertRaisesRegex(ValueError, "verifiably full-access CTO session"):
                self.run_plan(lead_provider="codex", inherit_full_access=True)
        self.assertEqual(engine.status(self.repo)["runs"], [])
        self.assertFalse((self.fixture.fixtures / "first.starts").exists())
        self.fixture.config["execution"]["backend"] = "herdr"
        with patch("awo.worker_permissions.verified_full_access", return_value=True):
            with self.assertRaisesRegex(ValueError, "Native backend"):
                self.run_plan(lead_provider="codex", inherit_full_access=True)
        self.assertEqual(engine.status(self.repo)["runs"], [])

    def test_plan_fields_do_not_enable_full_access_on_the_fake_worker(self):
        plan = self.plan()
        plan["inherit_full_access"] = True
        plan["worker_access"] = "full"
        with patch("awo.worker_permissions.verified_full_access", return_value=True) as proof:
            result = self.run_plan(plan, lead_provider="codex")
            proof.assert_not_called()
        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual(result["worker_access"], "scoped")
        argv, = self.fixture.starts("first")
        self.assertIn("--sandbox", argv)
        self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", argv)

    def test_verified_native_cto_passes_full_access_flags_only_to_fake_provider(self):
        plan = self.plan(provider="claude")
        with patch("awo.worker_permissions.verified_full_access", return_value=True) as proof:
            result = self.run_plan(plan, lead_provider="claude", inherit_full_access=True)
            proof.assert_called_once_with("claude")
        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual(result["worker_access"], "full")
        argv, = self.fixture.starts("first")
        self.assertIn("--dangerously-skip-permissions", argv)
        self.assertNotIn("--permission-mode", argv)
