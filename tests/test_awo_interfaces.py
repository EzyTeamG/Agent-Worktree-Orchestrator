"""Integration boundaries, worker recovery and capability diagnostics."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from awo import engine, interfaces, project_memory, task_context, worker_input
from awo.execution import native
import test_awo_engine as fixtures


class Capabilities(unittest.TestCase):
    def test_unavailable_syscall_is_named(self):
        with patch.object(native.os, "memfd_create", side_effect=OSError(), create=True):
            self.assertFalse(native.supervision_checks()["memfd_create"])
            self.assertFalse(native.supported())

    def test_adaptive_fanout(self):
        tasks = [{"id": name, "mode": "worktree", "writes": [name], "needs": needs}
                 for name, needs in [("a", []), ("b", ["a"]), ("c", ["a"]), ("d", ["b", "c"])]]
        plan = dict(tasks=tasks, adaptive_parallelism=True, worker_limit=5, parallel_implementation=True,
                    worktree_limit=6)
        self.assertEqual(interfaces.wave_limit(plan), 2)
        self.assertEqual(engine._capacity_limits(plan, {}, 6)["worker_limit"], 2)
        self.assertEqual(engine._capacity_limits(plan, {}, 2)["worker_limit"], 1)
        self.assertEqual(engine._capacity_limits(dict(plan, adaptive_parallelism=False), {}, 6)["worker_limit"], 5)

    def test_staggered_fanout(self):
        tasks = [dict(id=k, mode="worktree", writes=[k], needs=deps)
                 for k, deps in (("a", []), ("b", []), ("c", ["b"]), ("d", ["b"]))]
        self.assertEqual(interfaces.wave_limit(dict(tasks=tasks)), 3)

    def test_question_survives_invalid_optional_handoff(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            name = worker_input.new_outcome()
            path = Path(tmp) / name
            for kind in ("permission", "text"):
                path.write_text(json.dumps(dict(status="waiting_input", kind=kind, question="Proceed?", handoff={})))
                result = worker_input.read_outcome(Path(tmp), name, memory=True, preserve_request=True)
                self.assertEqual(result[0], {"kind": kind, "question": "Proceed?"})
                self.assertIsNone(result[3])
            path.write_text(json.dumps(dict(status="completed", handoff={})))
            result = worker_input.read_outcome(Path(tmp), name, memory=True, preserve_request=True)
            self.assertEqual(result[0]["kind"], "unclassified")


@unittest.skipUnless(native.supported(), "Requires native execution")
class Interfaces(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.repo = self.fx.repo
        self.memory = project_memory.ProjectMemory(self.repo)
        self.binary = self.fx.fixtures / "fake-codex"
        tasks = [self.fx.task("writer", "EMP-008"), self.fx.task("reader", "EMP-009", needs=["writer"])]
        self.plan = self.fx.plan("shared", tasks, final_files=["writer.txt", "reader.txt"])
        self.contract = dict(id="entry", producer="writer", consumers=["reader"],
                             inputs="private example", outputs="two integer values",
                             checks=[self.fx.check("integration", "writer.txt", "reader.txt")])
        self.plan["interfaces"] = [self.contract]

    def test_rejects_unsafe_owner(self):
        for owner in ("absent", "writer", 3):
            with self.assertRaises(ValueError):
                engine.validate_plan(self.repo, dict(self.plan, candidate_repair_owner=owner), self.fx.config)

    def test_dependency_review_and_hint_policy(self):
        qa = self.fx.task("qa", "EMP-047", needs=["reader"])
        del qa["prompt"]
        qa["writes"] = []
        self.plan["tasks"].append(qa)
        plan = dict(self.plan, parallel_implementation=True, candidate_repair_owner="reader",
                    require_repair_hint=True)
        preview = engine.validate_plan(self.repo, plan, self.fx.config, runnable=True)
        self.assertEqual(preview["dependency_review"], [{"task": "reader", "needs": ["writer"]}])
        self.assertTrue(preview["require_repair_hint"])
        for invalid in (dict(self.plan, require_repair_hint=True), dict(plan, require_repair_hint=1)):
            with self.assertRaisesRegex(ValueError, "require_repair_hint"):
                engine.validate_plan(self.repo, invalid, self.fx.config)

    def test_invalid_contracts(self):
        for change in ({"consumers": ["writer"]}, {"producer": "absent"}, {"checks": []},
                       {"id": "../other"}, {"checks": ["program"]}, {"inputs": False}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                engine.validate_plan(self.repo, dict(self.plan, interfaces=[dict(self.contract, **change)]),
                                     self.fx.config)

    def test_shared_prompt_and_candidate_receipt(self):
        self.binary.write_text(self.binary.read_text().replace("ask = fixtures", """
assert 'private example' in prompt
assert 'two integer values' in prompt
ask = fixtures"""))
        result = engine.run(self.repo, self.plan, self.fx.config)
        self.assertEqual(result["status"], "accepted", result)
        self.assertNotIn("private example", json.dumps(result))
        key = "qa/interface/entry/" + result["candidate_sha"]
        self.assertEqual(result["checks"][key]["status"], "passed")
        for task in ("writer", "reader"):
            record = self.memory.show("shared", task)["records"][0]
            self.assertEqual(record["interfaces"][0]["sha256"], interfaces.digest(self.contract))

    def test_gate_failure_recalled_only_on_matching_contract(self):
        self.contract["checks"] = [[sys.executable, "-c", "raise SystemExit(1)"]]
        result = engine.run(self.repo, self.plan, self.fx.config)
        self.assertEqual(result["status"], "failed", result)
        self.assertFalse((self.fx.fixtures / "final.json").exists())
        spec = dict(self.plan["tasks"][1], memory_from=[dict(run="shared", task="writer")])
        state = dict(run="followup", plan=self.plan, tasks={})
        def recall():
            return task_context.packet(self.memory, state, spec, {}, self.fx.base)["context"]
        self.assertEqual(recall()["prior_failures"][0]["candidate_sha"], result["candidate_sha"])
        self.contract["outputs"] = "updated"
        self.assertNotIn("prior_failures", recall())

    def test_retry_transient_only_on_clean_checkout(self):
        self.fx.config["supervision"]["max_transient_retries"] = 1
        self.binary.write_text(self.binary.read_text().replace("ask = fixtures", """
if len((fixtures / f'{task}.starts').read_text().splitlines()) == 1:
    if task == 'reader':
        Path('reader.txt').write_text('keep me')
    print(json.dumps({'type':'turn.failed','error':{'message':'status 503'}}))
    sys.exit(1)
assert 'provider_transient' in prompt
ask = fixtures"""))
        result = engine.run(self.repo, self.plan, self.fx.config)
        self.assertEqual(len(self.fx.starts("writer")), 2, result)
        self.assertEqual(len(self.fx.starts("reader")), 1)
        self.assertEqual(result["tasks"]["reader"]["status"], "failed")
        self.assertEqual(native._failure_kind("unauthorized status 503"), "auth")
        self.assertEqual(native._failure_kind("unexplained failure"), "provider_error")
