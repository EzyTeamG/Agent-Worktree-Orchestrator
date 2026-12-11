"""Shared commands, install locations, and recovery for project skill transactions."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess

DEFAULT_REPOSITORY = "EzyTeamG/Agent-Worktree-Orchestrator"
BACKUP_ROOT_PATH = "herdr-worktree-orchestrator/backups"
AGENT_DIRS = {
    "codex": (".agents", "skills"),
    "claude": (".claude", "skills"),
}
CLI_AGENTS = {"codex": "codex", "claude": "claude-code"}


class InstallationError(Exception):
    """An expected skill installation error."""


def skills_cli_base(*, use_npx=False):
    if use_npx:
        npx = shutil.which("npx")
        if npx is None:
            raise InstallationError("The --use-npx option requires npx on PATH.")
        return [npx, "--yes", "skills"]
    skills = shutil.which("skills")
    return [skills] if skills else None


def skills_command(cli_base, source, skill, agents, scope):
    command = [*cli_base, "add", source, "--skill", skill]
    for agent in agents:
        command.extend(["--agent", CLI_AGENTS[agent]])
    command.extend(["--copy", "--yes"])
    if scope == "global":
        command.append("--global")
    return command


def run_skills(command, root):
    result = subprocess.run(command, cwd=str(root), check=False, timeout=600)
    if result.returncode:
        raise InstallationError(f"Skills CLI exited with status {result.returncode}.")


def verify_skill(path):
    entry = path / "SKILL.md"
    if path.is_symlink() or not path.is_dir() or entry.is_symlink() or not entry.is_file():
        raise InstallationError(f"Expected a copied skill with a regular SKILL.md at {path}.")


def git_directory(root):
    result = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--absolute-git-dir"],
        text=True,
        capture_output=True,
        check=False,
        timeout=15,
    )
    if result.returncode or not result.stdout.strip():
        detail = result.stderr.strip() or "could not resolve the Git directory"
        raise InstallationError(f"Could not locate the Git metadata directory: {detail}")
    return Path(result.stdout.strip()).expanduser()


def skills_lock_path(root, scope):
    if scope == "global":
        return Path.home() / ".agents" / ".skill-lock.json"
    return root / "skills-lock.json"


def remove_path(path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def backup_installs(root, installs, repository, tag, scope, *, project_instructions=None):
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%S%fZ")
    backup_root = git_directory(root) / BACKUP_ROOT_PATH / f"{stamp}-{tag or 'initial'}"
    backup_root.mkdir(mode=0o700, parents=True, exist_ok=False)
    states = {}
    try:
        for name, path in installs:
            state = {"kind": "missing"}
            if path.is_symlink():
                link_target = os.readlink(path)
                state = {"kind": "symlink", "link_target": link_target}
                resolved = path.resolve()
                if resolved.is_dir() and (resolved / "SKILL.md").is_file():
                    destination = backup_root / "installs" / name
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(resolved, destination, symlinks=True)
                    state["backup"] = str(destination.relative_to(backup_root))
            elif path.is_dir():
                destination = backup_root / "installs" / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(path, destination, symlinks=True)
                state = {"kind": "directory", "backup": str(destination.relative_to(backup_root))}
            elif path.exists():
                destination = backup_root / "installs" / f"{name}.file"
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, destination)
                state = {"kind": "file", "backup": str(destination.relative_to(backup_root))}
            states[name] = state

        lock_path = skills_lock_path(root, scope)
        lock_backup_name = lock_path.name
        lock_state = {"kind": "missing"}
        if lock_path.is_file() and not lock_path.is_symlink():
            destination = backup_root / lock_backup_name
            shutil.copy2(lock_path, destination)
            lock_state = {"kind": "file", "backup": lock_backup_name}
        elif lock_path.is_symlink():
            destination = backup_root / lock_backup_name
            destination.write_text(os.readlink(lock_path), encoding="utf-8")
            lock_state = {"kind": "symlink", "link_target": os.readlink(lock_path)}
        elif lock_path.exists():
            raise InstallationError(f"Expected a file or symbolic link at the Skills lock path: {lock_path}")

        manifest = {
            "created_at": now.isoformat(),
            "repository": repository,
            "approved_release": tag,
            "targets": states,
            "skills_lock": lock_state,
        }
        if project_instructions is not None:
            (backup_root / "AGENTS.md").write_bytes(project_instructions.encode("utf-8"))
            manifest["project_instructions"] = "AGENTS.md"
        (backup_root / "backup-manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    except Exception:
        shutil.rmtree(backup_root, ignore_errors=True)
        raise
    return backup_root, states, lock_state


def restore_backup(root, backup_root, installs, states, scope, lock_state):
    for name, path in installs:
        remove_path(path)
        state = states.get(name, {"kind": "missing"})
        if state["kind"] == "directory":
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(backup_root / state["backup"], path, symlinks=True)
        elif state["kind"] == "file":
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup_root / state["backup"], path)
        elif state["kind"] == "symlink":
            path.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(state["link_target"], path, target_is_directory=True)

    lock_path = skills_lock_path(root, scope)
    remove_path(lock_path)
    if lock_state["kind"] == "file":
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup_root / lock_state["backup"], lock_path)
    elif lock_state["kind"] == "symlink":
        os.symlink(lock_state["link_target"], lock_path)
