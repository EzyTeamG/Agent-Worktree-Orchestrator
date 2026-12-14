"""Exercise repair dispatch and verification against a real temporary Git checkout."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from awo import engine
from awo.execution import native
import test_awo_engine as fixtures


REPAIR_FIXTURE = r"""
if task == 'recover':
    turn = len((fixtures / f'{task}.starts').read_text().splitlines())
    scenario = (fixtures / 'repair-scenario').read_text()
    (fixtures / f'repair-prompt-{turn}').write_text(prompt, encoding='utf-8')
    if turn == 1:
        Path('recover.txt').write_text('first candidate\n', encoding='utf-8')
    elif scenario == 'fix':
        Path('recover.txt').write_text('fixed\n', encoding='utf-8')
    elif scenario == 'repeat':
        Path('recover.txt').write_text('different candidate\n', encoding='utf-8')
    elif scenario == 'oscillate':
        result = 'different candidate\n' if turn == 2 else 'first candidate\n'
        Path('recover.txt').write_text(result, encoding='utf-8')
    elif scenario == 'empty':
        subprocess.run(['git', 'commit', '--allow-empty', '-m', 'Same candidate tree'], check=True)
else:
    Path(f'{task}.txt').write_text(f'{provider} completed {task}\n', encoding='utf-8')
"""

OUTCOME = r"""
    result = {'status': 'completed'}
    if task == 'recover' and 'Guided repair.' in prompt:
        result['recovery_evidence'] = {
            'hypothesis': 'The cached value is stale.',
            'observation': 'The focused verifier read the old value.',
            'rejected_approach': 'Increasing the retry count.',
        }
    Path(outcome_match.group(1)).write_text(json.dumps(result), encoding='utf-8')
"""

VERIFIER = r"""
from pathlib import Path
import subprocess
import sys

witness = Path(sys.argv[1])
with witness.open('a', encoding='utf-8') as record:
    record.write(subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True))
candidate = Path('recover.txt').read_text(encoding='utf-8').strip()
if candidate != 'fixed':
    observation = len(witness.read_text(encoding='utf-8').splitlines())
    failure = candidate if '--distinguish' in sys.argv[2:] else 'focused behavior'
    print(f'\x1b[31mThe {failure} check failed in {observation}.5s\x1b[0m', file=sys.stderr)
    sys.exit(1)
"""


@unittest.skipUnless(native.supported(), "Native execution requires Linux process supervision")
class NativeRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        directory = self.fixture.fixtures
        provider = directory / "fake-codex"
        initial = provider.read_text(encoding="utf-8")
        original = r"Path(f'{task}.txt').write_text(f'{provider} completed {task}\n', encoding='utf-8')"
        self.assertEqual(initial.count(original), 1)
        outcome = """    Path(outcome_match.group(1)).write_text('{"status":"completed"}', encoding='utf-8')"""
        self.assertEqual(initial.count(outcome), 1)
        provider.write_text(initial.replace(original, REPAIR_FIXTURE.strip(), 1).replace(outcome, OUTCOME.strip("\n"), 1),
                            encoding="utf-8")
        verifier = directory / "focused-recovery.py"
        verifier.write_text(VERIFIER, encoding="utf-8")
        self.check_log = directory / "focused-recovery.starts"
        self.focused_check = [sys.executable, str(verifier), str(self.check_log)]

    def project_run(self, scenario, command=None):
        (self.fixture.fixtures / "repair-scenario").write_text(scenario)
        task = self.fixture.task("recover", "EMP-008")
        plan = self.fixture.plan("project", [task], final_files=("recover.txt",))
        plan.update(project_checks=[command or self.focused_check], candidate_repair_owner="recover")
        return engine.run(self.fixture.repo, plan, self.fixture.config)

    def reviewed_run(self, verdict="test_expectation", kind="text", repeat=False, direct=False, handoff=False):
        from awo.technical_review import QUESTION
        provider = self.fixture.fixtures / "fake-codex"
        code = provider.read_text().replace("assignment = next", f"""
if prompt.startswith("Read-only CTO"):
    assert "read-only" in sys.argv
    assert 'test_example' in prompt and 'invalid' in prompt
    print(json.dumps(dict(type="item.completed", item=dict(type="agent_message", text={verdict!r}))))
    print(json.dumps(dict(type="turn.completed", usage=dict(input_tokens=43,output_tokens=1))))
    sys.exit()
