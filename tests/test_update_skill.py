import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from scripts import skill_installation, update_skill


REPOSITORY = "EzyTeamG/herdr-worktree-orchestrator"
CANONICAL_REPOSITORY = "EzyTeamG/Agent-Worktree-Orchestrator"
RELEASE = {
    "tag": "0.1.0",
    "url": "https://github.com/EzyTeamG/herdr-worktree-orchestrator/releases/tag/0.1.0",
    "body": "Add approval-gated updates.",
    "published_at": "2026-11-30T09:00:00Z",
}

START = b"<!-- agent-worktree-orchestrator:start -->"
END = b"<!-- agent-worktree-orchestrator:end -->"
MANAGED = START + b"\r\n## Agent worktree orchestration\r\nOld managed guidance.\r\n" + END
RELEASE_TEMPLATE = START + b"\n## Agent worktree orchestration\nApply the updated release guidance.\n" + END + b"\n"


def make_install(root, agent, version="0.0.2", skill=update_skill.SKILL_NAME):
    _, path = update_skill.selected_installs(root, agent, "project", skill)[0]
    path.mkdir(parents=True)
    (path / "SKILL.md").write_text(f"# {version}\n", encoding="utf-8")
    (path / update_skill.RELEASE_MARKER).write_text(
        f"{REPOSITORY}@{version}\n", encoding="utf-8"
    )
    return path


