import io
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from scripts import update_skill


REPOSITORY = "EzyTeamG/herdr-worktree-orchestrator"
RELEASE = {
    "tag": "0.1.0",
    "url": "https://github.com/EzyTeamG/herdr-worktree-orchestrator/releases/tag/0.1.0",
    "body": "Add approval-gated updates.",
    "published_at": "2026-11-30T09:00:00Z",
}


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
                self.assertIn(f"{REPOSITORY}@0.1.0", command)
                self.assertEqual(command[command.index("--skill") + 1], update_skill.SKILL_NAME)
                self.assertIn("--copy", command)
                self.assertIn("--yes", command)
                self.assertNotIn("install_project.py", " ".join(command))
                old.mkdir(parents=True)
                (old / "SKILL.md").write_text("# 0.1.0\n", encoding="utf-8")
                return SimpleNamespace(returncode=0)

            with (
                patch.object(update_skill, "latest_stable_release", return_value=RELEASE),
                patch.object(update_skill, "git_directory", return_value=git_dir),
                patch.object(update_skill, "skills_cli_base", return_value=["skills"]),
                patch.object(update_skill.subprocess, "run", side_effect=run_cli),
                patch.object(update_skill, "save_update_log"),
            ):
                status = update_skill.apply_approved_release(
                    root, "codex", "project", REPOSITORY, "0.1.0", log_path
                )

            self.assertEqual(status, 0)
            self.assertEqual(
                (old / update_skill.RELEASE_MARKER).read_text(),
                f"{REPOSITORY}@0.1.0\n",
            )
            self.assertEqual((root / "skills-lock.json").read_text(), "old lock\n")
            backup_dirs = list((git_dir / update_skill.BACKUP_ROOT_PATH).glob("*"))
            self.assertEqual(len(backup_dirs), 1)
            self.assertTrue((backup_dirs[0] / "backup-manifest.json").is_file())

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
                patch.object(update_skill, "git_directory", return_value=git_dir),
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
                patch.object(update_skill, "git_directory", return_value=git_dir),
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
                patch.object(update_skill, "git_directory", return_value=git_dir),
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
