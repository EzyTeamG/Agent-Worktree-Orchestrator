import contextlib
import io
import json
from pathlib import Path
import time
import unittest

from awo import cli, engine, git, plan_repair
from awo.execution import native
from awo.store import RunStore
import test_awo_engine as fixtures


@unittest.skipUnless(native.supported(), "Native execution requires Linux process supervision")
class PlanRepairTests(unittest.TestCase):
    run_id = "goal-repair"

    def setUp(self):
        self.fixture = fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.repo = self.fixture.repo
        _, common = git.layout(self.repo)
        self.store = RunStore(common, self.run_id)
        self.proposal = self.fixture.root / "revised.json"

    def invoke(self, *args):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = cli.main([*args, "--repo", str(self.repo), "--run", self.run_id])
        return code, output.getvalue(), errors.getvalue()

    def export(self):
        code, output, errors = self.invoke("plan", "export")
        self.assertEqual((code, errors), (0, ""))
        return json.loads(output)

    def repair(self, proposal, *, revision=1, apply=False):
        self.proposal.write_text(json.dumps(proposal), encoding="utf-8")
        args = ["plan", "repair", "--file", str(self.proposal), "--expect-revision", str(revision)]
        if apply:
            args.append("--apply")
        return self.invoke(*args)

    def waiting_run(self):
        question = self.fixture.fixtures / "question.outcome"
        question.write_text(json.dumps({
            "status": "waiting_input", "kind": "text", "question": "Which label should ship?",
        }), encoding="utf-8")
        tasks = [
            self.fixture.task("question", "EMP-008"),
            self.fixture.task("inventory", "EMP-009"),
            self.fixture.task("delivery", "EMP-010", needs=("question",)),
        ]
        tasks[2]["writes"].append("handoff.txt")
        plan = self.fixture.plan(self.run_id, tasks,
                                 final_files=["question.txt", "inventory.txt", "delivery.txt", "handoff.txt"])
        plan.pop("base_sha")
        plan["goal"] = "Ship the report together with its handoff."
        report = engine.run(self.repo, plan, self.fixture.config, lead_provider="codex")
        self.assertEqual(report["status"], "waiting_input", report)
        self.assertEqual(report["tasks"]["inventory"]["status"], "integrated")
        self.assertEqual(report["tasks"]["delivery"]["status"], "queued")
        return report

    def test_preview_and_apply_goal_and_split_preserve_existing_work(self):
        self.fixture.config["capacity"]["max_worktrees"] = 4
        before = self.waiting_run()
        exported = self.export()
        self.assertEqual(exported["run"], self.run_id)
        self.assertEqual(exported["revision"], 1)
        revised = exported["plan"]
        self.assertEqual(revised["base_sha"], self.fixture.base)
        self.assertEqual(revised["goal"], "Ship the report together with its handoff.")
        original_checks = revised["final_checks"]
        revised["goal"] = "Ship the reviewed report and give a second engineer ownership of the handoff."
        revised["tasks"][2]["writes"] = ["delivery.txt"]
        revised["tasks"].append(self.fixture.task("handoff", "EMP-011", needs=("question",)))
        qa = self.fixture.task("qa", "EMP-047", needs=("delivery", "handoff"))
        qa.pop("prompt")
        qa["writes"] = []
        revised["tasks"].append(qa)
        revised.update(parallel_implementation=True, worker_limit=3, worktree_limit=4)

        saved = self.store.state_file.read_bytes()
        reserved = git.reservation(self.repo, "list")["slots"]
        code, output, errors = self.repair(revised)
        self.assertEqual((code, errors), (0, ""))
        preview = json.loads(output)
        self.assertEqual(preview["worker_limit"], 3)
        self.assertEqual(preview["implementation_worktree_limit"], 3)
        self.assertEqual(preview["qa_reserved_slots"], 1)
        self.assertEqual(self.store.state_file.read_bytes(), saved)
        self.assertEqual(git.reservation(self.repo, "list")["slots"], reserved)
        self.assertFalse((self.fixture.fixtures / "handoff.starts").exists())

        code, output, errors = self.repair(revised, apply=True)
        self.assertEqual((code, errors), (0, ""))
        after = self.export()
        self.assertEqual(after["revision"], 2)
        self.assertEqual(after["plan"]["goal"], revised["goal"])
        self.assertEqual(after["plan"]["final_checks"], original_checks)
        state = engine.status(self.repo, self.run_id)
        self.assertEqual(state["worker_limit_source"], "plan")
        self.assertEqual(state["worktree_limit"], 4)
        self.assertEqual(state["candidate_sha"], before["candidate_sha"])
        self.assertEqual(before["tasks"]["delivery"]["dispatch_wait"]["task"], "question")
        self.assertNotIn("dispatch_wait", state["tasks"]["delivery"])
        for task in ("question", "inventory"):
            previous = {key: value for key, value in before["tasks"][task].items() if key != "dispatch_wait"}
            current = {key: value for key, value in state["tasks"][task].items() if key != "dispatch_wait"}
            self.assertEqual(current, previous)
        waiting = state["tasks"]["question"]
        self.assertTrue(Path(waiting["worktree"]).is_dir())
        self.assertEqual(git.reservation(self.repo, "list")["slots"], reserved)
        self.assertFalse((self.fixture.fixtures / "handoff.starts").exists())

        engine.answer(self.repo, self.run_id, "question", text="Ship the reviewed label.",
                      request_id=waiting["input_request"]["id"])
        code, output, errors = self.invoke("resume")
        self.assertEqual((code, errors), (0, ""))
        final = json.loads(output)
        self.assertEqual(final["status"], "accepted", final)
        self.assertEqual(final["worker_limit"], 3)
        self.assertEqual(final["implementation_worktree_limit"], 3)
        self.assertEqual(final["tasks"]["handoff"]["status"], "integrated")
        self.assertEqual(final["tasks"]["qa"]["status"], "verified")
        self.assertEqual(final["metrics"]["peak_recorded_running_workers"], 2)
        self.assertEqual(len(self.fixture.starts("handoff")), 1)
        self.assertEqual(len(self.fixture.starts("inventory")), 1)
        self.assertEqual(self.fixture.witness("final")["sha"], final["candidate_sha"])

    def test_repair_pins_worker_fallback_and_existing_worktree_layout(self):
        self.fixture.config["agents"]["codex_bin"] = str(self.fixture.fixtures / "missing-codex")
        self.fixture.config["agents"]["fallback_provider"] = "claude"
        before = self.waiting_run()
        state = self.store.load()
        self.assertEqual(state["provider_fallbacks"], {"codex": "claude"})
        self.assertEqual(state["checkout_layout"], "project")
        original_checkouts = state["checkouts"]

        proposal = self.export()["plan"]
        proposal["goal"] = "Preserve the original worker route and checkout while repairing the goal."
        proposal["tasks"][2]["writes"] = ["delivery.txt"]
        proposal["tasks"].append(self.fixture.task("handoff", "EMP-011", needs=("question",)))
        root, common = git.layout(self.repo)
        revision, changes, planned, preview = plan_repair._prepared_revision(
            root, common, state, proposal, expected_revision=1,
        )
        self.assertEqual(revision, 1)
        self.assertEqual(set(changes["fields"]), {"goal", "tasks"})
        self.assertEqual(planned["handoff"]["provider"], "claude")
        self.assertEqual(preview["providers"]["question"], "claude")
        self.assertEqual(preview["provider_fallbacks"], {"codex": "claude"})
        self.assertEqual(preview["executables"], state["executables"])
        self.assertEqual(preview["checkout_directory"], original_checkouts)
        self.assertEqual(preview["checkout_layout"], "project")

        code, output, errors = self.repair(proposal, apply=True)
        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(json.loads(output)["revision"], 2)
        after = self.store.load()
        self.assertEqual(after["provider_fallbacks"], {"codex": "claude"})
        self.assertEqual(after["checkouts"], original_checkouts)
        self.assertEqual(after["checkout_layout"], "project")
        self.assertEqual(after["tasks"]["question"]["provider"], "claude")
        self.assertEqual(after["tasks"]["handoff"]["provider"], "claude")

        question = after["tasks"]["question"]
        engine.answer(self.repo, self.run_id, "question", text="Keep the verified route.",
                      request_id=question["input_request"]["id"])
        final = engine.resume(self.repo, self.run_id)
        self.assertEqual(final["status"], "accepted", json.dumps({
            "status": final["status"], "checks": final.get("checks"), "tasks": final.get("tasks"),
            "provider_fallbacks": final.get("provider_fallbacks"),
        }, indent=2))
        self.assertEqual(final["provider_fallbacks"], {"codex": "claude"})
        self.assertEqual([task["provider"] for task in final["tasks"].values() if task["mode"] == "worktree"],
                         ["claude", "claude", "claude", "claude"])
        self.assertEqual(len(self.fixture.starts("question")), 2)
        for task in ("inventory", "delivery", "handoff"):
            self.assertEqual(len(self.fixture.starts(task)), 1)

    def test_invalid_repairs_cannot_replace_started_work_or_weaken_authority(self):
        self.waiting_run()
        saved = self.store.state_file.read_bytes()
        self.fixture.git("commit", "--allow-empty", "-m", "A later repository commit")
        new_base = self.fixture.git("rev-parse", "HEAD")
        candidates = {
            "started modified": lambda plan: plan["tasks"][0].update(prompt="Change the active question."),
            "integrated removed": lambda plan: plan["tasks"].pop(1),
            "checks removed": lambda plan: plan.update(final_checks=[]),
            "provider widened": lambda plan: plan["tasks"][2].update(provider="claude"),
            "base moved": lambda plan: plan.update(base_sha=new_base),
            "worktree budget reduced": lambda plan: plan.update(worktree_limit=2),
            "worktree budget above the configured maximum": lambda plan: plan.update(worktree_limit=4),
        }
        for change, revise in candidates.items():
            with self.subTest(change=change):
                proposal = self.export()["plan"]
                revise(proposal)
                code, output, errors = self.repair(proposal, apply=True)
                self.assertEqual((code, output), (1, ""))
                self.assertTrue(json.loads(errors)["error"])
                self.assertEqual(self.store.state_file.read_bytes(), saved)

    def test_repair_keeps_assignment_with_a_reservation_before_checkout_creation(self):
        self.waiting_run()
        state = self.store.load()
        worktree = Path(state["checkouts"]) / "delivery"
        git.reservation(self.repo, "reserve", f"{self.run_id}/delivery", "--path", str(worktree),
                        "--role", "implementation", "--limit", str(state["worktree_limit"]))
        self.assertFalse(worktree.exists())
        self.assertNotIn("worktree", state["tasks"]["delivery"])
        saved = self.store.state_file.read_bytes()
        reserved = git.reservation(self.repo, "list")["slots"]
        revised = self.export()["plan"]
        revised["tasks"].pop(2)
        replacement = self.fixture.task("replacement", "EMP-010", needs=("question",))
        replacement["writes"] = ["delivery.txt", "handoff.txt"]
        revised["tasks"].append(replacement)

        code, output, errors = self.repair(revised, apply=True)
        self.assertEqual((code, output), (1, ""))
        self.assertIn("delivery", json.loads(errors)["error"])
        self.assertIn("reserv", json.loads(errors)["error"].lower())
        self.assertEqual(self.store.state_file.read_bytes(), saved)
        self.assertEqual(git.reservation(self.repo, "list")["slots"], reserved)

    def test_preview_does_not_create_reservation_ledger_for_a_run_blocked_before_dispatch(self):
        plan = self.fixture.plan(self.run_id, [self.fixture.task("delivery", "EMP-010")],
                                 final_files=["delivery.txt"])
        self.fixture.config["capacity"]["min_free_disk_gib"] = 10**9
        result = engine.run(self.repo, plan, self.fixture.config)
        self.assertEqual(result["status"], "blocked", result)
        _, common = git.layout(self.repo)
        ledger = common / "herdr-worktree-slots.sqlite3"
        self.assertFalse(ledger.exists())
        saved = self.store.state_file.read_bytes()
        revised = self.export()["plan"]
        revised["tasks"][0]["prompt"] = "Refine the delivery assignment once capacity is available."

        code, output, errors = self.repair(revised)
        self.assertEqual((code, errors), (0, ""))
        self.assertFalse(json.loads(output)["applied"])
        self.assertFalse(ledger.exists())
        self.assertEqual(self.store.state_file.read_bytes(), saved)

    def test_in_progress_contract_check_keeps_original_producer_spec(self):
        producer = self.fixture.task("producer", "EMP-008")
        producer["contract_paths"] = ["control.txt"]
        producer["contract_checks"] = [self.fixture.check("contract", "--wait-for-release")]
        consumer = self.fixture.task("consumer", "EMP-009", needs=("producer",))
        consumer["dependency_gates"] = {"producer": "contract_verified"}
        plan = self.fixture.plan(self.run_id, [producer, consumer], final_files=["producer.txt", "consumer.txt"])
        with self.fixture.background_run(plan) as supervisor:
            deadline = time.monotonic() + 5
            while not (self.fixture.fixtures / "contract.starts").exists():
                if supervisor.poll() is not None or time.monotonic() >= deadline:
                    self.fail("The original supervisor did not start the contract check.")
                time.sleep(0.025)
            supervisor.terminate()
            supervisor.wait(timeout=5)

        self.addCleanup(engine.stop, self.repo, self.run_id)
        state = self.store.load()
        key = f"contract_verified/producer/{self.fixture.base}"
        self.assertEqual(state["checks"][key]["status"], "running")
        self.assertNotIn("gates", state["tasks"]["producer"])
        self.assertFalse(state["tasks"]["producer"]["attempts"])
        saved = self.store.state_file.read_bytes()
        revised = self.export()["plan"]
        revised["tasks"][0]["contract_checks"] = [self.fixture.check("replacement")]

        code, output, errors = self.repair(revised, apply=True)
        self.assertEqual((code, output), (1, ""))
        self.assertIn("producer", json.loads(errors)["error"])
        self.assertEqual(self.store.state_file.read_bytes(), saved)

        (self.fixture.fixtures / "contract.release").touch()
        final = engine.resume(self.repo, self.run_id)
        self.assertEqual(final["status"], "accepted", final)
        self.assertEqual(final["tasks"]["producer"]["gates"]["contract_verified"]["sha"], self.fixture.base)
        self.assertEqual((self.fixture.fixtures / "contract.starts").read_text().splitlines(), ["started"])
        self.assertFalse((self.fixture.fixtures / "replacement.json").exists())

    def test_stale_revision_and_active_supervisor_leave_revised_plan_in_place(self):
        before = self.waiting_run()
        revised = self.export()["plan"]
        revised["goal"] = "First approved revision."
        code, output, errors = self.repair(revised, apply=True)
        self.assertEqual((code, errors), (0, ""))
        self.assertTrue(json.loads(output))
        after = engine.status(self.repo, self.run_id)
        self.assertEqual(after["tasks"]["delivery"]["dispatch_wait"], before["tasks"]["delivery"]["dispatch_wait"])
        saved = self.store.state_file.read_bytes()

        revised["goal"] = "Overlapping revision."
        code, output, errors = self.repair(revised, apply=True)
        self.assertEqual((code, output), (1, ""))
        self.assertIn("revision", json.loads(errors)["error"].lower())
        self.assertEqual(self.store.state_file.read_bytes(), saved)

        with self.store.supervisor():
            code, output, errors = self.repair(revised, revision=2, apply=True)
            self.assertEqual((code, output), (1, ""))
            self.assertIn("supervisor", json.loads(errors)["error"].lower())
            self.assertEqual(self.store.state_file.read_bytes(), saved)
        self.assertEqual(self.export()["plan"]["goal"], "First approved revision.")