class UpdateSkillTests(unittest.TestCase):
    def test_release_marker_without_skill_file_is_not_current(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _, path = update_skill.selected_installs(root, "codex", "project")[0]
            path.mkdir(parents=True)
            (path / update_skill.RELEASE_MARKER).write_text(
                f"{REPOSITORY}@0.1.0\n", encoding="utf-8"
            )

            self.assertFalse(update_skill.is_current([("codex", path)], REPOSITORY, "0.1.0"))
            self.assertEqual(update_skill.current_version([("codex", path)], REPOSITORY), "unrecorded")

    def test_check_only_shows_release_details_without_installing(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            root.mkdir(exist_ok=True)
            make_install(root, "codex")
            make_install(root, "claude")
            instructions = root / "AGENTS.md"
            instructions.write_bytes(MANAGED)
            log_path = root / ".git-metadata" / "update-check.json"
            output = io.StringIO()

            with (
                patch.object(update_skill, "project_root", return_value=root),
                patch.object(update_skill, "update_log_path", return_value=log_path),
                patch.object(update_skill, "latest_stable_release", return_value=RELEASE),
                patch.object(update_skill, "skills_cli_base") as cli_base,
                redirect_stdout(output),
            ):
                status = update_skill.main(
                    ["--repo", str(root), "--scope", "project", "--check-only"]
                )

            self.assertEqual(status, 0)
            self.assertIn("Current version: 0.0.2", output.getvalue())
            self.assertIn("Latest stable version: 0.1.0", output.getvalue())
            self.assertIn("Add approval-gated updates.", output.getvalue())
            self.assertIn("No skill files were changed", output.getvalue())
            self.assertEqual(instructions.read_bytes(), MANAGED)
            cli_base.assert_not_called()

    def test_noninteractive_check_requires_approval_before_cli(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_install(root, "codex")
            make_install(root, "claude")
            log_path = root / ".git-metadata" / "update-check.json"
            output = io.StringIO()

            with (
                patch.object(update_skill, "project_root", return_value=root),
                patch.object(update_skill, "update_log_path", return_value=log_path),
                patch.object(update_skill, "latest_stable_release", return_value=RELEASE),
                patch.object(update_skill, "skills_cli_base") as cli_base,
                patch.object(update_skill.sys, "stdin", io.StringIO("")),
                redirect_stdout(output),
            ):
                status = update_skill.main(["--repo", str(root)])

            self.assertEqual(status, 0)
            self.assertIn("Approval is required", output.getvalue())
            self.assertIn("--approved-version 0.1.0", output.getvalue())
            cli_base.assert_not_called()

    def test_approved_update_uses_skills_cli_and_keeps_backup(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            git_dir = root / ".git-metadata"
            git_dir.mkdir()
            old = make_install(root, "codex")
            prefix = "# Project rules\r\nUse the existing test runner.\r\n\r\n".encode()
            suffix = "\r\n\r\n## تعليمات المشروع\r\nKeep the project gate.\r\n".encode()
            original_instructions = prefix + MANAGED + suffix
            agents_file = root / "AGENTS.md"
            agents_file.write_bytes(original_instructions)
            claude_file = root / "CLAUDE.md"
            claude_instructions = b"# Custom Claude instructions\r\n\r\n@AGENTS.md\r\n"
            claude_file.write_bytes(claude_instructions)
            (root / "skills-lock.json").write_text("old lock\n", encoding="utf-8")
            log_path = git_dir / "update-check.json"

            def run_cli(command, cwd, check, timeout):
                backup_paths = list((git_dir / update_skill.BACKUP_ROOT_PATH).glob("*"))
                self.assertEqual(cwd, str(root))
                self.assertTrue(backup_paths)
                self.assertEqual(
                    (backup_paths[0] / "installs" / "codex" / "SKILL.md").read_text(),
                    "# 0.0.2\n",
                )
                self.assertFalse(old.exists())
                self.assertEqual(agents_file.read_bytes(), original_instructions)
                self.assertIn(f"{CANONICAL_REPOSITORY}@0.1.0", command)
                self.assertEqual(command[command.index("--skill") + 1], update_skill.SKILL_NAME)
                self.assertIn("--copy", command)
                self.assertIn("--yes", command)
                self.assertNotIn("install_project.py", " ".join(command))
                old.mkdir(parents=True)
                (old / "SKILL.md").write_text("# 0.1.0\n", encoding="utf-8")
                (old / "assets").mkdir()
                (old / "assets" / "AGENTS_ORCHESTRATION_SNIPPET.md").write_bytes(RELEASE_TEMPLATE)
                return SimpleNamespace(returncode=0)

            with (
                patch.object(update_skill, "latest_stable_release", return_value=RELEASE),
                patch.object(skill_installation, "git_directory", return_value=git_dir),
                patch.object(update_skill, "skills_cli_base", return_value=["skills"]),
                patch.object(update_skill.subprocess, "run", side_effect=run_cli),
                patch.object(update_skill, "save_update_log"),
            ):
                status = update_skill.apply_approved_release(
                    root, "codex", "project", CANONICAL_REPOSITORY, "0.1.0", log_path
                )

            self.assertEqual(status, 0)
            self.assertEqual(
                (old / update_skill.RELEASE_MARKER).read_text(),
                f"{CANONICAL_REPOSITORY}@0.1.0\n",
            )
            actual_instructions = agents_file.read_bytes()
            self.assertTrue(actual_instructions.startswith(prefix + START + b"\r\n"))
            self.assertTrue(actual_instructions.endswith(END + suffix))
            self.assertNotIn(b"\n", actual_instructions.replace(b"\r\n", b""))
            self.assertIn(b"AWO instructions version: `0.1.0`", actual_instructions)
            self.assertIn(b"Apply the updated release guidance.", actual_instructions)
            self.assertNotIn(b"Old managed guidance.", actual_instructions)
            self.assertEqual(claude_file.read_bytes(), claude_instructions)
            self.assertEqual((root / "skills-lock.json").read_text(), "old lock\n")
            backup_dirs = list((git_dir / update_skill.BACKUP_ROOT_PATH).glob("*"))
            self.assertEqual(len(backup_dirs), 1)
            manifest = json.loads((backup_dirs[0] / "backup-manifest.json").read_text())
            self.assertEqual(manifest["project_instructions"], "AGENTS.md")
            self.assertEqual((backup_dirs[0] / "AGENTS.md").read_bytes(), original_instructions)

    def test_missing_or_unlinked_project_instructions_are_not_created_by_update(self):
        original = b"# User-owned instructions\nUse the existing runner.\n"
        for kind in ("missing", "unmanaged", "symlink", "directory"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                git_dir = root / ".git-metadata"
                git_dir.mkdir()
                skill = make_install(root, "codex")
                instructions = root / "AGENTS.md"
                external_instructions = root / "shared-instructions.md"
                if kind == "unmanaged":
                    instructions.write_bytes(original)
                elif kind == "symlink":
                    external_instructions.write_bytes(MANAGED)
                    instructions.symlink_to(external_instructions.name)
                elif kind == "directory":
                    instructions.mkdir()

                def install(_command, **_kwargs):
                    skill.mkdir(parents=True)
                    (skill / "SKILL.md").write_text("# Upgraded skill\n", encoding="utf-8")
                    return SimpleNamespace(returncode=0)

                with (
                    patch.object(update_skill, "latest_stable_release", return_value=RELEASE),
                    patch.object(skill_installation, "git_directory", return_value=git_dir),
                    patch.object(update_skill, "skills_cli_base", return_value=["skills"]),
                    patch.object(update_skill.subprocess, "run", side_effect=install),
                ):
                    status = update_skill.apply_approved_release(
                        root, "codex", "project", CANONICAL_REPOSITORY, "0.1.0", git_dir / "update-check.json"
                    )

                self.assertEqual(status, 0)
                self.assertEqual(update_skill.installed_release(skill, CANONICAL_REPOSITORY), "0.1.0")
                if kind == "missing":
                    self.assertFalse(instructions.exists())
                elif kind == "unmanaged":
                    self.assertEqual(instructions.read_bytes(), original)
                elif kind == "symlink":
                    self.assertEqual(instructions.readlink(), Path(external_instructions.name))
                    self.assertEqual(external_instructions.read_bytes(), MANAGED)
                else:
                    self.assertTrue(instructions.is_dir())

    def test_global_update_leaves_linked_project_instructions_untouched(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "project"
            git_dir = root / ".git-metadata"
            git_dir.mkdir(parents=True)
            home = Path(temporary) / "home"
            skill = home / ".agents" / "skills" / update_skill.SKILL_NAME
            instructions = root / "AGENTS.md"
            instructions.write_bytes(MANAGED)

            def install(command, **_kwargs):
                self.assertIn("--global", command)
                skill.mkdir(parents=True)
                (skill / "SKILL.md").write_text("# Upgraded global skill\n", encoding="utf-8")
                return SimpleNamespace(returncode=0)

            with (
                patch.object(update_skill.Path, "home", return_value=home),
                patch.object(update_skill, "latest_stable_release", return_value=RELEASE),
                patch.object(skill_installation, "git_directory", return_value=git_dir),
                patch.object(update_skill, "skills_cli_base", return_value=["skills"]),
                patch.object(update_skill.subprocess, "run", side_effect=install),
            ):
                status = update_skill.apply_approved_release(
                    root, "codex", "global", CANONICAL_REPOSITORY, "0.1.0", git_dir / "update-check.json"
                )

            self.assertEqual(status, 0)
            self.assertEqual(instructions.read_bytes(), MANAGED)

    def test_release_instruction_failure_restores_linked_update(self):
        for template in (None, RELEASE_TEMPLATE + b"Unmanaged appended instructions\n"):
            with self.subTest(template=template), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                git_dir = root / ".git-metadata"
                git_dir.mkdir()
                skill = make_install(root, "codex")
                instructions = root / "AGENTS.md"
                instructions.write_bytes(MANAGED)
                lock_file = root / "skills-lock.json"
                lock_file.write_bytes(b"Original lock\n")

                def install(_command, **_kwargs):
                    skill.mkdir(parents=True)
                    (skill / "SKILL.md").write_text("# Upgraded skill\n", encoding="utf-8")
                    lock_file.write_bytes(b"New lock\n")
                    if template is not None:
                        (skill / "assets").mkdir()
                        (skill / "assets" / "AGENTS_ORCHESTRATION_SNIPPET.md").write_bytes(template)
                    return SimpleNamespace(returncode=0)

                with (
                    patch.object(update_skill, "latest_stable_release", return_value=RELEASE),
                    patch.object(skill_installation, "git_directory", return_value=git_dir),
                    patch.object(update_skill, "skills_cli_base", return_value=["skills"]),
                    patch.object(update_skill.subprocess, "run", side_effect=install),
                ):
                    with self.assertRaisesRegex(update_skill.UpdateError, "previous installation was restored"):
                        update_skill.apply_approved_release(
                            root, "codex", "project", CANONICAL_REPOSITORY, "0.1.0", git_dir / "update-check.json"
                        )

                self.assertEqual((skill / "SKILL.md").read_text(), "# 0.0.2\n")
                self.assertEqual(update_skill.installed_release(skill, CANONICAL_REPOSITORY), "0.0.2")
                self.assertEqual(instructions.read_bytes(), MANAGED)
                self.assertEqual(lock_file.read_bytes(), b"Original lock\n")

    def test_approved_update_without_skills_fetches_the_exact_git_tag(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            source = base / "upstream"
            root = base / "project"
            for path in (source, root):
                subprocess.run(["git", "init", "-q", str(path)], check=True)

            def git(*args):
                subprocess.run(["git", "-C", str(source), *args], check=True, capture_output=True)

            git("config", "user.name", "Release fixture")
            git("config", "user.email", "release@example.invalid")
            git("config", "commit.gpgsign", "false")
            (source / "SKILL.md").write_text("# exact release\n", encoding="utf-8")
            (source / "assets").mkdir()
            (source / "assets" / "AGENTS_ORCHESTRATION_SNIPPET.md").write_bytes(RELEASE_TEMPLATE)
            script = source / "scripts" / "install_project.py"
            script.parent.mkdir()
            script.write_text("raise RuntimeError('A downloaded installer must never run')\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-m", "Approved release")
            git("tag", "-a", "0.1.0", "-m", "Approved release")
            (source / "SKILL.md").write_text("# newer branch content\n", encoding="utf-8")
            git("commit", "-am", "Later changes")
            git("branch", "0.1.0")  # A same-named branch must lose to refs/tags/0.1.0.
            installed = make_install(root, "codex")
            claude = make_install(root, "claude")
            (root / "AGENTS.md").write_bytes(MANAGED)
            lock = root / "skills-lock.json"
            lock.write_text("existing lock\n", encoding="utf-8")
            log = root / ".git" / update_skill.UPDATE_LOG_PATH

            with (
                patch.dict(os.environ, {
                    "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{source}.insteadOf",
                    "GIT_CONFIG_VALUE_0": f"https://github.com/{CANONICAL_REPOSITORY}.git",
                }),
                patch.object(update_skill, "latest_stable_release", return_value=RELEASE),
                patch.object(skill_installation.shutil, "which", return_value=None) as which,
            ):
                result = update_skill.apply_approved_release(
                    root, "codex", "project", CANONICAL_REPOSITORY, "0.1.0", log,
                )

            self.assertEqual(result, 0)
            which.assert_called_once_with("skills")
            self.assertEqual((installed / "SKILL.md").read_text(), "# exact release\n")
            self.assertEqual((claude / "SKILL.md").read_text(), "# 0.0.2\n")
            self.assertEqual((installed / update_skill.RELEASE_MARKER).read_text(), f"{CANONICAL_REPOSITORY}@0.1.0\n")
            self.assertFalse((installed / ".git").exists())
            self.assertIn(b"Apply the updated release guidance.", (root / "AGENTS.md").read_bytes())
            self.assertIn(b"AWO instructions version: `0.1.0`", (root / "AGENTS.md").read_bytes())
            self.assertEqual(lock.read_text(), "existing lock\n")
            backups = list((root / ".git" / update_skill.BACKUP_ROOT_PATH).glob("*/installs/codex/SKILL.md"))
            self.assertEqual([path.read_text() for path in backups], ["# 0.0.2\n"])

    def test_use_npx_is_explicit_and_reports_when_unavailable(self):
        with patch.object(skill_installation.shutil, "which", side_effect={"skills": None, "npx": "/bin/npx"}.get) as which:
            self.assertIsNone(update_skill.skills_cli_base())
            which.assert_called_once_with("skills")
            self.assertEqual(update_skill.skills_cli_base(use_npx=True), ["/bin/npx", "--yes", "skills"])
        with patch.object(skill_installation.shutil, "which", return_value=None):
            with self.assertRaisesRegex(update_skill.UpdateError, "--use-npx option requires npx"):
                update_skill.skills_cli_base(use_npx=True)

    def test_cli_failure_restores_installation_and_lockfile(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            git_dir = root / ".git-metadata"
            git_dir.mkdir()
            old = make_install(root, "codex")
            (old / "custom.txt").write_text("keep me\n", encoding="utf-8")
            lock_path = root / "skills-lock.json"
            lock_path.write_text("old lock\n", encoding="utf-8")
            log_path = git_dir / "update-check.json"

            def fail_cli(command, **kwargs):
                old.mkdir(parents=True)
                (old / "partial.txt").write_text("partial\n", encoding="utf-8")
                lock_path.write_text("partial lock\n", encoding="utf-8")
                return SimpleNamespace(returncode=7)

            with (
                patch.object(update_skill, "latest_stable_release", return_value=RELEASE),
                patch.object(skill_installation, "git_directory", return_value=git_dir),
                patch.object(update_skill, "skills_cli_base", return_value=["skills"]),
                patch.object(update_skill.subprocess, "run", side_effect=fail_cli),
                patch.object(update_skill, "save_update_log"),
            ):
                with self.assertRaisesRegex(update_skill.UpdateError, "previous installation was restored"):
                    update_skill.apply_approved_release(
                        root, "codex", "project", REPOSITORY, "0.1.0", log_path
                    )

            self.assertTrue((old / "custom.txt").is_file())
            self.assertFalse((old / "partial.txt").exists())
            self.assertEqual(lock_path.read_text(), "old lock\n")
            backup_dirs = list((git_dir / update_skill.BACKUP_ROOT_PATH).glob("*"))
            self.assertEqual(len(backup_dirs), 1)
            self.assertTrue((backup_dirs[0] / "installs" / "codex" / "custom.txt").is_file())

    def test_approval_for_a_stale_tag_does_not_run_cli(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            log_path = root / "update-check.json"
            output = io.StringIO()
            with (
                patch.object(update_skill, "latest_stable_release", return_value=RELEASE),
                patch.object(update_skill, "save_update_log"),
                patch.object(update_skill, "skills_cli_base") as cli_base,
                redirect_stdout(output),
            ):
                status = update_skill.apply_approved_release(
                    root, "codex", "project", REPOSITORY, "0.0.2", log_path
                )

            self.assertEqual(status, 2)
            self.assertIn("no files were changed", output.getvalue())
            cli_base.assert_not_called()

    def test_global_scope_adds_global_flag(self):
        command = update_skill.skills_add_command(
            REPOSITORY, "0.1.0", "both", "global", cli_base=["skills"]
        )
        self.assertIn("--global", command)
        self.assertEqual(command.count("--agent"), 2)

    def test_global_backup_restores_skill_and_global_skills_lock(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "project"
            root.mkdir()
            git_dir = root / ".git-metadata"
            git_dir.mkdir()
            fake_home = Path(temporary) / "home"
            skill = fake_home / ".agents" / "skills" / update_skill.SKILL_NAME
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text("# previous global skill\n", encoding="utf-8")
            lock_path = fake_home / ".agents" / ".skill-lock.json"
            lock_path.write_text("previous global lock\n", encoding="utf-8")

            with (
                patch.object(update_skill.Path, "home", return_value=fake_home),
                patch.object(skill_installation, "git_directory", return_value=git_dir),
            ):
                installs = update_skill.selected_installs(root, "codex", "global")
                backup_root, states, lock_state = update_skill.backup_installs(
                    root, installs, REPOSITORY, "0.1.0", "global"
                )
                update_skill.remove_path(skill)
                lock_path.write_text("changed global lock\n", encoding="utf-8")
                update_skill.restore_backup(
                    root, backup_root, installs, states, "global", lock_state
                )

            self.assertEqual((skill / "SKILL.md").read_text(), "# previous global skill\n")
            self.assertEqual(lock_path.read_text(), "previous global lock\n")


    def test_legacy_stable_release_still_checks_existing_legacy_copy(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            git_dir = root / ".git-metadata"
            git_dir.mkdir()
            old = make_install(root, "codex", "0.0.5", skill=update_skill.LEGACY_SKILL_NAME)
            release = {**RELEASE, "tag": "0.0.5"}
            output = io.StringIO()
            with (
                patch.object(update_skill, "project_root", return_value=root),
                patch.object(update_skill, "git_directory", return_value=git_dir),
                patch.object(update_skill, "latest_stable_release", return_value=release),
                patch.object(update_skill, "skills_cli_base") as cli_base,
                redirect_stdout(output),
            ):
                status = update_skill.main(["--repo", str(root), "--agents", "codex", "--check-only"])

            self.assertEqual(status, 0)
            self.assertIn("Up to date with latest stable release 0.0.5", output.getvalue())
            self.assertTrue(old.is_dir())
            self.assertTrue((git_dir / update_skill.UPDATE_LOG_PATH).is_file())
            cli_base.assert_not_called()

    def test_approved_legacy_update_keeps_legacy_selector_and_no_duplicate(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            git_dir = root / ".git-metadata"
            git_dir.mkdir()
            old = make_install(root, "codex", "0.0.4", skill=update_skill.LEGACY_SKILL_NAME)

            def run_cli(command, **kwargs):
                self.assertEqual(command[command.index("--skill") + 1], update_skill.LEGACY_SKILL_NAME)
                old.mkdir(parents=True)
                (old / "SKILL.md").write_text("# 0.0.5\n")
                return SimpleNamespace(returncode=0)

            with (
                patch.object(skill_installation, "git_directory", return_value=git_dir),
                patch.object(update_skill, "latest_stable_release", return_value={**RELEASE, "tag": "0.0.5"}),
                patch.object(update_skill, "skills_cli_base", return_value=["skills"]),
                patch.object(update_skill.subprocess, "run", side_effect=run_cli),
            ):
                status = update_skill.apply_approved_release(
                    root, "codex", "project", REPOSITORY, "0.0.5", git_dir / update_skill.UPDATE_LOG_PATH
                )

            self.assertEqual(status, 0)
            self.assertEqual((old / update_skill.RELEASE_MARKER).read_text(), f"{REPOSITORY}@0.0.5\n")
            self.assertFalse(old.with_name(update_skill.SKILL_NAME).exists())

    def test_renamed_release_guides_legacy_users_to_migration_before_approval(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            old = make_install(root, "codex", "0.0.5", skill=update_skill.LEGACY_SKILL_NAME)
            log_path = root / ".git-metadata" / "update-check.json"
            output = io.StringIO()
            with (
                patch.object(update_skill, "project_root", return_value=root),
                patch.object(update_skill, "update_log_path", return_value=log_path),
                patch.object(update_skill, "latest_stable_release", return_value=RELEASE),
                patch.object(update_skill, "skills_cli_base") as cli_base,
                redirect_stdout(output),
            ):
                status = update_skill.main(["--repo", str(root), "--agents", "codex", "--check-only"])
                with self.assertRaisesRegex(update_skill.UpdateError, "migrate_skill.py"):
                    update_skill.apply_approved_release(root, "codex", "project", REPOSITORY, "0.1.0", log_path)

            self.assertEqual(status, 0)
            self.assertIn("Current version: 0.0.5", output.getvalue())
            self.assertIn("migrate_skill.py", output.getvalue())
            self.assertTrue(old.is_dir())
            self.assertFalse(old.with_name(update_skill.SKILL_NAME).exists())
            cli_base.assert_not_called()

    def test_renamed_install_is_not_replaced_by_pre_rename_stable_release(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            current = make_install(root, "codex", "0.1.0")
            with (
                patch.object(update_skill, "latest_stable_release", return_value={**RELEASE, "tag": "0.0.5"}),
                patch.object(update_skill, "skills_cli_base") as cli_base,
            ):
                with self.assertRaisesRegex(update_skill.UpdateError, "publishes only the legacy skill selector"):
                    update_skill.apply_approved_release(
                        root, "codex", "project", REPOSITORY, "0.0.5", root / "update-check.json"
                    )

            self.assertEqual((current / update_skill.RELEASE_MARKER).read_text(), f"{REPOSITORY}@0.1.0\n")
            self.assertFalse(current.with_name(update_skill.LEGACY_SKILL_NAME).exists())
            cli_base.assert_not_called()


if __name__ == "__main__":
    unittest.main()
