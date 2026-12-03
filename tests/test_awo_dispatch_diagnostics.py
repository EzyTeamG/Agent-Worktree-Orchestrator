import json
import time
import unittest

from awo import engine, git
from awo.execution import native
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
