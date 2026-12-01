from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest


REPOSITORY = Path(__file__).resolve().parents[1]
SKILL_NAME = "herdr-worktree-orchestrator"


class InstallerTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "source"
        shutil.copytree(REPOSITORY / "scripts", self.source / "scripts")

        self.packaged_files = {
            "SKILL.md": "# Orchestrator\n",
            "references/guide.md": "# Reference\n",
            "references/example/docs/guide.md": "# Nested reference\n",
        }
        for path, content in self.packaged_files.items():
            self.write_source_file(path, content)
        self.write_source_file("docs/local-only.md", "Private fixture marker\n")
        for role in range(7):
            self.write_source_file(f"assets/team-skills/studio-role-{role}.md", f"# Role {role}\n")

    def write_source_file(self, path, content):
        file = self.source / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")

    def check_install(self, script, option, destination):
        result = subprocess.run(
            [sys.executable, "-B", str(self.source / "scripts" / script), option, str(destination)],
            cwd=self.source,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for agent in (".agents", ".claude"):
            with self.subTest(agent=agent):
                installed = destination / agent / "skills" / SKILL_NAME
                for path, content in self.packaged_files.items():
                    self.assertEqual((installed / path).read_text(encoding="utf-8"), content)
                self.assertFalse((installed / "docs" / "local-only.md").exists())
                self.assertFalse((installed / "docs").exists())

    def test_project_install_excludes_local_docs(self):
        project = self.root / "project"
        subprocess.run(["git", "init", "--quiet", str(project)], cwd=self.root, check=True, timeout=30)
        self.check_install("install_project.py", "--repo", project)

    def test_team_install_excludes_local_docs(self):
        self.check_install("install_team.py", "--home", self.root / "home")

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
        return project, instructions

    def project_install(self, project, *arguments, runner=()):
        return subprocess.run(
            [
                sys.executable, "-B", *runner, str(self.source / "scripts/install_project.py"),
                "--repo", str(project), "--link-instructions", *arguments,
            ],
            cwd=self.source,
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
        self.assertEqual(linked_instructions["AGENTS.md"].count("<!-- herdr-worktree-orchestrator:start -->"), 1)
        self.assertEqual(linked_instructions["CLAUDE.md"].count("@AGENTS.md"), 1)
        previous = {path: self.snapshot(path) for path in installed}

        self.write_source_file("SKILL.md", "# Updated orchestrator\n")
        updated = self.project_install(project, "--force")
        self.assertEqual(updated.returncode, 0, updated.stdout + updated.stderr)

        for path in installed:
            self.assertEqual((path / "SKILL.md").read_text(encoding="utf-8"), "# Updated orchestrator\n")
            backups = list(path.parent.glob(f"{SKILL_NAME}.backup-*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(self.snapshot(backups[0]), previous[path])
        for name, content in linked_instructions.items():
            self.assertEqual((project / name).read_text(encoding="utf-8"), content)

    def test_failed_project_reinstall_preserves_previous_install(self):
        project, _ = self.project_with_existing_instructions()
        initial = self.project_install(project, "--agents", "codex")
        self.assertEqual(initial.returncode, 0, initial.stdout + initial.stderr)
        installed = project / ".agents" / "skills" / SKILL_NAME
        previous = self.snapshot(installed)
        previous_instructions = (project / "AGENTS.md").read_bytes()
        self.write_source_file("references/interrupted.md", "New reference\n")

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
                if source.parent.name.startswith(".herdr-install-"):
                    raise OSError("simulated promotion failure")
                return rename_path(source, destination)

            fault = sys.argv.pop(1)
            if fault == "copy":
                shutil.copyfile = copy_with_interrupt
            elif fault == "promotion":
                Path.rename = rename_with_interrupt
            sys.argv.pop(0)
            runpy.run_path(sys.argv[0], run_name="__main__")
        """)
        for fault in ("copy", "promotion"):
            with self.subTest(fault=fault):
                failed = self.project_install(
                    project, "--agents", "codex", "--force",
                    runner=("-c", inject_failure, fault),
                )
                self.assertEqual(failed.returncode, 1, failed.stdout + failed.stderr)
                self.assertIn(f"simulated {fault} failure", failed.stderr)
                self.assertEqual(self.snapshot(installed), previous)
                self.assertEqual(list(installed.parent.glob(".herdr-install-*")), [])
                self.assertEqual((project / "AGENTS.md").read_bytes(), previous_instructions)