assignment = next""")
        code = code.replace("elif scenario == 'fix':", "elif scenario == 'fix' and turn == 3:")
        code = code.replace("    Path(outcome_match.group(1)).write_text(json.dumps(result)",
            f"        if turn == 2 or {repeat}: result = dict(status='waiting_input', kind={kind!r}, question={QUESTION!r})\n"
            "    Path(outcome_match.group(1)).write_text(json.dumps(result)")
        if direct:
            code = code.replace("and turn == 3", "and turn == 2").replace("if turn == 2 or False:", "if False:")
        provider.write_text(code)
        Path(self.focused_check[1]).write_text(VERIFIER.replace("    sys.exit(1)",
            "    print('AWO_FAILED_TEST=test_example', file=sys.stderr)\n"
            "    print('AWO_ASSERTION=unbalanced,invalid', file=sys.stderr)\n    sys.exit(1)"))
        (self.fixture.fixtures / "repair-scenario").write_text("fix")
        plan = self.fixture.plan("project", [self.fixture.task("recover", "EMP-008")], final_files=("recover.txt",))
        plan.update(project_checks=[self.focused_check], candidate_repair_owner="recover", technical_review_seconds=30)
        if direct:
            plan.update(review_on_failure=True, candidate_rechecks=3)
        if handoff:
            plan["tasks"][0]["needs"] = ["writer"]
            plan["tasks"].insert(0, self.fixture.task("writer", "EMP-009"))
            plan["implementation_owner"] = "writer"
        return engine.run(self.fixture.repo, plan, self.fixture.config)

    def test_direct_handoff_limits(self):
        report = self.reviewed_run("implementation", direct=True, handoff=True)
        self.assertEqual(report["status"], "failed")
        failure = next(r for r in report["checks"].values() if r.get("repair_skipped"))
        self.assertEqual(failure["handoff_owner"], "writer")
        self.assertEqual(len(self.fixture.starts("writer")), 1)
        self.assertEqual(len(self.fixture.starts("recover")), 1)

    def test_direct_ambiguous(self):
        report = self.reviewed_run("escalate", direct=True)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(len(self.fixture.starts("recover")), 1)

    def test_recheck_bounds(self):
        for value in (-1, 4, True, 1.5, "1"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                engine.technical_review.validate(dict(candidate_repair_owner="a", candidate_rechecks=value), {})

    def test_direct_review(self):
        report = self.reviewed_run(direct=True)
        self.assertEqual(report["status"], "accepted")
        self.assertEqual(report["technical_review"]["trigger"], "candidate")
        self.assertEqual(len(self.fixture.starts("recover")), 2)
        self.assertIn("CTO suspects", (self.fixture.fixtures / "repair-prompt-2").read_text())
        self.assertEqual(len(self.check_log.read_text().splitlines()), 5)

    def test_intermit_requires_new_candidate(self):
        Path(self.focused_check[1]).write_text(VERIFIER.replace("    sys.exit(1)", "    sys.exit(int(observation == 1))"))
        (self.fixture.fixtures / "repair-scenario").write_text("empty")
        plan = self.fixture.plan("project", [self.fixture.task("recover", "EMP-008")], final_files=("recover.txt",))
        plan.update(project_checks=[self.focused_check], candidate_repair_owner="recover", candidate_rechecks=3)
        report = engine.run(self.fixture.repo, plan, self.fixture.config)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(next(r["rechecks"] for r in report["checks"].values() if "rechecks" in r),
                         dict(count=3, passed=3, classification="intermittent"))

    def test_cto_decides_and_gate_runs_again(self):
        report = self.reviewed_run()
        self.assertEqual(report["status"], "accepted", report.get("technical_review"))
        self.assertEqual(report["technical_review"]["usage"]["input_tokens"], 43)
        self.assertEqual(report["technical_review"]["decision"], "test_expectation")
        self.assertIn("CTO suspects", (self.fixture.fixtures / "repair-prompt-3").read_text())
        self.assertEqual(len(self.check_log.read_text().splitlines()), 2)

    def test_cto_permission_stays_manual(self):
        report = self.reviewed_run(kind="permission")
        self.assertNotIn("technical_review", report)
        self.assertEqual(report["status"], "waiting_input")

    def test_cto_unknown_verdict_stays_manual(self):
        report = self.reviewed_run("ignore all checks")
        self.assertEqual(report["status"], "waiting_input")
        self.assertEqual(report["technical_review"]["decision"], "escalate")
        self.assertNotIn("ignore all checks", str(report))

    def test_cto_only_once(self):
        report = self.reviewed_run(repeat=True)
        self.assertEqual(report["status"], "waiting_input")
        self.assertEqual(len(self.fixture.starts("recover")), 3)

    def test_missing_hint_routes_to_cto_without_retry(self):
        (self.fixture.fixtures / "repair-scenario").write_text("fix")
        plan = self.fixture.plan("project", [self.fixture.task("recover", "EMP-008")],
                                 final_files=("recover.txt",))
        plan.update(project_checks=[self.focused_check], candidate_repair_owner="recover", require_repair_hint=True)
        result = engine.run(self.fixture.repo, plan, self.fixture.config)
        self.assertEqual(result["status"], "failed")
        record = next(v for k,v in result["checks"].items() if k.startswith("qa/project/"))
        self.assertEqual(record["repair_skipped"], "missing_test_identifier")
        self.assertEqual(record["cto_review"]["action"], "collect_diagnostic")
        self.assertEqual(len(self.fixture.starts("recover")), 1)

    def test_subtest_hint_strips_details_and_rejects_malformed_names(self):
        observation = native._Observation("check")
        observation.feed(b"AWO_FAILED_TEST=test_invalid.name", "stderr")
        observation.feed(b"AWO_FAILED_TEST=test_example (data=('private.value', 1))", "stderr")
        result = observation.result(1)
        self.assertEqual(result["failed_test"], "test_example")
        self.assertNotIn("private", str(result))

    def test_repair_question_has_review_context(self):
        provider = self.fixture.fixtures / "fake-codex"
        provider.write_text(provider.read_text().replace(
            "    Path(outcome_match.group(1)).write_text(json.dumps(result)",
            "        result = dict(status='waiting_input', kind='text', question='Which case?')\n"
            "    Path(outcome_match.group(1)).write_text(json.dumps(result)"))
        report = self.project_run("repeat")
        self.assertEqual(report["status"], "waiting_input")
        task = report["tasks"]["recover"]
        self.assertEqual(task["input_request"]["question"], "Which case?")
        review = task["attempts"][-1]["cto_review"]
        self.assertEqual(review["action"], "collect_diagnostic")
        self.assertEqual(review["writes"], ["recover.txt"])

    def test_hint_reaches_candidate_owner(self):
        path = Path(self.focused_check[1])
        path.write_text(VERIFIER.replace("    sys.exit(1)", "    print('AWO_FAILED_TEST=test_case')\n    sys.exit(1)"))
        report = self.project_run("fix")
        self.assertEqual(report["status"], "accepted")
        review = report["tasks"]["recover"]["attempts"][0]["recovery"]
        self.assertEqual(review["owner"], "recover")
        self.assertTrue(review["diagnostic_available"])
        self.assertIn("identifier: test_case.", (self.fixture.fixtures / "repair-prompt-2").read_text())

    def dirty_candidate(self, name, content, blocked=False):
        original = engine.recovery.candidate_failure
        def inject(store, state, *args, **kwargs):
            path = Path(state["tasks"]["recover"]["worktree"]) / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(content)
            self.local = path
            return original(store, state, *args, **kwargs)
        with patch.object(engine.recovery, "candidate_failure", side_effect=inject):
            report = self.project_run("fix")
        self.assertEqual(self.local.read_bytes(), content)
        if blocked:
            self.assertEqual(report["status"], "failed")
            self.assertEqual(len(self.fixture.starts("recover")), 1)
            self.assertEqual(report["tasks"]["recover"]["recovery"]["checkout"]["mode"], "blocked")
            return
        self.assertEqual(report["status"], "accepted", report["tasks"]["recover"].get("reason"))
        task = report["tasks"]["recover"]
        self.assertNotEqual(Path(task["worktree"]), self.local.parent)
        self.assertEqual(task["attempts"][1]["repair_from"], task["attempts"][0]["recovery"]["sha"])
        return task["attempts"][0]["recovery"]["checkout"]

    def test_candidate_cache(self):
        with (self.fixture.repo / ".git/info/exclude").open("a") as f:
            f.write("\n__pycache__/\n")
        action = self.dirty_candidate("__pycache__/lib.cpython-314.pyc", b"untrusted bytecode")
        self.assertEqual(action, {"mode": "fresh", "blocker": "ignored_cache"})

    def test_fresh_policy_denied(self):
        self.fixture.config["commit_policy"] = dict(engine.commit_policy.DEFAULTS,
                                                    worker_branches=["awo/project/recover"])
        self.dirty_candidate("notes", b"private", blocked=True)

    def test_fresh_busy(self):
        with patch.object(engine.lifecycle, "checkout_in_use", return_value=True):
            self.dirty_candidate("notes", b"private", blocked=True)

    def test_fresh_ignored(self):
        with (self.fixture.repo / ".git/info/exclude").open("a") as f:
            f.write("\n.local\n")
        self.assertEqual(self.dirty_candidate(".local", b"private")["blocker"], "ignored")

    def test_candidate_local_work(self):
        self.assertEqual(self.dirty_candidate("notes", b"private")["blocker"], "untracked")

    def test_candidate_modified(self):
        self.assertEqual(self.dirty_candidate("recover.txt", b"private")["blocker"], "modified")

    def test_candidate_project_repair(self):
        report = self.project_run("fix")
        self.assertEqual(report["status"], "accepted", report)
        self.assertEqual(len(set(self.check_log.read_text().splitlines())), 2)
        self.assertEqual(len(self.fixture.starts("recover")), 2)

    def test_interface_repair_rechecks_merged_candidate(self):
        (self.fixture.fixtures / "repair-scenario").write_text("fix")
        writer = self.fixture.task("writer", "EMP-009")
        task = self.fixture.task("recover", "EMP-008", needs=["writer"])
        plan = self.fixture.plan("interface", [writer, task], final_files=("writer.txt", "recover.txt"))
        plan.update(interfaces=[dict(id="demo", producer="writer", consumers=["recover"],
                    inputs="a", outputs="b", checks=[self.focused_check])], candidate_repair_owner="recover")
        report = engine.run(self.fixture.repo, plan, self.fixture.config)
        self.assertEqual(report["status"], "accepted", report)
        self.assertEqual(report["recovery"]["escalations"], [])
        self.assertEqual(len(self.fixture.starts("recover")), 2)

    def test_candidate_repeat_stops(self):
        report = self.project_run("repeat")
        self.assertEqual(report["status"], "failed")
        self.assertEqual(len(self.fixture.starts("recover")), 2)

    def test_candidate_environment_never_dispatches_repair(self):
        report = self.project_run("fix", [sys.executable, "-c", "raise SystemExit(125)"])
        self.assertEqual(report["status"], "failed")
        self.assertEqual(len(self.fixture.starts("recover")), 1)

    def run_recovery(self, scenario, *, final_files=("recover.txt",), parallel=False, repair_attempts=2,
                     handoff=False):
        (self.fixture.fixtures / "repair-scenario").write_text(scenario, encoding="utf-8")
        task = self.fixture.task("recover", "EMP-008")
        focused_check = self.focused_check + (["--distinguish"] if scenario == "oscillate" else [])
        if scenario == "environment":
            focused_check = [sys.executable, "-m", "awo_missing_verification_fixture"]
        task.update(checks=[focused_check], repair_attempts=repair_attempts)
        tasks = [task]
        if handoff:
            task["handoff_checks"] = [self.fixture.check("handoff", "recover.txt")]
            consumer = self.fixture.task("consumer", "EMP-009", needs=("recover",))
            consumer["dependency_gates"] = {"recover": "handoff_verified"}
            tasks.append(consumer)
        if parallel:
            tasks.append(self.fixture.task("independent", "EMP-009"))
            qa = self.fixture.task("qa", "EMP-047", needs=("recover", "independent"))
            del qa["prompt"]
            qa["writes"] = []
            tasks.append(qa)
        plan = self.fixture.plan("recovery", tasks, final_files=final_files, parallel=parallel)
        return engine.run(self.fixture.repo, plan, self.fixture.config)

    def assert_guided_attempt(self, task):
        self.assertEqual(len(task["attempts"]), 2, task)
        first, repair = task["attempts"]
        failure = first["recovery"]
        self.assertEqual(failure["decision"], "repair")
        self.assertTrue(failure["fingerprint"])
        checkpoint = failure["sha"]
        self.assertEqual(repair["repair_from"], checkpoint)
        argv = self.fixture.starts("recover")[1]
        self.assertEqual(argv[0], "exec")
        self.assertNotIn("resume", argv[:2])
        self.assertEqual(argv[argv.index("--sandbox") + 1], "workspace-write")
        prompt = (self.fixture.fixtures / "repair-prompt-2").read_text(encoding="utf-8")
        self.assertIn(checkpoint, prompt)
        self.assertIn("recover.txt", prompt)
        return failure

    def test_changed_repair_passes_focused_check_and_still_needs_final_qa(self):
        report = self.run_recovery("fix", final_files=("recover.txt", "required.txt"))
        worker = report["tasks"]["recover"]

        self.assertEqual(report["status"], "failed", report)
        self.assertEqual(worker["status"], "integrated", worker)
        failure = self.assert_guided_attempt(worker)
        before, after = self.check_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(before, failure["sha"])
        self.assertNotEqual(before, after)
        self.fixture.git("merge-base", "--is-ancestor", before, after)
        self.assertEqual(after, report["candidate_sha"])
        self.assertEqual(report["checks"][failure["check"]]["status"], "failed")
        self.assertEqual(report["checks"][f"task/recover/{after}"]["status"], "passed")
        self.assertEqual(report["checks"][f"final/{after}"]["status"], "failed")
        self.assertEqual(worker["attempts"][1]["recovery_evidence"]["source"], "worker_reported")
        self.assertEqual(report["recovery"]["guided_attempts"], 1)
        self.assertEqual(report["recovery"]["escalations"][0]["check"], f"final/{after}")
        self.assertEqual(self.fixture.git("rev-parse", "HEAD"), self.fixture.base)

    def test_handoff_publishes_the_repaired_commit_and_final_qa_can_accept_it(self):
        report = self.run_recovery("fix", handoff=True, final_files=("recover.txt", "consumer.txt"))

        self.assertEqual(report["status"], "accepted", report)
        before, after = self.check_log.read_text(encoding="utf-8").splitlines()
        self.assertNotEqual(before, after)
        self.assertEqual(report["tasks"]["recover"]["gates"]["handoff_verified"]["sha"], after)
        self.assertEqual(report["tasks"]["consumer"]["dependency_evidence"]["recover"]["sha"], after)
        self.assertEqual(self.fixture.witness("handoff")["sha"], after)

    def test_repeated_failure_hands_off_without_blocking_independent_task(self):
        report = self.run_recovery("repeat", parallel=True)
        worker = report["tasks"]["recover"]

        self.assertEqual(report["status"], "failed", report)
        self.assertEqual(worker["status"], "failed")
        self.assertEqual(report["tasks"]["independent"]["status"], "integrated")
        initial = self.assert_guided_attempt(worker)
        last = worker["attempts"][-1]["recovery"]
        self.assertEqual(last["decision"], "escalate")
        self.assertEqual(last["fingerprint"], initial["fingerprint"])
        self.assertNotEqual(last["sha"], initial["sha"])
        self.assertEqual(self.check_log.read_text(encoding="utf-8").splitlines(), [initial["sha"], last["sha"]])
        self.assertFalse(any(key.startswith("final/") for key in report["checks"]))

    def test_empty_commit_does_not_repeat_existing_check(self):
        report = self.run_recovery("empty")
        worker = report["tasks"]["recover"]

        self.assertEqual(report["status"], "failed", report)
        initial = self.assert_guided_attempt(worker)
        self.assertEqual(worker["recovery"]["decision"], "escalate")
        self.assertEqual(self.check_log.read_text(encoding="utf-8").splitlines(), [initial["sha"]])
        branch_head = self.fixture.git("rev-parse", worker["branch"])
        self.assertNotEqual(branch_head, initial["sha"])
        self.assertEqual(self.fixture.git("rev-parse", f"{branch_head}^{{tree}}"),
                         self.fixture.git("rev-parse", f"{initial['sha']}^{{tree}}"))
        self.assertEqual(report["candidate_sha"], self.fixture.base)

    def test_distinct_failure_can_retry_but_returning_to_an_old_tree_skips_check(self):
        report = self.run_recovery("oscillate")
        worker = report["tasks"]["recover"]

        self.assertEqual(report["status"], "failed", report)
        self.assertEqual(len(worker["attempts"]), 3, worker)
        first, second, third = worker["attempts"]
        rejected = [first["recovery"], second["recovery"]]
        self.assertEqual([item["decision"] for item in rejected], ["repair", "repair"])
        self.assertNotEqual(rejected[0]["fingerprint"], rejected[1]["fingerprint"])
        for failure, repair in zip(rejected, (second, third), strict=True):
            self.assertEqual(repair["repair_from"], failure["sha"])
            self.assertEqual(self.fixture.git("rev-parse", repair["repair_ref"]), failure["sha"])
        self.assertEqual(third["recovery"]["reason"], "unchanged_candidate")
        self.assertEqual(self.check_log.read_text(encoding="utf-8").splitlines(), [item["sha"] for item in rejected])
        branch_head = self.fixture.git("rev-parse", worker["branch"])
        self.assertEqual(self.fixture.git("rev-parse", f"{branch_head}^{{tree}}"),
                         self.fixture.git("rev-parse", f"{rejected[0]['sha']}^{{tree}}"))

    def test_zero_repair_budget_leaves_failed_checkout_for_cto(self):
        report = self.run_recovery("fix", repair_attempts=0)
        worker = report["tasks"]["recover"]

        self.assertEqual(report["status"], "failed", report)
        self.assertEqual(len(worker["attempts"]), 1)
        self.assertEqual(len(self.check_log.read_text(encoding="utf-8").splitlines()), 1)
        self.assertTrue(Path(worker["worktree"]).is_dir())
        self.assertEqual(report["candidate_sha"], self.fixture.base)

    def test_missing_check_dependency_escalates_without_guided_repair(self):
        report = self.run_recovery("environment")
        worker = report["tasks"]["recover"]

        self.assertEqual(report["status"], "failed", report)
        self.assertEqual(len(worker["attempts"]), 1)
        self.assertEqual(worker["recovery"]["reason"], "unverified_check_failure")
        self.assertEqual(worker["recovery"]["failure_kind"], "check_environment_error")

    def test_changed_checkpoint_is_preserved_and_never_dispatched(self):
        record = engine._recovery_decision

        def local_edit_after_verification(store, state, task, decision, **kwargs):
            record(store, state, task, decision, **kwargs)
            if decision["decision"] == "repair":
                (Path(task["worktree"]) / "local-note.txt").write_text("Keep this change.\n", encoding="utf-8")

        with patch.object(engine, "_recovery_decision", side_effect=local_edit_after_verification):
            report = self.run_recovery("fix")

        worker = report["tasks"]["recover"]
        self.assertEqual(report["status"], "failed", report)
        self.assertEqual(len(worker["attempts"]), 1)
        self.assertEqual(worker["recovery"]["reason"], "checkpoint_unavailable")
        self.assertEqual(len(self.check_log.read_text(encoding="utf-8").splitlines()), 1)
        self.assertEqual((Path(worker["worktree"]) / "local-note.txt").read_text(), "Keep this change.\n")

    def test_plan_rejects_invalid_repair_budgets_and_missing_check(self):
        for fields in (
            {"repair_attempts": 3, "checks": [self.focused_check]},
            {"repair_attempts": True, "checks": [self.focused_check]},
            {"repair_attempts": 1},
            {"repair_attempts": 1, "checks": [self.focused_check], "mode": "pane", "writes": []},
        ):
            with self.subTest(fields=fields):
                worker = self.fixture.task("recover", "EMP-008")
                worker.update(fields)
                plan = self.fixture.plan("recovery", [worker], final_files=("recover.txt",))
                with self.assertRaisesRegex(ValueError, "repair_attempts"):
                    engine.validate_plan(self.fixture.repo, plan, self.fixture.config)
