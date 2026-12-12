from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from awo import cli, engine, git
from awo.config import project_commit_policy
from awo.execution import herdr, native
from awo.store import RunStore


CODEX_SESSION = "0199a213-81c0-7800-8aa1-bbab2a035a53"
CLAUDE_SESSION = "ac87641f-d792-4fe1-ab54-2e064b44ef53"
PROJECT = Path(__file__).resolve().parents[1]

PROVIDER_FIXTURE = """
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

provider = Path(sys.argv[0]).name.split('-')[1]
prompt = sys.stdin.read()
assignment = next(line for line in prompt.splitlines() if line.startswith("Work only in this assigned checkout on branch "))
task = assignment.split(",")[0].rsplit("/", 1)[-1]
outcome_match = re.search(r'(?m)^Outcome file: (\\.awo-outcome-[0-9a-f]{32}\\.json)$', prompt)
assert all(not key.startswith('HERDR_') for key in os.environ)
assert subprocess.check_output(['git', 'branch', '--show-current'], text=True).strip().endswith('/' + task)
with (fixtures / f'{task}.starts').open('a') as starts:
    starts.write(json.dumps(sys.argv[1:]) + '\\n')

if provider == 'codex' and 'resume' in sys.argv[1:3] and (fixtures / f'{task}.resume-missing').exists():
    print(f'Error: thread/resume: thread/resume failed: no rollout found for thread id {codex_session} (code -32600)', file=sys.stderr)
    sys.exit(1)

session_absent = (fixtures / f'{task}.no-session').exists()
if provider == 'codex':
    started = {'type': 'thread.started', 'thread_id': codex_session}
    completed = {'type': 'turn.completed', 'usage': {'input_tokens': 1, 'cached_input_tokens': 0, 'output_tokens': 1}}
else:
    started = {'type': 'system', 'subtype': 'init', 'session_id': claude_session}
    completed = {'type': 'result', 'subtype': 'success', 'is_error': False, 'session_id': claude_session, 'result': 'Done'}
if session_absent:
    started.pop('thread_id', None)
    started.pop('session_id', None)
    completed.pop('session_id', None)
print(json.dumps(started), flush=True)

ask = fixtures / f'{task}.outcome'
if ask.exists() and len((fixtures / f'{task}.starts').read_text().splitlines()) == 1:
    response = ask.read_text()
    if response and outcome_match:
        Path(outcome_match.group(1)).write_text(response, encoding='utf-8')
    if not response:
        if provider == 'codex':
            print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'Which branch?'}}), flush=True)
        else:
            completed['result'] = 'Which branch?'
    print(json.dumps(completed), end='\\n', flush=True)
    sys.exit(0)
if ask.exists():
    (fixtures / f'{task}.reply').write_text(prompt, encoding='utf-8')

if task in {'api', 'ui'}:
    assert (fixtures / 'baseline.json').exists()
    other = 'api' if task == 'ui' else 'ui'
    deadline = time.monotonic() + 5
    while not (fixtures / f'{other}.starts').exists():
        assert time.monotonic() < deadline, 'Independent worker did not start concurrently'
        time.sleep(0.025)

if task == 'slow' and '--resume' not in sys.argv:
    time.sleep(30)
if task == 'slow':
    assert sys.argv[sys.argv.index('--resume') + 1] == claude_session
if task == 'finishing':
    while not (fixtures / 'finish').exists():
        time.sleep(0.025)

Path(f'{task}.txt').write_text(f'{provider} completed {task}\\n', encoding='utf-8')
if task in {'intruder', 'reverted'}:
    Path('control.txt').write_text('unauthorized change\\n', encoding='utf-8')
    subprocess.run(['git', 'add', '--', 'control.txt', f'{task}.txt'], check=True)
    subprocess.run(['git', 'commit', '-m', 'Commit unauthorized change'], check=True)
if task == 'reverted':
    Path('control.txt').write_text('original\\n', encoding='utf-8')
    subprocess.run(['git', 'commit', '-m', 'Restore original content', '--', 'control.txt'], check=True)
if outcome_match:
    Path(outcome_match.group(1)).write_text('{"status":"completed"}', encoding='utf-8')
print(json.dumps(completed), flush=True)
"""

