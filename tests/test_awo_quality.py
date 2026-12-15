"""Exercise the RC8 quality gate through the native supervisor."""

import unittest

import test_awo_engine as fixtures
from awo import engine, quality, task_context, git
from awo.project_memory import ProjectMemory
from awo.execution import native


@unittest.skipUnless(native.supported(), "Linux supervision required")
class QualityTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        worker = self.fx.task("feature", "EMP-008")
        self.plan = self.fx.plan("review", [worker], final_files=("feature.txt",))
        self.plan["quality_gate"] = dict(
            risks=["ordering", "lifecycle"], shared_paths=["control.txt"], review_seconds=20
        )

    def run_case(self, verdict, dirty=False):
        binary = self.fx.fixtures / "fake-codex"
        binary.write_text(
            binary.read_text().replace(
                "assignment = next",
                f"""
if prompt.startswith('Independent read-only QA'):
    assert 'read-only' in sys.argv and 'resume' not in sys.argv
    assert Path('feature.txt').is_file() and 'control.txt' in prompt
    if {dirty}:
        Path('extra').touch()
    print(json.dumps(dict(type="thread.started",thread_id=codex_session)))
    print(json.dumps(dict(type="item.completed",item=dict(type="agent_message",text={verdict!r}))))
    print(json.dumps(dict(type="turn.completed",reasoning_effort="medium",usage=dict(input_tokens=7))))
    sys.exit()
assert 'Vary arrival order' in prompt and 'control.txt' in prompt
assignment = next""",
            )
        )
        return engine.run(self.fx.repo, self.plan, self.fx.config)

    def test_approved_on_candidate_with_usage(self):
        result = self.run_case("approve")
        self.assertEqual(result["status"], "accepted", result.get("independent_qa"))
        self.assertEqual(result["quality_evidence"]["sha"], result["candidate_sha"])
        self.assertEqual(result["independent_qa"]["reported_effort"], "medium")
        self.assertEqual(result["independent_qa"]["decision"], "approve")
        self.assertEqual(result["metrics"]["reported_usage"]["input_tokens"], 8)

    def test_inconclusive_is_not_approval(self):
        result = self.run_case("approve the change")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["independent_qa"]["decision"], "escalate")

    def test_reviewer_change_invalidates_approval(self):
        result = self.run_case("approve", dirty=True)
        self.assertEqual(result["status"], "failed")

    def test_risk_blocks_and_is_reported(self):
        result = self.run_case("coverage_gap")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["recovery"]["escalations"][-1]["reason"], "coverage_gap")

        repo, _ = git.layout(self.fx.repo)
        packet = task_context.packet(
            ProjectMemory(repo),
            dict(run="new", tasks={}),
            dict(id="followup", memory_from=[dict(run="review", task="feature")]),
            {},
            self.fx.base,
        )
        self.assertEqual(packet["context"]["prior_failures"][0]["category"], "coverage_gap")

    def test_failed_checks_never_dispatch_review(self):
        self.plan["final_checks"] = [self.fx.check("final", "missing.txt")]
        result = self.run_case("approve")
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("independent_qa", result)

    def test_without_review(self):
        del self.plan["quality_gate"]["review_seconds"]
        result = self.run_case("defect")
        self.assertEqual(result["status"], "accepted")
        self.assertNotIn("independent_qa", result)
        self.assertIn("quality_evidence", result)

    def test_ambiguous_claim_never_relaunched(self):
        state = dict(
            plan=self.plan,
            candidate_sha="test",
            independent_qa=dict(sha="test", status="claimed", decision="escalate"),
            checks={"final/test": dict(sha="test", results=[{}], status="passed")},
        )
        self.assertFalse(quality.verify(None, state, None, lambda *_: True))

    def test_plan_validation(self):
        preview = engine.validate_plan(self.fx.repo, self.plan, self.fx.config, runnable=True)
        self.assertEqual(preview["quality_gate"]["review_calls"], 1)
        for change in (
            dict(risks=[]),
            dict(risks=["unsafe"]),
            dict(review_seconds=True),
            dict(review_seconds=181),
            dict(shared_paths=["../secret"]),
            dict(unknown=True),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                engine.validate_plan(
                    self.fx.repo,
                    dict(self.plan, quality_gate={**self.plan["quality_gate"], **change}),
                    self.fx.config,
                    runnable=True,
                )
        with self.assertRaises(ValueError):
            quality.validate(self.fx.repo, self.plan, dict(preview, worker_access="full"))
