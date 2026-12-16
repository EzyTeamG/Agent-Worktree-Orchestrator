import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from awo import review_contract as rc, technical_review, worker_input
import test_awo_scope as shared


class Contracts(unittest.TestCase):
    def review(self, case, *results, role="reviewer"):
        replies = iter(results)
        return rc.review(lambda *args: next(replies), case, role, "", {"owners": {"job1": []}})

    def test_separate_roles(self):
        case = {}
        approve = dict(decision="approve")
        self.review(case, approve)
        with self.assertRaisesRegex(ValueError, "invalid_review"):
            self.review(case, dict(decision="defect"), approve, role="final-cto")
        self.assertEqual(case["qa_review"], "approve")
        self.assertEqual(case["review"], "invalid")
        self.assertEqual(case["final_cto_review"], "invalid")
        self.assertEqual(case["review_events"][-1]["reason"], "decision_changed")

    def test_retry(self):
        case = {}
        defect = dict.fromkeys(rc.DETAILS, "redacted-data")
        defect.update(decision="defect", owner="job1")
        self.assertEqual(self.review(case, dict(defect, owner="job3"), defect), defect)
        self.assertEqual(case["review_events"][0]["reason"], "unknown_owner")
        self.assertTrue(case["review_events"][1]["correction"])
        self.assertNotIn("redacted-data", str(case))
        with self.assertRaisesRegex(ValueError, "review_escalated"):
            self.review({}, {})
        with self.assertRaisesRegex(ValueError, "invalid_review"):
            self.review({}, None, dict(decision="approve"))

    def test_fact(self):
        with tempfile.TemporaryDirectory() as d:
            store = SimpleNamespace(stop_file=Path(d)/"stop", save=lambda s: None)
            state = dict(plan=dict(quality_gate=dict(cto_recovery={})), backend="native", worker_access="scoped")
            request = dict(kind="text", id="1", question="May I edit more files?")
            task = dict(input_request=request, attempts=[dict(job=d, receipt=dict(status="succeeded"))])
            def answer():
                technical_review.contract_reply(store, state, task, dict(writes=["app.py"]))
                return worker_input.load_reply(Path(d))
            self.assertIsNone(answer())
            request.update(question="What are my write paths?")
            self.assertIn("app.py", answer()["reply"])
            self.assertEqual(task["contract_reply"]["source"], "assignment")
            (Path(d)/"reply.json").unlink()
            self.assertIsNone(answer())

    def test_team_rounds(self):
        fixture = shared.Shared()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.policy.update(rounds=1, repairs=4)
        def reserve(*names):
            return shared.scope.snapshot(fixture.store, fixture.state,
                repairs=[dict(paths=[n], strategy=n) for n in names])
        self.assertEqual(reserve("a", "b")["rounds"], 1)
        with self.assertRaisesRegex(ValueError, "shared_round_budget"):
            reserve("c")
