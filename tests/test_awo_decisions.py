from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest

import test_awo_engine as fixtures
import test_awo_project_memory as memory_fixtures
from awo import cli, decisions, engine, leadership, worker_input
from awo.execution import native
from awo.project_memory import ProjectMemory


@unittest.skipUnless(native.supported(), "Native execution requires Linux process supervision")
class ContestedDecisions(unittest.TestCase):
    def setUp(self):
        self.memories = memory_fixtures.ProjectMemoryTests()
        self.addCleanup(self.memories.doCleanups)
        self.memories.setUp()
        self.fixture = self.memories.fixture
        self.repo = self.fixture.repo
        (self.repo / "contract.md").write_text("Clients retry\n  five times.\nA lost reply is not a failure.\n")
        self.case = dict(goal="Support retries", requirements=["limit"], risks=[], expertise=["backend"],
                         route="solo", reason="one writer",
                         assessment=dict(complexity="low", precision="strict", split="coupled", verification="direct"))
        self.finish = dict(candidate="build-1",
                           evidence=dict(limit=dict(check="replay", result="matched", passed=True)))
        self.evidence = dict(source="contract.md", quote="Clients retry five times.")
        self.fits = "Three is within the range the contract allows"
        self.resolution = dict(source="contract.md", quote="A lost reply is not a failure.")

    def start(self, case="retry"):
        return leadership.checkpoint(self.repo, case, "start", None, self.case)

    def close(self, revision=1, case="retry", data=None):
        return leadership.checkpoint(self.repo, case, "finish", revision, data or self.finish)

    def show(self, case="retry"):
        return leadership.checkpoint(self.repo, case, "show")

    def item(self, **changes):
        base = dict(id="limit", question="How many retries?", recorded="3", chosen="5", action="change",
                    status="settled", evidence=self.evidence)
        return {k: v for k, v in {**base, **changes}.items() if v != "drop"}

    def decide(self, *items, case="retry"):
        return decisions.record(self.repo, case, {"decisions": list(items)})

    def handoff(self, run, doubts, task="parser", attempt=1):
        memory = ProjectMemory(self.repo)
        folder = self.fixture.root / f"journal-{run}-{task}-{attempt}"
        memory.import_record(folder, "update", dict(run=run, task=task, attempt=attempt,
                                                    handoff={**self.memories.handoff, "doubts": doubts}))

    def test_case_without_contested_decisions_still_closes(self):
        self.assertIn("record_contested_decisions", self.start()["next_actions"])
        self.assertTrue(self.show()["ready_to_finish"])
        self.assertEqual(self.close()["history"][-1]["decisions"]["recorded"], 0)

    def test_open_decision_blocks_finish_until_settled(self):
        self.start()
        self.assertFalse(self.decide(self.item(status="open", evidence="drop"))["ready_to_finish"])
        with self.assertRaisesRegex(ValueError, "Open decisions: limit"):
            self.close()
        self.assertEqual(self.show()["revision"], 1)
        result = self.decide(self.item())
        self.assertEqual((result["decisions"][0]["revision"], result["ready_to_finish"]), (2, True))
        self.assertEqual(self.decide(self.item())["decisions"][0]["revision"], 2)
        self.close()
        with self.assertRaisesRegex(ValueError, "Closed"):
            self.decide(self.item())

    def test_change_fill_and_withhold_need_evidence(self):
        self.start()
        for changes in (dict(), dict(action="fill", recorded=None), dict(action="withhold", chosen=None)):
            with self.assertRaisesRegex(ValueError, "needs evidence"):
                self.decide(self.item(evidence="drop", **changes))
            self.decide(self.item(**changes))
        self.decide(self.item(action="keep", chosen="3", evidence="drop"))

    def test_contested_change_or_withhold_needs_other_words(self):
        self.start()
        review = dict(reviewer="EMP-047", chosen="3", evidence="The table lists three")
        for contested in (dict(doubt="The scope is unclear"), dict(review=review),
                          dict(action="withhold", chosen=None, review=review)):
            with self.assertRaisesRegex(ValueError, "contested"):
                self.decide(self.item(**contested))
            with self.assertRaisesRegex(ValueError, "repeats"):
                self.decide(self.item(resolution=self.evidence, **contested))
            self.decide(self.item(resolution=self.resolution, **contested))
        self.decide(self.item(review=dict(review, chosen="5")))
        self.decide(self.item(action="keep", chosen="3", evidence="drop", doubt="The scope is unclear", still_possible=self.fits),
                    self.item(id="delay", action="fill", recorded=None, doubt="No unit is given"))
        closed = self.close()["history"][-1]["decisions"]
        self.assertEqual((closed["kept_with_doubt"], closed["filled_with_doubt"]), (["limit"], ["delay"]))

    def test_doubt_keeps_only_a_value_that_is_still_possible(self):
        self.start()
        keep = dict(action="keep", chosen="3", evidence="drop", doubt="No limit is recorded for this client")
        with self.assertRaisesRegex(ValueError, "still_possible"):
            self.decide(self.item(**keep))
        with self.assertRaisesRegex(ValueError, "rules out"):
            self.decide(self.item(**keep, still_possible=self.fits, ruled_out=self.resolution))
        change = dict(doubt=keep["doubt"], inference="No exception is listed in contract.md")
        with self.assertRaisesRegex(ValueError, "ruled_out"):
            self.decide(self.item(**change, resolution=self.resolution))
        with self.assertRaisesRegex(ValueError, "repeats"):
            self.decide(self.item(**change, ruled_out=self.evidence))
        with self.assertRaisesRegex(ValueError, "missing record"):
            self.decide(self.item(**change, action="withhold", chosen=None, resolution=self.resolution))
        with self.assertRaisesRegex(ValueError, "contested"):
            self.decide(self.item(doubt="Unclear", action="withhold", chosen=None, ruled_out=self.resolution))
        self.decide(self.item(**change, ruled_out=self.resolution))
        self.assertEqual(self.close()["history"][-1]["decisions"]["changed_with_doubt"], ["limit"])

    def test_a_case_holds_ten_decisions(self):
        self.start()
        self.decide(*(self.item(id=f"q{n}") for n in range(10)))
        self.decide(self.item(id="q3", chosen="6"))
        with self.assertRaisesRegex(ValueError, "up to 10"):
            self.decide(self.item(id="q10"))

    def test_quotes_are_matched_in_text_files_only(self):
        self.start()
        with self.assertRaisesRegex(ValueError, "not in contract.md"):
            self.decide(self.item(evidence=dict(source="contract.md", quote="Clients retry nine times")))
        (self.repo / "scan.pdf").write_bytes(b"\xff\xfe\x00")
        for source in ("scan.pdf", "missing.md", "https://example.com/contract", "a" * 900):
            result = self.decide(self.item(evidence=dict(source=source, quote="five")))
            self.assertEqual(result["decisions"][0]["quote_checks"], {"evidence": "unchecked"})
        self.assertEqual(self.close()["history"][-1]["decisions"]["unchecked_quotes"], ["limit"])

    def test_invalid_batch_writes_nothing(self):
        self.start()
        for bad in (self.item(action="keep"), self.item(chosen="3"), self.item(recorded=None),
                    self.item(action="withhold"), self.item(status="done"), self.item(extra="x"),
                    self.item(question=""), self.item(id="../x"), self.item(settles=["a/b/1/1"]),
                    self.item(settles="a"), self.item(review=dict(reviewer="x")), "limit"):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.decide(self.item(id="valid"), bad)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.decide(self.item(), self.item())
        for bad in ({}, {"decisions": []}, [], {"decisions": [self.item()], "force": True}):
            with self.assertRaises(ValueError):
                decisions.record(self.repo, "retry", bad)
        with self.assertRaisesRegex(ValueError, "Unknown"):
            self.decide(self.item(), case="other")
        self.assertEqual(self.show()["decisions"], [])

    def test_worker_doubt_must_be_addressed_by_a_settled_decision(self):
        self.handoff("earlier", ["Belongs to finished work"])
        self.start()
        self.assertEqual(self.show()["open_doubts"], {})
        self.handoff("build", ["Used 5 retries. The scope is unclear"])
        ref = "build/parser/1/1"
        self.assertEqual(self.show()["open_doubts"], {ref: "Used 5 retries. The scope is unclear"})
        with self.assertRaisesRegex(ValueError, ref):
            self.close()
        self.assertIn(ref, self.decide(self.item(status="open", settles=[ref]))["open_doubts"])
        with self.assertRaisesRegex(ValueError, "contested"):
            self.decide(self.item(settles=[ref]))
        self.decide(self.item(action="keep", chosen="3", evidence="drop", settles=[ref], still_possible=self.fits))
        self.assertEqual(self.close()["history"][-1]["decisions"]["kept_with_doubt"], ["limit"])

    def test_stop_remains_available_with_an_open_decision(self):
        self.start()
        self.decide(self.item(status="open"))
        leadership.checkpoint(self.repo, "retry", "stop", 1, dict(
            reason="needs_input", observation="The scope is undefined", alternatives="None in the contract",
            unblock="Name the scope"))

    def test_case_from_an_earlier_version_ignores_worker_doubts(self):
        self.start()
        with ProjectMemory(self.repo).connect(write=True) as db:
            body = json.loads(db.execute("SELECT body FROM cto_cases").fetchone()[0])
            del body["doubts_after"]
            db.execute("UPDATE cto_cases SET body=?", (json.dumps(body),))
        self.handoff("build", ["Unclear"])
        self.close()

    def test_handoff_doubts_are_optional_and_bounded(self):
        base = self.memories.handoff
        for good in ([], ["Unclear"], ["x"] * 10):
            self.assertTrue(worker_input.valid_handoff({**base, "doubts": good}))
        for bad in ("Unclear", [1], [""], ["x" * 501], ["x"] * 11, None):
            self.assertFalse(worker_input.valid_handoff({**base, "doubts": bad}))
        self.assertFalse(worker_input.valid_handoff({"doubts": ["Unclear"]}))

    def test_doubt_from_a_real_worker_run_reaches_the_cli(self):
        def awo(*args, data=None, code=0):
            path = self.fixture.root / "input.json"
            path.write_text(json.dumps(data))
            output, errors = io.StringIO(), io.StringIO()
            with redirect_stdout(output), redirect_stderr(errors):
                result = cli.main(["cto", *args, "--repo", str(self.repo), "--case", "retry",
                                   *(["--file", str(path)] if data else [])])
            self.assertEqual(result, code, errors.getvalue())
            return json.loads(output.getvalue() or errors.getvalue())

        self.start()
        self.memories.handoff["doubts"] = ["Used 5 retries. The scope is unclear"]
        self.memories.configure_worker_handoff()
        plan = self.fixture.plan("build", [self.fixture.task("first", "EMP-008")], final_files=("first.txt",))
        state = engine.run(self.repo, plan, self.fixture.config)
        self.assertEqual(state["status"], "accepted", state)
        report = engine.status(self.repo, "build")
        check = next(iter(report["claim_audit"]["checks"]))
        finish = dict(run="build", candidate=report["candidate_sha"],
                      evidence=dict(limit=dict(check=check, result="passed", passed=True)))
        ref = "build/first/1/1"
        self.assertIn(ref, awo("finish", "--expect-revision", "1", data=finish, code=1)["error"])
        kept = self.item(action="keep", chosen="3", evidence="drop", settles=[ref], still_possible=self.fits)
        self.assertTrue(awo("decide", data={"decisions": [kept]})["ready_to_finish"])
        self.assertTrue(awo("show")["ready_to_finish"])
        done = awo("finish", "--expect-revision", "1", data=finish)
        self.assertEqual(done["history"][-1]["decisions"]["kept_with_doubt"], ["limit"])


if __name__ == "__main__":
    unittest.main()
