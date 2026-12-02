from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from awo import agents, worker_permissions


_SESSION = "76db3f8a-7a5a-469f-9ebb-d7538a6abac4"
_CODEX_MARKER = {
    "CODEX_PERMISSION_PROFILE": ":danger-full-access",
    "CODEX_THREAD_ID": _SESSION,
}
_CLAUDE_MARKER = {
    "CLAUDECODE": "1",
    "CLAUDE_PID": "42",
    "CLAUDE_CODE_SESSION_ID": _SESSION,
}
_CODEX_BYPASS = "--dangerously-bypass-approvals-and-sandbox"
_CLAUDE_BYPASS = "--dangerously-skip-permissions"


class WorkerAccessOptionsTests(unittest.TestCase):
    def test_worker_flags_are_opt_in_and_preserve_model_and_resume_options(self):
        for provider, flag in (("codex", _CODEX_BYPASS), ("claude", _CLAUDE_BYPASS)):
            for session_id in (None, _SESSION):
                with self.subTest(provider=provider, resume=bool(session_id)):
                    baseline = agents.command(provider, "/fixture/provider", "prompt", session_id, model="some-model")
                    command = agents.command(provider, "/fixture/provider", "prompt", session_id, model="some-model", full_access=True)
                    self.assertNotIn(flag, baseline)
                    self.assertIn(flag, command)
                    self.assertIn("--model", command)
                    self.assertEqual(session_id in command, session_id is not None)
                    for conflict in ("--sandbox", '--permission-mode', "--permission-prompts", 'approval_policy="never"'):
                        self.assertNotIn(conflict, command)
                    self.assertFalse(any(value.startswith("sandbox_mode=") for value in command))
                    _, prompt = agents.stdin_command(provider, command)
                    self.assertEqual(prompt, b"prompt")

    def test_explicit_read_only_worker_rejects_full_access(self):
        for provider in ("codex", "claude"):
            with self.subTest(provider=provider):
                with self.assertRaisesRegex(ValueError, "read-only"):
                    agents.command(provider, "/fixture/provider", "prompt", read_only=True, full_access=True)


