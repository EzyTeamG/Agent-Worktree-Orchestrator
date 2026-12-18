import json
import unittest

import test_awo_council as fixtures
from awo import leadership
from awo.project_memory import ProjectMemory


class CheckpointReview(unittest.TestCase):
    def setUp(self):
        fx = fixtures.Recovery()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        self.repo = fx.fx.repo
        self.assessment = dict(complexity="high", precision="strict", split="coupled", verification="direct")
        self.start = dict(goal="Recover transfers", requirements=["balance", "fees"], risks=[],
                          expertise=["backend"], route="solo", reason="single writer",
                          assessment=self.assessment)
        self.failure = dict(hypothesis="private replay order", check="replay", artifact_sha256="a"*64)
        self.reassess = dict(observation="fee delta", strategy="independent reconstruction", route="solo",
                             reason="isolated fixture", next_check="reverse replay", failure=self.failure,
                             diagnosis=dict(method="independent_check", evidence="reference persisted one fee"))
        self.stop = dict(reason="external_blocker", observation="No connection to staging",
                         alternatives="The fixture cannot exercise failover", unblock="Restore staging",
                         review=dict(environment="runtime", check="health probe", result="connection refused"))
        passed = dict(check="replay", result="matched reference", passed=True)
        self.finish = dict(candidate="build-5", evidence=dict(balance=passed, fees=passed))

    def event(self, event, data=None, revision=None, case="current"):
        return leadership.checkpoint(self.repo, case, event, revision, data)

    def test_staffing_assessment_and_cto_decision_preserve_route(self):
        self.event("start", self.start)
        data = dict(self.reassess,
                    failure=dict(self.failure, expertise="FreeCAD tangent arc geometry"),
                    skill_gap=dict(requirement="fees", verification="unavailable",
                                   evidence="local contract is insufficient", next_check="independent recompute"))
        result = self.event("reassess", data, 1)
        self.assertEqual(result["staffing_assessment"]["recommendation"], "brief_hr_on_skill_gap")
        self.assertEqual(result["history"][-1]["route"], "solo")
        choice = dict(action="defer", reason="first obtain source fixture", next_check="inspect fixture")
        self.event("reassess", dict(data, staffing_decision=choice), 2)
        self.assertEqual(self.event("show")["history"][-1]["staffing_decision"], choice)
        verified = dict(data["skill_gap"], verification="available")
        result = self.event("reassess", dict(data, skill_gap=verified), 3)
        self.assertIn("verify_requirement", result["next_actions"])
        self.assertNotIn("brief_hr_on_skill_gap", result["next_actions"])
        with self.assertRaisesRegex(ValueError, "original requirement"):
            self.event("reassess", dict(data, skill_gap=dict(verified, requirement="other")), 4)

    def test_strict_advice_requires_diagnosis_without_forcing_a_worker(self):
        result = self.event("start", dict(self.start, route="research"))
        self.assertEqual(result["history"][0]["checkpoint_version"], 16)
        self.assertIn("cross_check_against_independent_reference", result["next_actions"])
        failure = self.reassess.copy()
        del failure["diagnosis"]
        with self.assertRaisesRegex(ValueError, "diagnosis"):
            self.event("reassess", failure, 1)
        for bad in (None, {}, dict(method="self", evidence="ok"), dict(method="reviewer", evidence=""),
                    dict(method="specialist", evidence="found it", approved=True)):
            with self.assertRaisesRegex(ValueError, "diagnosis"):
                self.event("reassess", dict(failure, diagnosis=bad), 1)
        self.assertEqual(self.event("show")["revision"], 1)
        result = self.event("reassess", self.reassess, 1)
        self.assertEqual(result["history"][-1]["route"], "solo")
        self.assertEqual(self.event("show")["next_actions"], result["options"])
        done = self.event("finish", self.finish, 2)
        self.assertEqual(done["history"][-1]["verification"], "unverified")
        self.assertEqual(done["next_actions"], [])

    def test_ordinary_solo_failure_and_alternate_diagnosis(self):
        self.event("start", dict(self.start, assessment=dict(self.assessment, precision="ordinary")))
        failure = self.reassess.copy()
        del failure["diagnosis"]
        with self.assertRaisesRegex(ValueError, "diagnosis"):
            self.event("reassess", failure, 1)
        diagnosis = dict(method="unavailable", evidence="Reference requires a restricted account")
        result = self.event("reassess", dict(failure, diagnosis=diagnosis), 1)
        self.assertIn("identify_validation_blocker", result["next_actions"])
        new = self.event("reassess", dict(self.reassess, next_check="compare timestamps"), 2)
        self.assertTrue(new["repeated_artifact"])
        self.assertIn("change_hypothesis_or_owner", new["next_actions"])
        self.assertEqual(new["related_failures"]["cases"], 0)

    def test_blocker_review_is_transactional_and_reversible(self):
        self.event("start", self.start)
        missing = self.stop.copy()
        del missing["review"]
        for invalid in (missing, dict(self.stop, review=dict(self.stop["review"], environment="unknown")),
                        dict(self.stop, review=dict(self.stop["review"], result="")),
                        dict(self.stop, alternatives=self.stop["observation"])):
            with self.assertRaises(ValueError):
                self.event("stop", invalid, 1)
        with self.assertRaisesRegex(ValueError, "Reassess"):
            self.event("stop", dict(self.stop, reason="no_safe_progress"), 1)
        self.event("reassess", self.reassess, 1)
        with self.assertRaisesRegex(ValueError, "review"):
            self.event("stop", dict(missing, reason="no_safe_progress"), 2)
        stopped = self.event("stop", self.stop, 2)
        self.assertEqual(stopped["next_actions"], ["reassess_after_unblock"])
        with self.assertRaisesRegex(ValueError, "Reassess"):
            self.event("finish", self.finish, 3)
        self.event("reassess", dict(observation="staging restored", strategy="rerun probe",
                                    route="solo", reason="access restored", next_check="replay"), 3)
        self.event("stop", dict(missing, reason="unsafe"), 4)

    def test_future_promise_cannot_close_a_case(self):
        self.event("start", self.start)
        for promise in ("I’ll continue later", "No connection. We will resume tomorrow", "سأكمل لاحقا"):
            with self.assertRaisesRegex(ValueError, "promising"):
                self.event("stop", dict(self.stop, unblock=promise), 1)
            with self.assertRaisesRegex(ValueError, "promising"):
                row = dict(self.finish["evidence"]["fees"], result=promise)
                self.event("finish", dict(self.finish, evidence=dict(balance=row, fees=row)), 1)
        self.assertEqual(self.event("show")["revision"], 1)
        self.event("finish", self.finish, 1)

    def test_related_cases_keep_only_an_advisory_summary(self):
        self.event("start", self.start, case="private-case")
        self.event("reassess", self.reassess, 1, "private-case")
        start = self.event("start", dict(self.start, requirements=["fees", "balance"]))
        self.assertIn("compare_prior_failures", start["next_actions"])
        self.assertEqual(start["related_failures"]["cases"], 1)
        for detail in ("private-case", "private replay order", self.failure["artifact_sha256"]):
            self.assertNotIn(detail, json.dumps(start))
        saved = self.event("reassess", self.reassess, 1)
        self.assertFalse(saved["repeated_hypothesis"])
        self.assertEqual(saved["related_failures"], dict(cases=1, attempts=1, same_check=True,
                                                        same_hypothesis=True, same_artifact=True))
        self.assertIn("change_hypothesis_or_owner", saved["next_actions"])
        isolated = self.event("start", dict(self.start, requirements=["balance"]), case="different")
        self.assertEqual(isolated["related_failures"]["attempts"], 0)

    def test_explicit_memory_scope_and_roster_gap(self):
        for value in ("../migration", "", "a" * 81, True):
            with self.assertRaisesRegex(ValueError, "memory_scope"):
                self.event("start", dict(self.start, memory_scope=value))
        self.event("start", dict(self.start, memory_scope="payments"), case="related")
        self.event("reassess", self.reassess, 1, "related")
        other = self.event("start", dict(self.start, memory_scope="refunds"), case="unrelated")
        self.assertEqual(other["related_failures"]["cases"], 0)
        start = self.event("start", dict(self.start, goal="Retry safely", memory_scope="payments",
                                         expertise=["backend", "backend actuarial"]))
        self.assertEqual(start["related_failures"]["cases"], 1)
        self.assertEqual(start["unmatched_expertise"], ["backend actuarial"])
        self.assertEqual(start["seat_matches"][0]["expertise"], ["backend"])
        self.assertLess(start["options"].index("assess_existing_seats"),
                        start["options"].index("brief_hr_on_skill_gap"))
        self.assertTrue(start["consider_hr"])

    def test_existing_assessed_case_keeps_rc15_rules(self):
        self.event("start", self.start)
        with ProjectMemory(self.repo).connect(write=True) as db:
            body = json.loads(db.execute("SELECT body FROM cto_cases").fetchone()[0])
            del body["checkpoint_version"]
            db.execute("UPDATE cto_cases SET body=?", (json.dumps(body),))
        failure, stop = self.reassess.copy(), self.stop.copy()
        del failure["diagnosis"], stop["review"]
        self.event("reassess", failure, 1)
        self.event("stop", stop, 2)
        related = self.event("start", self.start, case="follow-up")
        self.assertEqual(related["related_failures"]["attempts"], 1)
