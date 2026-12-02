import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from awo.agents import command, stdin_command
from awo.execution import native


SESSION_ID = "0199a213-81c0-7800-8aa1-bbab2a035a53"
PROMPT = "--private test prompt"
REPO = Path(__file__).resolve().parents[1]


class ProviderCommandTests(unittest.TestCase):
    def test_headless_commands_and_stdin_prompt(self):
        for provider in ("codex", "claude"):
            for resume in (None, SESSION_ID):
                with self.subTest(provider=provider, resume=resume):
                    argv = command(provider, "/fake/agent", PROMPT, resume)
                    self.assertEqual(argv[0], "/fake/agent")
                    self.assertEqual(argv[-1], PROMPT)
                    self.assertEqual(resume is not None, SESSION_ID in argv)
                    self.assertFalse(any("dangerous" in argument for argument in argv))
                    adapted, data = stdin_command(provider, argv)
                    self.assertNotIn(PROMPT, adapted)
                    self.assertEqual(data, PROMPT.encode())
        self.assertIn("read-only", command("codex", "/fake/codex", PROMPT, read_only=True))
        self.assertIn("plan", command("claude", "/fake/claude", PROMPT, read_only=True))
        with self.assertRaises(ValueError):
            command("codex", "/fake/codex", PROMPT, "--last")


@unittest.skipUnless(sys.platform == "linux" and hasattr(os, "pidfd_open"), "Linux pidfds required")
class NativeExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.job = self.root / "job"
        self.addCleanup(native.stop, self.job)

    def wait_for(self, predicate):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if value := predicate():
                return value
            time.sleep(0.025)
        self.fail("native worker did not reach expected condition")

    def result(self):
        return self.wait_for(
            lambda: result if (result := native.poll(self.job))["status"] != "running" else None
        )

    def test_semantic_success_survives_launcher_exit_and_retains_only_metadata(self):
        fake = self.root / "fake-claude"
        fake.write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys, time\n"
            f"assert sys.stdin.read() == {PROMPT!r}\n"
            "assert not any(key.startswith('HERDR_') for key in os.environ)\n"
            "assert os.environ.get('AWO_TEST_PROVIDER_AUTH') == 'secret credential'\n"
            f"print(json.dumps(dict(type='system', subtype='init', session_id={SESSION_ID!r})), flush=True)\n"
            "print('secret credential', file=sys.stderr, flush=True)\n"
            "while not os.path.exists('release'):\n"
            "    time.sleep(0.01)\n"
            f"print(json.dumps(dict(type='result', subtype='success', is_error=False, result={PROMPT!r})))\n"
        )
        fake.chmod(0o700)
        launcher = (
            "import sys; from pathlib import Path; from awo.agents import command; "
            "from awo.execution.native import start; "
            "start(Path(sys.argv[1]), Path(sys.argv[2]), command('claude', sys.argv[3], sys.argv[4]), 15, 'claude')"
        )
        with patch.dict(os.environ, HERDR_ENV="1", HERDR_SESSION="carried", AWO_TEST_PROVIDER_AUTH="secret credential"):
            subprocess.run(
                [sys.executable, "-c", launcher, str(self.job), str(self.root), str(fake), PROMPT],
                cwd=REPO, check=True, timeout=5,
            )
        self.wait_for(lambda: native.poll(self.job).get("session_id") == SESSION_ID)
        self.assertEqual(native.poll(self.job)["status"], "running")
        (self.root / "release").touch()
        self.assertEqual(self.result(), {
            "status": "succeeded", "exit_code": 0, "completion_event": "result.success",
            "session_id": SESSION_ID,
        })
        persisted = "".join(path.read_text() for path in self.job.iterdir())
        self.assertNotIn(PROMPT, persisted)
        self.assertNotIn("secret credential", persisted)

    def test_exit_zero_without_semantic_receipt_fails(self):
        native.start(self.job, self.root, [sys.executable, "-c", "print('unstructured')"], 5, "codex")
        self.assertEqual(self.result(), {"status": "failed", "exit_code": 0, "failure_kind": "missing_receipt"})

    def test_codex_structured_rate_limit_preserves_session_and_classifies_error(self):
        start = json.dumps({"type": "thread.started", "thread_id": SESSION_ID})
        failed = json.dumps({"type": "turn.failed", "error": {"message": "rate limit for secret credential", "retry_after_seconds": 12}})
        fixture = f"print({start!r}); print({failed!r}); raise SystemExit(1)"
        native.start(self.job, self.root, [sys.executable, "-c", fixture], 5, "codex")
        self.assertEqual(self.result(), {
            "status": "failed", "exit_code": 1, "failure_kind": "rate_limit", "session_id": SESSION_ID, "retry_after_seconds": 12,
        })
        self.assertNotIn("secret credential", (self.job / "observation.json").read_text())

    def test_timeout_gets_a_terminal_failure_receipt(self):
        native.start(self.job, self.root, [sys.executable, "-c", "import time; time.sleep(60)"], 0.1, "codex")
        result = self.result()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["failure_kind"], "timeout")

    def test_stop_terminates_provider_process_group_and_keeps_receipt(self):
        fixture = (
            "import os, signal, time; from pathlib import Path; "
            "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
            "pid = os.fork(); "
            "pid and Path('pids').write_text(f'{os.getpid()} {pid}'); "
            "time.sleep(60)"
        )
        native.start(self.job, self.root, [sys.executable, "-c", fixture], 15, "codex")
        pids = self.root / "pids"
        self.wait_for(lambda: pids.is_file() and len(pids.read_text().split()) == 2)
        self.assertTrue(native.stop(self.job))
        self.assertEqual(self.result()["status"], "cancelled")
        for pid in pids.read_text().split():
            stat = Path(f"/proc/{pid}/stat")
            if stat.exists():
                try:
                    self.assertEqual(stat.read_text().rsplit(") ", 1)[1][0], "Z")
                except FileNotFoundError:
                    pass
        self.assertFalse(native.stop(self.job))

    def test_ambiguous_identity_refuses_to_signal_or_relaunch(self):
        foreign = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
        try:
            self.job.mkdir()
            (self.job / "launch.claim").touch()
            boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
            started = Path(f"/proc/{foreign.pid}/stat").read_text().rsplit(") ", 1)[1].split()[19]
            (self.job / "identity.json").write_text(json.dumps({
                "pid": foreign.pid, "boot_id": boot_id, "start_time": int(started),
            }))
            self.assertEqual(native.poll(self.job), {"status": "unknown"})
            self.assertFalse(native.stop(self.job))
            self.assertIsNone(foreign.poll())
            with self.assertRaises(FileExistsError):
                native.start(self.job, self.root, [sys.executable], 5, "codex")
        finally:
            foreign.send_signal(signal.SIGTERM)
            foreign.wait(timeout=5)
