#!/usr/bin/env python3
"""Migrate legacy skill installations from a trusted local checkout."""

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp

from install_project import (
    CURRENT_CAP, END, LEGACY_CAP, START, managed_block, read_instructions, write_instructions,
)
from install_team import LEGACY_NAME, NAME, SKILL_ROOT, stage_copy
from update_skill import AGENT_DIRS, BACKUP_ROOT_PATH, UpdateError, git_directory, project_root


OLD_BACKUP = re.compile(rf"{LEGACY_NAME}\.backup-\d{{8}}T\d{{6}}Z(?:-\d+)?")


def present(path):
    return path.exists() or path.is_symlink()


def file_identity(path):
    state = path.lstat()
    return state.st_dev, state.st_ino, state.st_mtime_ns


def canonical_skill(path):
    skill_file = path / "SKILL.md"
    if not skill_file.is_file():
        return False
    lines = skill_file.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return False
    return f"name: {NAME}" in lines[1:lines.index("---", 1)]


def managed_changes(root):
    changes = {}
    for name in ("AGENTS.md", "CLAUDE.md"):
        path = root / name
        original = read_instructions(path)
        block = managed_block(path, original)
        if block and block[0] == LEGACY_NAME:
            _, before, body, after = block
            body = (body.replace("## Herdr worktree orchestration", "## Agent worktree orchestration", 1)
                    .replace(f"`{LEGACY_NAME}`", f"`{NAME}`")
                    .replace(f"/skills/{LEGACY_NAME}/", f"/skills/{NAME}/")
                    .replace("or integrating Codex CLI / Claude Code CLI with Herdr,",
                             "or coordinating Codex CLI and Claude Code CLI,", 1)
                    .replace(LEGACY_CAP, CURRENT_CAP, 1))
            changes[path] = (original, before + START + body + END + after)
    return changes


def legacy_paths(parent):
    active = parent / LEGACY_NAME
    historical = sorted(path for path in parent.glob(f"{LEGACY_NAME}.backup-*")
                        if OLD_BACKUP.fullmatch(path.name) and (path.is_dir() or path.is_symlink()))
    return ([active] if present(active) else []) + historical


def migration_plan(target_root, agents, instructions):
    retire, install, verify, verify_unselected = [], [], [], []
    for agent, parts in AGENT_DIRS.items():
        parent = target_root.joinpath(*parts)
        legacy = legacy_paths(parent)
        active = parent / LEGACY_NAME
        if agents not in ("both", agent):
            if instructions and present(active):
                raise ValueError("Both agents use the managed project instructions. Re-run with --agents both.")
            other = parent / NAME
            if other.is_symlink() and canonical_skill(other):
                verify_unselected.append(other)
            continue
        current = parent / NAME
        if legacy:
            if parent.resolve() != parent:
                raise ValueError(f"Review the symlinked skill directory before migration: {parent}")
            if present(active) and not (active.is_dir() or active.is_symlink()):
                raise ValueError(f"The legacy skill location is occupied by a file: {active}")
            if any(path == SKILL_ROOT or SKILL_ROOT.is_relative_to(path) for path in legacy):
                raise ValueError("Run migration from a trusted checkout outside the legacy skill directory.")
            retire.extend(legacy)
        if present(current) and (legacy or instructions):
            if not canonical_skill(current):
                raise ValueError(f"Review the existing destination before migration: {current}")
            verify.append(current)
        elif present(active):
            install.append(current)
    if instructions and not (install or verify):
        raise ValueError("There is no selected project skill to link. Install the renamed project skill before migrating its instructions.")
    return retire, install, verify + verify_unselected


def same_filesystem_storage(parent):
    return parent.parent if parent.stat().st_dev == parent.parent.stat().st_dev else parent


def backup_migration(backup_base, target_root, retire, install, instructions):
    backup_base.mkdir(parents=True, exist_ok=True)
    backup = Path(mkdtemp(prefix="rename-", dir=backup_base))
    retired = {}
    local_backups = {}
    try:
        for path in retire:
            destination = backup / "originals" / path.relative_to(target_root)
            parent = path.parent
            if parent.stat().st_dev != backup.stat().st_dev:
                if parent not in local_backups:
                    local_backups[parent] = Path(mkdtemp(
                        prefix=".skill-migration-backup-", dir=same_filesystem_storage(parent),
                    ))
                destination = local_backups[parent] / path.name
            destination.parent.mkdir(parents=True, exist_ok=True)
            retired[path] = destination
        for path in instructions:
            destination = backup / "originals" / path.relative_to(target_root)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination, follow_symlinks=False)
        (backup / "migration-manifest.json").write_text(json.dumps({
            "target_root": str(target_root),
            "retired_skills": [str(path.relative_to(target_root)) for path in retire],
            "retired_skill_backups": {str(path.relative_to(target_root)): str(destination)
                                      for path, destination in retired.items()},
            "installed_skills": [str(path.relative_to(target_root)) for path in install],
            "updated_instructions": [str(path.relative_to(target_root)) for path in instructions],
        }, indent=2) + "\n", encoding="utf-8")
    except (OSError, KeyboardInterrupt):
        for directory in local_backups.values():
            directory.rmdir()
        shutil.rmtree(backup, ignore_errors=True)
        raise
    return backup, retired


