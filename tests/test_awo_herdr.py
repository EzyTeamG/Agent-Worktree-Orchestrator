import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from awo.execution import herdr


PLUGIN = Path(__file__).resolve().parents[1] / "integrations" / "herdr" / "awo_plugin.py"


class HerdrAdapterTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.repo = self.root / "repo"
        self.cwd = self.root / "job worktree"
        self.job = self.root / "job-state"
        self.repo.mkdir()
        self.cwd.mkdir()
        self.socket = socket.socket(socket.AF_UNIX)
        self.addCleanup(self.socket.close)
        self.endpoint = self.root / "s"
        self.socket.bind(str(self.endpoint))
        self.addCleanup(patch.stopall)
        patch.dict(os.environ, {"HERDR_ENV": "1", "HERDR_SOCKET_PATH": str(self.endpoint)}).start()
        patch.object(herdr.shutil, "which", return_value="/usr/bin/herdr").start()
        self.cli = patch.object(herdr.subprocess, "run", side_effect=self.command).start()
        self.identity = {"workspace_id": "wAB", "pane_id": "wAB:p9", "terminal_id": "term-1"}
        self.agent = {
            **self.identity, "agent": "codex", "agent_status": "idle",
            "completion_seq": None, "state_change_seq": 4, "interactive_ready": True,
        }
        self.prompt_timeout = False
        self.preexisting_workspace = False
        self.open_race = False
        self.server_version = "0.9.5"

    def command(self, argv, **kwargs):
        self.assertEqual(argv[0], "/usr/bin/herdr")
        args = argv[1:]
        if args == ["status", "--json"]:
            response = {
                "client": {"version": "0.9.5"},
                "server": {"version": self.server_version, "compatible": True, "running": True,
                           "socket": str(self.endpoint)},
            }
        elif args == ["worktree", "list", "--cwd", str(self.repo)]:
            entry = {"path": str(self.cwd), "is_linked_worktree": True}
            if self.preexisting_workspace:
                entry["open_workspace_id"] = "wBefore"
            response = {"result": {"type": "worktree_list", "worktrees": [entry]}}
        elif args[:2] == ["worktree", "open"]:
            self.assertEqual(args[2:7], ["--cwd", str(self.repo), "--path", str(self.cwd), "--label"])
            self.assertEqual(args[8:], ["--no-focus"])
            response = {"result": {
                "type": "worktree_opened", "already_open": self.open_race,
                "workspace": {"workspace_id": "wAB"},
                "worktree": {"path": str(self.cwd)},
                "root_pane": {**self.identity, "cwd": str(self.cwd)},
            }}
        elif args[:2] == ["agent", "start"]:
            self.assertEqual(args[3:], ["--kind", "codex", "--pane", "wAB:p9", "--timeout", "20000"])
            self.agent["name"] = args[2]
            response = {"result": {"type": "agent_started", "agent": self.agent}}
        elif args[:2] == ["agent", "prompt"]:
            self.assertEqual(args[2:], [self.agent["name"], "One\nTwo; $()"])
            if self.prompt_timeout:
                raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
            response = {"result": {"type": "agent_prompted", "agent": self.agent}}
        elif args[:2] == ["agent", "get"]:
            self.assertEqual(args[2:], [self.agent["name"]])
            response = {"result": {"type": "agent_info", "agent": self.agent}}
        else:
            self.fail(f"Unexpected Herdr arguments {args!r}")
        return subprocess.CompletedProcess(argv, 0, json.dumps(response), "")

    def start(self):
        herdr.start(self.job, self.cwd, "codex", "One\nTwo; $()", "herdr", self.repo, timeout=20)

    def test_doctor_requires_real_socket_and_supported_server(self):
        self.assertTrue(herdr.doctor("herdr")["available"])
        self.server_version = "0.9.4"
        self.assertFalse(herdr.doctor("herdr")["available"])
        self.cli.reset_mock()
        with patch.dict(os.environ, {"HERDR_ENV": "0"}):
            self.assertFalse(herdr.doctor("herdr")["available"])
        with patch.dict(os.environ, {"HERDR_SOCKET_PATH": str(self.repo)}):
            self.assertFalse(herdr.doctor("herdr")["available"])
        self.cli.assert_not_called()

    def test_poll_requires_new_completion_evidence_and_matching_agent(self):
        self.start()
        self.assertEqual(herdr.poll(self.job)["status"], "running")
        self.agent.update(agent_status="working", state_change_seq=5)
        self.assertEqual(herdr.poll(self.job)["status"], "running")
        self.agent.update(agent_status="idle", completion_seq=4)
        self.assertEqual(herdr.poll(self.job)["status"], "running")
        self.agent.update(completion_seq=6, state_change_seq=6)
        result = herdr.poll(self.job)
        self.assertEqual((result["status"], result["completion_seq"]), ("succeeded", 6))
        self.agent.update(terminal_id="replacement")
        self.assertEqual(herdr.poll(self.job)["status"], "unknown")
        self.cli.reset_mock()
        self.assertFalse(herdr.stop(self.job))
        self.cli.assert_not_called()

    def test_blocked_or_unavailable_session_keeps_job_unknown(self):
        self.start()
        self.agent.update(agent_status="blocked")
        self.assertEqual(herdr.poll(self.job)["status"], "unknown")
        self.cli.reset_mock()
        with patch.dict(os.environ, {"HERDR_SOCKET_PATH": ""}):
            self.assertEqual(herdr.poll(self.job)["status"], "unknown")
        self.cli.assert_not_called()

    def test_preexisting_workspace_or_open_race_cannot_be_targeted(self):
        self.preexisting_workspace = True
        with self.assertRaisesRegex(herdr.HerdrError, "already open"):
            self.start()
        self.assertFalse(self.job.exists())
        self.preexisting_workspace = False
        self.open_race = True
        with self.assertRaisesRegex(herdr.HerdrError, "newly opened"):
            self.start()
        self.assertEqual(herdr.poll(self.job)["status"], "unknown")
        self.assertFalse(any(call.args[0][1:2] == ["agent"] for call in self.cli.call_args_list))

    def test_job_metadata_cannot_select_herdr_executable(self):
        self.start()
        path = self.job / "herdr.json"
        state = json.loads(path.read_text())
        state["binary"] = str(self.cwd / "replacement")
        path.write_text(json.dumps(state))
        self.cli.reset_mock()
        self.assertEqual(herdr.poll(self.job)["status"], "unknown")
        self.cli.assert_not_called()

    def test_prompt_timeout_is_never_replayed(self):
        self.prompt_timeout = True
        with self.assertRaisesRegex(herdr.HerdrError, "timed out"):
            self.start()
        state = json.loads((self.job / "herdr.json").read_text())
        self.assertEqual(state["stage"], "submitting")
        self.assertNotIn("One", json.dumps(state))
        self.assertEqual(herdr.poll(self.job)["status"], "unknown")
        with self.assertRaisesRegex(herdr.HerdrError, "already has a Herdr dispatch"):
            self.start()
        prompts = [call for call in self.cli.call_args_list if call.args[0][1:3] == ["agent", "prompt"]]
        self.assertEqual(len(prompts), 1)


