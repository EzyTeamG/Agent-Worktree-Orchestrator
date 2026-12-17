"""Locate project control tools without running a provider or touching the target."""

import os
from pathlib import Path
import re
import shutil
import subprocess

from . import __version__
from .worktree_slots import git_output


def inspect(repo: Path, extra: list[str], reported: dict | None) -> dict:
    """Local lookups and externally reported availability have separate provenance."""
    if reported is not None and (
        not isinstance(reported, dict)
        or any(v is not None and type(v) is not bool for v in reported.values())
    ):
        raise ValueError("Use a runtime tool map with true, false or null values")
    names = dict.fromkeys(["git", "awo", *extra, *(reported or {})])
    for name in names:
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,79}", name):
            raise ValueError("Supply executable names without paths or arguments")
    current = {name: shutil.which(name) is not None for name in names}
    target = {name: (reported or {}).get(name) for name in names}
    repo = repo.expanduser().resolve()
    root = None
    writable = None
    if not repo.is_dir():
        status = "missing_directory"
    elif not current["git"]:
        status = "git_unavailable"
    else:
        try:
            root = Path(git_output(repo, "rev-parse", "--show-toplevel").rstrip("\n")).resolve()
            common = Path(git_output(root, "rev-parse", "--path-format=absolute", "--git-common-dir").rstrip("\n"))
            writable = all(os.access(p, os.W_OK | os.X_OK) for p in (root, common))
            status = "worktree" if writable else "read_only"
        except (OSError, subprocess.SubprocessError):
            status = "worktree_unconfirmed"
    guidance = []
    if status == "worktree":
        guidance.append("Use this Git checkout for authorized CTO records, staffing and worktrees.")
    elif status == "read_only":
        guidance.append("Keep the checklist in session. Check for an authorized writable checkout.")
    else:
        guidance.append("Locate the authorized Git checkout before treating this shell as a project blocker.")
    if reported is None:
        guidance.append("Check required dependencies and output paths in the actual execution environment.")
    else:
        if any(target[k] is False for k in ("awo", "git")):
            guidance.append("Missing management tools in the target do not rule out local coordination.")
        guidance.append("Verify the delivered artifact in the target. Confirm any unknown tools there.")
    return dict(
        active_awo=__version__,
        checkout=dict(status=status, root=str(root) if root else None, writable_hint=writable,
                      tools=current, source="local_path"),
        runtime=dict(tools=target, source="reported" if reported is not None else "unknown"),
        guidance=guidance,
    )
