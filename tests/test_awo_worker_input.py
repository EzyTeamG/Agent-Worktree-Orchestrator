import json
from pathlib import Path
import time
import unittest
from unittest.mock import patch

from awo import engine, git
from awo.execution import herdr, native
from awo.store import RunStore
import test_awo_engine as fixtures


@unittest.skipUnless(native.supported(), "Native execution requires Linux process supervision")
class WorkerInputTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.repo = self.fixture.repo

    def request(self, task, outcome):
        (self.fixture.fixtures / f"{task}.outcome").write_text(
            json.dumps(outcome) if outcome is not None else "", encoding="utf-8"
        )

    def plan(self, *tasks, parallel=False):
        final_files = [f"{task['id']}.txt" for task in tasks]
        assigned = list(tasks)
        if parallel:
            qa = self.fixture.task("qa", "EMP-047", needs=[task["id"] for task in tasks])
            del qa["prompt"]
            qa["writes"] = []
            assigned.append(qa)
        return self.fixture.plan(
            "questions", assigned, final_files=final_files, parallel=parallel
        )

    def run_plan(self, plan):
        return engine.run(self.repo, plan, self.fixture.config)

    def test_choice_keeps_checkout_releases_progress_and_reuses_confirmed_session(self):
        question = "Which layout should I implement?"
        selected = "private-choice-witness"
        self.request("asking", {
            "status": "waiting_input", "kind": "choice", "question": question,
            "options": ["Grid", selected],
        })
        asking = self.fixture.task("asking", "EMP-008")
        independent = self.fixture.task("independent", "EMP-009")
        self.fixture.config["capacity"]["initial_parallelism"] = 1
        report = self.run_plan(self.plan(asking, independent, parallel=True))

        self.assertEqual(report["status"], "waiting_input", report)
        worker = report["tasks"]["asking"]
        self.assertEqual(worker["status"], "waiting_input")
        self.assertEqual(worker["input_request"]["kind"], "choice")
        self.assertEqual(worker["input_request"]["question"], question)
        self.assertEqual(worker["input_request"]["options"], ["Grid", selected])
        self.assertEqual(report["tasks"]["independent"]["status"], "integrated")
        self.assertTrue(Path(worker["worktree"]).is_dir())
        reservation = git.reservation(self.repo, "list")["slots"]
        self.assertTrue(any(slot["task"] == "questions/asking" for slot in reservation))
        self.assertFalse((self.fixture.fixtures / "final.json").exists())

        with self.assertRaises((ValueError, RuntimeError)):
            engine.answer(self.repo, "questions", "asking", choice=3)
        with self.assertRaises((ValueError, RuntimeError)):
            engine.answer(self.repo, "questions", "asking", choice=2, request_id="999")
        engine.answer(self.repo, "questions", "asking", choice=2, request_id=worker["input_request"]["id"])
        try:
            engine.answer(self.repo, "questions", "asking", choice=1)
        except (ValueError, RuntimeError):
            pass

        final = engine.resume(self.repo, "questions")
        self.assertEqual(final["status"], "accepted", final)
        first, resumed = self.fixture.starts("asking")
        self.assertNotIn("resume", first[:2])
        self.assertEqual(resumed[:2], ["exec", "resume"])
        self.assertIn(fixtures.CODEX_SESSION, resumed)
        self.assertIn(selected, (self.fixture.fixtures / "asking.reply").read_text(encoding="utf-8"))
        self.assertEqual(self.fixture.witness("final")["sha"], final["candidate_sha"])

    def test_unstructured_question_waits_and_text_reply_can_start_a_fresh_attempt(self):
        self.request("asking", None)
        (self.fixture.fixtures / "asking.no-session").touch()
        asking = self.fixture.task("asking", "EMP-008")
        report = self.run_plan(self.plan(asking))
        self.assertEqual(report["status"], "waiting_input", report)
        self.assertEqual(report["tasks"]["asking"]["input_request"]["kind"], "unclassified")
        self.assertEqual(report["tasks"]["asking"]["input_request"]["question"], "Which branch?")
        self.assertEqual(report["candidate_sha"], self.fixture.base)
        self.assertFalse((self.fixture.fixtures / "final.json").exists())

        reply = "private-text-witness"
        engine.answer(self.repo, "questions", "asking", text=reply)
        self.assertNotIn(reply, json.dumps(engine.status(self.repo, "questions")))
        final = engine.resume(self.repo, "questions")
        self.assertEqual(final["status"], "accepted", final)
        self.assertEqual([args[0] for args in self.fixture.starts("asking")], ["exec", "exec"])
        self.assertNotIn("resume", self.fixture.starts("asking")[1][:2])
        self.assertIn(reply, (self.fixture.fixtures / "asking.reply").read_text(encoding="utf-8"))
        self.assertNotIn(reply, json.dumps(final))

    def test_permission_request_reply_preserves_the_original_native_policy(self):
        self.request("asking", {
            "status": "waiting_input", "kind": "permission", "question": "May I run the external checker?"
        })
        asking = self.fixture.task("asking", "EMP-008", provider="claude")
        report = self.run_plan(self.plan(asking))
        self.assertEqual(report["status"], "waiting_input", report)
        self.assertEqual(report["tasks"]["asking"]["input_request"]["kind"], "permission")
        self.assertEqual(len(self.fixture.starts("asking")), 1)
        self.assertFalse((self.fixture.fixtures / "final.json").exists())

        engine.answer(self.repo, "questions", "asking", text="Use the local verifier instead.")
        final = engine.resume(self.repo, "questions")
        self.assertEqual(final["status"], "accepted", final)
        initial, resumed = self.fixture.starts("asking")
        for argv in (initial, resumed):
            self.assertEqual(argv[argv.index("--permission-prompts") + 1], "none")
            self.assertEqual(argv[argv.index("--permission-mode") + 1], "acceptEdits")
            self.assertNotIn("--dangerously-skip-permissions", argv)
        self.assertEqual(resumed[resumed.index("--resume") + 1], fixtures.CLAUDE_SESSION)

    def test_missing_codex_rollout_retries_once_with_same_reply_and_scope(self):
        self.request("asking", {"status": "waiting_input", "kind": "text", "question": "Which label?"})
        (self.fixture.fixtures / "asking.resume-missing").touch()
        asking = self.fixture.task("asking", "EMP-008")
        report = self.run_plan(self.plan(asking))
        self.assertEqual(report["status"], "waiting_input", report)
        reply = "Keep the reviewed label from the previous question."
        engine.answer(self.repo, "questions", "asking", text=reply)

        final = engine.resume(self.repo, "questions")

        self.assertEqual(final["status"], "accepted", final)
        first, rejected, fresh = self.fixture.starts("asking")
        self.assertEqual(first[0], "exec")
        self.assertEqual(rejected[:2], ["exec", "resume"])
        self.assertIn(fixtures.CODEX_SESSION, rejected)
        self.assertNotIn("resume", fresh[:2])
        self.assertNotIn(fixtures.CODEX_SESSION, fresh)
        self.assertIn("--sandbox", fresh)
        self.assertEqual(fresh[fresh.index("--sandbox") + 1], "workspace-write")
        self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", fresh)
        self.assertIn(reply, (self.fixture.fixtures / "asking.reply").read_text(encoding="utf-8"))
        self.assertNotIn(reply, json.dumps(final))
        self.assertEqual(self.fixture.witness("final")["sha"], final["candidate_sha"])

    def test_herdr_reply_survives_resume_outside_the_original_session(self):
        self.request("asking", {"status": "waiting_input", "kind": "text", "question": "Which label?"})
        report = self.run_plan(self.plan(self.fixture.task("asking", "EMP-008")))
        request = report["tasks"]["asking"]["input_request"]
        engine.answer(self.repo, "questions", "asking", text="Use the reviewed label.", request_id=request["id"])
        _, common = git.layout(self.repo)
        store = RunStore(common, "questions")
        with store.supervisor():
            state = store.load()
            state["backend"] = "herdr"
            original = Path(state["tasks"]["asking"]["attempts"][0]["job"])
            (original / "herdr.json").write_text(
                json.dumps({"context": {"socket": "original"}, "permission_policy": herdr._PERMISSION_POLICY}),
                encoding="utf-8",
            )
            store.save(state)

        with patch.object(herdr, "_context", return_value={"socket": "other"}), patch.object(herdr, "_submit") as submit:
            deferred = engine.resume(self.repo, "questions")
        submit.assert_not_called()
        self.assertEqual(deferred["status"], "waiting_input", deferred)
        waiting = store.load()["tasks"]["asking"]
        self.assertEqual(waiting["input_request"]["id"], request["id"])
        self.assertIn("original Herdr session", waiting["reason"])
        self.assertEqual(len(waiting["attempts"]), 1)
        self.assertFalse((original.parent / "2" / "herdr.json").exists())

        with (patch.object(herdr, "_verified_executable", return_value="herdr"),
              patch.object(herdr, "_completed_turn", return_value={}),
              patch.object(herdr, "_submit") as submit,
              patch.object(herdr, "poll", return_value={"status": "unknown", "reason": "Test dispatch observed"})):
            (original / "herdr.json").write_text(
                json.dumps({"checkout": waiting["worktree"], "permission_policy": herdr._PERMISSION_POLICY}),
                encoding="utf-8",
            )
            continued = engine.resume(self.repo, "questions")

        self.assertEqual(continued["tasks"]["asking"]["status"], "unknown", continued)
        submit.assert_called_once()
        self.assertIn("Use the reviewed label.", submit.call_args.args[4])
        self.assertEqual(len(store.load()["tasks"]["asking"]["attempts"]), 2)

    def test_reply_can_be_recorded_while_an_independent_worker_is_running(self):
        self.request("asking", {"status": "waiting_input", "kind": "text", "question": "Which label?"})
        asking = self.fixture.task("asking", "EMP-008")
        finishing = self.fixture.task("finishing", "EMP-009")
        with self.fixture.background_run(self.plan(asking, finishing, parallel=True)) as supervisor:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if (self.fixture.fixtures / "asking.starts").exists():
                    report = engine.status(self.repo, "questions")
                    if report["tasks"]["asking"]["status"] == "waiting_input" and report["tasks"]["finishing"]["status"] == "running":
                        break
                if supervisor.poll() is not None:
                    self.fail(f"Supervisor exited before the question: {supervisor.communicate()}")
                time.sleep(0.025)
            else:
                self.fail("Independent worker and waiting task were not observed together")

            engine.answer(self.repo, "questions", "asking", text="Use the reviewed label.")
            (self.fixture.fixtures / "finish").touch()
            stdout, stderr = supervisor.communicate(timeout=10)
            self.assertEqual(supervisor.returncode, 0, stderr)
        self.assertEqual(json.loads(stdout)["status"], "accepted", stdout)
