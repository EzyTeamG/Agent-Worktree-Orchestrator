"""End-to-end outcome protocol tests with disposable repositories and local providers."""

import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from awo import engine, git, outcome, worker_input
from awo.execution import native
from awo.store import RunStore
import test_awo_engine as fixtures


@unittest.skipUnless(native.supported(), "Requires native supervision")
class OutcomeTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.repo = self.fx.repo

    def run_worker(self, behavior, provider="codex", *, allow_correction=True):
        if allow_correction:
            self.fx.config["supervision"]["outcome_retries"] = 1
        binary = self.fx.fixtures / ("fake-" + provider)
        code = binary.read_text().split("ask = fixtures")[0]
        code += f"""
sys.path.insert(0, {str(fixtures.PROJECT)!r})
from awo.cli import main
behavior = {behavior!r}
name = os.environ['AWO_OUTCOME_FILE']
assert name == outcome_match.group(1)
path = Path(name)
correcting = 'Outcome correction only' in prompt
if correcting:
    assert 'resume' in ' '.join(sys.argv)
    assert 'Do not repeat implementation' in prompt
    for other in Path('.').glob('.awo-outcome-*.json'):
        other.unlink()
    if behavior == 'change':
        Path('test.txt').write_text('unexpected change')
else:
    Path('test.txt').write_text('first version')
    if behavior == 'sandbox':
        print(json.dumps(dict(type='item.completed', item=dict(type='command_execution', exit_code=1,
            aggregated_output='bwrap: Failed to make / slave: Permission denied'))), flush=True)
if behavior == 'repeat' or (behavior == 'invalid' and not correcting):
    path.write_text('bad json')
elif not correcting and behavior in ('swapped', 'ambiguous'):
    index = next(i for i in range(len(name)-7, 12, -1) if name[i] != name[i+1])
    wrong = name[:index] + name[index+1] + name[index] + name[index+2:]
    Path(wrong).write_text(json.dumps(dict(status='completed')))
    if behavior == 'ambiguous':
        Path('.awo-outcome-extra.json').write_text('null')
elif behavior == 'blocked':
    assert main(['outcome','blocked','--reason','Need a decision']) == 0
elif behavior == 'failed':
    import subprocess
    Path('commit.txt').write_text('partial work')
    Path('staged.txt').write_text('staged work')
    subprocess.run(['git', 'add', '--', 'commit.txt'], check=True)
    subprocess.run(['git', '-c', 'user.name=Worker', '-c', 'user.email=worker@example.test',
                    '-c', 'commit.gpgsign=false', 'commit', '-qm', 'Preserve partial work'], check=True)
    subprocess.run(['git', 'add', '--', 'staged.txt'], check=True)
    Path('staged.txt').write_text('more work after staging')
    assert main(['outcome','failed','--reason','Cannot build']) == 0
elif behavior == 'question':
    assert main(['outcome','waiting-input','--question','Which version?']) == 0
elif correcting or behavior == 'cli':
    handoff = dict(completed='reported', checks='none', remaining='none', reference='test.txt')
    assert main(['outcome','completed','--handoff', json.dumps(handoff)]) == 0
    assert main(['outcome','completed']) == 1
print(json.dumps(completed),flush=True)
"""
        binary.write_text(code)
        task = self.fx.task("test", "EMP-008", provider=provider)
        plan = self.fx.plan("protocol", [task], final_files=["test.txt"])
        self.report = engine.run(self.repo, plan, self.fx.config, lead_provider=provider)
        self.task = self.report["tasks"]["test"]
        self.attempts = self.task["attempts"]

    def test_swapped_id_correction_preserves_work_and_journals_handoff(self):
        self.run_worker("swapped")
        self.assertEqual(self.report["status"], "accepted", self.task)
        first, second = self.attempts
        self.assertEqual(first["outcome_diagnostic"], "outcome_mismatch")
        self.assertEqual(second["correction_from"], 1)
        self.assertNotEqual(first["outcome_file"], second["outcome_file"])
        self.assertEqual(self.report["metrics"]["outcome_corrections_completed"], 1)
        self.assertEqual(self.fx.git("show", self.report["candidate_sha"] + ":test.txt"), "first version")
        journal = RunStore(git.layout(self.repo)[1], "protocol").path / "memory/test/2/update.json"
        self.assertEqual(json.loads(journal.read_text())["handoff"]["completed"], "reported")
        self.assertEqual(engine.resume(self.repo, "protocol")["status"], "accepted")
        self.assertEqual(len(self.fx.starts("test")), 2)

    def test_claude_invalid_json(self):
        self.run_worker("invalid", "claude")
        self.assertEqual(self.report["status"], "accepted", self.task)
        self.assertEqual(self.attempts[0]["outcome_diagnostic"], "outcome_invalid")

    def test_missing_outcome_only_retries_once(self):
        self.run_worker("missing")
        self.assertEqual(self.attempts[0]["outcome_diagnostic"], "outcome_missing")
        self.assertEqual(self.report["status"], "accepted", self.task)
        self.assertEqual(len(self.attempts), 2)

    def test_default_handoff_preserves_changes_and_requests_cto_decision(self):
        self.run_worker("missing", allow_correction=False)
        self.assertEqual(self.report["status"], "waiting_input")
        self.assertEqual(len(self.attempts), 1)
        evidence = self.attempts[0]["worker_failure"]
        self.assertEqual(evidence["reason"], "outcome_missing")
        self.assertEqual(evidence["snapshot_timing"], "handoff")
        self.assertEqual(evidence["worktree"]["status"], "observed")
        self.assertEqual(evidence["worktree"]["untracked"]["paths"], ["test.txt"])
        self.assertEqual(evidence["checks"]["configured"]["final_checks"], 1)
        self.assertEqual(evidence["checks"]["recorded"], [])
        self.assertEqual(self.report["cto_inbox"][0]["action"], "review_worker_failure")
        self.assertIn("assess_skill_gap", self.report["cto_inbox"][0]["options"])
        self.assertEqual(engine.resume(self.repo, "protocol")["status"], "waiting_input")
        self.assertEqual(len(self.fx.starts("test")), 1)
        self.assertEqual(self.report["candidate_sha"], self.fx.base)

    def test_older_run_reports_current_evidence_without_rewriting_state(self):
        self.run_worker("missing", allow_correction=False)
        store = RunStore(git.layout(self.repo)[1], "protocol")
        state = store.load()
        del state["tasks"]["test"]["attempts"][0]["worker_failure"]
        store.save(state)
        before = store.state_file.read_bytes()
        report = engine.status(self.repo, "protocol")
        evidence = report["tasks"]["test"]["attempts"][0]["worker_failure"]
        self.assertEqual(evidence["snapshot_timing"], "current")
        self.assertEqual(evidence["worktree"]["untracked"]["paths"], ["test.txt"])
        self.assertEqual(store.state_file.read_bytes(), before)

    def test_sandbox_command_failure_is_reported_even_after_completed_turn(self):
        self.run_worker("sandbox")
        self.assertEqual(self.report["status"], "waiting_input")
        self.assertEqual(len(self.attempts), 1)
        attempt = self.attempts[0]
        self.assertEqual(attempt["receipt"]["status"], "succeeded")
        self.assertEqual(attempt["receipt"]["tool_failure_kind"], "sandbox_startup_failed")
        self.assertEqual(attempt["worker_failure"]["reason"], "sandbox_startup_failed")
        self.assertIn("sandbox", self.task["input_request"]["question"])

    def test_second_invalid_stops_and_resume_does_not_replay(self):
        self.run_worker("repeat")
        self.assertEqual(self.report["status"], "waiting_input")
        self.assertEqual(engine.resume(self.repo, "protocol")["status"], "waiting_input")
        self.assertEqual(len(self.fx.starts("test")), 2)

    def test_correction_may_not_change_owned_files(self):
        self.run_worker("change")
        self.assertEqual(self.report["status"], "waiting_input", self.task)
        self.assertEqual(self.attempts[-1]["outcome_diagnostic"], "correction_changed_worktree")
        self.assertEqual(self.report["candidate_sha"], self.fx.base)

    def test_disable_correction(self):
        self.fx.config["supervision"]["outcome_retries"] = 0
        self.run_worker("swapped", allow_correction=False)
        self.assertEqual(self.report["status"], "waiting_input")
        self.assertEqual(len(self.attempts), 1)

    def test_ambiguous_never_guesses(self):
        self.run_worker("ambiguous")
        self.assertEqual(self.attempts[0]["outcome_diagnostic"], "outcome_ambiguous")
        self.assertEqual(len(self.attempts), 1)

    def test_explicit_question(self):
        self.run_worker("question")
        self.assertEqual(self.task["input_request"]["question"], "Which version?")
        self.assertEqual(len(self.attempts), 1)

    def test_blocked_requires_review(self):
        self.run_worker("blocked")
        self.assertEqual(self.task["input_request"]["kind"], "blocked")
        self.assertEqual(len(self.attempts), 1)

    def test_failed_cannot_integrate(self):
        self.run_worker("failed")
        self.assertEqual(self.task["status"], "failed")
        packet = self.attempts[0]["worker_failure"]
        self.assertEqual(packet["reason"], "worker_failed")
        checkout = packet["worktree"]
        self.assertEqual(checkout["committed"]["paths"], ["commit.txt"])
        self.assertEqual(checkout["staged"]["paths"], ["staged.txt"])
        self.assertEqual(checkout["unstaged"]["paths"], ["staged.txt"])
        self.assertEqual(checkout["untracked"]["paths"], ["test.txt"])
        self.assertEqual(self.report["cto_inbox"][0]["action"], "review_worker_failure")
        self.assertEqual(self.report["candidate_sha"], self.fx.base)

    def test_expired_attempt_cannot_publish(self):
        self.run_worker("question")
        first = self.attempts[0]
        path = Path(self.task["worktree"])
        with patch.dict(os.environ, AWO_OUTCOME_ROOT=str(path), AWO_OUTCOME_JOB=first["job"],
                        AWO_OUTCOME_FILE=first["outcome_file"]):
            with self.assertRaisesRegex(ValueError, "no longer active"):
                outcome.publish(path, "completed")

    def test_stale_name_is_not_recovered(self):
        old = worker_input.new_outcome()
        (self.repo / old).write_text('{"status":"completed"}')
        current = {"outcome_file": worker_input.new_outcome()}
        task = {"attempts": [{"outcome_file": old}, current]}
        self.assertEqual(outcome.diagnose(self.repo, task, current, None), "outcome_stale")

    def test_herdr_reuses_verified_turn_and_keeps_file_fallback(self):
        from awo.execution import herdr

        self.fx.config["execution"]["backend"] = "herdr"
        self.fx.config["supervision"]["outcome_retries"] = 1
        plan = self.fx.plan("herdr-meta", [self.fx.task("docs", "EMP-008")], final_files=["docs.txt"])

        def start(job, checkout, *_args, **_kwargs):
            (checkout / "docs.txt").write_text("implementation")

        def correct(job, previous, prompt, *, checkout, receipt, **kwargs):
            self.assertEqual(receipt["pane_id"], "pane-1")
            self.assertEqual(previous.name, "1")
            self.assertIn("Outcome correction only", prompt)
            self.assertNotIn("awo outcome completed", prompt)
            filename = prompt.split("Outcome file: ")[1].splitlines()[0]
            (checkout / filename).write_text('{"status":"completed"}')

        with (patch.object(herdr, "start", side_effect=start) as dispatch,
              patch.object(herdr, "poll", return_value={"status": "succeeded", "pane_id": "pane-1"}),
              patch.object(herdr, "visible_outcome", return_value="Ready for review"),
              patch.object(herdr, "continue_turn", side_effect=correct) as continuation,
              patch.object(herdr, "update_workspace_label", return_value=True),
              patch.object(herdr, "close_finished"), patch.object(herdr, "ensure_checkout_closed")):
            result = engine.run(self.repo, plan, self.fx.config)
        dispatch.assert_called_once()
        continuation.assert_called_once()
        self.assertEqual(result["status"], "accepted", result)

    def test_legacy_run_keeps_its_protocol(self):
        original = engine._new_state

        def old_state(*args, **kwargs):
            state = original(*args, **kwargs)
            state.pop("project_memory")
            state.pop("outcome_protocol")
            return state

        with patch.object(engine, "_new_state", side_effect=old_state):
            self.run_worker("missing")
        self.assertEqual(self.task["status"], "waiting_input")
        self.assertEqual(len(self.attempts), 1)
        self.assertFalse((self.repo / ".awo/memory").exists())
        self.assertEqual(engine.resume(self.repo, "protocol")["status"], "waiting_input")

    def test_duplicate_fields_do_not_confirm_completion(self):
        name = worker_input.new_outcome()
        (self.repo / name).write_text('{"status":"waiting_input","status":"completed"}')
        self.assertEqual(worker_input.read_outcome(self.repo, name)[0]["kind"], "unclassified")
