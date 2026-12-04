import json
import time
import unittest
from unittest.mock import patch

from awo import engine, git
from awo.execution import herdr, native
import test_awo_engine as fixtures


@unittest.skipUnless(native.supported(), "Native execution requires Linux process supervision")
class DispatchDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()

    def qa(self, *needs):
        task = self.fixture.task("qa", "EMP-047", needs=needs)
        del task["prompt"]
        task["writes"] = []
        return task

    def test_dry_run_shows_first_wave_and_warns_about_unnecessary_serial_order(self):
        producer = self.fixture.task("producer", "EMP-008")
        producer["contract_paths"] = ["control.txt"]
        producer["contract_checks"] = [self.fixture.check("contract")]
        consumer = self.fixture.task("consumer", "EMP-009", needs=("producer",))
        consumer["dependency_gates"] = {"producer": "contract_verified"}
        downstream = self.fixture.task("downstream", "EMP-010", needs=("producer",))
        plan = self.fixture.plan("preview", [producer, consumer, downstream, self.qa("consumer", "downstream")],
                                 final_files=("producer.txt", "consumer.txt", "downstream.txt"))
        checkout_list = git.worktrees(self.fixture.repo)
        _, common = git.layout(self.fixture.repo)

        serial = engine.validate_plan(self.fixture.repo, plan, self.fixture.config, runnable=True)["dispatch_preview"]
        self.assertEqual(serial["first_wave"], ["producer"])
        self.assertEqual(serial["waiting"]["consumer"]["code"], "worker_capacity")
        self.assertEqual(serial["waiting"]["downstream"]["gate"], "integrated")
        self.assertEqual(serial["qa_worktree"], "baseline_then_release")
        self.assertTrue(serial["warnings"])

        plan["parallel_implementation"] = True
        parallel = engine.validate_plan(self.fixture.repo, plan, self.fixture.config, runnable=True)["dispatch_preview"]
        self.assertEqual(parallel["first_wave"], ["producer", "consumer"])
        self.assertEqual(parallel["qa_worktree"], "before_implementation")
        self.assertEqual(parallel["warnings"], [])
        self.assertEqual(checkout_list, git.worktrees(self.fixture.repo))
        self.assertFalse((common / "herdr-worktree-slots.sqlite3").exists())

    def test_cto_worker_limit_overrides_legacy_cap_and_respects_qa_slot(self):
        seats = ("EMP-008", "EMP-009", "EMP-010", "EMP-011", "EMP-012")
        ids = [f"worker-{index}" for index in range(5)]
        tasks = [self.fixture.task(task, seat) for task, seat in zip(ids, seats)]
        repo, config = self.fixture.repo, self.fixture.config
        config["capacity"]["max_worktrees"] = 6
        plan = self.fixture.plan("cto-capacity", tasks + [self.qa(*ids)],
                                 final_files=tuple(f"{task}.txt" for task in ids), parallel=True)
        plan["worktree_limit"] = 6

        legacy = engine.validate_plan(repo, plan, config, runnable=True)
        self.assertEqual(legacy["worker_limit_source"], "legacy_config")
        self.assertEqual(legacy["worker_limit"], 2)
        self.assertEqual(legacy["dispatch_preview"]["first_wave"], ids[:2])

        plan.update(worker_limit=5, worktree_limit=4)
        constrained = engine.validate_plan(repo, plan, config, runnable=True)
        self.assertEqual(constrained["worker_limit_source"], "plan")
        self.assertEqual(constrained["worker_limit"], 5)
        self.assertEqual(constrained["qa_reserved_slots"], 1)
        self.assertEqual(constrained["implementation_worktree_limit"], 3)
        self.assertEqual(constrained["dispatch_preview"]["first_wave"], ids[:3])
        self.assertEqual(constrained["dispatch_preview"]["waiting"][ids[3]]["code"], "worktree_capacity")

        plan["worktree_limit"] = 6
        report = engine.run(repo, plan, config)
        self.assertEqual(report["status"], "accepted", report)
        self.assertEqual(report["requested_worker_limit"], 5)
        self.assertEqual(report["worker_limit_source"], "plan")
        self.assertEqual(report["metrics"]["peak_recorded_running_workers"], 5)
        self.assertEqual(report["tasks"]["qa"]["status"], "verified")

    def test_cto_worker_limit_validates_serial_plan_and_standalone_dispatch(self):
        repo, config = self.fixture.repo, self.fixture.config
        tasks = [self.fixture.task("first", "EMP-008"), self.fixture.task("second", "EMP-009")]
        plan = self.fixture.plan("cto-serial", tasks, final_files=("first.txt", "second.txt"))
        for invalid in (True, 0, 51, "5", None):
            with self.subTest(worker_limit=invalid), self.assertRaisesRegex(ValueError, "between 1 and 50"):
                engine.validate_plan(repo, {**plan, "worker_limit": invalid}, config)
        with self.assertRaisesRegex(ValueError, "requires parallel_implementation"):
            engine.validate_plan(repo, {**plan, "worker_limit": 2}, config)
        preview = engine.validate_plan(repo, {**plan, "worker_limit": 1}, config, runnable=True)
        self.assertEqual(preview["dispatchable"], ["first"])
        self.assertEqual(preview["dispatch_preview"]["first_wave"], ["first"])
        self.assertEqual(preview["dispatch_preview"]["warnings"], [])

    def test_herdr_run_rejects_a_different_session_before_creating_worktrees(self):
        repo, config = self.fixture.repo, self.fixture.config
        config["execution"]["backend"] = "herdr"
        source = {"path": "/tmp/original-session.sock", "device": 1, "inode": 2}
        config["herdr"]["source_context"] = source
        worktrees = git.worktrees(repo)
        task = self.fixture.task("worker", "EMP-008")
        plan = self.fixture.plan("session-pin", [task], final_files=("worker.txt",))

        with patch.object(herdr, "_context", return_value={**source, "inode": 3}):
            for result in (engine.run(repo, plan, config), engine.resume(repo, "session-pin")):
                self.assertEqual(result["status"], "blocked")
                self.assertEqual(result["tasks"]["worker"]["dispatch_wait"]["code"], "herdr_context")
                self.assertEqual(result["tasks"]["worker"]["attempts"], [])
                self.assertNotIn(source["path"], json.dumps(result))

        self.assertEqual(git.worktrees(repo), worktrees)
        self.assertIsNone(git.ref_value(repo, "awo/session-pin/integration"))

    def test_report_shows_current_ownership_and_dependency_then_clears_them(self):
        owner = self.fixture.task("finishing", "EMP-008")
        same_seat = self.fixture.task("same-seat", "EMP-008")
        overlap = self.fixture.task("overlap", "EMP-009")
        overlap["writes"].append("finishing.txt")
        downstream = self.fixture.task("downstream", "EMP-010", needs=("finishing",))
        plan = self.fixture.plan("live", [owner, same_seat, overlap, downstream, self.qa("downstream")],
                                 final_files=("finishing.txt", "same-seat.txt", "overlap.txt", "downstream.txt"),
                                 parallel=True)

        with self.fixture.background_run(plan) as supervisor:
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline:
                if (self.fixture.fixtures / "finishing.starts").exists():
                    report = engine.status(self.fixture.repo, "live")
                    if report["tasks"]["overlap"].get("dispatch_wait"):
                        break
                self.assertIsNone(supervisor.poll(), "Supervisor exited before the waits were published.")
                time.sleep(0.025)
            else:
                self.fail("Dispatch waits were never published.")

            tasks = report["tasks"]
            self.assertEqual(tasks["same-seat"]["dispatch_wait"]["code"], "seat_occupied")
            self.assertEqual(tasks["overlap"]["dispatch_wait"]["code"], "write_overlap")
            self.assertEqual(tasks["downstream"]["dispatch_wait"]["task"], "finishing")
            self.assertEqual(tasks["downstream"]["dispatch_wait"]["gate"], "integrated")
            self.assertEqual(tasks["qa"]["dispatch_wait"]["code"], "final_candidate")
            self.assertNotIn("dispatch_wait", tasks["finishing"])
            (self.fixture.fixtures / "finish").touch()
            stdout, stderr = supervisor.communicate(timeout=12)

        self.assertEqual(supervisor.returncode, 0, stderr)
        final = json.loads(stdout)
        self.assertEqual(final["status"], "accepted", final)
        self.assertTrue(all("dispatch_wait" not in task for task in final["tasks"].values()))

    def test_missing_qa_reservation_identifies_the_first_blocker(self):
        repo = self.fixture.repo
        for index in range(3):
            git.reservation(repo, "reserve", f"other/{index}", "--path", str(self.fixture.root / f"held-{index}"),
                            "--role", "implementation", "--limit", "3")
        worker = self.fixture.task("worker", "EMP-008")
        plan = self.fixture.plan("qa-capacity", [worker, self.qa("worker")], final_files=("worker.txt",), parallel=True)

        preview = engine.validate_plan(repo, plan, self.fixture.config, runnable=True)["dispatch_preview"]
        self.assertEqual(preview["first_wave"], [])
        self.assertEqual(preview["existing_reservations"], 3)
        self.assertEqual(preview["waiting"]["worker"]["code"], "qa_capacity")

        report = engine.run(repo, plan, self.fixture.config)

        self.assertEqual(report["status"], "blocked", report)
        self.assertEqual(report["tasks"]["worker"]["dispatch_wait"]["code"], "qa_capacity")
        self.assertIn("baseline QA", report["reason"])
        self.assertFalse((self.fixture.fixtures / "worker.starts").exists())
