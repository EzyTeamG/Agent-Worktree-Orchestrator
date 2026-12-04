"""Exercise typed scheduling gates with real Git and isolated fake coding CLIs."""

import json
from pathlib import Path
import signal
import sys
import time
import unittest
from unittest.mock import patch

from awo import engine
from awo.execution import native

import test_awo_engine as fixtures


TRANSIENT_CHECK = """
from pathlib import Path
import runpy
import sys
import time

verifier, witness, *expected = sys.argv[1:]
witness = Path(witness)
scratch = Path('check-output.tmp')
scratch.write_text('transient output\\n')
try:
    with witness.with_suffix('.starts').open('a', encoding='utf-8') as starts:
        starts.write('started\\n')
    while not witness.with_suffix('.release').exists():
        time.sleep(0.025)
finally:
    scratch.unlink()
sys.argv = [verifier, str(witness), *expected]
runpy.run_path(verifier, run_name='__main__')
"""


@unittest.skipUnless(native.supported(), "Native execution requires Linux process supervision")
class StudioUtilizationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.fixture.config["supervision"]["timeout_seconds"] = 15

    def task(self, name, seat, *, upstream=None, gate=None, **fields):
        task = self.fixture.task(name, seat, needs=(upstream,) if upstream else ())
        if gate:
            task["dependency_gates"] = {upstream: gate}
        return {**task, **fields}

    def qa(self, *upstream, name="qa", seat="EMP-047"):
        task = self.fixture.task(name, seat, needs=upstream)
        del task["prompt"]
        task["writes"] = []
        return task

    def plan(self, run, tasks, *final_files, parallel=False):
        return self.fixture.plan(run, tasks, final_files=final_files, parallel=parallel)

    def run_plan(self, plan):
        return engine.run(self.fixture.repo, plan, self.fixture.config)

    def event_position(self, result, task, status):
        return next(
            position for position, entry in enumerate(result["history"])
            if entry.get("task") == task and entry.get("status") == status
        )

    def wait_for(self, supervisor, name):
        deadline = time.monotonic() + 8
        while not (self.fixture.fixtures / name).exists():
            if supervisor.poll() is not None:
                self.fail(f"Supervisor exited before {name}: {supervisor.communicate()}")
            self.assertLess(time.monotonic(), deadline, f"Timed out waiting for {name}")
            time.sleep(0.025)

    def extend_worker(self, source):
        binary = self.fixture.fixtures / "fake-codex"
        marker = "Path(f'{task}.txt').write_text("
        existing = binary.read_text(encoding="utf-8")
        self.assertEqual(existing.count(marker), 1)
        binary.write_text(existing.replace(marker, source + "\n" + marker), encoding="utf-8")

    def transient_check(self, name, *expected):
        return [sys.executable, "-c", TRANSIENT_CHECK, *self.fixture.check(name, *expected)[1:]]

    def assert_reported_gate(self, result, producer, gate, status, sha):
        evidence = result["tasks"][producer]["gates"][gate]
        self.assertEqual((evidence["status"], evidence["sha"]), (status, sha))
        check = result["checks"][evidence["check"]]
        self.assertEqual((check["status"], check["sha"]), (status, sha))
        self.assertEqual(len(check["results"]), 1)
        return check

    def assert_final_qa(self, result, run):
        self.assertEqual(result["status"], "accepted", result)
        sha = result["candidate_sha"]
        self.assertEqual(self.fixture.witness("final")["sha"], sha)
        self.assertEqual(result["checks"][f"final/{sha}"]["status"], "passed")
        self.assertEqual(self.fixture.git("rev-parse", "HEAD"), self.fixture.base)
        self.assertEqual(engine.resume(self.fixture.repo, run)["candidate_sha"], sha)

    def test_published_contract_needs_evidence_and_cannot_overlap_any_planned_write(self):
        for phase, paths, expected_error in (
            ([], ["control.txt"], "contract_checks"),
            ([self.fixture.check("contract")], ["missing.txt"], "tracked regular file"),
            ([self.fixture.check("contract")], ["control.txt"], "overlaps planned writes"),
        ):
            with self.subTest(expected_error=expected_error):
                producer = self.task("publisher", "EMP-008", contract_paths=paths, contract_checks=phase)
                consumer = self.task("consumer", "EMP-009", upstream="publisher", gate="contract_verified")
                if "overlaps" in expected_error:
                    consumer["writes"].append("control.txt")
                plan = self.plan("invalid-contract", [producer, consumer], "publisher.txt", "consumer.txt")
                with self.assertRaisesRegex(ValueError, expected_error):
                    engine.validate_plan(self.fixture.repo, plan, self.fixture.config)
        self.assertFalse((self.fixture.fixtures / "publisher.starts").exists())

    def test_contract_consumer_starts_before_writer_finishes(self):
        self.extend_worker("""
if task == 'publisher':
    assert (fixtures / 'contract.json').is_file()
    deadline = time.monotonic() + 6
    while not (fixtures / 'contractconsumer.starts').is_file():
        assert time.monotonic() < deadline, 'The verified contract did not unlock its consumer'
        time.sleep(0.025)
if task == 'contractconsumer':
    assert Path('control.txt').read_text() == 'original\\n'
    assert not Path('publisher.txt').exists()
""")
        publisher = self.task(
            "publisher", "EMP-008", contract_paths=["control.txt"],
            contract_checks=[self.fixture.check("contract")],
        )
        consumer = self.task(
            "contractconsumer", "EMP-009", upstream="publisher", gate="contract_verified",
        )
        qa = self.qa("publisher", "contractconsumer")
        plan = self.plan("contract-first", [publisher, consumer, qa], "publisher.txt", "contractconsumer.txt", parallel=True)

        result = self.run_plan(plan)

        self.assert_final_qa(result, plan["run"])
        self.assert_reported_gate(result, "publisher", "contract_verified", "passed", self.fixture.base)
        self.assertEqual(self.fixture.witness("contract")["sha"], self.fixture.base)
        self.assertEqual(result["tasks"]["contractconsumer"]["dependency_evidence"]["publisher"], {
            "gate": "contract_verified", "sha": self.fixture.base,
        })
        self.assertLess(
            self.event_position(result, "contractconsumer", "starting"),
            self.event_position(result, "publisher", "integrated"),
        )
        self.assertEqual(result["tasks"]["qa"]["verified_sha"], result["candidate_sha"])

    def test_handoff_releases_consumer_on_pinned_commit_before_producer_integrates(self):
        self.extend_worker("""
if task == 'handoffconsumer':
    expected = json.loads((fixtures / 'handoff.json').read_text())['sha']
    subprocess.run(['git', 'merge-base', '--is-ancestor', expected, 'HEAD'], check=True)
    assert Path('publisher.txt').read_text() == 'codex completed publisher\\n'
""")
        producer = self.task(
            "publisher", "EMP-008", handoff_checks=[self.fixture.check("handoff", "publisher.txt")],
            checks=[self.transient_check("producer", "publisher.txt")],
        )
        consumer = self.task(
            "handoffconsumer", "EMP-009", upstream="publisher", gate="handoff_verified",
        )
        qa = self.qa("publisher", "handoffconsumer")
        plan = self.plan("handoff-first", [producer, consumer, qa], "publisher.txt", "handoffconsumer.txt", parallel=True)

        with self.fixture.background_run(plan) as supervisor:
            try:
                self.wait_for(supervisor, "producer.starts")
                self.wait_for(supervisor, "handoffconsumer.starts")
                observed = engine.status(self.fixture.repo, plan["run"])
                self.assertEqual(observed["candidate_sha"], self.fixture.base)
                self.assertTrue((Path(observed["tasks"]["publisher"]["worktree"]) / "check-output.tmp").exists())
                self.assertFalse((self.fixture.fixtures / "final.json").exists())
            finally:
                (self.fixture.fixtures / "producer.release").touch()
            output, error = supervisor.communicate(timeout=12)
            self.assertEqual(supervisor.returncode, 0, error)
        result = json.loads(output)

        self.assert_final_qa(result, plan["run"])
        pin = self.fixture.witness("handoff")["sha"]
        self.assertEqual(pin, result["tasks"]["publisher"]["result_sha"])
        self.assert_reported_gate(result, "publisher", "handoff_verified", "passed", pin)
        self.assertEqual(result["tasks"]["handoffconsumer"]["dependency_evidence"]["publisher"], {
            "gate": "handoff_verified", "sha": pin,
        })
        self.assertLess(
            self.event_position(result, "handoffconsumer", "starting"),
            self.event_position(result, "publisher", "integrated"),
        )
        self.assertEqual(len(self.fixture.starts("handoffconsumer")), 1)

    def test_failed_producer_cannot_merge_through_early_handoff_consumer(self):
        producer = self.task(
            "publisher", "EMP-008", handoff_checks=[self.fixture.check("handoff", "publisher.txt")],
            checks=[self.fixture.check("producer", "publisher.txt", "absent.txt", "--wait-for-release")],
        )
        consumer = self.task(
            "handoffconsumer", "EMP-009", upstream="publisher", gate="handoff_verified",
        )
        independent = self.task("independent", "EMP-010")
        qa = self.qa("publisher", "handoffconsumer", "independent")
        plan = self.plan("handoff-failed", [producer, consumer, independent, qa], "independent.txt", parallel=True)

        with self.fixture.background_run(plan) as supervisor:
            try:
                self.wait_for(supervisor, "producer.starts")
                self.fixture.wait_for_receipt(
                    supervisor, plan["run"], "handoffconsumer", lambda receipt: receipt["status"] == "succeeded",
                )
            finally:
                (self.fixture.fixtures / "producer.release").touch()
            output, error = supervisor.communicate(timeout=12)
            self.assertEqual(supervisor.returncode, 0, error)
        result = json.loads(output)

        self.assertEqual(result["status"], "failed", result)
        self.assertEqual(result["tasks"]["publisher"]["status"], "failed")
        self.assertEqual(result["tasks"]["handoffconsumer"]["status"], "blocked")
        self.assertEqual(result["tasks"]["independent"]["status"], "integrated")
        self.assertEqual(self.fixture.git("ls-tree", "--name-only", result["candidate_sha"]), "control.txt\nindependent.txt")
        self.assertFalse((self.fixture.fixtures / "final.json").exists())

    def test_failed_handoff_preserves_opted_in_integrated_checkout(self):
        producer = self.task(
            "publisher", "EMP-008", retire_after_integration=True,
            handoff_checks=[self.fixture.check("handoff", "missing.txt")],
        )
        consumer = self.task("handoffconsumer", "EMP-009", upstream="publisher", gate="handoff_verified")
        plan = self.plan("failed-handoff-retirement", [producer, consumer], "publisher.txt")

        result = self.run_plan(plan)

        publisher = result["tasks"]["publisher"]
        self.assertEqual(publisher["status"], "integrated", result)
        self.assertEqual(result["cleanup"]["publisher"], {
            "path": publisher["worktree"], "status": "retained", "phase": "integration",
            "reason": "The handoff_verified gate failed.",
        })
        self.assertTrue(Path(publisher["worktree"]).is_dir())
        self.assertEqual(result["tasks"]["handoffconsumer"]["status"], "blocked")

    def test_acceptance_gate_is_observed_on_independent_candidate_and_final_qa_stays_required(self):
        producer = self.task(
            "producer", "EMP-008", acceptance_checks=[self.fixture.check("accepted", "producer.txt")],
        )
        consumer = self.task("consumer", "EMP-009", upstream="producer", gate="accepted")
        plan = self.plan("acceptance-gate", [producer, consumer], "producer.txt", "consumer.txt")

        result = self.run_plan(plan)

        self.assert_final_qa(result, plan["run"])
        stage = self.fixture.witness("accepted")
        self.assertEqual(stage["sha"], result["tasks"]["producer"]["integrated_sha"])
        self.assertNotEqual(stage["sha"], result["candidate_sha"])
        self.assertNotEqual(stage["checkout"], result["tasks"]["producer"]["worktree"])
        self.assertNotEqual(stage["checkout"], str(self.fixture.repo))
        self.assert_reported_gate(result, "producer", "accepted", "passed", stage["sha"])
        self.assertEqual(result["tasks"]["consumer"]["dependency_evidence"]["producer"], {
            "gate": "accepted", "sha": stage["sha"],
        })

    def test_failed_gate_does_not_launch_its_consumer_or_strand_unrelated_work(self):
        producer = self.task(
            "producer", "EMP-008", acceptance_checks=[[sys.executable, "-c", "raise SystemExit(4)"]],
        )
        dependent = self.task("dependent", "EMP-009", upstream="producer", gate="accepted")
        parallel = self.task("independent", "EMP-010")
        plan = self.plan("rejected-gate", [producer, dependent, parallel], "producer.txt", "independent.txt")

        result = self.run_plan(plan)

        self.assertEqual(result["status"], "failed", result)
        self.assertEqual(result["tasks"]["dependent"]["status"], "blocked")
        self.assertFalse((self.fixture.fixtures / "dependent.starts").exists())
        self.assertEqual(result["tasks"]["independent"]["status"], "integrated")
        self.assertTrue(self.fixture.starts("independent"))
        pin = result["tasks"]["producer"]["integrated_sha"]
        self.assert_reported_gate(result, "producer", "accepted", "failed", pin)
        self.assertFalse((self.fixture.fixtures / "final.json").exists())
        resumed = engine.resume(self.fixture.repo, plan["run"])
        self.assertEqual(resumed["checks"], result["checks"])

    def test_intermediate_qa_allows_independent_dispatch_and_preserves_original_pin(self):
        self.fixture.config["capacity"]["initial_parallelism"] = 1
        producer = self.task(
            "producer", "EMP-008",
            acceptance_checks=[self.transient_check("accepted", "producer.txt")],
        )
        consumer = self.task("consumer", "EMP-009", upstream="producer", gate="accepted")
        independent = self.task("independent", "EMP-010")
        qa = self.qa("producer", "consumer", "independent")
        plan = self.plan(
            "waiting-qa", [producer, consumer, independent, qa], "producer.txt", "consumer.txt", "independent.txt",
            parallel=True,
        )

        with self.fixture.background_run(plan) as supervisor:
            try:
                self.wait_for(supervisor, "accepted.starts")
                self.wait_for(supervisor, "independent.starts")
                deadline = time.monotonic() + 8
                while True:
                    observed = engine.status(self.fixture.repo, plan["run"])
                    if observed["tasks"]["independent"]["status"] == "integrated":
                        break
                    self.assertIsNone(supervisor.poll(), "Run ended while independent work was in progress")
                    self.assertLess(time.monotonic(), deadline, "Independent task could not integrate during QA")
                    time.sleep(0.025)
                self.assertFalse((self.fixture.fixtures / "consumer.starts").exists())
                waiting_sha = observed["tasks"]["producer"]["integrated_sha"]
                self.assertNotEqual(observed["candidate_sha"], waiting_sha)
                checkout = Path(observed["checks"][f"accepted/producer/{waiting_sha}"]["checkout"])
                self.assertTrue((checkout / "check-output.tmp").exists())
            finally:
                (self.fixture.fixtures / "accepted.release").touch()
            output, error = supervisor.communicate(timeout=12)
            self.assertEqual(supervisor.returncode, 0, error)
        result = json.loads(output)

        self.assert_final_qa(result, plan["run"])
        pin = self.fixture.witness("accepted")["sha"]
        self.assertEqual(pin, result["tasks"]["producer"]["integrated_sha"])
        self.assert_reported_gate(result, "producer", "accepted", "passed", pin)
        self.assertEqual((self.fixture.fixtures / "accepted.starts").read_text().splitlines(), ["started"])

    def test_passing_final_check_cannot_override_failed_acceptance_required_by_qa(self):
        producer = self.task(
            "producer", "EMP-008", acceptance_checks=[[sys.executable, "-c", "raise SystemExit(3)"]],
        )
        qa = self.qa("producer")
        qa["dependency_gates"] = {"producer": "accepted"}
        plan = self.plan("qa-gate", [producer, qa], "producer.txt")

        result = self.run_plan(plan)

        candidate = result["candidate_sha"]
        self.assertEqual(result["status"], "failed", result)
        self.assertEqual(result["tasks"]["qa"]["status"], "blocked")
        self.assert_reported_gate(result, "producer", "accepted", "failed", candidate)
        self.assertEqual(self.fixture.witness("final")["sha"], candidate)
        self.assertEqual(result["checks"][f"final/{candidate}"]["status"], "passed")

    def test_qa_capacity_leaves_intermediate_gate_resumable(self):
        producer = self.task(
            "producer", "EMP-008", acceptance_checks=[self.fixture.check("acceptance", "producer.txt")],
        )
        qa = self.qa("producer")
        qa["dependency_gates"] = {"producer": "accepted"}
        plan = self.plan("qa-capacity", [producer, qa], "producer.txt")

        with patch.object(engine, "_qa_checkout", return_value=None) as checkout:
            result = self.run_plan(plan)

        self.assertEqual(checkout.call_count, 1)
        self.assertEqual(result["status"], "blocked", result)
        self.assertFalse((self.fixture.fixtures / "final.json").exists())
        self.assertFalse((self.fixture.fixtures / "acceptance.json").exists())

        resumed = engine.resume(self.fixture.repo, plan["run"])

        self.assert_final_qa(resumed, plan["run"])
        self.assert_reported_gate(resumed, "producer", "accepted", "passed", result["candidate_sha"])
        self.assertEqual(len(self.fixture.starts("producer")), 1)

    def test_failed_qa_prerequisite_blocks_its_successor_and_allows_other_final_checks(self):
        worker = self.task("worker", "EMP-008")
        first = self.qa("worker", name="verify-contract")
        first["checks"] = [[sys.executable, "-c", "raise SystemExit(3)"]]
        dependent = self.qa("verify-contract", name="verify-consumer", seat="EMP-048")
        dependent["checks"] = [self.fixture.check("must-not-run", "worker.txt")]
        independent = self.qa("worker", name="verify-independent", seat="EMP-046")
        independent["checks"] = [self.fixture.check("independent", "worker.txt")]
        plan = self.plan("qa-prerequisites", [worker, first, dependent, independent], "worker.txt")

        result = self.run_plan(plan)

        candidate = result["candidate_sha"]
        self.assertEqual(result["status"], "failed", result)
        self.assertEqual(result["tasks"]["verify-contract"]["status"], "failed")
        self.assertEqual(result["tasks"]["verify-consumer"]["status"], "blocked")
        self.assertFalse((self.fixture.fixtures / "must-not-run.json").exists())
        self.assertEqual(result["tasks"]["verify-independent"]["verified_sha"], candidate)
        self.assertEqual(self.fixture.witness("independent")["sha"], candidate)
        self.assertEqual(self.fixture.witness("final")["sha"], candidate)

    def test_exact_same_final_check_satisfies_qa_prerequisite_with_one_observation(self):
        worker = self.task("worker", "EMP-008")
        shares_final = self.qa("worker", name="final-equivalent")
        successor = self.qa("final-equivalent", name="qa-successor", seat="EMP-048")
        successor["checks"] = [self.fixture.check("successor", "worker.txt")]
        plan = self.plan("check-reuse", [worker, shares_final, successor], "worker.txt")
        shares_final["checks"] = plan["final_checks"]

        result = self.run_plan(plan)

        self.assert_final_qa(result, plan["run"])
        candidate = result["candidate_sha"]
        final_key = f"final/{candidate}"
        self.assertEqual(result["tasks"]["final-equivalent"]["check"], final_key)
        self.assertEqual(len(result["checks"][final_key]["results"]), 1)
        self.assertNotIn(f"qa/final-equivalent/{candidate}", result["checks"])
        self.assertEqual(self.fixture.witness("successor")["sha"], candidate)
        self.assertLess(
            self.event_position(result, "final-equivalent", "verified"),
            self.event_position(result, "qa-successor", "verified"),
        )

    def test_resume_after_supervisor_loss_consumes_the_existing_intermediate_check_receipt(self):
        producer = self.task(
            "producer", "EMP-008",
            acceptance_checks=[self.fixture.check("accepted", "producer.txt", "--wait-for-release")],
        )
        consumer = self.task("consumer", "EMP-009", upstream="producer", gate="accepted")
        plan = self.plan("recover-gate", [producer, consumer], "producer.txt", "consumer.txt")

        with self.fixture.background_run(plan) as supervisor:
            try:
                self.wait_for(supervisor, "accepted.starts")
                before = engine.status(self.fixture.repo, plan["run"])
                pin = before["tasks"]["producer"]["integrated_sha"]
                check = before["checks"][f"accepted/producer/{pin}"]
                self.assertEqual(check["status"], "running")
                supervisor.kill()
                self.assertEqual(supervisor.wait(timeout=5), -signal.SIGKILL)
            finally:
                (self.fixture.fixtures / "accepted.release").touch()

        result = engine.resume(self.fixture.repo, plan["run"])

        self.assert_final_qa(result, plan["run"])
        observed = self.assert_reported_gate(result, "producer", "accepted", "passed", pin)
        self.assertEqual(observed["results"][0]["job"], check["results"][0]["job"])
        self.assertEqual((self.fixture.fixtures / "accepted.starts").read_text().splitlines(), ["started"])
        self.assertEqual(len(self.fixture.starts("producer")), 1)
        self.assertEqual(len(self.fixture.starts("consumer")), 1)

    def test_longest_path_gets_first_worker_and_legacy_edges_still_wait_for_integration(self):
        short = self.task("short", "EMP-008", estimated_minutes=2)
        critical = self.task("critical", "EMP-009", estimated_minutes=2)
        tail = self.task("tail", "EMP-010", upstream="critical", estimated_minutes=15)
        plan = self.plan("critical-path", [short, critical, tail], "short.txt", "critical.txt", "tail.txt")

        result = self.run_plan(plan)

        self.assert_final_qa(result, plan["run"])
        start_order = [entry["task"] for entry in result["history"] if entry.get("status") == "starting"]
        self.assertEqual(start_order, ["critical", "tail", "short"])
        self.assertLess(
            self.event_position(result, "critical", "integrated"),
            self.event_position(result, "tail", "starting"),
        )
