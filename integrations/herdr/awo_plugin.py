"""Dispatch read-only AWO commands using Herdr's Git workspace context."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def _context_directory():
    if os.environ.get("HERDR_ENV") != "1":
        raise ValueError("Invoke this action from Herdr.")
    context = json.loads(os.environ.get("HERDR_PLUGIN_CONTEXT_JSON", "{}"))
    if not isinstance(context, dict):
        raise ValueError("Herdr returned an invalid plugin context.")
    worktree = context.get("worktree")
    checkout = worktree.get("checkout_path") if isinstance(worktree, dict) else None
    for candidate in (checkout, context.get("focused_pane_cwd"), context.get("workspace_cwd")):
        if isinstance(candidate, str) and Path(candidate).is_absolute():
            path = Path(candidate).resolve(strict=True)
            if path.is_dir():
                return path
    raise ValueError("Herdr did not provide an absolute Git checkout directory.")


def _environment():
    env = {
        key: value for key, value in os.environ.items()
        if not key.startswith("GIT_") and key not in {"PYTHONHOME", "PYTHONPATH"}
    }
    env["PATH"] = os.pathsep.join(
        entry for entry in os.get_exec_path(env) if Path(entry).is_absolute()
    )
    if not env["PATH"]:
        raise ValueError("PATH must contain absolute directories for Git and the installed awo.")
    return env


def _git_checkouts(git, directory, env):
    result = subprocess.run(
        [git, "-C", str(directory), "worktree", "list", "--porcelain", "-z"],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=5, env=env, check=False,
    )
    records = os.fsdecode(result.stdout).split("\0\0")
    checkouts = []
    for record in records:
        line = record.split("\0", 1)[0]
        raw_path = line.removeprefix("worktree ")
        if raw_path != line and Path(raw_path).is_absolute():
            checkouts.append(Path(raw_path).resolve())
    if result.returncode != 0 or not checkouts:
        raise ValueError("The Herdr context is outside a Git worktree.")
    root = checkouts[0]
    candidates = [path for path in checkouts if directory.is_relative_to(path)]
    if not root.is_dir() or not candidates:
        raise ValueError("The Git worktree context could not be verified.")
    return root, max(candidates, key=lambda path: len(path.parts))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("doctor", "status"))
    args = parser.parse_args(argv)
    try:
        directory = _context_directory()
        env = _environment()
        git = shutil.which("git", path=os.defpath)
        if git is None:
            raise ValueError("A system Git installation is required to inspect the workspace.")
        root, checkout = _git_checkouts(git, directory, env)
        # Prevent repository-owned PATH entries from shadowing the installed command
        # or executables AWO may use to report status.
        entries = (Path(entry).resolve() for entry in env["PATH"].split(os.pathsep))
        env["PATH"] = os.pathsep.join(str(entry) for entry in entries
                                      if not any(entry.is_relative_to(path)
                                                 for path in (root, checkout)))
        found = shutil.which("awo", path=env["PATH"]) if env["PATH"] else None
        if found is None:
            raise ValueError("Install awo on PATH before invoking this action.")
        executable = Path(found).resolve(strict=True)
        if any(executable.is_relative_to(path) for path in (root, checkout)):
            raise ValueError("The installed awo must resolve outside the active Git checkouts.")
        result = subprocess.run(
            [str(executable), args.action, "--repo", str(root)], cwd=root,
            stdin=subprocess.DEVNULL, env=env, check=False,
        )
        return result.returncode
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"AWO plugin. {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
