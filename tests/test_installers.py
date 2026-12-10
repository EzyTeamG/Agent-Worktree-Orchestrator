from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest


REPOSITORY = Path(__file__).resolve().parents[1]
SKILL_NAME = "agent-worktree-orchestrator"
LEGACY_NAME = "herdr-worktree-orchestrator"


class InstallerTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        (self.bin / "git").symlink_to(shutil.which("git"))
        self.source = self.root / "source"
        shutil.copytree(REPOSITORY / "scripts", self.source / "scripts")

        self.packaged_files = {
            "SKILL.md": f"---\nname: {SKILL_NAME}\n---\n# Orchestrator\n",
            ".github/public.md": "# Public repository information\n",
            "references/guide.md": "# Reference\n",
            "references/example/docs/guide.md": "# Nested reference\n",
            "references/example/.agents/guide.md": "# Example agent instructions\n",
        }
        for path, content in self.packaged_files.items():
            self.write_source_file(path, content)
        for role in range(8):
            self.write_source_file(f"assets/team-skills/studio-role-{role}.md", f"# Role {role}\n")

    def write_source_file(self, path, content):
        file = self.source / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")

    def run_installer(self, script, option, destination, *arguments):
        return subprocess.run(
            [sys.executable, "-B", str(self.source / "scripts" / script), option, str(destination), *arguments],
            cwd=self.source,
            env={**os.environ, "PATH": str(self.bin)},
            capture_output=True,
            text=True,
            timeout=30,
        )

    def check_install(self, script, option, destination):
        for directory in ("docs", ".agents", ".claude", ".codex", "references/example/.git"):
            self.write_source_file(f"{directory}/local-only.md", "Local fixture marker\n")
        self.write_source_file(".git", "gitdir: ../metadata\n")
        external = self.root / "external"
        external.mkdir()
        external_file = external / "local-only.md"
        external_file.write_text("External fixture marker\n", encoding="utf-8")
        (self.source / "references/external-file.md").symlink_to(external_file)
        (self.source / "external-directory").symlink_to(external, target_is_directory=True)
        (self.source / "references/dangling.md").symlink_to(external / "missing.md")

        result = self.run_installer(script, option, destination)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for agent in (".agents", ".claude"):
            with self.subTest(agent=agent):
                installed = destination / agent / "skills" / SKILL_NAME
                for path, content in self.packaged_files.items():
                    self.assertEqual((installed / path).read_text(encoding="utf-8"), content)
                for path in (
                    "docs", ".agents", ".claude", ".codex", ".git", "references/example/.git",
                    "references/external-file.md", "external-directory", "references/dangling.md",
                ):
                    with self.subTest(path=path):
                        self.assertFalse((installed / path).exists())
                        self.assertFalse((installed / path).is_symlink())

    def fake_skills_cli(self, executable):
        command = self.bin / executable
        command.write_text(f"#!{sys.executable}\n" + dedent(f"""
            import json
            from pathlib import Path
            import sys

            root = Path.cwd()
            args = sys.argv[1:]
            with (root / "cli-calls.jsonl").open("a", encoding="utf-8") as log:
                print(json.dumps([{executable!r}, args]), file=log)
            for index, flag in enumerate(args[:-1]):
                if flag != "--agent":
                    continue
                agent = {{'codex': '.agents', 'claude-code': '.claude'}}[args[index + 1]]
                skill = root / agent / 'skills' / {SKILL_NAME!r}
                skill.mkdir(parents=True)
                (skill / 'SKILL.md').write_text("# Installed from GitHub")
                (skill / 'assets').mkdir()
                template = Path({str(self.source)!r}) / 'assets' / 'AGENTS_ORCHESTRATION_SNIPPET.md'
                (skill / 'assets' / template.name).write_bytes(template.read_bytes())
                (skill / 'awo').mkdir()
                (skill / 'awo' / '__init__.py').write_text('__version__ = "0.1.0"')
            (root / "skills-lock.json").write_text("New lock")
            if (root / "fail-cli").exists():
                sys.exit(4)
            """), encoding="utf-8")
        command.chmod(0o700)

    def test_project_install_prefers_skills_and_uses_the_installed_instruction_version(self):
        project, _ = self.project_with_existing_instructions()
        self.fake_skills_cli("skills")
        self.fake_skills_cli("npx")
        codex = project / ".agents" / "skills" / SKILL_NAME
        claude = project / ".claude" / "skills" / SKILL_NAME
        codex.mkdir(parents=True)
        (codex / "SKILL.md").write_text("# Existing Codex")

        preview = self.project_install(project, "--dry-run")
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertIn("with Skills CLI", preview.stdout)
        self.assertFalse((project / "cli-calls.jsonl").exists())
        result = self.project_install(project)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        log = (project / "cli-calls.jsonl").read_text().splitlines()
        self.assertEqual([json.loads(line) for line in log], [["skills", [
            "add", "EzyTeamG/Agent-Worktree-Orchestrator", "--skill", SKILL_NAME,
            "--agent", "claude-code", "--copy", "--yes",
        ]]])
        self.assertEqual((codex / "SKILL.md").read_text(), "# Existing Codex")
        self.assertEqual((claude / "SKILL.md").read_text(), "# Installed from GitHub")
        self.assertIn("`0.1.0`", (project / "AGENTS.md").read_text())

    def test_project_missing_skills_copies_locally_unless_npx_is_requested(self):
        project, _ = self.project_with_existing_instructions()
        self.fake_skills_cli("npx")
        fallback = self.project_install(project, "--agents", "codex")
        self.assertEqual(fallback.returncode, 0, fallback.stdout + fallback.stderr)
        self.assertFalse((project / "cli-calls.jsonl").exists())
        codex = project / ".agents" / "skills" / SKILL_NAME
        self.assertEqual((codex / "SKILL.md").read_text(), self.packaged_files["SKILL.md"])

        selected = self.project_install(project, "--agents", "codex", "--force", "--use-npx")

        self.assertEqual(selected.returncode, 0, selected.stdout + selected.stderr)
        executable, command = json.loads((project / "cli-calls.jsonl").read_text())
        self.assertEqual(executable, "npx")
        self.assertEqual(command[:3], ["--yes", "skills", "add"])
        self.assertEqual((codex / "SKILL.md").read_text(), "# Installed from GitHub")

    def test_project_skills_failure_restores_previous_copy_and_lock(self):
        project, _ = self.project_with_existing_instructions()
        initial = self.project_install(project, "--agents", "codex")
        self.assertEqual(initial.returncode, 0, initial.stdout + initial.stderr)
        codex = project / ".agents" / "skills" / SKILL_NAME
        existing = self.snapshot(codex)
        lock = project / "skills-lock.json"
        lock.write_text("Previous lock")
        (project / "fail-cli").touch()
        self.fake_skills_cli("skills")

        failed = self.project_install(project, "--agents", "codex", "--force")

        self.assertEqual(failed.returncode, 1, failed.stdout + failed.stderr)
        self.assertIn("Skills CLI exited with status 4.", failed.stderr)
        self.assertEqual(self.snapshot(codex), existing)
        self.assertEqual(lock.read_text(), "Previous lock")

    def test_project_install_excludes_local_files_and_symlinks(self):
        project = self.root / "project"
        subprocess.run(["git", "init", "--quiet", str(project)], cwd=self.root, check=True, timeout=30)
        self.check_install("install_project.py", "--repo", project)

    def test_team_install_excludes_local_files_and_symlinks(self):
        self.check_install("install_team.py", "--home", self.root / "home")

    def add_department_skill(self, role, name, reference):
        team = Path("assets/team-skills")
        (self.source / team / f"studio-role-{role}.md").unlink()
        for relative in (f"{name}.md", reference):
            self.write_source_file(team / relative, (REPOSITORY / team / relative).read_text(encoding="utf-8"))
        return self.source / team / reference

    def add_cto_skill(self):
        return self.add_department_skill(6, "studio-cto-office", "references/technical-research.md")

    def test_team_install_resolves_staffing_guide_in_both_agents(self):
        guide = self.add_department_skill(7, "studio-technical-staffing", "references/technical-staffing.md")
        home = self.root / "home"
        result = self.run_installer("install_team.py", "--home", home)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for agent in (".agents", ".claude"):
            with self.subTest(agent=agent):
                staffing = home / agent / "skills" / "studio-technical-staffing"
                reference = "references/technical-staffing.md"
                self.assertIn(f"]({reference})", (staffing / "SKILL.md").read_text(encoding="utf-8"))
                self.assertEqual((staffing / reference).read_bytes(), guide.read_bytes())

    def test_team_install_resolves_cto_research_guide_in_both_agents(self):
        guide = self.add_cto_skill()
        home = self.root / "home"
        result = self.run_installer("install_team.py", "--home", home)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for agent in (".agents", ".claude"):
            with self.subTest(agent=agent):
                skills = home / agent / "skills"
                cto = skills / "studio-cto-office"
                reference = "references/technical-research.md"
                self.assertIn(f"]({reference})", (cto / "SKILL.md").read_text(encoding="utf-8"))
                self.assertEqual((cto / reference).read_bytes(), guide.read_bytes())
                self.assertEqual(len(list(skills.glob("*/SKILL.md"))), 9)

    def test_team_install_rejects_symlinked_department_guide(self):
        guide = self.add_cto_skill()
        external = guide.rename(self.root / "external.md")
        guide.symlink_to(external)
        self.check_team_install_rejects_symlinks()

    def test_team_install_rejects_symlinked_department_skill(self):
        private_role = self.root / "local-role.md"
        private_role.write_text("Local fixture marker\n", encoding="utf-8")
        role = self.source / "assets/team-skills/studio-role-0.md"
        role.unlink()
        role.symlink_to(private_role)
        self.check_team_install_rejects_symlinks()

    def test_team_install_rejects_symlinked_department_directory(self):
        roles = self.source / "assets/team-skills"
        local_roles = roles.rename(self.root / "local-roles")
        roles.symlink_to(local_roles, target_is_directory=True)
        self.check_team_install_rejects_symlinks()

    def check_team_install_rejects_symlinks(self):
        home = self.root / "home"
        result = self.run_installer("install_team.py", "--home", home)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(home.exists())

    def project_with_existing_instructions(self):
        project = self.root / "project"
        subprocess.run(["git", "init", "--quiet", str(project)], check=True, timeout=30)
        instructions = {
            "AGENTS.md": "# Existing project rules\n\nUse the shared lint configuration.\n",
            "CLAUDE.md": "# Local Claude instructions\n\nKeep the release checklist.\n",
        }
        for name, content in instructions.items():
            (project / name).write_text(content, encoding="utf-8")
        snippet = Path("assets/AGENTS_ORCHESTRATION_SNIPPET.md")
        shutil.copyfile(REPOSITORY / snippet, self.source / snippet)
        self.write_source_file("awo/__init__.py", '__version__ = "0.0.8"\n')
        return project, instructions

    def project_install(self, project, *arguments, runner=()):
        return subprocess.run(
            [
                sys.executable, "-B", *runner, str(self.source / "scripts/install_project.py"),
                "--repo", str(project), "--link-instructions", *arguments,
            ],
            cwd=self.source,
            env={**os.environ, "PATH": str(self.bin)},
            capture_output=True,
            text=True,
            timeout=30,
        )

    def snapshot(self, directory):
        return {
            path.relative_to(directory): sha256(path.read_bytes()).hexdigest()
            for path in directory.rglob("*")
            if path.is_file()
        }

    def test_project_rejects_symlinked_instructions_before_install(self):
        project, instructions = self.project_with_existing_instructions()
        local_instructions = self.root / "local-instructions.md"
        local_instructions.write_text("Local fixture marker\n", encoding="utf-8")
        snippet = self.source / "assets/AGENTS_ORCHESTRATION_SNIPPET.md"
        snippet.unlink()
        snippet.symlink_to(local_instructions)

        result = self.project_install(project)

        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        for name, content in instructions.items():
            self.assertEqual((project / name).read_text(encoding="utf-8"), content)
        for agent in (".agents", ".claude"):
            self.assertFalse((project / agent).exists())

    def test_project_install_without_force_skips_install_created_during_staging(self):
        project, _ = self.project_with_existing_instructions()
        installed = project / ".agents" / "skills" / SKILL_NAME
        concurrent = self.root / "concurrent-install"
        shutil.copytree(self.source, concurrent)
        (concurrent / "SKILL.md").write_text("# Concurrent install\n", encoding="utf-8")
        expected = self.snapshot(concurrent)
        inject_concurrent_install = dedent("""
            import runpy
            import shutil
            import sys
            from pathlib import Path

            concurrent = Path(sys.argv.pop(1))
            installed = Path(sys.argv.pop(1))
            copy_file = shutil.copyfile

            def copy_with_concurrent_install(source, destination, *args, **kwargs):
                if Path(source).name == "SKILL.md":
                    concurrent.rename(installed)
                return copy_file(source, destination, *args, **kwargs)

            shutil.copyfile = copy_with_concurrent_install
            sys.argv.pop(0)
            sys.path.insert(0, str(Path(sys.argv[0]).parent))
            runpy.run_path(sys.argv[0], run_name="__main__")
        """)
        result = self.project_install(
            project, "--agents", "codex",
            runner=("-c", inject_concurrent_install, str(concurrent), str(installed)),
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.snapshot(installed), expected)
        self.assertEqual(list((installed.parent.parent / ".skill-backups").glob(f"{SKILL_NAME}.backup-*")), [])
        self.assertEqual(list(installed.parent.glob(".herdr-install-*")), [])

    def test_project_reinstall_preserves_instructions_and_backups(self):
        project, original_instructions = self.project_with_existing_instructions()
        installed = [project / agent / "skills" / SKILL_NAME for agent in (".agents", ".claude")]
        initial = self.project_install(project)
        self.assertEqual(initial.returncode, 0, initial.stdout + initial.stderr)
        linked_instructions = {
            name: (project / name).read_text(encoding="utf-8") for name in original_instructions
        }
        for name, content in original_instructions.items():
            self.assertTrue(linked_instructions[name].startswith(content))
        self.assertEqual(linked_instructions["AGENTS.md"].count("<!-- agent-worktree-orchestrator:start -->"), 1)
        self.assertIn("AWO instructions version: `0.0.8`.", linked_instructions["AGENTS.md"])
        self.assertEqual(linked_instructions["CLAUDE.md"].count("@AGENTS.md"), 1)
        previous = {path: self.snapshot(path) for path in installed}

        self.write_source_file("SKILL.md", "# Updated orchestrator\n")
        updated = self.project_install(project, "--force")
        self.assertEqual(updated.returncode, 0, updated.stdout + updated.stderr)

        for path in installed:
            self.assertEqual((path / "SKILL.md").read_text(encoding="utf-8"), "# Updated orchestrator\n")
            backups = list((path.parent.parent / ".skill-backups").glob(f"{SKILL_NAME}.backup-*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(self.snapshot(backups[0]), previous[path])
        for name, content in linked_instructions.items():
            self.assertEqual((project / name).read_text(encoding="utf-8"), content)

    def test_project_refresh_versions_only_the_managed_block_after_an_upgrade(self):
        project, _ = self.project_with_existing_instructions()
        directives = project / "AGENTS.md"
        prefix = "# Project policy\r\n\r\nKeep the existing checks.\r\n\r\n"
        suffix = "\r\n\r\nProtect local fixture state.\r\n"
        old = (
            prefix + "<!-- agent-worktree-orchestrator:start -->\r\n"
            "## Previous orchestration guidance\r\n\r\n"
            "AWO instructions version: `0.0.7`.\r\n"
            "<!-- agent-worktree-orchestrator:end -->" + suffix
        ).encode()
        directives.write_bytes(old)
        preview = self.project_install(project, "--agents", "codex", "--dry-run")
        self.assertEqual(preview.returncode, 0, preview.stdout + preview.stderr)
        self.assertEqual(directives.read_bytes(), old)

        initial = self.project_install(project, "--agents", "codex")
        self.assertEqual(initial.returncode, 0, initial.stdout + initial.stderr)
        upgraded = directives.read_bytes()
        self.assertTrue(upgraded.startswith(prefix.encode()))
        self.assertTrue(upgraded.endswith(suffix.encode()))
        self.assertIn(b"AWO instructions version: `0.0.8`.\r\n", upgraded)
        self.assertIn(b"independent QA", upgraded)
        self.assertNotIn(b"Previous orchestration guidance", upgraded)

        self.write_source_file("awo/__init__.py", '__version__ = "0.0.9"\n')
        skipped = self.project_install(project, "--agents", "codex")
        self.assertEqual(skipped.returncode, 0, skipped.stdout + skipped.stderr)
        self.assertIn("SKIPPED EXISTS", skipped.stdout)
        self.assertEqual(directives.read_bytes(), upgraded)

        forced = self.project_install(project, "--agents", "codex", "--force")
        self.assertEqual(forced.returncode, 0, forced.stdout + forced.stderr)
        self.assertEqual(directives.read_bytes(), upgraded.replace(b"`0.0.8`", b"`0.0.9`"))

    def test_failed_project_reinstall_preserves_previous_install(self):
        project, _ = self.project_with_existing_instructions()
        initial = self.project_install(project, "--agents", "codex")
        self.assertEqual(initial.returncode, 0, initial.stdout + initial.stderr)
        installed = project / ".agents" / "skills" / SKILL_NAME
        previous = self.snapshot(installed)
        previous_instructions = (project / "AGENTS.md").read_bytes()
        new_reference = Path("references/interrupted.md")
        new_content = "New reference\n"
        self.write_source_file(new_reference, new_content)

        inject_failure = dedent("""
            import runpy
            import shutil
            import sys
            from pathlib import Path

            copy_file = shutil.copyfile
            rename_path = Path.rename

            def copy_with_interrupt(source, destination, *args, **kwargs):
                if Path(source).name == "interrupted.md":
                    Path(destination).write_text("Incomplete copy", encoding="utf-8")
                    raise OSError("simulated copy failure")
                return copy_file(source, destination, *args, **kwargs)

            def rename_with_interrupt(source, destination):
                promoting = source.parent.name.startswith(".herdr-install-")
                backing_up = ".backup-" in Path(destination).name
                if fault == "promotion" and promoting:
                    raise OSError("simulated promotion failure")
                if fault == "interrupt before promotion" and promoting:
                    raise KeyboardInterrupt
                renamed = rename_path(source, destination)
                if (fault == "interrupt after backup" and backing_up
                        or fault == "interrupt after promotion" and promoting):
                    raise KeyboardInterrupt
                return renamed

            fault = sys.argv.pop(1)
            if fault == "copy":
                shutil.copyfile = copy_with_interrupt
            else:
                Path.rename = rename_with_interrupt
            sys.argv.pop(0)
            sys.path.insert(0, str(Path(sys.argv[0]).parent))
            runpy.run_path(sys.argv[0], run_name="__main__")
        """)
        for fault in (
            "copy", "promotion", "interrupt after backup", "interrupt before promotion",
            "interrupt after promotion",
        ):
            with self.subTest(fault=fault):
                failed = self.project_install(
                    project, "--agents", "codex", "--force",
                    runner=("-c", inject_failure, fault),
                )
                if fault.startswith("interrupt"):
                    self.assertEqual(failed.returncode, 130, failed.stdout + failed.stderr)
                    self.assertIn("Installation interrupted.", failed.stderr)
                else:
                    self.assertEqual(failed.returncode, 1, failed.stdout + failed.stderr)
                    self.assertIn(f"simulated {fault} failure", failed.stderr)
                active = self.snapshot(installed)
                backups = list((installed.parent.parent / ".skill-backups").glob(f"{SKILL_NAME}.backup-*"))
                if fault == "interrupt after promotion" and active != previous:
                    self.assertEqual(active, previous | {new_reference: sha256(new_content.encode()).hexdigest()})
                    self.assertEqual(len(backups), 1)
                    self.assertEqual(self.snapshot(backups[0]), previous)
                else:
                    self.assertEqual(active, previous)
                    self.assertEqual(backups, [])
                self.assertEqual(list(installed.parent.glob(".herdr-install-*")), [])
                self.assertEqual((project / "AGENTS.md").read_bytes(), previous_instructions)

    def test_project_migration_previews_then_preserves_existing_project_instructions(self):
        project, original = self.project_with_existing_instructions()
        relative_old = Path(".agents/skills") / LEGACY_NAME
        old = project / relative_old
        old.mkdir(parents=True)
        (old / "SKILL.md").write_text("# Legacy orchestrator\n")
        (old / "local.md").write_text("Local skill customization\n")
        old_backup = old.with_name(f"{LEGACY_NAME}.backup-20261201T130000Z")
        shutil.copytree(old, old_backup)
        (old_backup / "historical.md").write_text("Earlier backup\n")
        claude_old = project / ".claude" / "skills" / LEGACY_NAME
        claude_old.parent.mkdir(parents=True)
        claude_old.symlink_to(f"../../{relative_old}", target_is_directory=True)
        old_managed = f"""<!-- {LEGACY_NAME}:start -->
## Herdr worktree orchestration

Load `{LEGACY_NAME}` from `.agents/skills/{LEGACY_NAME}/`.
Keep this local line inside the block.
<!-- {LEGACY_NAME}:end -->
"""
        freeform = f"Free-form mention of `{LEGACY_NAME}`.\n"
        old_instructions = (original["AGENTS.md"] + old_managed + freeform).replace("\n", "\r\n").encode()
        (project / "AGENTS.md").write_bytes(old_instructions)
        (project / "CLAUDE.md").write_text(original["CLAUDE.md"] + "@AGENTS.md\n")
        claude_before = (project / "CLAUDE.md").read_bytes()
        self.write_source_file("docs/maintainer.md", "Local only\n")
        before = self.snapshot(project)

        blocked = self.project_install(project, "--force")
        self.assertEqual(blocked.returncode, 1, blocked.stdout + blocked.stderr)
        self.assertIn("migrate_skill.py", blocked.stderr)
        preview = self.run_installer("migrate_skill.py", "--repo", project, "--dry-run")
        self.assertEqual(preview.returncode, 0, preview.stdout + preview.stderr)
        self.assertIn(f"Retire: {old}", preview.stdout)
        self.assertIn(f"Update managed block: {project / 'AGENTS.md'}", preview.stdout)
        self.assertEqual(self.snapshot(project), before)
        self.assertTrue(claude_old.is_symlink())

        migrated = self.run_installer("migrate_skill.py", "--repo", project)
        self.assertEqual(migrated.returncode, 0, migrated.stdout + migrated.stderr)
        for path in (old, old_backup, claude_old):
            self.assertFalse(path.exists())
            self.assertFalse(path.is_symlink())
        for path in (old, claude_old):
            installed = path.with_name(SKILL_NAME)
            self.assertIn(f"name: {SKILL_NAME}", (installed / "SKILL.md").read_text())
            self.assertFalse((installed / "docs").exists())
        updated = (project / "AGENTS.md").read_bytes()
        self.assertIn(f"<!-- {SKILL_NAME}:start -->".encode(), updated)
        self.assertIn(f"`{SKILL_NAME}` from `.agents/skills/{SKILL_NAME}/`".encode(), updated)
        self.assertIn(b"Keep this local line inside the block.\r\n", updated)
        self.assertTrue(updated.endswith(freeform.replace("\n", "\r\n").encode()))
        self.assertEqual((project / "CLAUDE.md").read_bytes(), claude_before)
        backup_base = project / ".git" / LEGACY_NAME / "backups"
        backup, = backup_base.glob("rename-*")
        originals = backup / "originals"
        self.assertEqual((originals / relative_old / "local.md").read_text(), "Local skill customization\n")
        self.assertTrue((originals / claude_old.relative_to(project)).is_symlink())
        self.assertTrue((originals / old_backup.relative_to(project) / "historical.md").is_file())
        self.assertEqual((originals / "AGENTS.md").read_bytes(), old_instructions)
        self.assertTrue((backup / "migration-manifest.json").is_file())

        repeated = self.run_installer("migrate_skill.py", "--repo", project)
        self.assertEqual(repeated.returncode, 0, repeated.stdout + repeated.stderr)
        self.assertIn("No legacy installation", repeated.stdout)
        self.assertEqual(list(backup_base.glob("rename-*")), [backup])

    def test_user_wide_migration_keeps_standalone_skills_and_existing_canonical_copy(self):
        project, instructions = self.project_with_existing_instructions()
        home = self.root / "home"
        old = home / ".agents" / "skills" / LEGACY_NAME
        old.mkdir(parents=True)
        (old / "SKILL.md").write_text("# Legacy skill\n")
        canonical = old.with_name(SKILL_NAME)
        canonical.mkdir()
        (canonical / "SKILL.md").write_text(self.packaged_files["SKILL.md"])
        marker = canonical / "existing.md"
        marker.write_text("Keep this canonical copy\n")
        departments_before = {}
        for agent in (".agents", ".claude"):
            for role in range(8):
                department = home / agent / "skills" / f"studio-role-{role}" / "SKILL.md"
                department.parent.mkdir(parents=True)
                department.write_text(f"R{role}\n")
                departments_before[department] = department.read_bytes()

        blocked = self.run_installer("install_team.py", "--home", home, "--replace")
        self.assertEqual(blocked.returncode, 1, blocked.stdout + blocked.stderr)
        self.assertIn("--scope global --dry-run", blocked.stderr)
        migrated = self.run_installer("migrate_skill.py", "--repo", project, "--scope", "global", "--home", str(home))
        self.assertEqual(migrated.returncode, 0, migrated.stdout + migrated.stderr)
        self.assertFalse(old.exists())
        self.assertEqual(marker.read_text(), "Keep this canonical copy\n")
        self.assertFalse((home / ".claude" / "skills" / SKILL_NAME).exists())
        self.assertEqual({path: path.read_bytes() for path in departments_before}, departments_before)
        self.assertEqual({name: (project / name).read_text() for name in instructions}, instructions)

    def test_migration_archives_edit_made_immediately_before_retirement(self):
        project, _ = self.project_with_existing_instructions()
        old = project / ".agents" / "skills" / LEGACY_NAME
        old.mkdir(parents=True)
        (old / "SKILL.md").write_text("# legacy\n")
        (old / "custom.md").write_text("Before staging\n")
        original_inode = old.stat().st_ino
        edit = dedent("""
            import runpy
            import sys
            from pathlib import Path

            script, old = sys.argv[1:3]
            sys.path.insert(0, str(Path(script).parent))
            sys.argv = [script, *sys.argv[3:]]
            rename = Path.rename

            def edit_then_retire(source, destination):
                if source == Path(old):
                    (source / "custom.md").write_text("Edited immediately before retirement\\n")
                return rename(source, destination)

            Path.rename = edit_then_retire
            runpy.run_path(script, run_name="__main__")
        """)
        result = subprocess.run(
            [sys.executable, "-B", "-c", edit, str(self.source / "scripts/migrate_skill.py"), str(old),
             "--repo", str(project), "--agents", "codex"],
            cwd=self.source, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(old.exists())
        backup, = (project / ".git" / LEGACY_NAME / "backups").glob("rename-*")
        archived = backup / "originals" / old.relative_to(project)
        self.assertEqual(archived.stat().st_ino, original_inode)
        self.assertEqual((archived / "custom.md").read_text(), "Edited immediately before retirement\n")

    def test_migration_failure_rolls_back_all_changed_paths(self):
        project, _ = self.project_with_existing_instructions()
        for agent in (".agents", ".claude"):
            old = project / agent / "skills" / LEGACY_NAME
            old.mkdir(parents=True)
            (old / "SKILL.md").write_text(f"# Legacy {agent}\n")
        agent_rules = project / "AGENTS.md"
        claude_rules = project / "CLAUDE.md"
        for instructions in (agent_rules, claude_rules):
            instructions.write_text(f"<!-- {LEGACY_NAME}:start -->\n`{LEGACY_NAME}`\n<!-- {LEGACY_NAME}:end -->\n")
        original = {path: path.read_bytes() for path in (agent_rules, claude_rules)}
        fault = dedent("""
            import runpy
            import sys
            from pathlib import Path
            path = sys.argv.pop(1)
            sys.path.insert(0, str(Path(path).parent))
            sys.argv[0] = path
            replace = Path.replace

            def fail_after_first_write(source, destination):
                if destination.name == "CLAUDE.md":
                    raise OSError("injected instruction write failure")
                return replace(source, destination)

            Path.replace = fail_after_first_write
            runpy.run_path(path, run_name="__main__")
        """)
        result = subprocess.run(
            [sys.executable, "-B", "-c", fault, str(self.source / "scripts/migrate_skill.py"), "--repo", str(project)],
            cwd=self.source, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("Migration rolled back.", result.stderr)
        self.assertIn("injected instruction write failure", result.stderr)
        for agent in (".agents", ".claude"):
            parent = project / agent / "skills"
            self.assertEqual((parent / LEGACY_NAME / "SKILL.md").read_text(), f"# Legacy {agent}\n")
            self.assertFalse((parent / SKILL_NAME).exists())
        self.assertEqual({path: path.read_bytes() for path in original}, original)
        backup_base = project / ".git" / LEGACY_NAME / "backups"
        self.assertEqual(len(list(backup_base.glob("rename-*"))), 1)
