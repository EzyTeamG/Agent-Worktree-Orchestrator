import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from awo import cli
from awo.config import load_config


class CliTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.repo = base / "repo"
        self.repo.mkdir()
        self.user_config = base / "config" / "awo" / "config.toml"
        self.user_config.parent.mkdir(parents=True)
        self.local_config = self.repo / "awo.toml"
        self.enterContext(patch.dict("os.environ", {"XDG_CONFIG_HOME": str(self.user_config.parents[1])}))
        self.git("init", "-q")
        self.git("-c", "user.name=AWO Tests", "-c", "user.email=awo@example.test",
                 "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "Initial commit")

    def git(self, *argv):
        return subprocess.run(["git", "-C", str(self.repo), *argv], check=True, capture_output=True)

    def invoke(self, *args):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            result = cli.main([*args, "--repo", str(self.repo)])
        return result, output.getvalue(), errors.getvalue()

    def test_config_precedence_and_relative_executable_paths(self):
        self.user_config.write_text(
            '[execution]\nbackend = "herdr"\n[agents]\nclaude_bin = "bin/claude"\ncodex_bin = "bin/codex"\n', encoding="utf-8",
        )
        self.local_config.write_text(
            '[execution]\nbackend = "auto"\n[agents]\ncodex_bin = "codex"\n', encoding="utf-8",
        )

        code, output, errors = self.invoke("config", "show")

        self.assertEqual((code, errors), (0, ""))
        config = json.loads(output)
        self.assertEqual(config["execution"]["backend"], "auto")
        self.assertEqual(config["agents"]["codex_bin"], str(self.user_config.parent / "bin/codex"))
        self.assertEqual(config["agents"]["claude_bin"], str(self.user_config.parent / "bin/claude"))
        self.assertEqual(config["capacity"]["max_worktrees"], 50)
        self.assertEqual(load_config(self.repo, backend="native")["execution"]["backend"], "native")
        with patch.dict("os.environ", {"AWO_BACKEND": "herdr"}):
            self.assertEqual(load_config(self.repo)["execution"]["backend"], "herdr")
            self.assertEqual(load_config(self.repo, backend="native")["execution"]["backend"], "native")
        self.local_config.write_text('[herdr]\nbinary = "./unexpected-tool"\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "overrides belong in the user configuration"):
            load_config(self.repo)

    def test_invalid_config_is_reported_without_its_values(self):
        for config, message in (
            ("schema_version = 2", "schema_version must be 1"),
            ("[capacity]\nmax_worktrees = true", "must be an integer"),
            ("[capacity]\nmax_worktrees = 1", "must not exceed"),
            ("[supervision]\npoll_seconds = inf", "finite positive number"),
            ('[agents]\napi_key = "private-test-value"', "Unknown config key 'api_key'"),
        ):
            with self.subTest(config=config):
                self.local_config.write_text(config, encoding="utf-8")
                code, output, errors = self.invoke("config", "show")

                self.assertEqual((code, output), (1, ""))
                self.assertIn(message, json.loads(errors)["error"])
                self.assertNotIn("private-test-value", errors)

    def test_config_rejects_symlink_and_world_writable_sources(self):
        self.user_config.write_text("schema_version = 1\n", encoding="utf-8")
        self.local_config.symlink_to(self.user_config)
        with self.assertRaisesRegex(ValueError, "must not be a symlink"):
            load_config(self.repo)
        self.local_config.unlink()
        self.user_config.chmod(0o666)
        with self.assertRaisesRegex(ValueError, "without world write access"):
            load_config(self.repo)

    def test_native_doctor_skips_herdr_in_a_herdr_session(self):
        self.local_config.write_text('[execution]\nbackend = "auto"\n', encoding="utf-8")
        execution = types.ModuleType("awo.execution")
        execution.native = types.SimpleNamespace(supported=lambda: True)
        with (patch.dict("os.environ", {"HERDR_ENV": "1"}),
              patch.dict("sys.modules", {"awo.execution": execution}),
              patch.object(cli, "_herdr_capability") as herdr,
              patch("awo.cli.shutil.which", return_value="/test/codex"),
              patch("awo.cli.shutil.disk_usage", return_value=types.SimpleNamespace(free=7 * 1024**3))):
            code, output, errors = self.invoke("doctor", "--backend", "native")

        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(json.loads(output)["backend"], "native")
        herdr.assert_not_called()

    def test_forced_herdr_doctor_explains_missing_environment(self):
        with patch.dict("os.environ", {"HERDR_ENV": ""}):
            code, output, errors = self.invoke("doctor", "--backend", "herdr")

        self.assertEqual((code, errors), (1, ""))
        result = json.loads(output)
        self.assertEqual(result["backend"], "herdr")
        self.assertIn("HERDR_ENV=1", result["checks"]["herdr"]["reason"])

    def test_dry_run_resolves_auto_backend_without_starting_engine(self):
        path = self.repo / "plan.json"
        path.write_text('{"run": "example"}', encoding="utf-8")
        engine = Mock()
        engine.validate_plan.return_value = {"run": "example"}
        with (patch("awo.engine", engine, create=True),
              patch.dict("os.environ", {"HERDR_ENV": ""})):
            code, output, errors = self.invoke("run", "--plan", str(path), "--backend", "auto", "--dry-run")

        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(json.loads(output), {"run": "example", "dry_run": True, "backend": "native"})
        call = engine.validate_plan.call_args
        self.assertEqual(call.args[:2], (self.repo, {"run": "example"}))
        self.assertEqual(call.args[2]["execution"]["backend"], "native")
        self.assertEqual(call.kwargs, {"runnable": True})
        engine.run.assert_not_called()

    def test_plan_validate_does_not_probe_herdr(self):
        self.local_config.write_text('[execution]\nbackend = "herdr"\n', encoding="utf-8")
        path = self.repo / "plan.json"
        path.write_text('{"run": "example"}', encoding="utf-8")
        engine = Mock()
        engine.validate_plan.return_value = {"run": "example"}
        with (patch("awo.engine", engine, create=True),
              patch.object(cli, "_herdr_capability") as herdr):
            code, output, errors = self.invoke("plan", "validate", "--file", str(path))

        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(json.loads(output), {"run": "example"})
        self.assertEqual(engine.validate_plan.call_args.kwargs, {})
        herdr.assert_not_called()

    def test_status_and_report_do_not_require_current_config(self):
        self.local_config.write_text("[malformed", encoding="utf-8")
        engine = Mock()
        engine.status.return_value = {"status": "failed"}
        with patch("awo.engine", engine, create=True):
            for command in ("status", "report"):
                with self.subTest(command=command):
                    code, output, errors = self.invoke(command, "--run", "example")

                    self.assertEqual((code, errors), (0, ""))
                    self.assertEqual(json.loads(output), {"status": "failed"})
                    engine.status.assert_called_with(self.repo, "example")


if __name__ == "__main__":
    unittest.main()
