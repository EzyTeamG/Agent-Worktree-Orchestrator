"""Verify engineer model selection at the provider launch boundary."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from awo import agents, engine, model_catalog
from awo.config import DEFAULTS, load_config
from awo.execution import herdr, native

import test_awo_engine as engine_fixtures
import test_awo_herdr as herdr_fixtures


LUNA = "gpt-6-luna"


class EngineerModelConfigTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.repo = root / "repo"
        self.repo.mkdir()
        self.user = root / "config" / "awo" / "config.toml"
        self.user.parent.mkdir(parents=True)
        self.enterContext(patch.dict("os.environ", {"XDG_CONFIG_HOME": str(self.user.parents[1])}))

    def test_defaults_and_user_opt_out_or_fixed_model(self):
        defaults = load_config(self.repo)["agents"]
        self.assertEqual(defaults["codex_engineering_model"], "latest-luna")
        self.assertEqual(defaults["claude_engineering_model"], "sonnet")

        self.user.write_text(
            '[agents]\ncodex_engineering_model = "gpt-5.6-luna"\nclaude_engineering_model = ""\n',
            encoding="utf-8",
        )
        chosen = load_config(self.repo)["agents"]
        self.assertEqual(chosen["codex_engineering_model"], "gpt-5.6-luna")
        self.assertEqual(chosen["claude_engineering_model"], "")

    def test_project_cannot_override_model_or_replace_user_pin_with_default(self):
        self.user.write_text('[agents]\ncodex_engineering_model = "gpt-5.6-luna"\n', encoding="utf-8")
        project = self.repo / "awo.toml"
        project.write_text('[agents]\ncodex_engineering_model = "latest-luna"\n', encoding="utf-8")
        self.assertEqual(load_config(self.repo)["agents"]["codex_engineering_model"], "gpt-5.6-luna")
        for option, value in (("codex_engineering_model", "gpt-6-sol"), ("claude_engineering_model", "")):
            with self.subTest(option=option):
                project.write_text(f'[agents]\n{option} = "{value}"\n', encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "overrides belong in the user configuration"):
                    load_config(self.repo)


class EngineerModelLaunchTests(unittest.TestCase):
    def test_native_model_flags_work_on_both_command_shapes(self):
        for provider, model, session in (
            ("codex", LUNA, engine_fixtures.CODEX_SESSION),
            ("claude", "sonnet", engine_fixtures.CLAUDE_SESSION),
        ):
            for resume in (None, session):
                with self.subTest(provider=provider, resume=resume is not None):
                    argv = agents.command(provider, "/mock/provider", "fixture task", resume, model=model)
                    argv, prompt = agents.stdin_command(provider, argv)
                    index = argv.index("--model")
                    self.assertEqual(argv[index + 1], model)
                    self.assertEqual(prompt, b"fixture task")
                    self.assertEqual(session in argv, resume is not None)
                    self.assertNotIn("--fallback-model", argv)

    def test_herdr_passes_model_after_separator_to_the_provider(self):
        fixture = herdr_fixtures.HerdrAdapterTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.agent["model"] = LUNA
        original = fixture.cli.side_effect

        def check_arguments(argv, **kwargs):
            if argv[1:3] == ["agent", "start"]:
                self.assertEqual(argv[-7:], ["--", "--sandbox", "workspace-write", "--ask-for-approval",
                                             "on-request", "--model", LUNA])
            return original(argv, **kwargs)

        fixture.cli.side_effect = check_arguments
        herdr.start(fixture.job, fixture.cwd, "codex", "One\nTwo; $()", "herdr", fixture.repo, timeout=20, model=LUNA)
        self.assertEqual(sum(call.args[0][1:3] == ["agent", "start"] for call in fixture.cli.call_args_list), 1)

    def test_herdr_claude_uses_manual_permission_mode(self):
        fixture = herdr_fixtures.HerdrAdapterTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.start(provider="claude", model="sonnet")
        self.assertEqual(sum(call.args[0][1:3] == ["agent", "start"] for call in fixture.cli.call_args_list), 1)

    def test_preview_reports_backend_dependent_access_for_auto_backend(self):
        fixture = engine_fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        task = fixture.task("first", "EMP-008")
        for backend, expected in (("herdr", "provider-managed"), ("auto", "backend-dependent")):
            with self.subTest(backend=backend):
                plan = fixture.plan(f"{backend}-access-label", [task], final_files=("first.txt",))
                config = {
                    **fixture.config,
                    "execution": {**fixture.config["execution"], "backend": backend},
                }
                preview = engine.validate_plan(fixture.repo, plan, config)
                self.assertEqual(preview["worker_access"], expected)


@unittest.skipUnless(native.supported(), "Native execution requires Linux process supervision")
class EngineerModelRunTests(unittest.TestCase):
    def setUp(self):
        self.fixture = engine_fixtures.NativeEngineAcceptanceTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        current = self.fixture.config["agents"]
        for key in ("codex_engineering_model", "claude_engineering_model"):
            current[key] = DEFAULTS["agents"][key]

    def test_preview_applies_the_policy_only_to_software_engineer_worktrees(self):
        names = {
            "backend": "EMP-008", "frontend": "EMP-011", "fullstack": "EMP-013", "cto": "EMP-001",
            "lead": "EMP-007", "ai": "EMP-034", "qa": "EMP-047", "pane": "EMP-009",
        }
        tasks = {name: self.fixture.task(name, seat) for name, seat in names.items()}
        tasks["frontend"]["provider"] = "claude"
        tasks["qa"]["writes"] = []
        del tasks["qa"]["prompt"]
        tasks["pane"].update(mode="pane", writes=[])
        plan = self.fixture.plan("preview-models", list(tasks.values()), final_files=())

        with patch.object(model_catalog, "latest_codex_luna") as catalog:
            preview = engine.validate_plan(self.fixture.repo, plan, self.fixture.config, runnable=True,
                                           allow_mixed_providers=True)

        catalog.assert_not_called()
        self.assertEqual(preview["engineering_models"], {
            "backend": "latest-luna", "frontend": "sonnet", "fullstack": "latest-luna",
        })

    def test_mixed_run_pins_catalog_result_and_uses_provider_selection(self):
        claude_cli = self.fixture.fixtures / "fake-claude"
        fixture = claude_cli.read_text(encoding="utf-8")
        init = "print(json.dumps(started), flush=True)"
        claude_cli.write_text(fixture.replace(init, 'started["model"] = "claude-sonnet-5-5"\n' + init), encoding="utf-8")
        codex = self.fixture.task("backend", "EMP-008")
        claude = self.fixture.task("frontend", "EMP-011", provider="claude")
        fullstack = self.fixture.task("fullstack", "EMP-013")
        qa = self.fixture.task("qa", "EMP-047", needs=("backend", "frontend", "fullstack"))
        qa["writes"] = []
        del qa["prompt"]
        plan = self.fixture.plan("mixed-models", [codex, claude, fullstack, qa],
                                 final_files=("backend.txt", "frontend.txt", "fullstack.txt"), parallel=True)

        with patch.object(model_catalog, "latest_codex_luna", return_value=LUNA) as catalog:
            result = engine.run(self.fixture.repo, plan, self.fixture.config, allow_mixed_providers=True)

        catalog.assert_called_once_with(self.fixture.config["agents"]["codex_bin"])
        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual(self.fixture.witness("final")["sha"], result["candidate_sha"])
        for task, model in (("backend", LUNA), ("frontend", "sonnet"), ("fullstack", LUNA)):
            self.assertEqual(result["tasks"][task]["model"], model)
            argv, = self.fixture.starts(task)
            self.assertEqual(argv[argv.index("--model") + 1], model)
        receipt = result["tasks"]["frontend"]["attempts"][0]["receipt"]
        self.assertEqual(receipt["reported_model"], "claude-sonnet-5-5")
        self.assertNotIn("model", result["tasks"]["qa"])

    def test_fixed_model_skips_catalog_and_empty_value_defers_to_provider(self):
        self.fixture.config["agents"].update(codex_engineering_model="gpt-5.6-luna", claude_engineering_model="")
        codex = self.fixture.task("backend", "EMP-008")
        claude = self.fixture.task("frontend", "EMP-011", provider="claude")
        plan = self.fixture.plan("fixed-models", [codex, claude], final_files=("backend.txt", "frontend.txt"))

        with patch.object(model_catalog, "latest_codex_luna") as catalog:
            result = engine.run(self.fixture.repo, plan, self.fixture.config, allow_mixed_providers=True)

        catalog.assert_not_called()
        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual(result["tasks"]["backend"]["model"], "gpt-5.6-luna")
        codex_argv, = self.fixture.starts("backend")
        self.assertEqual(codex_argv[codex_argv.index("--model") + 1], "gpt-5.6-luna")
        self.assertNotIn("model", result["tasks"]["frontend"])
        claude_argv, = self.fixture.starts("frontend")
        self.assertNotIn("--model", claude_argv)

    def test_missing_luna_leaves_the_repo_and_workers_untouched(self):
        backend = self.fixture.task("backend", "EMP-008")
        plan = self.fixture.plan("unavailable-luna", [backend], final_files=("backend.txt",))
        initial_worktrees = self.fixture.git("worktree", "list", "--porcelain")

        with patch.object(model_catalog, "latest_codex_luna", side_effect=ValueError("No visible GPT Luna")):
            with self.assertRaisesRegex(ValueError, "No visible GPT Luna"):
                engine.run(self.fixture.repo, plan, self.fixture.config)

        self.assertEqual(self.fixture.git("worktree", "list", "--porcelain"), initial_worktrees)
        self.assertEqual(engine.status(self.fixture.repo)["runs"], [])
        self.assertFalse((self.fixture.fixtures / "backend.starts").exists())

    def test_resume_preserves_saved_model_after_global_preferences_change(self):
        slow = self.fixture.task("slow", "EMP-011", provider="claude")
        plan = self.fixture.plan("resume-model", [slow], final_files=("slow.txt",))

        with self.fixture.background_run(plan) as supervisor:
            self.fixture.wait_for_receipt(supervisor, "resume-model", "slow",
                                          lambda receipt: receipt.get("session_id") == engine_fixtures.CLAUDE_SESSION)
            self.assertIn(engine.stop(self.fixture.repo, "resume-model")["status"], {"stopping", "stopped"})
            output, error = supervisor.communicate(timeout=10)

        self.assertEqual(supervisor.returncode, 0, error)
        self.assertEqual(json.loads(output)["status"], "stopped", output)
        config_home = self.fixture.root / "user-config"
        user = config_home / "awo" / "config.toml"
        user.parent.mkdir(parents=True)
        user.write_text('[agents]\nclaude_engineering_model = "claude-sonnet-5"\n', encoding="utf-8")
        with patch.dict("os.environ", {"XDG_CONFIG_HOME": str(config_home)}):
            result = engine.resume(self.fixture.repo, "resume-model")

        self.assertEqual(result["status"], "accepted", result)
        self.assertEqual(result["tasks"]["slow"]["model"], "sonnet")
        first, resumed = self.fixture.starts("slow")
        for argv in (first, resumed):
            self.assertEqual(argv[argv.index("--model") + 1], "sonnet")
        self.assertEqual(resumed[resumed.index("--resume") + 1], engine_fixtures.CLAUDE_SESSION)
