import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

import test_awo_engine as fixtures
from awo import delivery, engine, leadership
from awo.execution import native


@unittest.skipUnless(native.supported(), "Native execution requires Linux process supervision")
class WorkersDeliver(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.repo = self.fixture.repo
        self.case = dict(goal="Support retries", requirements=["limit", "publish"], risks=[], expertise=["backend"],
                         route="parallel", reason="Two separable parts", delivery="workers", reviews=["plan"])
        self.evidence = {name: dict(check="replay", result="matched", passed=True) for name in ("limit", "publish")}

    def start(self, **changes):
        return leadership.checkpoint(self.repo, "retry", "start", None, {**self.case, **changes})

    def audited(self, **changes):
        """Open the case and let the Assumption Auditor finish, so that builders may start."""
        opened = self.start(**changes)
        self.assertEqual(self.run_plan("audit", self.task("audit", seat="EMP-111", requirements="drop"))["status"], "accepted")
        return opened

    def run_plan(self, run, *tasks):
        return engine.run(self.repo, self.plan(run, *tasks), self.fixture.config)

    def check_plan(self, run, *tasks):
        return engine.validate_plan(self.repo, self.plan(run, *tasks), self.fixture.config)["cto_case"]

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def show(self):
        return leadership.checkpoint(self.repo, "retry", "show")

    def finish(self):
        return leadership.checkpoint(self.repo, "retry", "finish", 1, dict(candidate="build", evidence=self.evidence))

    def task(self, name="first", **changes):
        base = dict(self.fixture.task(name, "EMP-008"), goal=f"{name}.txt holds the limit", requirements=["limit"],
                    acceptance=["The file exists"], checks=[["test", "-f", f"{name}.txt"]])
        return {k: v for k, v in {**base, **changes}.items() if v != "drop"}

    def plan(self, run, *tasks, **changes):
        return dict(self.fixture.plan(run, list(tasks), final_files=[f"{t['id']}.txt" for t in tasks]),
                    case="retry", final_checks=[["test", "-f", f"{t['id']}.txt"] for t in tasks], **changes)

    def lead(self, **changes):
        base = dict(id="publish", goal="The notes are published", requirements=["publish"], done_when=["Page is live"],
                    reason="irreversible", detail="Publishing cannot be undone", status="done",
                    evidence=dict(check="Opened the page", result="New version shown"))
        return {k: v for k, v in {**base, **changes}.items() if v != "drop"}

    def take(self, *items):
        return delivery.take(self.repo, "retry", {"tasks": list(items)})

    def test_case_closes_only_when_every_requirement_has_finished_work(self):
        self.assertIn("assign_small_goal_tasks", self.audited()["next_actions"])
        self.assertEqual(self.show()["open_requirements"], ["limit", "publish"])
        with self.assertRaisesRegex(ValueError, "limit; publish"):
            self.finish()
        plan = self.plan("build", self.task())
        preview = engine.validate_plan(self.repo, plan, self.fixture.config)
        self.assertEqual(preview["cto_case"], dict(case="retry", tasks=1, reviews_without_a_task=[], requirements_without_a_task=["publish"]))
        self.assertEqual(engine.run(self.repo, plan, self.fixture.config)["status"], "accepted")
        shown = self.show()
        self.assertEqual((shown["tasks"][1]["ref"], shown["tasks"][1]["done"], shown["open_requirements"]),
                         ("build/first", True, ["publish"]))
        self.assertFalse(shown["ready_to_finish"])
        self.assertEqual(self.take(self.lead(status="open", evidence="drop"))["open_tasks"], ["cto:publish"])
        with self.assertRaisesRegex(ValueError, "cto:publish"):
            self.finish()
        self.assertTrue(self.take(self.lead())["delivery_ready"])
        self.assertEqual(self.finish()["history"][-1]["delivered_by"],
                         dict(worker_tasks=2, worker_roles=["Assumption Auditor", "Backend Engineer"],
                              lead_tasks={"publish": "irreversible"}))
        for blocked in (lambda: self.take(self.lead()),
                        lambda: engine.validate_plan(self.repo, self.plan("late", self.task()), self.fixture.config)):
            with self.assertRaisesRegex(ValueError, "Closed"):
                blocked()

    def test_workers_deliver_unless_the_lead_says_otherwise(self):
        bare = {k: v for k, v in self.case.items() if k not in ("delivery", "reviews")}
        def start(case, **changes):
            return leadership.checkpoint(self.repo, case, "start", None, {**bare, **changes})["history"][0]
        for route in ("parallel", "specialist"):
            opened = start(route, route=route)
            self.assertEqual((opened["delivery"], opened["reviews"]), ("workers", ["plan"]))
        self.assertEqual(start("named", reviews=["plan", "change"])["reviews"], ["plan", "change"])
        for case, changes in (("solo", dict(route="solo")), ("review", dict(route="solo_review")),
                              ("research", dict(route="research"))):
            self.assertNotIn("delivery", start(case, **changes))
        self.assertNotIn("reviews", start("lead", delivery="lead"))
        with self.assertRaisesRegex(ValueError, "Expected fields"):
            start("both", delivery="lead", reviews=["plan"])
        split = dict(complexity="low", precision="ordinary", split="independent", verification="direct")
        self.assertIn("reconsider_delivery_by_workers", leadership.checkpoint(
            self.repo, "alone", "start", None, {**bare, "route": "solo", "assessment": split})["options"])

    def test_plan_without_a_case_names_the_open_one(self):
        plan = {k: v for k, v in self.plan("build", self.task(goal="drop", requirements="drop")).items() if k != "case"}
        self.assertNotIn("cto_case", engine.validate_plan(self.repo, plan, self.fixture.config))
        self.start()
        self.assertEqual(engine.validate_plan(self.repo, plan, self.fixture.config)["cto_case"], {"plan_names_no_case": ["retry"]})
        self.assertEqual(engine.run(self.repo, plan, self.fixture.config)["status"], "accepted")

    def test_guide_examples_are_valid(self):
        guide = (Path(__file__).parents[1] / "references" / "lead-run.md").read_text(encoding="utf-8")
        record = json.loads(guide.split("<<'JSON'\n")[1].split("\nJSON\n")[0])
        plan = json.loads(guide.split("```json\n")[1].split("```")[0])
        leadership.checkpoint(self.repo, "retry", "start", None, record)
        self.assertEqual(self.run_plan("audit", self.task("audit", seat="EMP-111", requirements="drop"))["status"], "accepted")
        self.assertEqual(engine.validate_plan(self.repo, plan, self.fixture.config)["cto_case"],
                         dict(case="retry", tasks=3, reviews_without_a_task=[], requirements_without_a_task=[]))

    def test_failed_task_stays_open_until_replaced(self):
        self.audited()
        failed = engine.run(self.repo, self.plan("one", self.task(checks=[["false"]])), self.fixture.config)
        self.assertNotEqual(failed["status"], "accepted")
        self.assertEqual(self.show()["open_tasks"], ["one/first"])
        for bad in ("one/none", "cto:publish"):
            with self.assertRaisesRegex(ValueError, "unfinished task"):
                engine.validate_plan(self.repo, self.plan("two", self.task("second", replaces=bad)), self.fixture.config)
        retry = self.plan("two", self.task("second", replaces="one/first"))
        self.assertEqual(engine.run(self.repo, retry, self.fixture.config)["status"], "accepted")
        self.assertEqual((self.show()["open_tasks"], self.show()["open_requirements"]), ([], ["publish"]))
        with self.assertRaisesRegex(ValueError, "unfinished task"):
            self.take(self.lead(reason="worker_failed", replaces="two/second"))

    def test_lead_takes_only_work_that_workers_cannot_finish(self):
        self.audited()
        engine.run(self.repo, self.plan("one", self.task(checks=[["false"]])), self.fixture.config)
        for bad in (self.lead(reason="faster"), self.lead(evidence="drop"), self.lead(reason="worker_failed"),
                    self.lead(replaces="one/first"), self.lead(requirements=["other"]), self.lead(requirements=[]),
                    self.lead(status="skipped"), self.lead(goal=""), self.lead(done_when=[]), self.lead(extra=1), "x"):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.take(self.lead(id="valid"), bad)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.take(self.lead(), self.lead())
        self.assertEqual(len(self.show()["tasks"]), 2)
        took = self.take(self.lead(id="limit", requirements=["limit"], reason="worker_failed", replaces="one/first"),
                         self.lead(reason="assembly"))
        self.assertEqual((took["open_tasks"], took["open_requirements"]), ([], ["publish"]))

    def test_plan_for_a_case_needs_small_tasks_with_a_goal(self):
        self.audited()
        def invalid(pattern, **changes):
            with self.assertRaisesRegex(ValueError, pattern):
                engine.validate_plan(self.repo, self.plan("build", self.task(**changes)), self.fixture.config)
        invalid("goal", goal="drop")
        invalid("goal", goal="x" * 301)
        invalid("acceptance", acceptance="drop")
        invalid("Split", acceptance=["x"] * 6)
        invalid("Split", writes=["a", "b", "c", "d"])
        invalid("requirements", requirements=["other"])
        invalid("check", checks="drop")
        engine.validate_plan(self.repo, self.plan("build", self.task()), self.fixture.config)

    def test_case_must_ask_for_worker_delivery(self):
        for bad in (dict(delivery="lead"), dict(route="solo"), dict(route="solo_review")):
            with self.assertRaises(ValueError):
                self.start(**bad)
        with self.assertRaisesRegex(ValueError, "Unknown"):
            engine.validate_plan(self.repo, self.plan("build", self.task()), self.fixture.config)
        for bad in (None, [], ["change"], ["plan", "plan"], ["plan", "speed"], "plan"):
            with self.assertRaisesRegex(ValueError, "reviews"):
                self.start(reviews=bad)
        del self.case["reviews"]
        self.start(delivery="lead")
        self.assertNotIn("open_tasks", self.show())
        with self.assertRaisesRegex(ValueError, "delivery"):
            self.take(self.lead())
        self.finish()

    def test_builders_wait_for_the_plan_audit_and_an_audit_shows_no_requirement(self):
        self.start()
        with self.assertRaisesRegex(ValueError, "Assumption Auditor"):
            self.check_plan("build", self.task())
        audit = self.task("audit", seat="EMP-111", requirements=["limit"])
        self.assertEqual(self.check_plan("audit", audit)["requirements_without_a_task"], ["limit", "publish"])
        self.run_plan("audit", audit)
        shown = self.show()
        self.assertEqual((shown["open_reviews"], shown["open_requirements"]), ([], ["limit", "publish"]))
        self.check_plan("build", self.task())

    def test_change_review_covers_all_and_only_current_work(self):
        self.audited(reviews=["plan", "change"])
        first, second = self.task(), self.task("second", seat="EMP-009", requirements=["publish"])
        review = dict(seat="EMP-154", requirements="drop")
        self.assertEqual(self.check_plan("build", first, second)["reviews_without_a_task"], ["change"])
        with self.assertRaisesRegex(ValueError, "needs"):
            self.check_plan("build", first, second, self.task("review", needs=["first"], **review))
        # A review that follows the last step also sees the steps before it.
        second["needs"] = ["first"]
        self.assertEqual(self.run_plan("build", first, second, self.task("review", needs=["second"], **review))["status"], "accepted")
        self.assertTrue(self.show()["delivery_ready"])
        (self.repo / "TASK.md").write_text("The limit is five.\n")
        self.git("add", "TASK.md")
        self.git("commit", "-qm", "Add the task")
        late = self.task("late", seat="EMP-142")
        with self.assertRaisesRegex(ValueError, "correction"):
            self.check_plan("fix", late)
        with self.assertRaisesRegex(ValueError, "not in TASK.md"):
            self.check_plan("fix", dict(late, correction=dict(source="TASK.md", quote="The limit is six")))
        late["correction"] = dict(source="TASK.md", quote="The limit is five")
        self.assertEqual(self.check_plan("fix", late)["reviews_without_a_task"], ["change"])
        self.run_plan("fix", late)
        self.assertEqual(self.show()["open_reviews"], ["change"])
        with self.assertRaisesRegex(ValueError, "latest work: change"):
            self.finish()
        self.run_plan("again", self.task("again", **review))
        self.assertEqual(self.show()["open_reviews"], [])

    def test_repairer_needs_the_words_of_the_task(self):
        self.audited()
        with self.assertRaisesRegex(ValueError, "correction"):
            self.check_plan("build", self.task(seat="EMP-142"))

    def test_lead_may_take_a_review_that_failed(self):
        self.start()
        self.run_plan("audit", self.task("audit", seat="EMP-111", requirements="drop", checks=[["false"]]))
        self.assertEqual(self.show()["open_reviews"], ["plan"])
        self.take(self.lead(id="audit", requirements=["limit"], reason="worker_failed", replaces="audit/audit"))
        self.assertEqual(self.show()["open_reviews"], [])
        self.check_plan("build", self.task())

    def test_plans_without_a_case_are_unchanged_and_may_use_a_goal(self):
        plan = self.fixture.plan("plain", [self.fixture.task("first", "EMP-008")], final_files=("first.txt",))
        self.assertNotIn("cto_case", engine.validate_plan(self.repo, plan, self.fixture.config))
        self.assertEqual(delivery.goal_prompt(plan["tasks"][0]), "")
        plan["tasks"][0]["goal"] = "first.txt exists"
        engine.validate_plan(self.repo, plan, self.fixture.config)

    def test_goal_text_reaches_the_worker_within_the_provider_limit(self):
        text = delivery.objective(self.task(acceptance=["One", "Two"]))
        self.assertEqual(text, "first.txt holds the limit Done when: (1) One (2) Two")
        self.assertLess(len(delivery.objective(self.task(acceptance=["x" * 1000] * 5))), delivery.OBJECTIVE_LIMIT)
        prompt = delivery.goal_prompt(self.task())
        for words in ("create_goal", "mark the goal complete as your last action", "blocked at once"):
            self.assertIn(words, prompt)


@unittest.skipUnless(native.supported(), "Native execution requires Linux process supervision")
class GoalTurns(unittest.TestCase):
    def run_turns(self, body):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        job = Path(temporary.name) / "job"
        self.addCleanup(native.stop, job)
        script = ("import json,time\n"
                  "def say(**e): print(json.dumps(e), flush=True)\n"
                  "def turn(kind):\n"
                  "    say(type='turn.started')\n"
                  "    say(type='item.completed', item={'type': kind, 'text': 'x'})\n"
                  "    say(type='turn.completed', usage={'input_tokens': 10, 'output_tokens': 2})\n" + body)
        native.start(job, Path(temporary.name), [sys.executable, "-c", script], 20, "codex")
        deadline = time.monotonic() + 10
        while (receipt := native.poll(job))["status"] == "running" and time.monotonic() < deadline:
            time.sleep(0.02)
        return receipt

    def test_worker_that_only_talks_is_stopped(self):
        receipt = self.run_turns("while True:\n    turn('agent_message'); time.sleep(0.05)\n")
        self.assertEqual((receipt["status"], receipt["failure_kind"]), ("failed", "goal_stalled"))

    def test_working_turns_continue_and_their_usage_adds_up(self):
        receipt = self.run_turns("for kind in ('agent_message', 'agent_message', 'tool_call', 'agent_message',"
                                 " 'agent_message'):\n    turn(kind); time.sleep(0.05)\n")
        self.assertEqual(receipt["status"], "succeeded")
        self.assertEqual(receipt["usage"], dict(input_tokens=50, output_tokens=10))


if __name__ == "__main__":
    unittest.main()
