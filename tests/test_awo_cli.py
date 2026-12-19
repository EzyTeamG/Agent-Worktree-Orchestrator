import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from awo import agents, cli
from awo.config import load_config
from awo.execution import herdr


class CliTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.repo = base / "repo"
        self.repo.mkdir()
        self.user_config = base / "config" / "awo" / "config.toml"
        self.user_config.parent.mkdir(parents=True)
        self.local_config = self.repo / "awo.toml"
        self.enterContext(patch.dict("os.environ", {
            "XDG_CONFIG_HOME": str(self.user_config.parents[1]),
            "CODEX_SESSION_ID": "", "CODEX_THREAD_ID": "", "CLAUDECODE": "",
        }))
        os.environ.pop("AWO_BACKEND", None)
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
        self.local_config.write_text("[capacity]\nmax_worktrees = 1\n", encoding="utf-8")
        self.assertEqual(load_config(self.repo)["capacity"]["max_worktrees"], 1)

    def test_invalid_config_is_reported_without_its_values(self):
        for config, message in (
            ("schema_version = 2", "schema_version must be 1"),
            ("[capacity]\nmax_worktrees = true", "must be an integer"),
            ("[capacity]\ninitial_parallelism = 51", "must be an integer"),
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
        execution.native = types.SimpleNamespace(supervision_checks=lambda: {"linux": True})
        with (patch.dict("os.environ", {"HERDR_ENV": "1"}),
              patch.dict("sys.modules", {"awo.execution": execution}),
              patch.object(cli, "_herdr_capability") as herdr,
              patch("awo.cli.shutil.which", return_value="/test/codex"),
              patch("awo.cli.shutil.disk_usage", return_value=types.SimpleNamespace(free=7 * 1024**3))):
            code, output, errors = self.invoke("doctor", "--backend", "native")

        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(json.loads(output)["backend"], "native")
        self.assertTrue(json.loads(output)["checks"]["supervision"]["capabilities"]["linux"])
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
        engine.validate_plan.return_value = {"run": "example", "commit_policy": {"conflicts": []}}
        with (patch("awo.engine", engine, create=True),
              patch.dict("os.environ", {"HERDR_ENV": ""})):
            code, output, errors = self.invoke("run", "--plan", str(path), "--dry-run")

        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(json.loads(output), {
            "run": "example", "commit_policy": {"conflicts": []}, "dry_run": True, "backend": "native",
        })
        call = engine.validate_plan.call_args
        self.assertEqual(call.args[:2], (self.repo, {"run": "example"}))
        self.assertEqual(call.args[2]["execution"]["backend"], "native")
        self.assertEqual(call.kwargs, {
            "runnable": True, "report_policy_conflicts": True, "lead_provider": None,
            "allow_mixed_providers": False, "inherit_full_access": False,
        })
        engine.run.assert_not_called()

    def test_herdr_dry_run_pins_cto_choices_and_preserves_backend_overrides(self):
        path = self.repo / "plan.json"
        path.write_text('{"run": "example", "worker_limit": 2}', encoding="utf-8")
        engine = Mock()
        engine.validate_plan.return_value = {"run": "example", "commit_policy": {"conflicts": []}}
        placement = {"source_workspace_id": "w42", "source_checkout_path": str(self.repo),
                     "selector": "workspace", "warnings": []}
        context = {"path": "/tmp/herdr-test.sock", "device": 1, "inode": 2}
        with (patch("awo.engine", engine, create=True),
              patch.dict("os.environ", {"HERDR_ENV": "1"}),
              patch.object(cli, "_herdr_capability", return_value={"available": True, "binary": "/opt/herdr"}) as probe,
              patch.object(herdr, "_context", return_value=context),
              patch.object(herdr, "preview_placement", return_value=placement) as prepare):
            code, output, errors = self.invoke("run", "--plan", str(path), "--workers", "5",
                                               "--herdr-source-workspace", "w42", "--dry-run")
            self.assertEqual((code, errors), (0, ""))
            self.assertEqual(json.loads(output)["herdr_placement"], placement)
            self.assertEqual(engine.validate_plan.call_args.args[1]["worker_limit"], 5)
            self.assertEqual(engine.validate_plan.call_args.args[2]["herdr"]["source_workspace"], "w42")
            self.assertEqual(engine.validate_plan.call_args.args[2]["herdr"]["source_context"], context)
            prepare.assert_called_once_with(self.repo, "/opt/herdr", source_workspace="w42")

            probe.reset_mock()
            prepare.reset_mock()
            code, output, errors = self.invoke("run", "--plan", str(path), "--inherit-full-access", "--dry-run")
            self.assertEqual((code, errors), (0, ""))
            self.assertEqual(json.loads(output)["backend"], "native")
            self.assertTrue(engine.validate_plan.call_args.kwargs["inherit_full_access"])
            probe.assert_not_called()
            prepare.assert_not_called()

            code, output, errors = self.invoke("run", "--plan", str(path), "--backend", "native",
                                               "--herdr-source-workspace", "w42", "--dry-run")
            self.assertEqual((code, output), (1, ""))
            self.assertIn("requires a verified Herdr backend", json.loads(errors)["error"])
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["worker_limit"], 2)
        engine.run.assert_not_called()

    def test_auto_falls_back_only_for_unsupported_implicit_placement(self):
        path = self.repo / "plan.json"
        path.write_text('{"run": "example"}', encoding="utf-8")
        engine = Mock()
        engine.validate_plan.return_value = {"run": "example", "commit_policy": {"conflicts": []}}
        reason = "No supported project source is available in Herdr."
        with (patch("awo.engine", engine, create=True), patch.dict("os.environ", {"HERDR_ENV": "1"}),
              patch.object(cli, "_herdr_capability", return_value={"available": True, "binary": "/opt/herdr"}),
              patch.object(herdr, "_context", return_value={}),
              patch.object(herdr, "preview_placement", side_effect=herdr.HerdrError(reason, code="unsupported_source")) as prepare):
            command = ("run", "--plan", str(path), "--dry-run")
            code, output, errors = self.invoke(*command)
            self.assertEqual((code, errors), (0, ""))
            self.assertEqual(json.loads(output)["herdr_unavailable_reason"], reason)
            self.assertEqual(json.loads(output)["backend"], "native")

            for explicit in (("--backend", "herdr"), ("--herdr-source-workspace", "w42")):
                code, output, errors = self.invoke(*command, *explicit)
                self.assertEqual((code, output), (1, ""))
                self.assertEqual(json.loads(errors)["error"], reason)

            prepare.side_effect = herdr.HerdrError("Source could not be verified.")
            code, output, errors = self.invoke(*command)
            self.assertEqual((code, output), (1, ""))
            self.assertEqual(json.loads(errors)["error"], "Source could not be verified.")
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
        self.assertEqual(engine.validate_plan.call_args.kwargs, {
            "lead_provider": None, "allow_mixed_providers": False, "inherit_full_access": False,
        })
        herdr.assert_not_called()

    def test_validate_infers_the_lead_provider_and_ignores_plan_authorization(self):
        path = self.repo / "plan.json"
        path.write_text('{"run": "example", "allow_mixed_providers": true, "inherit_full_access": true}',
                        encoding="utf-8")
        engine = Mock()
        engine.validate_plan.return_value = {"run": "example"}
        with (patch("awo.engine", engine, create=True),
              patch.dict("os.environ", {"CODEX_THREAD_ID": "codex-session"})):
            code, output, errors = self.invoke("plan", "validate", "--file", str(path))

        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(json.loads(output), {"run": "example"})
        self.assertEqual(engine.validate_plan.call_args.kwargs, {
            "lead_provider": "codex", "allow_mixed_providers": False, "inherit_full_access": False,
        })

    def test_default_worker_policy_is_independent_of_both_cto_clients(self):
        example = Path(__file__).resolve().parents[1] / "examples" / "plan.json"
        plan = json.loads(example.read_text())
        plan["tasks"][0]["provider"] = "claude"
        path = self.repo / "plan.json"
        path.write_text(json.dumps(plan))
        for provider, marker, customer_options in (
            ("codex", "CODEX_THREAD_ID", ["-m", "gpt-6-luna", "-c", 'model_reasoning_effort="max"']),
            ("claude", "CLAUDECODE", ["--model", "sonnet", "--effort", "high"]),
        ):
            with self.subTest(provider=provider), patch.dict(os.environ, {marker: "1"}):
                code, output, errors = self.invoke("cto", "delegation-options", "--provider", provider)
                self.assertEqual((code, errors), (0, ""))
                lead_options = json.loads(output)["lead_options"]
                self.assertTrue(lead_options)
                self.assertNotIn("--model", lead_options)
                self.assertNotIn("--effort", lead_options)
                self.assertFalse(any("model_reasoning_effort" in flag for flag in lead_options))
                self.assertEqual((customer_options + lead_options)[:len(customer_options)], customer_options)

                code, output, errors = self.invoke("plan", "validate", "--file", str(path),
                                                   "--worker-provider", "claude", "--allow-mixed-providers")
                self.assertEqual((code, errors), (0, ""))
                preview = json.loads(output)
                self.assertEqual(preview["lead_provider"], provider)
                self.assertEqual(preview["worker_provider"], "codex")
                self.assertFalse(preview["allow_mixed_providers"])
                policy = preview["worker_session_policy"]
                self.assertEqual(policy, "luna-medium")
                for argv in (agents.command("codex", "codex", "test", model="another-model", policy=policy),
                             agents.herdr_options("codex", "another-model", policy=policy)):
                    self.assertEqual(argv[argv.index("--model") + 1], "gpt-6-luna")
                    self.assertIn('model_reasoning_effort="medium"', argv)
                    self.assertNotIn("another-model", argv)

        self.local_config.write_text('[agents]\ndelegation_policy = "configured"\n')
        code, output, errors = self.invoke("plan", "validate", "--file", str(path))
        self.assertEqual((code, output), (1, ""))
        self.assertIn("overrides belong in the user configuration", errors)

    def test_real_validation_inherits_claude_and_requires_an_explicit_mixed_run(self):
        self.user_config.write_text('[agents]\ndelegation_policy = "configured"\n')
        path = self.repo / "plan.json"
        tasks = [
            {"id": task, "seat": seat, "product": "demo", "monitor": "EMP-001",
             "mode": "worktree", "status": "queued", "needs": [], "writes": [f"{task}.txt"]}
            for task, seat in (("api", "EMP-008"), ("ui", "EMP-017"))
        ]
        plan = {"run": "example", "worktree_limit": 2, "parallel_implementation": False, "tasks": tasks}
        path.write_text(json.dumps(plan), encoding="utf-8")

        with patch.dict("os.environ", {"CLAUDECODE": "1"}):
            code, output, errors = self.invoke("plan", "validate", "--file", str(path))
            self.assertEqual((code, errors), (0, ""))
            self.assertEqual(json.loads(output)["providers"], {"api": "claude", "ui": "claude"})

            code, output, errors = self.invoke(
                "plan", "validate", "--file", str(path), "--lead-provider", "codex", "--allow-mixed-providers",
            )
            self.assertEqual((code, output), (1, ""))
            self.assertIn("conflicts with the detected claude session", json.loads(errors)["error"])

            tasks[1]["provider"] = "codex"
            path.write_text(json.dumps(plan), encoding="utf-8")
            code, output, errors = self.invoke("plan", "validate", "--file", str(path))
            self.assertEqual((code, output), (1, ""))
            self.assertIn("--allow-mixed-providers", json.loads(errors)["error"])

            code, output, errors = self.invoke("plan", "validate", "--file", str(path), "--allow-mixed-providers")
            self.assertEqual((code, errors), (0, ""))
            self.assertEqual(json.loads(output)["providers"], {"api": "claude", "ui": "codex"})

    def test_project_and_round_preferences_route_workers_independently_of_method(self):
        self.user_config.write_text('[agents]\ndelegation_policy = "configured"\n')
        plan = json.loads((Path(__file__).resolve().parents[1] / "examples" / "plan.json").read_text())
        first, second = plan["tasks"][:2]
        plan["tasks"][0]["provider"] = "claude"
        path = self.repo / "plan.json"
        path.write_text(json.dumps(plan))
        self.local_config.write_text('[agents]\nworker_provider = "codex"\n[execution]\nwork_method = "plan"\n')
        with patch.dict(os.environ, CLAUDECODE="1"):
            for flags, expected, method in (
                ((), ("codex", "codex"), "plan"),
                (("--worker-provider", "lead"), ("claude", "claude"), "plan"),
                (("--worker-provider", "claude", "--work-method", "direct"), ("claude", "claude"), "direct"),
                (("--allow-mixed-providers",), ("claude", "codex"), "plan"),
            ):
                with self.subTest(flags=flags):
                    code, output, errors = self.invoke("plan", "validate", "--file", str(path), *flags)
                    self.assertEqual((code, errors), (0, ""))
                    result = json.loads(output)
                    self.assertEqual(result["lead_provider"], "claude")
                    self.assertEqual(result["work_method"], method)
                    self.assertEqual(tuple(result["providers"][t["id"]] for t in (first, second)), expected)

        self.local_config.write_text('[agents]\nworker_provider = "plan"\n')
        with patch.dict(os.environ, CODEX_THREAD_ID="thread"):
            code, output, errors = self.invoke("plan", "validate", "--file", str(path))
            self.assertEqual((code, errors), (0, ""))
            self.assertEqual(json.loads(output)["providers"][first["id"]], "claude")

    def test_run_requires_an_explicit_lead_when_both_client_markers_are_set(self):
        path = self.repo / "plan.json"
        path.write_text('{"run": "example"}', encoding="utf-8")
        engine = Mock()
        engine.run.return_value = {"status": "accepted"}
        with (patch("awo.engine", engine, create=True),
              patch.dict("os.environ", {"CODEX_SESSION_ID": "codex-session", "CLAUDECODE": "1"})):
            code, output, errors = self.invoke("run", "--plan", str(path), "--backend", "native")
            self.assertEqual((code, output), (1, ""))
            self.assertIn("--lead-provider", json.loads(errors)["error"])
            engine.run.assert_not_called()

            code, output, errors = self.invoke(
                "run", "--plan", str(path), "--backend", "native",
                "--lead-provider", "claude", "--allow-mixed-providers", "--inherit-full-access",
            )

        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(json.loads(output), {"status": "accepted"})
        self.assertEqual(engine.run.call_args.kwargs, {
            "lead_provider": "claude", "allow_mixed_providers": True, "inherit_full_access": True,
        })

    def test_cleanup_dispatches_without_requiring_current_agent_configuration(self):
        self.local_config.write_text("[malformed", encoding="utf-8")
        engine = Mock()
        engine.cleanup.return_value = {"status": "accepted", "dry_run": True}
        with patch("awo.engine", engine, create=True):
            code, output, errors = self.invoke("cleanup", "--run", "example", "--dry-run")

        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(json.loads(output), {"status": "accepted", "dry_run": True})
        engine.cleanup.assert_called_once_with(self.repo, "example", dry_run=True)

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