def apply_migration(backup_base, target_root, retire, install, verify, instructions):
    with ExitStack() as cleanup:
        staging = {}
        for path in install:
            parent = path.parent
            if parent not in staging:
                staging[parent] = Path(cleanup.enter_context(TemporaryDirectory(
                    prefix=".skill-migration-", dir=same_filesystem_storage(parent),
                )))
        incoming = {path: staging[path.parent] / path.name for path in install}
        for staged in incoming.values():
            stage_copy(SKILL_ROOT, staged)
            if not canonical_skill(staged):
                raise ValueError(f"The staged distribution is missing the renamed skill: {staged}")
        before = {path: file_identity(path) for path in retire}
        staged_identities = {path: file_identity(staged) for path, staged in incoming.items()}
        backup, retired = backup_migration(backup_base, target_root, retire, install, instructions)
        print(f"Backup: {backup}")
        try:
            for path, (original, _) in instructions.items():
                if read_instructions(path) != original:
                    raise ValueError(f"Instructions changed during migration: {path}")
            for path, original in retired.items():
                if file_identity(path) != before[path]:
                    raise ValueError(f"The legacy skill changed during migration: {path}")
                # Keep the exact tree removed from discovery, including edits made during staging.
                path.rename(original)
            for path, staged in incoming.items():
                if present(path):
                    raise FileExistsError(f"The destination appeared during migration: {path}")
                staged.rename(path)
            for path in verify:
                if not canonical_skill(path):
                    raise ValueError(f"The existing renamed skill depends on a retired path: {path}")
            for path, (original, updated) in instructions.items():
                if read_instructions(path) != original:
                    raise ValueError(f"Instructions changed during migration: {path}")
                write_instructions(path, updated)
        except (OSError, ValueError, KeyboardInterrupt):
            for path, (original, updated) in instructions.items():
                if not path.is_symlink() and present(path) and read_instructions(path) == updated:
                    write_instructions(path, original)
            for path, staged in incoming.items():
                if not present(staged) and present(path) and file_identity(path) == staged_identities[path]:
                    path.rename(staged)
            for path, original in reversed(list(retired.items())):
                if present(original):
                    if present(path):
                        raise FileExistsError(f"Cannot restore {path}. The retained backup is at {backup}.")
                    original.rename(path)
            print("Migration rolled back.", file=sys.stderr)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path, help="Git project used for the backup")
    parser.add_argument("--scope", choices=("project", "global"), default="project")
    parser.add_argument("--agents", choices=("both", *AGENT_DIRS), default="both")
    parser.add_argument("--home", type=Path, help="Target home directory for global scope")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without writing")
    args = parser.parse_args()
    if args.home is not None and args.scope != "global":
        parser.error("--home can only be used with --scope global")
    try:
        if not canonical_skill(SKILL_ROOT):
            raise ValueError(f"The source must contain the renamed {NAME} skill: {SKILL_ROOT}")
        root = project_root(args.repo.expanduser().resolve())
        target_root = (args.home or Path.home()).expanduser().resolve() if args.scope == "global" else root
        instructions = managed_changes(root) if args.scope == "project" else {}
        retire, install, verify = migration_plan(target_root, args.agents, instructions)
        if not (retire or instructions):
            print("No legacy installation or managed instructions found in the selected scope.")
            return 0
        backup_base = git_directory(root) / BACKUP_ROOT_PATH
        if any(backup_base.resolve().is_relative_to(path) for path in retire):
            raise ValueError("Use a Git project outside the legacy skill directories to store the backup.")
        for operation, paths in (("Retire", retire), ("Install", install),
                                 ("Keep", verify), ("Update managed block", instructions)):
            for path in paths:
                print(f"{operation}: {path}")
        if args.dry_run:
            print(f"Backup location: {backup_base}")
            return 0
        apply_migration(backup_base, target_root, retire, install, verify, instructions)
        print("Migration complete. Start new agent sessions to load the renamed skill.")
        return 0
    except KeyboardInterrupt:
        print("Migration interrupted.", file=sys.stderr)
        return 130
    except (OSError, ValueError, subprocess.SubprocessError, UpdateError) as exc:
        print(f"Migration error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
