import io
import json
import unittest
from unittest.mock import patch

import test_awo_council as fixtures
from awo import cli, engine, leadership
from awo.execution import native
from awo.project_memory import ProjectMemory


class Lead(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.Recovery()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.repo = self.fx.fx.repo
        self.start = dict(goal="Verify a migration", requirements=["rollback"], risks=["ordering"],
                          expertise=["backend"], route="solo", reason="shared writer")
        self.review = dict(observation="missing rollback", strategy="replay early",
                           route="solo_review", reason="ordering", next_check="interruption")

    def event(self, action, data=None, revision=None):
        return leadership.checkpoint(self.repo, "migration", action, revision, data)

    def test_decision_memory(self):
        m = ProjectMemory(self.repo)
        with m.connect(write=True) as db:
            db.execute("INSERT INTO records VALUES ('prev','x',1,'cto-verified',?)",
                       (json.dumps(dict(seat="EMP-009")),))
        result = self.event("start", self.start)
        self.assertTrue(result["consider_review"])
        self.assertEqual(result["seat_matches"][0]["seat"], "EMP-009")
        self.assertEqual(self.event("show")["revision"], 1)
        with self.assertRaises(ValueError):
            self.event("start", self.start)
        with self.assertRaises(ValueError):
            self.event("reassess", self.review, 0)
        self.event("reassess", self.review, 1)
        with self.assertRaisesRegex(ValueError, "Repeated"):
            self.event("reassess", dict(self.review, strategy="Replay early!"), 2)
        self.event("reassess", dict(self.review, strategy="fixture"), 2)

    def test_risk_advice_does_not_dispatch(self):
        assessment = dict(complexity="high", precision="strict", split="independent", verification="direct")
        for bad in ([], {}, dict(assessment, split="auto"), dict(assessment, dispatch=True)):
            with self.assertRaisesRegex(ValueError, "assessment"):
                self.event("start", dict(self.start, assessment=bad))
        result = self.event("start", dict(self.start, assessment=assessment, risks=[]))
        self.assertTrue(result["consider_review"])
        self.assertIn("evaluate_parallel_scopes", result["options"])
        self.assertEqual(result["history"][0]["route"], "solo")
        self.assertEqual(result["history"][0]["assessment"], assessment)

    def test_failed_artifact_history_and_skill_gap(self):
        self.event("start", self.start)
        failed = dict(hypothesis="Wrong ordering", check="replay", artifact_sha256="a" * 64,
                      expertise="unmatchedskill")
        for bad in ({}, dict(failed, check=""), dict(failed, artifact_sha256="not-a-digest")):
            with self.assertRaises(ValueError):
                self.event("reassess", dict(self.review, failure=bad), 1)
        review = dict(self.review, failure=failed)
        advice = self.event("reassess", review, 1)
        self.assertTrue(advice["consider_hr"])
        self.assertTrue(advice["consider_review"])
        self.assertEqual(advice["prior_route"], "solo")
        self.assertFalse(advice["repeated_artifact"])
        with self.assertRaisesRegex(ValueError, "Repeated"):
            self.event("reassess", dict(review, observation="same problem again"), 2)
        retry = self.event("reassess", dict(review, route="specialist",
                           failure=dict(failed, hypothesis="Wrong ORDERING!", expertise="backend")), 2)
        self.assertTrue(retry["repeated_artifact"])
        self.assertTrue(retry["repeated_hypothesis"])
        self.assertIn("change_hypothesis_or_owner", retry["options"])
        self.assertIn("consult_qualified_specialist", retry["options"])
        self.assertEqual(self.event("show")["history"][-1]["advice"]["options"], retry["options"])
        leadership.checkpoint(self.repo, "separate", "start", data=self.start)
        new = leadership.checkpoint(self.repo, "separate", "reassess", 1, review)
        self.assertFalse(new["repeated_artifact"])
        self.assertFalse(new["repeated_hypothesis"])

    def test_delivery(self):
        self.event("start", self.start)
        passed = dict(passed=True, check="replay", result="restored")
        for evidence in [{}, {"rollback": dict(passed, passed=False)}, {"rollback": dict(passed, check="")}]:
            with self.assertRaises(ValueError):
                self.event("finish", dict(candidate="abc", evidence=evidence), 1)
        done = self.event("finish", dict(candidate="abc", evidence={"rollback": passed}), 1)
        self.assertEqual(done["history"][-1]["source"], "lead_attestation")
        self.assertEqual(done["history"][-1]["verification"], "unverified")
        with self.assertRaises(ValueError):
            self.event("reassess", self.review, 2)

    def test_stop(self):
        self.assertTrue(self.event("start", dict(self.start, expertise=["absentdomain"]))["consider_hr"])
        stop = dict(reason="no_safe_progress", observation="rollback blocked", alternatives="review", unblock="fixture")
        with self.assertRaisesRegex(ValueError, "Reassess"):
            self.event("stop", stop, 1)
        self.event("stop", dict(stop, reason="unsafe"), 1)
        with self.assertRaisesRegex(ValueError, "Reassess"):
            self.event("finish", {}, 2)
        self.event("reassess", self.review, 2)

    def test_cli(self):
        with patch("sys.stdin", io.StringIO(json.dumps(self.start))), patch("sys.stdout", io.StringIO()) as out:
            self.assertEqual(cli.main(["cto", "start", "--repo", str(self.repo), "--case", "migration", "--file", "-"]), 0)
            self.assertEqual(json.loads(out.getvalue())["revision"], 1)

    def gap(self):
        spec = self.fx.plan["tasks"][0]
        spec.update(staffing_gap="transaction snapshot ordering", acceptance=["handles concurrent writes"])

    @unittest.skipUnless(native.supported(), "Native supervision")
    def test_early_specialist(self):
        self.gap()
        result = self.fx.execute()
        self.assertEqual(result["staff_requests"][0]["phase"], "before_dispatch")
        self.assertEqual(result["tasks"]["feature"]["seat"], "TEMP-001")
        self.assertEqual(result["tasks"]["feature"]["original_seat"], "EMP-008")
        self.assertEqual(result["status"], "accepted", result.get("reason"))
        self.assertNotIn("_profiles", result)

    @unittest.skipUnless(native.supported(), "Native supervision")
    def test_early_veto(self):
        self.gap()
        result = self.fx.execute(reject=True)
        self.assertEqual(result["staff_requests"][0]["status"], "rejected")
        self.assertEqual(result["tasks"]["feature"]["attempts"], [])
        self.assertEqual(result["status"], "failed")

    @unittest.skipUnless(native.supported(), "Native supervision")
    def test_preflight(self):
        self.gap()
        plan = self.fx.plan
        def validate():
            return engine.validate_plan(self.repo, plan, self.fx.fx.config, runnable=True)
        self.assertEqual(validate()["early_staffing"], {"feature": "EMP-008"})
        plan["quality_gate"]["cto_recovery"] = dict(staffing=0)
        with self.assertRaisesRegex(ValueError, "staffing budget"):
            validate()
        del plan["quality_gate"]
        with self.assertRaisesRegex(ValueError, "staffing_gap"):
            validate()
