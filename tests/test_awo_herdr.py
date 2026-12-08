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
        patch.dict(os.environ, {"HERDR_ENV": "1", "HERDR_SOCKET_PATH": str(self.endpoint),
                                "HERDR_WORKSPACE_ID": ""}).start()
        self.common = self.repo / ".git"
        patch.object(herdr.git, "layout", side_effect=lambda path: (path, self.common)).start()
        self.git_worktrees = patch.object(herdr.git, "worktrees", return_value={self.repo: {}, self.cwd: {}}).start()
        patch.object(herdr.shutil, "which", return_value="/usr/bin/herdr").start()
        self.cli = patch.object(herdr.subprocess, "run", side_effect=self.command).start()
        self.identity = {"workspace_id": "wAB", "pane_id": "wAB:p9", "terminal_id": "term-1"}
        self.agent = {
            **self.identity, "agent": "codex", "agent_status": "idle",
            "completion_seq": None, "state_change_seq": 4, "interactive_ready": True,
            "tab_id": "wAB:t1", "cwd": str(self.cwd), "focused": False, "revision": 1,
        }
        self.workspace = {
            "workspace_id": "wAB", "active_tab_id": "wAB:t1", "pane_count": 1, "tab_count": 1,
            "focused": False, "worktree": {"is_linked_worktree": True, "checkout_path": str(self.cwd),
                                          "repo_root": str(self.repo), "repo_key": str(self.common)},
        }
        self.root_pane = {**self.identity, "tab_id": "wAB:t1", "cwd": str(self.cwd), "focused": False}
        self.workspaces = []
        self.panes = []
        self.reopen_after_close = False
        self.prompt_timeout = False
        self.rename_timeout = False
        self.start_blocked = False
        self.read_error = False
        self.visible = "Choose a target branch:\nA. stable\nB. experimental"
        self.preexisting_workspace = False
        self.open_race = False
        self.opened = False
        self.live_workspace_id = "wAB"
        self.live_pane = {}
        self.caller_repo = self.repo
        self.caller_parent = None
        self.discovered_parent = None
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
        elif args[:2] == ["worktree", "list"]:
            self.assertIn(args[2:], (["--cwd", str(self.repo)], ["--workspace", "wLead"],
                                    ["--workspace", "wParent"]))
            repo = self.caller_repo if args[2] == "--workspace" else self.repo
            entry = {"path": str(self.cwd), "is_linked_worktree": True, "is_bare": False,
                     "is_prunable": False, "branch": "worker"}
            if self.preexisting_workspace:
                entry["open_workspace_id"] = "wBefore"
            elif self.opened:
                entry["open_workspace_id"] = self.live_workspace_id
            parent = args[3] if args[2] == "--workspace" else "wParent" if self.opened else None
            if parent == "wLead" and self.caller_parent is not None:
                parent = self.caller_parent
            if args[2:] == ["--workspace", "wParent"] and self.discovered_parent is not None:
                parent = self.discovered_parent
            source = {"repo_key": str(self.common if repo == self.repo else repo / ".git"), "repo_root": str(repo),
                      "source_checkout_path": str(repo), "source_workspace_id": parent}
            response = {"result": {"type": "worktree_list", "worktrees": [entry], "source": source}}
        elif args[:2] == ["worktree", "open"]:
            self.assertIn(args[2:4], (["--cwd", str(self.repo)], ["--workspace", "wLead"],
                                      ["--workspace", "wParent"]))
            self.assertEqual(args[4:7], ["--path", str(self.cwd), "--label"])
            self.assertEqual(args[8:], ["--no-focus"])
            self.opened = True
            self.workspace["label"] = args[7]
            self.workspaces = [self.workspace]
            self.panes = [self.root_pane]
            response = {"result": {
                "type": "worktree_opened", "already_open": self.open_race,
                "workspace": self.workspace,
                "worktree": {"path": str(self.cwd)},
                "root_pane": self.root_pane,
            }}
        elif args == ["workspace", "get", "wAB"]:
            response = {"result": {"type": "workspace_info", "workspace": self.workspace}}
        elif args == ["pane", "get", "wAB:p9"]:
            response = {"result": {"type": "pane_info", "pane": {**self.root_pane, **self.live_pane}}}
        elif args[:2] == ["agent", "start"]:
            provider = self.agent["agent"]
            expected = ["--kind", provider, "--pane", "wAB:p9", "--timeout", "20000", "--"]
            if provider == "codex":
                expected += ["--sandbox", "workspace-write", "--ask-for-approval", "on-request"]
            else:
                expected += ["--permission-mode", "manual"]
            if model := self.agent.get("model"):
                expected += ["--model", model]
            self.assertEqual(args[3:], expected)
            self.agent["name"] = args[2]
            if self.start_blocked:
                self.agent.update(agent_status="blocked", state_change_seq=5, interactive_ready=False)
                return subprocess.CompletedProcess(argv, 1, "", '{"error":{"code":"agent_not_ready"}}')
            response = {"result": {"type": "agent_started", "agent": self.agent}}
        elif args[:2] == ["agent", "prompt"]:
            self.assertEqual(args[2], self.agent["name"])
            self.assertIn(args[3], ("One\nTwo; $()", "The selected backend is A."))
            if self.prompt_timeout:
                raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
            response = {"result": {"type": "agent_prompted", "agent": self.agent}}
        elif args[:2] == ["agent", "get"]:
            self.assertEqual(args[2:], [self.agent["name"]])
            response = {"result": {"type": "agent_info", "agent": self.agent}}
        elif args[:2] == ["agent", "read"]:
            self.assertEqual(args[2:], [self.agent["name"], "--source", "visible", "--format", "text"])
            return subprocess.CompletedProcess(argv, int(self.read_error), self.visible, "")
        elif args == ["workspace", "list"]:
            response = {"result": {"type": "workspace_list", "workspaces": self.workspaces}}
        elif args == ["pane", "list"]:
            response = {"result": {"type": "pane_list", "panes": self.panes}}
        elif args[:3] == ["workspace", "rename", "wAB"]:
            self.assertEqual(len(args), 4)
            self.workspace["label"] = args[3]
            if self.rename_timeout:
                raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
            response = {"result": {"type": "workspace_info", "workspace": self.workspace}}
        elif args == ["workspace", "close", "wAB"]:
            self.workspaces = []
            self.panes = [{"workspace_id": "wOther", "cwd": str(self.cwd)}] if self.reopen_after_close else []
            response = {"result": {"type": "ok"}}
        else:
            self.fail(f"Unexpected Herdr arguments {args!r}")
        return subprocess.CompletedProcess(argv, 0, json.dumps(response), "")

    def start(self, *, provider="codex", model=None, repo=None, source_workspace=None, source_context=None):
        self.agent["agent"] = provider
        self.agent["model"] = model
        herdr.start(self.job, self.cwd, provider, "One\nTwo; $()", "herdr", repo or self.repo, timeout=20,
                    model=model, source_workspace=source_workspace, source_context=source_context)

    def finish(self):
        self.start()
        self.agent.update(agent_status="done", completion_seq=6, state_change_seq=6, revision=10)
        return herdr.poll(self.job)

    def close(self, receipt, **kwargs):
        return herdr.close_finished(self.job, receipt, binary="herdr", checkout=self.cwd, **kwargs)

    def close_calls(self):
        return [call.args[0][1:] for call in self.cli.call_args_list if call.args[0][1:3] == ["workspace", "close"]]

    def rename(self, label, *, job=None):
        return herdr.update_workspace_label(job or self.job, binary="herdr", checkout=self.cwd, label=label)

    def rename_calls(self):
        return [call.args[0][1:] for call in self.cli.call_args_list if call.args[0][1:3] == ["workspace", "rename"]]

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

    def test_interactive_question_reports_visible_choices_and_resumes_the_same_worker(self):
        self.start()
        self.agent.update(agent_status="blocked", state_change_seq=5)
        with patch.object(herdr.time, "time", return_value=10**10):
            receipt = herdr.poll(self.job)
            self.assertEqual(receipt["status"], "waiting_input")
            self.assertEqual(receipt["input_request"], {
                "kind": "interactive", "question": self.visible, "turn_in_progress": True,
            })
            self.assertEqual(receipt["pane_id"], self.agent["pane_id"])
            self.assertEqual(herdr.poll(self.job), receipt)
        self.assertEqual(sum(call.args[0][1:3] == ["agent", "read"] for call in self.cli.call_args_list), 1)
        self.agent.update(agent_status="done", completion_seq=6, state_change_seq=6)
        self.assertEqual(herdr.poll(self.job)["status"], "succeeded")
        self.assertEqual(sum(call.args[0][1:3] == ["agent", "prompt"] for call in self.cli.call_args_list), 1)

    def test_interactive_question_survives_a_failed_visible_read(self):
        self.start()
        self.agent.update(agent_status="blocked", state_change_seq=5)
        self.read_error = True
        receipt = herdr.poll(self.job)
        self.assertEqual(receipt["status"], "waiting_input")
        self.assertIn("original Herdr pane", receipt["input_request"]["question"])
        self.read_error = False
        self.agent.update(state_change_seq=6)
        self.visible = "x" * 2400 + "\0\x1b\nChoose 1 or 2"
        question = herdr.poll(self.job)["input_request"]["question"]
        self.assertEqual(len(question), 1800)
        self.assertTrue(question.endswith("Choose 1 or 2"))
        self.assertNotIn("\x1b", question)
        self.assertNotIn("\0", question)

    def test_interactive_wait_pauses_the_running_deadline(self):
        with patch.object(herdr.time, "time", return_value=100):
            self.start()
        self.agent.update(agent_status="blocked", state_change_seq=5)
        with patch.object(herdr.time, "time", return_value=110):
            self.assertEqual(herdr.poll(self.job)["status"], "waiting_input")
        self.agent.update(agent_status="working", state_change_seq=6)
        with patch.object(herdr.time, "time", return_value=200):
            self.assertEqual(herdr.poll(self.job)["status"], "running")
        with patch.object(herdr.time, "time", return_value=211):
            self.assertEqual(herdr.poll(self.job)["status"], "unknown")

    def test_unavailable_session_keeps_job_unknown(self):
        self.start()
        self.cli.reset_mock()
        with patch.dict(os.environ, {"HERDR_SOCKET_PATH": ""}):
            self.assertEqual(herdr.poll(self.job)["status"], "unknown")
        self.cli.assert_not_called()

    def test_startup_question_submits_only_once_after_manual_resolution_and_authorized_poll(self):
        self.start_blocked = True
        self.start()
        waiting = herdr.poll(self.job, allow_submit=True)
        self.assertEqual(waiting["status"], "waiting_input")
        self.assertFalse(waiting["input_request"]["turn_in_progress"])
        self.agent.update(agent_status="idle", interactive_ready=True, state_change_seq=6)
        self.assertEqual(herdr.poll(self.job)["status"], "waiting_input")
        self.assertFalse(any(call.args[0][1:3] == ["agent", "prompt"] for call in self.cli.call_args_list))
        self.assertEqual(herdr.poll(self.job, allow_submit=True)["status"], "running")
        self.assertEqual(herdr.poll(self.job, allow_submit=True)["status"], "running")
        self.assertFalse((self.job / "herdr-pending-prompt.json").exists())
        self.assertEqual(sum(call.args[0][1:3] == ["agent", "prompt"] for call in self.cli.call_args_list), 1)

    def test_startup_prompt_timeout_cannot_replay(self):
        self.start_blocked = True
        self.start()
        self.agent.update(agent_status="idle", interactive_ready=True, state_change_seq=6)
        self.prompt_timeout = True
        self.assertEqual(herdr.poll(self.job, allow_submit=True)["status"], "unknown")
        self.prompt_timeout = False
        self.assertEqual(herdr.poll(self.job, allow_submit=True)["status"], "unknown")
        self.assertEqual(sum(call.args[0][1:3] == ["agent", "prompt"] for call in self.cli.call_args_list), 1)

    def test_continuation_uses_original_verified_agent_and_never_replays(self):
        previous = self.finish()
        reply = self.root / "reply"
        herdr.continue_turn(reply, self.job, "The selected backend is A.", binary="herdr", checkout=self.cwd,
                            timeout=20, request_timeout=5, receipt=previous)
        self.assertEqual(herdr.poll(reply)["status"], "running")
        self.agent.update(completion_seq=8, state_change_seq=8, revision=12)
        self.assertEqual(herdr.poll(reply)["status"], "succeeded")
        with self.assertRaisesRegex(herdr.HerdrError, "already has a Herdr dispatch record"):
            herdr.continue_turn(reply, self.job, "The selected backend is A.", binary="herdr", checkout=self.cwd,
                                timeout=20, request_timeout=5, receipt=previous)
        calls = [call.args[0][1:3] for call in self.cli.call_args_list]
        self.assertEqual(calls.count(["agent", "prompt"]), 2)
        self.assertEqual(calls.count(["agent", "start"]), 1)

    def test_continuation_refuses_a_revised_agent_or_different_turn(self):
        previous = self.finish()
        for update in ({"revision": 11}, {"completion_seq": 7, "state_change_seq": 7},
                       {"agent_status": "blocked"}, {"terminal_id": "term-other"},
                       {"cwd": str(self.repo)}):
            with self.subTest(update=update), patch.dict(self.agent, update):
                with self.assertRaises(herdr.HerdrError):
                    herdr.continue_turn(self.root / "reply", self.job, "The selected backend is A.", binary="herdr",
                                        checkout=self.cwd, timeout=20, request_timeout=5, receipt=previous)
        self.assertFalse((self.root / "reply").exists())
        self.assertEqual(sum(call.args[0][1:3] == ["agent", "prompt"] for call in self.cli.call_args_list), 1)

    def test_legacy_worker_without_permission_policy_is_not_resumed(self):
        previous = self.finish()
        metadata = self.job / "herdr.json"
        state = json.loads(metadata.read_text())
        state.pop("permission_policy")
        metadata.write_text(json.dumps(state))
        self.cli.reset_mock()
        with self.assertRaisesRegex(herdr.HerdrPermissionPolicyUnavailable, "follow-up prompt"):
            herdr.continue_turn(self.root / "reply", self.job, "Please clarify.", binary="herdr",
                                checkout=self.cwd, timeout=20, request_timeout=5, receipt=previous)
        self.assertFalse((self.root / "reply").exists())
        self.assertFalse(any(call.args[0][1:3] == ["agent", "prompt"] for call in self.cli.call_args_list))

    def test_poll_observes_completed_legacy_worker_without_followup_prompt(self):
        receipt = self.finish()
        metadata = self.job / "herdr.json"
        state = json.loads(metadata.read_text())
        state.pop("permission_policy")
        metadata.write_text(json.dumps(state))
        self.cli.reset_mock()
        result = herdr.poll(self.job)
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["completion_seq"], receipt["completion_seq"])
        self.assertFalse(any(call.args[0][1:3] == ["agent", "prompt"] for call in self.cli.call_args_list))

    def test_poll_does_not_submit_a_pending_prompt_for_legacy_startup(self):
        self.start_blocked = True
        self.start()
        metadata = self.job / "herdr.json"
        state = json.loads(metadata.read_text())
        state.pop("permission_policy")
        metadata.write_text(json.dumps(state))
        self.cli.reset_mock()
        result = herdr.poll(self.job)
        self.assertEqual(result["status"], "unknown")
        self.assertIn("cannot safely submit", result["reason"])
        self.cli.assert_not_called()

    def test_visible_outcome_reads_only_the_same_verified_completed_turn(self):
        previous = self.finish()
        self.assertEqual(herdr.visible_outcome(self.job, binary="herdr", receipt=previous), self.visible)
        self.read_error = True
        self.assertIsNone(herdr.visible_outcome(self.job, binary="herdr", receipt=previous))
        self.read_error = False
        self.cli.reset_mock()
        self.agent.update(completion_seq=7, state_change_seq=7, revision=11)
        self.assertIsNone(herdr.visible_outcome(self.job, binary="herdr", receipt=previous))
        self.assertFalse(any(call.args[0][1:3] == ["agent", "read"] for call in self.cli.call_args_list))

    def test_temporary_unknown_status_waits_for_the_same_agent_until_deadline(self):
        self.start()
        self.agent.update(agent_status="unknown", state_change_seq=5)
        self.assertEqual(herdr.poll(self.job)["status"], "running")
        with patch.object(herdr.time, "time", return_value=10**10):
            expired = herdr.poll(self.job)
        self.assertEqual(expired["status"], "unknown")
        self.assertIn("deadline", expired["reason"])
        self.agent.update(agent_status="done", completion_seq=6, state_change_seq=6)
        self.assertEqual(herdr.poll(self.job)["status"], "succeeded")
        self.assertEqual(sum(call.args[0][1:3] == ["agent", "prompt"] for call in self.cli.call_args_list), 1)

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

    def test_matching_caller_workspace_is_pinned_instead_of_using_cwd(self):
        with patch.dict(os.environ, {"HERDR_WORKSPACE_ID": "wLead"}):
            self.start()
        calls = [call.args[0][1:] for call in self.cli.call_args_list]
        opened = next(args for args in calls if args[:2] == ["worktree", "open"])
        self.assertEqual(opened[2:4], ["--workspace", "wLead"])
        self.assertIn(["pane", "get", "wAB:p9"], calls)
        self.assertEqual(json.loads((self.job / "herdr.json").read_text())["source_workspace_id"], "wLead")

    def test_unrelated_caller_workspace_uses_the_requested_repository(self):
        self.caller_repo = self.root / "other"
        with patch.dict(os.environ, {"HERDR_WORKSPACE_ID": "wLead"}):
            self.start()
        opened = next(call.args[0][1:] for call in self.cli.call_args_list if call.args[0][1:3] == ["worktree", "open"])
        self.assertEqual(opened[2:4], ["--cwd", str(self.repo)])

    def test_linked_checkout_preview_and_open_use_primary_git_checkout(self):
        plan = herdr.preview_placement(self.cwd, "herdr")
        self.assertEqual(plan["source_checkout_path"], str(self.repo))
        self.assertIsNone(plan["source_workspace_id"])
        self.assertEqual(plan["selector"], "cwd")
        self.assertIn("may create a primary workspace", plan["warnings"][0])
        calls = [call.args[0][1:3] for call in self.cli.call_args_list]
        self.assertEqual(calls, [["status", "--json"], ["worktree", "list"], ["workspace", "list"]])

        self.start(repo=self.cwd)
        receipt = herdr.poll(self.job)
        self.assertEqual(receipt["source_workspace_id"], "wParent")
        self.assertEqual(receipt["source_checkout_path"], str(self.repo))
        self.assertEqual(receipt["workspace_id"], "wAB")

    def test_explicit_source_rejects_unrelated_or_redirected_workspace_before_open(self):
        for caller_repo, redirected in ((self.root / "other", None), (self.repo, "wParent")):
            with self.subTest(caller_repo=caller_repo, redirected=redirected):
                self.caller_repo = caller_repo
                self.caller_parent = redirected
                with self.assertRaisesRegex(herdr.HerdrError, "not the verified primary"):
                    self.start(source_workspace="wLead")
                self.assertFalse(self.job.exists())
        self.assertFalse(any(call.args[0][1:3] == ["worktree", "open"] for call in self.cli.call_args_list))

    def test_explicit_primary_placement_reports_duplicate_repository_rows(self):
        self.workspaces = [{"workspace_id": "wDup", "worktree": {"is_linked_worktree": False,
                                                                 "repo_key": str(self.common)}}]
        with patch.dict(os.environ, {"HERDR_WORKSPACE_ID": "wUnrelated"}):
            plan = herdr.preview_placement(self.repo, "herdr", source_workspace="wLead")
            self.start(source_workspace=plan["source_workspace_id"])
        self.assertEqual(plan["source_workspace_id"], "wLead")
        self.assertEqual(plan["selector"], "workspace")
        self.assertIn("Multiple Herdr primary rows", plan["warnings"][0])
        opened = next(call.args[0][1:] for call in self.cli.call_args_list if call.args[0][1:3] == ["worktree", "open"])
        self.assertEqual(opened[2:4], ["--workspace", "wLead"])
        self.assertNotIn("wUnrelated", str(self.cli.call_args_list))

    def test_discovered_parent_must_resolve_to_itself_before_open(self):
        self.caller_parent = "wParent"
        self.discovered_parent = "wRedirected"
        with patch.dict(os.environ, {"HERDR_WORKSPACE_ID": "wLead"}):
            with self.assertRaisesRegex(herdr.HerdrError, "redirected the discovered source workspace"):
                self.start()
        self.assertFalse(self.job.exists())
        self.assertFalse(self.opened)

    def test_missing_primary_git_checkout_cannot_open_a_workspace(self):
        self.git_worktrees.return_value = {self.repo: {"prunable": ""}, self.cwd: {}}
        with self.assertRaisesRegex(herdr.HerdrError, "no verifiable primary Git source") as rejected:
            self.start(repo=self.cwd)
        self.assertEqual(rejected.exception.code, "unsupported_source")
        self.assertFalse(self.job.exists())
        self.assertFalse(any(call.args[0][1:2] == ["worktree"] for call in self.cli.call_args_list))

    def test_linked_checkout_can_use_verified_bare_repository_source(self):
        self.common = self.repo
        self.git_worktrees.return_value = {self.repo: {"bare": ""}, self.cwd: {}}
        self.workspace["worktree"]["repo_key"] = str(self.common)
        self.start(repo=self.cwd)
        self.assertEqual(herdr.poll(self.job)["source_checkout_path"], str(self.repo))

    def test_launch_rejects_a_different_session_before_contacting_herdr(self):
        context = herdr.require_session(None)
        changed = {**context, "inode": context["inode"] + 1}
        with self.assertRaisesRegex(herdr.HerdrError, "selected Herdr session changed"):
            self.start(source_workspace="wLead", source_context=changed)
        self.cli.assert_not_called()
        self.assertFalse(self.job.exists())

    def test_inventory_cannot_redirect_dispatch_after_open(self):
        self.live_workspace_id = "wOther"
        with self.assertRaisesRegex(herdr.HerdrError, "live inventory"):
            self.start()
        self.assertFalse(any(call.args[0][1:2] == ["agent"] for call in self.cli.call_args_list))

    def test_pane_with_a_different_foreground_cwd_is_rejected_before_start(self):
        self.live_pane["foreground_cwd"] = str(self.repo)
        with self.assertRaisesRegex(herdr.HerdrError, "live pane"):
            self.start()
        self.assertFalse(any(call.args[0][1:2] == ["agent"] for call in self.cli.call_args_list))

    def test_workspace_from_a_different_repository_is_rejected_before_start(self):
        self.workspace["worktree"]["repo_key"] = str(self.root / "other" / ".git")
        with self.assertRaisesRegex(herdr.HerdrError, "live workspace"):
            self.start()
        self.assertFalse(any(call.args[0][1:2] == ["agent"] for call in self.cli.call_args_list))

    def test_agent_in_a_different_cwd_does_not_receive_prompt(self):
        self.agent["cwd"] = str(self.repo)
        with self.assertRaisesRegex(herdr.HerdrError, "ready for input"):
            self.start()
        self.assertFalse(any(call.args[0][1:3] == ["agent", "prompt"] for call in self.cli.call_args_list))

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

    def test_close_exact_finished_workspace_in_dry_run_and_retry(self):
        receipt = self.finish()
        self.assertEqual(receipt["revision"], 10)
        self.close(receipt, dry_run=True)
        self.assertEqual(self.close_calls(), [])
        self.close(receipt)
        self.close(receipt)
        self.assertEqual(self.close_calls(), [["workspace", "close", "wAB"]])
        self.assertTrue(self.cwd.is_dir())

    def test_labels_keep_agent_identity_and_allow_cleanup(self):
        receipt = self.finish()
        label = "✓ MERGED — API-042 معالجة الفاتورة"
        self.assertTrue(self.rename(label))
        self.assertTrue(self.rename(label))
        self.assertEqual(self.rename_calls(), [["workspace", "rename", "wAB", label]])
        self.assertEqual(self.agent["name"], receipt["name"])
        self.close(receipt)
        self.assertEqual(self.close_calls(), [["workspace", "close", "wAB"]])

    def test_label_timeout_reconciles_live_result_without_replaying(self):
        receipt = self.finish()
        self.rename_timeout = True
        with self.assertRaisesRegex(herdr.HerdrError, "timed out"):
            self.rename("DONE — task")
        self.assertTrue(self.rename("DONE — task"))
        self.assertEqual(self.rename_calls(), [["workspace", "rename", "wAB", "DONE — task"]])
        self.close(receipt)
        self.assertEqual(len(self.close_calls()), 1)

    def test_user_label_is_preserved_and_workspace_retained(self):
        receipt = self.finish()
        self.rename("DONE — task")
        self.workspace["label"] = "My workspace"
        self.assertFalse(self.rename("MERGED — task"))
        self.assertEqual(self.rename_calls(), [["workspace", "rename", "wAB", "DONE — task"]])
        self.assertEqual(self.workspace["label"], "My workspace")
        with self.assertRaisesRegex(herdr.HerdrError, "label was changed outside AWO"):
            self.close(receipt)
        self.assertEqual(self.close_calls(), [])

    def test_user_label_changed_during_verification_is_preserved(self):
        self.start()

        def rename_during_pane_check(argv, **kwargs):
            if argv[1:3] == ["pane", "get"]:
                self.workspace["label"] = "My workspace"
            return self.command(argv, **kwargs)

        self.cli.side_effect = rename_during_pane_check
        self.assertFalse(self.rename("RUNNING — task"))
        self.assertEqual(self.workspace["label"], "My workspace")
        self.assertEqual(self.rename_calls(), [])

    def test_label_refuses_an_unverified_workspace_or_pane(self):
        self.start()
        self.live_workspace_id = "wOther"
        with self.assertRaisesRegex(herdr.HerdrError, "live inventory"):
            self.rename("RUNNING — task")
        self.live_workspace_id = "wAB"
        self.live_pane["terminal_id"] = "other-terminal"
        with self.assertRaisesRegex(herdr.HerdrError, "live pane"):
            self.rename("RUNNING — task")
        self.assertEqual(self.rename_calls(), [])

    def test_continuation_preserves_managed_labels(self):
        receipt = self.finish()
        self.rename("WAITING INPUT — task")
        reply = self.root / "reply"
        herdr.continue_turn(reply, self.job, "The selected backend is A.", binary="herdr", checkout=self.cwd,
                            timeout=20, request_timeout=5, receipt=receipt)
        self.assertTrue(self.rename("RUNNING — task", job=reply))
        self.assertEqual(self.workspace["label"], "RUNNING — task")

    def test_cleanup_refuses_other_panes_focus_and_ambiguous_layout(self):
        receipt = self.finish()
        self.workspace["tab_count"] = 2
        with self.assertRaisesRegex(herdr.HerdrError, "no longer matches"):
            self.close(receipt)
        self.workspace.update(tab_count=1, focused=True)
        with self.assertRaisesRegex(herdr.HerdrError, "no longer matches"):
            self.close(receipt)
        self.workspace["focused"] = False
        self.panes.append({**self.root_pane, "pane_id": "wAB:p10"})
        with self.assertRaisesRegex(herdr.HerdrError, "layout changed"):
            self.close(receipt)
        self.assertEqual(self.close_calls(), [])

    def test_cleanup_refuses_a_revised_worker_and_an_unbound_receipt(self):
        receipt = self.finish()
        for update in ({"agent_status": "working"}, {"revision": 11}, {"completion_seq": 7, "state_change_seq": 7},
                       {"terminal_id": "term-other"}, {"focused": True}):
            with self.subTest(update=update), patch.dict(self.agent, update):
                with self.assertRaisesRegex(herdr.HerdrError, "changed or become active"):
                    self.close(receipt)
        with self.assertRaisesRegex(herdr.HerdrError, "could not be verified"):
            self.close({**receipt, "pane_id": "wOther:p3"})
        self.assertEqual(self.close_calls(), [])

    def test_cleanup_rechecks_workspace_after_verifying_the_worker(self):
        receipt = self.finish()

        def focus_during_agent_check(argv, **kwargs):
            if argv[1:3] == ["agent", "get"]:
                self.workspace["focused"] = True
            return self.command(argv, **kwargs)

        self.cli.side_effect = focus_during_agent_check
        with self.assertRaisesRegex(herdr.HerdrError, "no longer matches"):
            self.close(receipt)
        self.assertEqual(self.close_calls(), [])

    def test_checkout_users_in_other_panes_prevent_git_removal(self):
        receipt = self.finish()
        self.panes.append({"workspace_id": "wOther", "cwd": "/", "foreground_cwd": str(self.cwd / "subdir")})
        with self.assertRaisesRegex(herdr.HerdrError, "Another Herdr pane"):
            self.close(receipt)
        self.assertEqual(self.close_calls(), [])

        self.panes.pop()
        self.reopen_after_close = True
        with self.assertRaisesRegex(herdr.HerdrError, "Another Herdr pane"):
            self.close(receipt)
        with self.assertRaisesRegex(herdr.HerdrError, "Another Herdr pane"):
            herdr.ensure_checkout_closed(self.cwd, binary="herdr")
        self.assertEqual(self.close_calls(), [["workspace", "close", "wAB"]])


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