@unittest.skipUnless(worker_permissions.sys.platform == "linux", "Lead verification needs Linux /proc")
class LeadPermissionTests(unittest.TestCase):
    def lead(self, provider, *argv):
        return worker_permissions._Lead(provider, 42, Path("/fixture/cto"), argv)

    def verify(self, provider, lead, environ):
        with patch.object(worker_permissions, "_provider_lead", return_value=lead), patch.dict("os.environ", environ, clear=True):
            return worker_permissions.verified_full_access(provider)

    def test_codex_requires_effective_full_profile_and_same_provider_ancestor(self):
        lead = self.lead("codex", "exec", "--yolo")
        self.assertTrue(self.verify("codex", lead, _CODEX_MARKER))
        self.assertFalse(self.verify("codex", None, _CODEX_MARKER))
        self.assertFalse(self.verify("codex", self.lead("claude", "--print", _CLAUDE_BYPASS), _CODEX_MARKER))
        for profile in ("danger-full-access", ":read-only", ":workspace", ""):
            self.assertFalse(self.verify("codex", lead, {**_CODEX_MARKER, "CODEX_PERMISSION_PROFILE": profile}))
        self.assertFalse(self.verify("codex", lead, {"CODEX_PERMISSION_PROFILE": ":danger-full-access"}))

    def test_codex_requires_a_canonical_session_uuid(self):
        lead = self.lead("codex", "exec", _CODEX_BYPASS)
        self.assertTrue(self.verify("codex", lead, {
            "CODEX_PERMISSION_PROFILE": ":danger-full-access", "CODEX_SESSION_ID": _SESSION,
        }))
        for session in ("task", "../../foo", _SESSION.upper(), " " + _SESSION, ""):
            with self.subTest(session=session):
                self.assertFalse(self.verify("codex", lead, {**_CODEX_MARKER, "CODEX_THREAD_ID": session}))
                self.assertFalse(self.verify("codex", lead, {**_CODEX_MARKER, "CODEX_SESSION_ID": session}))

    def test_codex_accepts_explicit_noninteractive_options_before_prompt(self):
        for args in (
            ("exec", "--yolo", "--json", "--", "prompt"),
            ("exec", "--json", "--model", "test-model", _CODEX_BYPASS, "--", "-"),
            ("exec", "resume", "--model=test-model", _CODEX_BYPASS, "--", _SESSION, "-"),
        ):
            with self.subTest(args=args):
                self.assertTrue(self.verify("codex", self.lead("codex", *args), _CODEX_MARKER))

    def test_codex_rejects_environment_only_interactive_or_ambiguous_launches(self):
        for args in (
            (),
            ("--yolo",),
            ("app-server", "--yolo"),
            ("exec",),
            ("exec", "--", "--yolo"),
            ("exec", "prompt", _CODEX_BYPASS),
            ("exec", "resume", _SESSION, _CODEX_BYPASS),
            ("exec", "--model", "--yolo"),
            ("exec", "--model=--yolo"),
            ("exec", "--unknown-option", "--yolo"),
            ("exec", "--yolo=true"),
            ("exec", "--yolo", "--sandbox", "workspace-write"),
            ("exec", "--yolo", _CODEX_BYPASS),
        ):
            with self.subTest(args=args):
                self.assertFalse(self.verify("codex", self.lead("codex", *args), _CODEX_MARKER))

    def test_ancestor_detection_binds_process_to_executable_inode(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            bin_dir = root / ".local" / "bin"
            bin_dir.mkdir(parents=True)
            codex = bin_dir / "codex"
            claude = bin_dir / "claude"
            impostor = root / "codex"
            for binary in (codex, claude, impostor):
                binary.touch()
                binary.chmod(0o700)

            def process(pid, parent, binary):
                proc = root / str(pid)
                proc.mkdir()
                (proc / "stat").write_text(f"{pid} (agent) S {parent}")
                (proc / "exe").symlink_to(binary)
                (proc / "cwd").symlink_to(root, target_is_directory=True)
                (proc / "cmdline").write_bytes(b"codex\0--yolo\0")

            process(40, 1, codex)
            process(41, 40, claude)
            process(42, 41, impostor)
            with (
                patch.object(worker_permissions, "_PROC", root),
                patch.object(worker_permissions.os, "getppid", return_value=42),
                patch.object(worker_permissions, "_local_home", return_value=root),
                patch.dict("os.environ", {"PATH": str(root), "HOME": str(root / "other-home")}),
            ):
                self.assertEqual(worker_permissions._provider_lead().provider, "claude")

    def test_claude_requires_fixed_bypass_launch_and_matching_effective_mode(self):
        with patch.object(worker_permissions, "_claude_transcript_mode", return_value="bypassPermissions") as mode:
            for options in (("--print", _CLAUDE_BYPASS), ("-p", "--input-format=text", "--permission-mode", "bypassPermissions")):
                self.assertTrue(self.verify("claude", self.lead("claude", *options), _CLAUDE_MARKER))
            mode.assert_called_with(Path("/fixture/cto"), _SESSION)

        lead = self.lead("claude", "--print", _CLAUDE_BYPASS)
        for current_mode in ("default", "plan", "acceptEdits", "auto", None):
            with patch.object(worker_permissions, "_claude_transcript_mode", return_value=current_mode):
                self.assertFalse(self.verify("claude", lead, _CLAUDE_MARKER))

    def test_claude_rejects_changed_context_or_ambiguous_authority(self):
        with patch.object(worker_permissions, "_claude_transcript_mode") as mode:
            for options in (
                (_CLAUDE_BYPASS,),
                ("--print", "--allow-dangerously-skip-permissions"),
                ("--print", "--input-format", "stream-json", _CLAUDE_BYPASS),
                ("--print", "--permission-mode", "plan", _CLAUDE_BYPASS),
                ("--print", "--permission-mode=bypassPermissions", "--permission-mode=acceptEdits"),
                ("--print", "--", _CLAUDE_BYPASS),
                ("--print", _CLAUDE_BYPASS, "--disallowedTools", "Bash"),
            ):
                self.assertFalse(self.verify("claude", self.lead("claude", *options), _CLAUDE_MARKER))
            lead = self.lead("claude", "--print", _CLAUDE_BYPASS)
            for env in (
                {**_CLAUDE_MARKER, "CLAUDE_PID": "41"},
                {**_CLAUDE_MARKER, "CLAUDE_CODE_SESSION_ID": "../../somewhere"},
                {**_CLAUDE_MARKER, "CLAUDE_CONFIG_DIR": "/fixture/other"},
            ):
                self.assertFalse(self.verify("claude", lead, env))
            mode.assert_not_called()

    def test_claude_transcript_uses_last_matching_session_mode(self):
        cwd = Path("/fixture/cto")
        with TemporaryDirectory() as home, patch.object(worker_permissions, "_local_home", return_value=Path(home)):
            destination = Path(home) / ".claude" / "projects" / "-fixture-cto" / f"{_SESSION}.jsonl"
            destination.parent.mkdir(parents=True)
            record = {"type": "user", "cwd": str(cwd), "sessionId": _SESSION}
            with destination.open("w") as out:
                rows = [
                    {**record, "permissionMode": "bypassPermissions"},
                    {**record, "permissionMode": "plan"},
                    {**record, "cwd": "/other", "permissionMode": "bypassPermissions"},
                    {**record, "sessionId": "old", "permissionMode": "bypassPermissions"},
                    {**record, "permissionDecision": {"behavior": "allow"}},
                ]
                for row in rows:
                    out.write(json.dumps(row) + "\n")
            destination.chmod(0o600)
            self.assertEqual(worker_permissions._claude_transcript_mode(cwd, _SESSION), "plan")
            destination.chmod(0o666)
            self.assertIsNone(worker_permissions._claude_transcript_mode(cwd, _SESSION))