CHECK_FIXTURE = """
import json
import os
from pathlib import Path
import subprocess
import sys
import time

witness, *expected = sys.argv[1:]
assert all(not key.startswith('HERDR_') for key in os.environ)

if '--wait-for-release' in expected:
    expected.remove('--wait-for-release')
    with Path(witness).with_suffix('.starts').open('a', encoding='utf-8') as starts:
        starts.write('started\\n')
    while not Path(witness).with_suffix('.release').exists():
        time.sleep(0.025)

def git(*args):
    return subprocess.check_output(['git', *args], text=True).strip()

assert not git('status', '--porcelain')
assert Path('control.txt').read_text(encoding='utf-8') == 'original\\n'
assert sorted(git('ls-files').splitlines()) == sorted(['control.txt', *expected])
with Path(witness).open('x', encoding='utf-8') as record:
    json.dump({'sha': git('rev-parse', 'HEAD'), 'checkout': str(Path.cwd())}, record)
"""


@unittest.skipUnless(native.supported(), "Native execution requires Linux process supervision")
class NativeEngineAcceptanceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.fixtures = self.root / "fixtures"
        self.fixtures.mkdir()

        git_environment = patch.dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                                     CODEX_SESSION_ID="", CODEX_THREAD_ID="", CLAUDECODE="")
        git_environment.start()
        self.addCleanup(git_environment.stop)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "AWO QA Fixture")
        self.git("config", "user.email", "awo-qa@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        (self.repo / "control.txt").write_text("original\n", encoding="utf-8")
        self.git("add", "--", "control.txt")
        self.git("commit", "-m", "Baseline")
        self.base = self.git("rev-parse", "HEAD")

        providers = {}
        for provider in ("codex", "claude"):
            binary = self.fixtures / f"fake-{provider}"
            binary.write_text(
                f"#!{sys.executable}\n"
                "from pathlib import Path\n"
                f"fixtures = Path({str(self.fixtures)!r})\n"
                f"codex_session = {CODEX_SESSION!r}\n"
                f"claude_session = {CLAUDE_SESSION!r}\n"
                + PROVIDER_FIXTURE,
                encoding="utf-8",
            )
            binary.chmod(0o700)
            providers[f"{provider}_bin"] = str(binary)

        self.verifier = self.fixtures / "verify.py"
        self.verifier.write_text(CHECK_FIXTURE, encoding="utf-8")
        self.config = {
            "execution": {"backend": "native"},
            "agents": {"default": "codex", **providers},
            "capacity": {"max_worktrees": 3, "initial_parallelism": 2, "min_free_disk_gib": 0},
            "supervision": {
                "poll_seconds": 0.025, "timeout_seconds": 8, "max_transient_retries": 0,
                "retry_backoff_seconds": 0,
            },
            "herdr": {"binary": str(self.fixtures / "herdr-is-unavailable")},
        }

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.repo, *args], text=True, timeout=10).strip()

    def check(self, name, *expected):
        return [sys.executable, str(self.verifier), str(self.fixtures / f"{name}.json"), *expected]

    def witness(self, name):
        return json.loads((self.fixtures / f"{name}.json").read_text(encoding="utf-8"))

    def starts(self, task):
        return [json.loads(line) for line in (self.fixtures / f"{task}.starts").read_text().splitlines()]

    def task(self, task, seat, *, provider="codex", needs=()):
        return {
            "id": task, "product": "acceptance", "seat": seat, "monitor": "EMP-002",
            "mode": "worktree", "status": "queued", "needs": list(needs), "writes": [f"{task}.txt"],
            "provider": provider, "prompt": f"Run the assigned test fixture for this task.\n{task}",
        }

    def plan(self, run, tasks, *, final_files, parallel=False):
        return {
            "run": run, "base_sha": self.base, "worktree_limit": 3,
            "parallel_implementation": parallel, "tasks": tasks,
            "final_checks": [self.check("final", *final_files)],
        }

    @contextmanager
    def background_run(self, plan, **authorization):
        launcher = """
import json
import sys
from awo import engine
repo, plan, config, authorization = json.load(sys.stdin)
print(json.dumps(engine.run(repo, plan, config, **authorization)))
"""
        with subprocess.Popen(
            [sys.executable, "-B", "-c", launcher], cwd=PROJECT, text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ) as supervisor:
            supervisor.stdin.write(json.dumps([str(self.repo), plan, self.config, authorization]))
            supervisor.stdin.close()
            supervisor.stdin = None
            try:
                yield supervisor
            finally:
                if supervisor.poll() is None:
                    supervisor.terminate()
                    supervisor.wait(timeout=5)
                    if any(run["run"] == plan["run"] for run in engine.status(self.repo)["runs"]):
                        engine.stop(self.repo, plan["run"])

    def wait_for_receipt(self, supervisor, run, task, predicate):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if supervisor.poll() is not None:
                self.fail(f"Supervisor exited before recording the provider receipt: {supervisor.communicate()}")
            if (self.fixtures / f"{task}.starts").exists():
                attempt = engine.status(self.repo, run)["tasks"][task]["attempts"][-1]
                receipt = native.poll(Path(attempt["job"]))
                if predicate(receipt):
                    return
            time.sleep(0.025)
        self.fail(f"Provider fixture did not record the expected receipt for {task}")

    def test_nested_layout_uses_primary_checkout_and_ignores_only_generated_worktrees(self):
        lead = self.root / "lead"
        self.git("worktree", "add", "--detach", str(lead), self.base)
        (self.repo / ".awo").mkdir()
        (self.repo / ".awo" / "staffing.json").write_text("{}", encoding="utf-8")
        exclude = self.repo / ".git" / "info" / "exclude"
        exclude.write_text("# existing local rule\n/local-cache/\n", encoding="utf-8")
        plan = self.plan("nested", [self.task("first", "EMP-008")], final_files=("first.txt",))
        expected = self.repo / ".awo" / "worktrees" / plan["run"]

        preview = engine.validate_plan(lead, plan, self.config, runnable=True)

        self.assertEqual(preview["checkout_directory"], str(expected))
        self.assertFalse(expected.parent.exists())
        self.assertNotIn("worktrees", exclude.read_text(encoding="utf-8"))

        result = engine.run(lead, plan, self.config)

        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual(result["checkouts"], str(expected))
        self.assertEqual(result["checkout_layout"], "project")
        self.assertEqual(result["tasks"]["first"]["worktree"], str(expected / "first"))
        self.assertEqual(result["cleanup"]["first"]["status"], "removed")
        self.assertEqual(result["cleanup"]["qa-checkout"]["status"], "removed")
        self.assertEqual(self.git("status", "--porcelain", "-uall"), "?? .awo/staffing.json")
        self.assertEqual(exclude.read_text(encoding="utf-8"),
                         "# existing local rule\n/local-cache/\n/.awo/worktrees/\n/.awo/memory/\n")

    def test_worktree_layout_refuses_symlink_and_tracked_collision(self):
        target = self.root / "external"
        target.mkdir()
        awo = self.repo / ".awo"
        awo.symlink_to(target, target_is_directory=True)
        plan = self.plan("collision", [self.task("first", "EMP-008")], final_files=("first.txt",))

        with self.assertRaisesRegex(ValueError, "Invalid or linked AWO worktree path"):
            engine.validate_plan(self.repo, plan, self.config, runnable=True)
        self.assertEqual(list(target.iterdir()), [])
        awo.unlink()
        folder = awo / "worktrees"
        folder.mkdir(parents=True)
        (folder / "tracked.txt").write_text("existing data", encoding="utf-8")
        self.git("add", "-f", "--", ".awo/worktrees/tracked.txt")

        with self.assertRaisesRegex(ValueError, "project index tracks files"):
            engine.run(self.repo, plan, self.config)
        self.assertEqual(self.git("ls-files", "--", ".awo"), ".awo/worktrees/tracked.txt")
        self.assertEqual(engine.status(self.repo)["runs"], [])
        self.assertFalse((self.fixtures / "first.starts").exists())

    def test_resume_and_cleanup_preserve_a_pre_upgrade_run_directory(self):
        task = "asking"
        request = {"status": "waiting_input", "kind": "text", "question": "Which label?"}
        (self.fixtures / f"{task}.outcome").write_text(json.dumps(request), encoding="utf-8")
        plan = self.plan("old-path", [self.task(task, "EMP-008")], final_files=(f"{task}.txt",))
        root, common = git.layout(self.repo)
        legacy = git.legacy_checkout_parent(root, common) / plan["run"]
        new_state = engine._new_state

        def legacy_state(*args):
            state = new_state(*args)
            state.pop("project_memory")
            return state

        with (patch.object(git, "checkout_placement", return_value=("legacy", legacy)),
              patch.object(engine, "_new_state", side_effect=legacy_state)):
            waiting = engine.run(self.repo, plan, self.config)
        self.assertEqual(waiting["status"], "waiting_input", waiting)
        store = RunStore(common, plan["run"])
        state = store.load()
        state.pop("checkout_layout")
        state.pop("commit_policy")
        store.save(state)
        request_id = waiting["tasks"][task]["input_request"]["id"]
        engine.answer(self.repo, plan["run"], task, text="Use the reviewed label.", request_id=request_id)

        result = engine.resume(self.repo, plan["run"])

        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual(result["checkouts"], str(legacy))
        self.assertEqual(result["tasks"][task]["worktree"], str(legacy / task))
        self.assertEqual(result["cleanup"][task]["status"], "removed")
        self.assertEqual(result["cleanup"]["qa-checkout"]["status"], "removed")
        self.assertFalse((self.repo / ".awo").exists())

    def test_dev_only_policy_blocks_dry_run_and_dispatch(self):
        hook_dir = self.repo / ".githooks"
        hook_dir.mkdir()
        hook = hook_dir / "pre-commit"
        script = '#!/bin/sh\ntest "$(git branch --show-current)" = dev\n'
        hook.write_text(script, encoding="utf-8")
        hook.chmod(0o700)
        self.git("config", "core.hooksPath", ".githooks")
        config = self.repo / "awo.toml"
        config.write_text('[commit_policy]\nworker_branches = ["dev"]\ncandidate_branches = ["dev"]\n',
                          encoding="utf-8")
        self.config["commit_policy"] = project_commit_policy(self.repo)
        plan = self.plan("restricted", [self.task("first", "EMP-008")], final_files=("first.txt",))
        plan_file = self.root / "plan.json"
        plan_file.write_text(json.dumps(plan), encoding="utf-8")
        args = ["run", "--repo", str(self.repo), "--plan", str(plan_file)]
        refs_before = self.git("show-ref")
        with patch.object(cli, "load_config", return_value=self.config):
            preview, code = cli._dispatch(cli.make_parser().parse_args([*args, "--dry-run"]))
            self.assertEqual(code, 1)
            with self.assertRaisesRegex(ValueError, "Commit policy conflict.*awo/restricted/first.*dev"):
                cli._dispatch(cli.make_parser().parse_args(args))
        policy = preview["commit_policy"]
        self.assertEqual(policy["source"], "awo.toml")
        self.assertEqual([item["branch"] for item in policy["conflicts"]],
                         ["awo/restricted/first", "awo/restricted/integration"])
        self.assertEqual(Path(policy["hooks"]["pre-commit"]), hook)
        self.assertEqual(hook.read_text(encoding="utf-8"), script)
        self.assertEqual(self.git("config", "core.hooksPath"), ".githooks")
        self.assertEqual(self.git("show-ref"), refs_before)
        self.assertFalse(Path(preview["checkout_directory"]).exists())
        self.assertFalse((self.fixtures / "first.starts").exists())

    def test_candidate_hook_uses_configured_branch_and_retries_after_rejection(self):
        # A real pre-commit hook rejects the divergent merge until the operator allows it.
        hooks = self.fixtures / "hooks"
        hooks.mkdir()
        log = self.fixtures / "hook-branches"
        approved = self.fixtures / "allow-merge"
        hook = hooks / "pre-commit"
        hook.write_text(
            '#!/bin/sh\nbranch=$(git branch --show-current)\n'
            f'printf "%s\\n" "$branch" >> "{log}"\n'
            'case "$branch" in\n'
            '  team/work/*) exit 0 ;;\n'
            f'  team/candidate/*) test -f "{approved}" && exit 0 ;;\n'
            'esac\necho "candidate review required" >&2\nexit 1\n',
            encoding="utf-8",
        )
        hook.chmod(0o700)
        self.git("config", "core.hooksPath", str(hooks))
        (self.repo / "awo.toml").write_text(
            '[commit_policy]\nworker_prefix = "team/work"\ncandidate_prefix = "team/candidate"\n'
            'worker_branches = ["team/work/*"]\ncandidate_branches = ["team/candidate/*"]\n',
            encoding="utf-8",
        )
        self.config["commit_policy"] = project_commit_policy(self.repo)
        api = self.task("api", "EMP-008")
        ui = self.task("ui", "EMP-009")
        qa = self.task("qa", "EMP-047", needs=("api", "ui"))
        del qa["prompt"]
        qa["writes"] = []
        plan = self.plan("hooks", [api, ui, qa], final_files=("api.txt", "ui.txt"), parallel=True)
        plan["baseline_checks"] = [self.check("baseline")]

        blocked = engine.run(self.repo, plan, self.config)

        self.assertEqual(blocked["status"], "blocked", blocked)
        self.assertIn("candidate review required", blocked["reason"])
        self.assertEqual(self.git("rev-parse", blocked["candidate_branch"]), blocked["candidate_sha"])
        self.assertEqual(blocked["candidate_branch"], "team/candidate/hooks/integration")
        pending = blocked["pending_integration"]
        self.assertTrue(Path(blocked["tasks"][pending["task"]]["worktree"]).is_dir())
        approved.touch()

        result = engine.resume(self.repo, plan["run"])

        self.assertEqual(result["status"], "accepted", result)
        self.assertNotIn("pending_integration", result)
        self.assertEqual(result["cleanup"]["api"]["status"], "removed")
        self.assertEqual(result["cleanup"]["qa-checkout"]["status"], "removed")
        self.assertEqual(self.git("show", "-s", "--format=%P", result["candidate_sha"]),
                         f"{pending['before']} {pending['proposed']}")
        requests = log.read_text(encoding="utf-8").splitlines()
        self.assertCountEqual(requests, ["team/work/hooks/api", "team/work/hooks/ui",
                                        result["candidate_branch"], result["candidate_branch"]])
        self.assertEqual(len(self.starts("api")), 1)
        self.assertEqual(len(self.starts("ui")), 1)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)

    def test_duplicate_check_warning_preserves_phases_and_execution(self):
        task = self.task("first", "EMP-008")
        plan = self.plan("repeated-check", [task], final_files=("first.txt",))
        run_log = self.fixtures / "repeated.log"
        repeated = [sys.executable, "-c", "import sys; open(sys.argv[1], 'a').write('ran\\n')", str(run_log)]
        plan["baseline_checks"] = [repeated]
        task["checks"] = [repeated]
        task["handoff_checks"] = [repeated, repeated]
        plan["final_checks"] = [repeated, *plan["final_checks"], repeated]

        for runnable in (False, True):
            with self.subTest(runnable=runnable):
                preview = engine.validate_plan(self.repo, plan, self.config, runnable=runnable)
                self.assertEqual(preview["test_command_warnings"], [
                    {"scope": "final_checks", "positions": [1, 3]},
                    {"scope": "handoff_checks", "task": "first", "positions": [1, 2]},
                ])
        self.assertFalse(run_log.exists())

        result = engine.run(self.repo, plan, self.config)

        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual(run_log.read_text(encoding="utf-8").splitlines(), ["ran"] * 4)
        plan["baseline_checks"] = [["python", {}]]
        with self.assertRaisesRegex(ValueError, "Check commands must be arrays"):
            engine.validate_plan(self.repo, plan, self.config)

    def test_herdr_display_follows_integration_and_final_qa(self):
        self.config["execution"]["backend"] = "herdr"
        task = self.task("first", "EMP-008")
        task["title"] = "الفواتير"
        plan = self.plan("label-workspace", [task], final_files=("first.txt",))

        def start(job, checkout, *_args, **_kwargs):
            outcome = engine.status(self.repo, plan["run"])["tasks"]["first"]["attempts"][-1]["outcome_file"]
            (checkout / outcome).write_text('{"status": "completed"}', encoding="utf-8")
            (checkout / "first.txt").write_text("completed\n", encoding="utf-8")

        waiting = {"status": "waiting_input", "input_request": {"kind": "interactive", "turn_in_progress": True}}
        with (patch.object(herdr, "start", side_effect=start),
              patch.object(herdr, "poll", side_effect=[waiting, {"status": "succeeded"}]),
              patch.object(herdr, "update_workspace_label", side_effect=[
                  True, herdr.HerdrError("Rename timed out."), True, True, True, True,
              ]) as rename,
              patch.object(herdr, "close_finished") as close,
              patch.object(herdr, "ensure_checkout_closed")):
            pending = engine.run(self.repo, plan, self.config)
            self.assertEqual(pending["status"], "waiting_input", pending)
            self.assertEqual(pending["tasks"]["first"]["attempts"][-1]["workspace_display"]["status"], "unavailable")
            result = engine.resume(self.repo, plan["run"])

        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual([call.kwargs["label"] for call in rename.call_args_list], [
            f"{phase} — first · الفواتير"
            for phase in ("RUNNING", "WAITING INPUT", "WAITING INPUT", "DONE", "MERGED", "ACCEPTED")
        ])
        display = result["tasks"]["first"]["attempts"][-1]["workspace_display"]
        self.assertEqual(display, {"status": "applied", "phase": "ACCEPTED", "label": "ACCEPTED — first · الفواتير"})
        self.assertEqual(result["cleanup"]["first"]["status"], "removed")
        close.assert_called_once()

    def test_missing_cli_requires_a_choice_and_only_uses_the_configured_fallback(self):
        self.config["agents"]["codex_bin"] = str(self.fixtures / "missing")
        self.config["execution"]["work_method"] = "verify"
        plan = self.plan("fallback", [self.task("first", "EMP-008")], final_files=("first.txt",))
        with self.assertRaisesRegex(ValueError, "--fallback-provider"):
            engine.run(self.repo, plan, self.config, lead_provider="codex")
        self.assertFalse((self.fixtures / "first.starts").exists())
        self.config["agents"]["fallback_provider"] = "claude"
        preview = engine.validate_plan(self.repo, plan, self.config, runnable=True, lead_provider="codex")
        self.assertEqual(preview["providers"], {"first": "claude"})
        self.assertEqual(preview["provider_fallbacks"], {"codex": "claude"})
        with patch.object(engine.agents, "command", wraps=engine.agents.command) as command:
            result = engine.run(self.repo, plan, self.config, lead_provider="codex")
        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual(result["tasks"]["first"]["provider"], "claude")
        self.assertEqual(result["work_method"], "verify")
        self.assertIn("test a consequential assumption", command.call_args.args[2])
        self.config["agents"]["codex_bin"] = str(self.fixtures / "fake-codex")
        repair_preview = engine.validate_plan(self.repo, plan, self.config, runnable=True, lead_provider="codex",
                                              pinned_fallbacks=result["provider_fallbacks"])
        self.assertEqual(repair_preview["providers"], preview["providers"])
        self.assertEqual(engine.resume(self.repo, "fallback")["provider_fallbacks"], {"codex": "claude"})

    def test_parallel_providers_integrate_then_verify_one_candidate_in_isolated_checkout(self):
        api = self.task("api", "EMP-008")
        api["checks"] = [self.check("api", "api.txt")]
        ui = self.task("ui", "EMP-009", provider="claude")
        qa = self.task("qa", "EMP-047", needs=("api", "ui"))
        del qa["prompt"]
        qa["writes"] = []
        qa["checks"] = [self.check("qa", "api.txt", "ui.txt")]
        plan = self.plan("mixed", [api, ui, qa], final_files=("api.txt", "ui.txt"), parallel=True)
        plan["baseline_checks"] = [self.check("baseline")]

        (self.repo / "control.txt").write_text("staged local edit\n", encoding="utf-8")
        self.git("add", "--", "control.txt")
        (self.repo / "control.txt").write_text("unstaged local edit\n", encoding="utf-8")
        (self.repo / "personal.txt").write_text("untracked local data\n", encoding="utf-8")
        control_status = self.git("status", "--porcelain")
        with (patch.dict(os.environ, HERDR_ENV="fixture-herdr-session"),
              patch.object(engine.agents, "command", wraps=engine.agents.command) as worker_command):
            result = engine.run(self.repo, plan, self.config, allow_mixed_providers=True)

        self.assertEqual(worker_command.call_count, 2)
        for call in worker_command.call_args_list:
            prompt = call.args[2]
            self.assertIn("inspect existing coverage first", prompt)
            self.assertIn("unless repository policy or documented risk calls for your own run", prompt)
            self.assertIn("uncovered behavior or risk behind each added test", prompt)

        self.assertEqual(result["status"], "accepted", result)
        candidate = result["candidate_sha"]
        self.assertNotEqual(candidate, self.base)
        self.assertEqual(self.git("rev-parse", "awo/mixed/integration"), candidate)
        self.assertEqual(self.git("show", f"{candidate}:api.txt"), "codex completed api")
        self.assertEqual(self.git("show", f"{candidate}:ui.txt"), "claude completed ui")
        self.assertEqual(self.witness("baseline")["sha"], self.base)
        self.assertEqual(self.witness("api")["sha"], result["tasks"]["api"]["result_sha"])
        self.assertEqual(self.witness("qa"), self.witness("final"))
        self.assertEqual(self.witness("qa")["sha"], candidate)
        self.assertNotEqual(self.witness("qa")["checkout"], str(self.repo))
        self.assertNotEqual(self.witness("qa")["checkout"], self.witness("api")["checkout"])
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertEqual(self.git("status", "--porcelain"), control_status)
        self.assertEqual(self.git("show", ":control.txt"), "staged local edit")
        self.assertEqual((self.repo / "control.txt").read_text(), "unstaged local edit\n")
        self.assertEqual((self.repo / "personal.txt").read_text(), "untracked local data\n")
        self.assertEqual(engine.status(self.repo, "mixed")["candidate_sha"], candidate)
        self.assertEqual(engine.resume(self.repo, "mixed")["status"], "accepted")
        self.assertEqual(len(self.starts("api")), 1)
        self.assertEqual(len(self.starts("ui")), 1)

    def test_rejects_out_of_scope_commit_and_integrates_independent_task(self):
        intruder = self.task("intruder", "EMP-008")
        independent = self.task("independent", "EMP-009")
        dependent = self.task("dependent", "EMP-010", needs=("intruder",))
        plan = self.plan("ownership", [intruder, independent, dependent], final_files=("independent.txt",))

        result = engine.run(self.repo, plan, self.config)

        self.assertEqual(result["status"], "failed", result)
        self.assertEqual(result["tasks"]["intruder"]["status"], "failed")
        self.assertIn("control.txt", result["tasks"]["intruder"]["reason"])
        self.assertEqual(result["tasks"]["independent"]["status"], "integrated")
        self.assertEqual(result["tasks"]["dependent"]["status"], "blocked")
        self.assertFalse((self.fixtures / "dependent.starts").exists())
        self.assertFalse((self.fixtures / "final.json").exists())
        candidate = self.git("rev-parse", "awo/ownership/integration")
        self.assertEqual(self.git("ls-tree", "--name-only", candidate), "control.txt\nindependent.txt")
        self.assertEqual(self.git("show", f"{candidate}:control.txt"), "original")
        self.assertEqual(self.git("show", "awo/ownership/intruder:control.txt"), "unauthorized change")

    def test_restoring_out_of_scope_file_does_not_add_unauthorized_history_to_candidate(self):
        reverted = self.task("reverted", "EMP-008")
        plan = self.plan("restore", [reverted], final_files=("reverted.txt",))

        result = engine.run(self.repo, plan, self.config)

        candidate = self.git("rev-parse", "awo/restore/integration")
        self.assertEqual(self.git("log", "--format=%s", candidate, "--", "control.txt"), "Baseline")
        self.assertEqual(result["status"], "failed", result)
        self.assertIn("control.txt", result["tasks"]["reverted"]["reason"])

    def test_disk_reserve_blocks_before_launching_qa_or_implementation(self):
        task = self.task("first", "EMP-008")
        plan = self.plan("disk-pressure", [task], final_files=("first.txt",))
        plan["baseline_checks"] = [self.check("baseline")]
        self.config["capacity"]["min_free_disk_gib"] = shutil.disk_usage(self.repo).total // (1024**3) + 1
        worktrees = self.git("worktree", "list", "--porcelain")

        result = engine.run(self.repo, plan, self.config)

        self.assertEqual(result["status"], "blocked", result)
        self.assertEqual(self.git("worktree", "list", "--porcelain"), worktrees)
        self.assertFalse((self.fixtures / "baseline.json").exists())
        self.assertFalse((self.fixtures / "first.starts").exists())
        self.assertFalse((self.fixtures / "final.json").exists())

    def test_stop_and_resume_continue_saved_provider_session_without_repeating_completed_work(self):
        first = self.task("first", "EMP-008")
        slow = self.task("slow", "EMP-009", provider="claude", needs=("first",))
        plan = self.plan("restart", [first, slow], final_files=("first.txt", "slow.txt"))
        with self.background_run(plan, allow_mixed_providers=True) as supervisor:
            self.wait_for_receipt(supervisor, "restart", "slow", lambda receipt: receipt.get("session_id") == CLAUDE_SESSION)
            stopped = engine.stop(self.repo, "restart")
            self.assertIn(stopped["status"], {"stopping", "stopped"}, stopped)
            output, error = supervisor.communicate(timeout=10)

        self.assertEqual(supervisor.returncode, 0, error)
        self.assertEqual(json.loads(output)["status"], "stopped", output)
        self.assertEqual(engine.status(self.repo, "restart")["tasks"]["slow"]["status"], "cancelled")
        self.assertFalse((self.fixtures / "final.json").exists())

        result = engine.resume(self.repo, "restart")

        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual(self.witness("final")["sha"], result["candidate_sha"])
        self.assertEqual(len(self.starts("first")), 1)
        initial, resumed = self.starts("slow")
        self.assertNotIn("--resume", initial)
        self.assertEqual(resumed[resumed.index("--resume") + 1], CLAUDE_SESSION)

    def test_stop_preserves_terminal_success_and_resume_does_not_dispatch_it_again(self):
        task = self.task("finishing", "EMP-008")
        plan = self.plan("finish-before-stop", [task], final_files=("finishing.txt",))
        with self.background_run(plan) as supervisor:
            self.wait_for_receipt(supervisor, plan["run"], "finishing", lambda receipt: receipt.get("session_id") == CODEX_SESSION)
            supervisor.send_signal(signal.SIGSTOP)
            try:
                _, child_status = os.waitpid(supervisor.pid, os.WUNTRACED)
                self.assertTrue(os.WIFSTOPPED(child_status))
                (self.fixtures / "finish").touch()
                self.wait_for_receipt(supervisor, plan["run"], "finishing", lambda receipt: receipt["status"] == "succeeded")
                stopped = engine.stop(self.repo, plan["run"])
                self.assertEqual(stopped["status"], "stopping", stopped)
            finally:
                supervisor.send_signal(signal.SIGCONT)
            output, error = supervisor.communicate(timeout=10)

        self.assertEqual(supervisor.returncode, 0, error)
        self.assertEqual(json.loads(output)["status"], "stopped", output)
        result = engine.resume(self.repo, plan["run"])
        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual(len(self.starts("finishing")), 1)

    def test_resume_accepts_exact_sha_after_final_check_outlives_supervisor(self):
        task = self.task("first", "EMP-008")
        plan = self.plan("check-recovery", [task], final_files=("first.txt",))
        plan["final_checks"][0].append("--wait-for-release")
        started = self.fixtures / "final.starts"
        release = self.fixtures / "final.release"

        with self.background_run(plan) as supervisor:
            try:
                deadline = time.monotonic() + 8
                while not started.exists():
                    self.assertIsNone(supervisor.poll(), "Supervisor exited before starting its final check")
                    self.assertLess(time.monotonic(), deadline, "Final check did not start")
                    time.sleep(0.025)
                state = engine.status(self.repo, plan["run"])
                candidate = state["candidate_sha"]
                check_key = f"final/{candidate}"
                job = Path(state["checks"][check_key]["results"][0]["job"])
                self.assertEqual(native.poll(job)["status"], "running")
                supervisor.kill()
                self.assertEqual(supervisor.wait(timeout=5), -signal.SIGKILL)
            finally:
                release.touch()

        deadline = time.monotonic() + 8
        while (receipt := native.poll(job))["status"] == "running":
            self.assertLess(time.monotonic(), deadline, "Final check did not write an independent receipt")
            time.sleep(0.025)
        self.assertEqual(receipt["status"], "succeeded", receipt)
        self.assertEqual(engine.status(self.repo, plan["run"])["checks"][check_key]["status"], "running")

        result = engine.resume(self.repo, plan["run"])

        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual(result["candidate_sha"], candidate)
        self.assertEqual(self.git("rev-parse", result["candidate_branch"]), candidate)
        self.assertEqual(self.witness("final")["sha"], candidate)
        self.assertEqual(started.read_text(encoding="utf-8").splitlines(), ["started"])
