import io
import json
import unittest
from unittest.mock import patch
import hashlib

import test_awo_engine as fixtures
from awo import cli, engine, claims, leadership
from awo.execution import native
from awo.project_memory import ProjectMemory


class Claims(unittest.TestCase):
    def setUp(self):
        cmds = [["python", "verify.py"]]
        self.result = dict(
            index=0,
            status="passed",
            exit_code=0,
            receipt=dict(
                status="succeeded", exit_code=0, completion_event="check.exit"
            ),
        )
        self.final = dict(
            sha="v1",
            commands_sha256=hashlib.sha256(json.dumps(cmds).encode()).hexdigest(),
            status="passed",
            results=[self.result],
        )
        self.attempt = dict(
            receipt=dict(status="succeeded"),
            outcome_file="out",
            outcome_diagnostic="completed",
        )
        self.worker = dict(
            mode="worktree",
            attempts=[self.attempt],
            integrated_sha="v1",
            status="integrated",
        )
        self.state = dict(
            run="demo",
            status="accepted",
            plan=dict(run="demo", tasks=[dict(id="w")], final_checks=cmds),
            tasks={"w": self.worker},
            candidate_sha="v1",
            checks={"final/v1": self.final},
            claim_protocol=1,
        )

    def status(self, name="completed"):
        return claims.evidence(self.state)["claims"][name]["status"]

    def test_proof(self):
        self.assertEqual(self.status(), "verified")
        self.assertEqual(self.status("qa_passed"), "not_attempted")
        self.assertEqual(self.status("fixed"), "unverified")
        self.state["checks"]["final/v0"] = dict(
            self.final, status="failed", sha="v0", resolved_by="v1"
        )
        self.assertEqual(self.status("fixed"), "verified")
        self.final["sha"] = "v0"
        self.assertEqual(self.status(), "contradicted")

    def test_worker_contradiction(self):
        self.attempt["receipt"]["exit_code"] = 1
        self.assertEqual(self.status("worker_completed"), "contradicted")
        self.assertEqual(self.status(), "contradicted")
        self.attempt["receipt"] = dict(status="failed", failure_kind="permission")
        self.assertEqual(self.status("permission_blocked"), "blocked")
        self.assertEqual(self.status(), "blocked")
        self.attempt.clear()
        self.assertEqual(self.status(), "unverified")

    def test_missing_or_mismatched_check(self):
        self.result.pop("receipt")
        self.assertEqual(self.status(), "unverified")
        self.state["plan"]["final_checks"] = [["true"]]
        self.assertEqual(self.status(), "contradicted")
        self.state["checks"].clear()
        self.assertEqual(self.status(), "not_attempted")

    def test_qa_and_hr(self):
        self.state["tasks"]["qa"] = dict(qa=True, status="verified", verified_sha="old")
        self.assertEqual(self.status(), "contradicted")
        self.state["tasks"]["qa"]["verified_sha"] = "v1"
        self.assertEqual(self.status("qa_passed"), "verified")
        self.state["staff_requests"] = [
            dict(sha="v1", status="approved", seat="TEMP-001")
        ]
        self.assertEqual(self.status("hr_approved"), "unverified")
        self.assertEqual(self.status(), "unverified")

    @unittest.skipUnless(native.supported(), "Linux supervision required")
    def test_supervised_run_cli_archive_finish_and_rejection(self):
        fx = fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        plan = fx.plan(
            "audit", [fx.task("feature", "EMP-008")], final_files=("feature.txt",)
        )
        out = engine.run(fx.repo, plan, fx.config)
        self.assertEqual(out["status"], "accepted", out.get("reason"))
        self.assertEqual(
            out["claim_audit"]["claims"]["completed"]["status"], "verified"
        )
        args = ["claims", "--repo", str(fx.repo), "--run", "audit", "--claims"]
        for name, rc in [("completed", 0), ("worker_completed", 0), ("hr_approved", 1)]:
            with patch("sys.stdout", io.StringIO()) as buf:
                self.assertEqual(cli.main(args + [json.dumps({name: True})]), rc)
                self.assertEqual(json.loads(buf.getvalue())["ok"], not rc)
        meta = ProjectMemory(fx.repo)
        with meta.connect() as db:
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM claim_audits WHERE run_id='audit'"
                ).fetchone()[0],
                4,
            )
        sha = out["candidate_sha"]
        start = dict(
            goal="ship",
            requirements=["feature"],
            risks=[],
            expertise=[],
            route="solo",
            reason="small",
        )
        leadership.checkpoint(fx.repo, "proof", "start", data=start)
        data = dict(
            run="audit",
            candidate="old",
            evidence={
                "feature": dict(check="final/" + sha, passed=True, result="passed")
            },
        )
        with self.assertRaisesRegex(ValueError, "correction"):
            leadership.checkpoint(fx.repo, "proof", "finish", 1, data)
        data["candidate"] = sha
        done = leadership.checkpoint(fx.repo, "proof", "finish", 1, data)
        self.assertEqual(done["history"][-1]["verification"], "verified")
        store = engine.RunStore(meta.common, "audit")
        store.memory = meta
        state = store.load()
        state["checks"]["final/" + sha]["results"][0]["exit_code"] = 1
        claims.settle(store, state)
        self.assertEqual(state["status"], "blocked")