@unittest.skipUnless(shutil.which("git"), "requires Git")
class HerdrPluginTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.repo = self.root / "trusted repo"
        self.repo.mkdir()
        self.checkout = self.root / "linked checkout"
        self.fake_bin = self.root / "path bin"
        self.fake_bin.mkdir()
        self.marker = self.root / "argv.json"
        self.git("init", "-q")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.com",
                 "-c", "commit.gpgSign=false", "commit", "-q", "--allow-empty", "-m", "Initial")
        self.git("worktree", "add", "-q", "--detach", str(self.checkout))
        executable = self.fake_bin / "awo"
        # The fake executable records exact argv without relying on shell interpretation.
        executable.write_text(
            "#!/bin/sh\nexec " + shlex.quote(sys.executable) +
            " -I -c 'import json,os,sys; json.dump([os.getcwd(), sys.argv[1:]], "
            "open(os.environ[\"AWO_TEST_MARKER\"], \"w\"))' \"$@\"\n",
            encoding="utf-8",
        )
        executable.chmod(0o755)
        self.executable = executable
        git_env_path = str(Path(shutil.which("git")).resolve().parent)
        self.env = dict(os.environ, HERDR_ENV="1",
                        PATH=os.pathsep.join([str(self.fake_bin), git_env_path]),
                        AWO_TEST_MARKER=str(self.marker))

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    def plugin(self, action, context):
        return subprocess.run(
            [sys.executable, "-I", str(PLUGIN), action],
            env=dict(self.env, HERDR_PLUGIN_CONTEXT_JSON=json.dumps(context)),
            capture_output=True, text=True, check=False,
        )

    def test_read_only_actions_use_primary_root_and_ignore_selected_text(self):
        context = {"focused_pane_cwd": str(self.checkout), "selected_text": "/tmp/unrelated"}
        for action in ("doctor", "status"):
            with self.subTest(action=action):
                result = self.plugin(action, context)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(self.marker.read_text()),
                                 [str(self.repo), [action, "--repo", str(self.repo)]])

    def test_selected_text_alone_cannot_choose_repository(self):
        result = self.plugin("status", {"selected_text": str(self.repo)})
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.marker.exists())

    def test_checkout_executable_cannot_shadow_installed_awo(self):
        replacement = self.checkout / "awo"
        self.executable.rename(replacement)
        self.executable.symlink_to(replacement)
        result = self.plugin("doctor", {"focused_pane_cwd": str(self.checkout)})
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.marker.exists())


if __name__ == "__main__":
    unittest.main()
