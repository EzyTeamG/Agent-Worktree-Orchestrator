"""Preserve evidence for the CTO when a worker cannot hand off work."""

import os
from pathlib import Path
import subprocess

from . import git


_PATH_LIMIT = 100
_CHECK_FIELDS = ("checks", "contract_checks", "handoff_checks", "acceptance_checks")
_PROJECT_CHECKS = ("project_checks", "final_checks")


def _paths(worktree, *args):
    raw = git.execute(worktree, *args, text=False).stdout
    paths = sorted({os.fsdecode(p) for p in raw.split(b"\0") if p and not p.startswith(b".awo-outcome-")})
    return {"count": len(paths), "paths": paths[:_PATH_LIMIT]}


def _snapshot(state, task, common):
    path = Path(task["worktree"])
    result = {"path": str(path), "branch": task.get("branch"), "start_sha": task.get("start_sha")}
    try:
        identity = state.get("checkout_identities", {}).get(task["id"])
        if identity is not None and git.checkout_identity(path) != identity:
            return {**result, "status": "identity_changed"}
        if path.resolve(strict=True) != path or git.layout(path) != (path, common):
            return {**result, "status": "identity_changed"}
        head = git.head(path)
        base = git.commit_id(path, task["start_sha"])
        branch = git.execute(path, "symbolic-ref", "--quiet", "--short", "HEAD", check=False).stdout.strip()
        return {
            **result, "status": "observed", "head": head, "observed_branch": branch or None,
            "committed": _paths(path, "diff", "--no-ext-diff", "--no-textconv", "--name-only", "--no-renames", "-z", base, head, "--"),
            "staged": _paths(path, "diff", "--cached", "--no-ext-diff", "--no-textconv", "--name-only", "--no-renames", "-z", "--"),
            "unstaged": _paths(path, "diff", "--no-ext-diff", "--no-textconv", "--name-only", "--no-renames", "-z", "--"),
            "untracked": _paths(path, "ls-files", "--others", "--exclude-standard", "-z", "--"),
        }
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError):
        return {**result, "status": "unavailable"}


def capture(store, state, task, attempt, reason, *, timing="handoff"):
    """Record a read-only view of the checkout and check availability at handoff."""
    path = _snapshot(state, task, store.common) if task.get("worktree") else {"status": "unavailable"}
    task_id = task["id"]
    plan = state["plan"]
    spec = next((item for item in plan["tasks"] if item["id"] == task_id), {})
    spec = state.get("_repairs", {}).get(task_id, spec)
    configured = {key: len(spec[key]) for key in _CHECK_FIELDS if spec.get(key)}
    configured.update({key: len(plan[key]) for key in _PROJECT_CHECKS if plan.get(key)})
    prefixes = ("task", "contract_verified", "handoff_verified", "accepted")
    revision = path.get("head") or task.get("result_sha")
    recorded = [
        {"check": key, "status": row["status"], "sha": row["sha"]}
        for key, row in sorted(state.get("checks", {}).items())
        if key.startswith(tuple(f"{prefix}/{task_id}/" for prefix in prefixes))
        or (revision and row["sha"] == revision and key.startswith(("qa/", "final/")))
    ]
    attempt["worker_failure"] = {
        "reason": reason, "snapshot_timing": timing, "worktree": path, "assignment": {"seat": task["seat"], "writes": spec.get("writes", [])},
        "checks": {"configured": configured, "recorded": recorded},
    }


def inspect_older_attempts(store, state):
    """Expose current checkout evidence for saved runs without rewriting history."""
    for task in state["tasks"].values():
        if task["status"] not in {"failed", "waiting_input"} or not task["attempts"]:
            continue
        attempt = task["attempts"][-1]
        if "worker_failure" in attempt:
            continue
        receipt = attempt.get("receipt", {})
        diagnostic = attempt.get("outcome_diagnostic")
        reason = receipt.get("tool_failure_kind") or receipt.get("failure_kind")
        if not reason and diagnostic not in (None, "completed", "worker_question"):
            reason = diagnostic
        if not reason and task["status"] == "failed":
            reason = task.get("recovery", {}).get("reason", "worker_failed")
        if reason:
            capture(store, state, task, attempt, reason, timing="current")
