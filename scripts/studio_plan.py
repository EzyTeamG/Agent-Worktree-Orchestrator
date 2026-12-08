#!/usr/bin/env python3
"""Validate a Product Studio plan and identify tasks eligible for dispatch."""
import argparse
from graphlib import TopologicalSorter
import json
from pathlib import Path, PurePosixPath
import re
import sys

ROSTER = Path(__file__).resolve().parents[1] / "assets" / "roster.json"
STATUSES = {"queued", "active", "blocked", "accepted"}
MODES = {"pane", "worktree"}
DEPENDENCY_GATES = {"contract_verified", "handoff_verified", "integrated", "accepted"}
MAX_ESTIMATED_MINUTES = 7 * 24 * 60


def identifier(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", value))


def relative_path(value):
    path = PurePosixPath(value)
    if (
        not path.parts or path.is_absolute() or ".." in path.parts
        or path.parts[0] == ".git" or any(char in value for char in "\\*?[]\x00")
    ):
        raise ValueError(f"Expected a literal repo path or directory: {value!r}")
    return path


def overlaps(paths, other):
    return any(a == b or a in b.parents or b in a.parents for a in paths for b in other)


def is_qa(task, roster):
    return task["mode"] == "worktree" and roster[task["seat"]]["department"] == "quality-assurance"


def can_monitor(seat, monitor, roster):
    if monitor in {"EMP-001", "EMP-002"}:
        return seat != monitor
    manager = roster[seat]["reports_to"]
    while manager != "CEO":
        if manager == monitor:
            return True
        manager = roster[manager]["reports_to"]
    return False


def dependency_gate(task, prerequisite, *, default="accepted"):
    return task.get("dependency_gates", {}).get(prerequisite, default)


def critical_path_minutes(tasks):
    """Return each task's estimate plus its longest dependent path."""
    graph = {key: task["needs"] for key, task in tasks.items()}
    order = tuple(TopologicalSorter(graph).static_order())
    estimates = {key: task.get("estimated_minutes", 1) for key, task in tasks.items()}
    remaining = dict(estimates)
    for key in reversed(order):
        for prerequisite in graph[key]:
            remaining[prerequisite] = max(
                remaining[prerequisite], estimates[prerequisite] + remaining[key]
            )
    return remaining


def validate_dispatch_metadata(task, roster):
    key = task["id"]
    if "title" in task:
        title = task["title"]
        if (not isinstance(title, str) or not 1 <= len(title) <= 48 or title != title.strip()
                or not title.isprintable()):
            raise ValueError(f"{key}: title must be 1–48 printable characters without leading or trailing whitespace.")
    if "retire_after_integration" in task and (
        type(task["retire_after_integration"]) is not bool or task["mode"] != "worktree" or is_qa(task, roster)
    ):
        raise ValueError(f"{key}: retire_after_integration is a boolean for implementation worktrees only.")
    gates = task.get("dependency_gates", {})
    if not isinstance(gates, dict) or any(
        parent not in task["needs"] or not isinstance(gate, str) or gate not in DEPENDENCY_GATES
        for parent, gate in gates.items()
    ):
        raise ValueError(f"{key}: dependency_gates must map listed dependencies to supported gates.")
    for field, default, minimum, maximum in (
        ("estimated_minutes", 1, 1, MAX_ESTIMATED_MINUTES),
        ("priority", 0, 0, 100),
        ("repair_attempts", 0, 0, 2),
    ):
        value = task.get(field, default)
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError(f"{key}: {field} must be an integer between {minimum} and {maximum}.")
    if task.get("repair_attempts", 0) and (
        task["mode"] != "worktree" or is_qa(task, roster) or not task.get("checks")
    ):
        raise ValueError(f"{key}: repair_attempts requires an implementation worktree and task checks.")
    acceptance = task.get("acceptance", [])
    if not isinstance(acceptance, list) or any(
        not isinstance(criterion, str) or not criterion.strip() for criterion in acceptance
    ):
        raise ValueError(f"{key}: acceptance must be a list of nonblank strings.")
    if "reviewer" in task:
        reviewer = task["reviewer"]
        if not isinstance(reviewer, str) or reviewer not in roster or reviewer == task["seat"]:
            raise ValueError(f"{key}: reviewer must be a roster seat other than the assignee.")


def validate(plan, roster):
    if not isinstance(plan, dict) or not identifier(plan.get("run")):
        raise ValueError("Supply a plan object with a run identifier.")
    if "goal" in plan and (not isinstance(plan["goal"], str) or not plan["goal"].strip() or "\0" in plan["goal"]):
        raise ValueError("The optional goal must be nonblank text without NUL characters.")
    limit = plan["worktree_limit"]
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("worktree_limit must be an integer between 1 and 50.")
    if type(plan["parallel_implementation"]) is not bool or not isinstance(plan["tasks"], list):
        raise ValueError("Supply parallel_implementation as a boolean and tasks as a list.")
    worker_limit = plan.get("worker_limit")
    if "worker_limit" in plan:
        if type(worker_limit) is not int or not 1 <= worker_limit <= 50:
            raise ValueError("worker_limit must be an integer between 1 and 50.")
        if worker_limit > 1 and not plan["parallel_implementation"]:
            raise ValueError("worker_limit above 1 requires parallel_implementation and a dedicated QA worktree task.")

    tasks = {}
    for task in plan["tasks"]:
        if not isinstance(task, dict):
            raise ValueError("Each task must be an object.")
        key = task["id"]
        if not identifier(key) or key in tasks or not identifier(task.get("product")):
            raise ValueError(f"Invalid or duplicate task ID, or invalid product ID: {key!r}")
        seat = task["seat"]
        if isinstance(seat, str) and seat.startswith("PROJ-") and seat not in roster:
            raise ValueError(f"{key}: {seat} is not an approved project seat at the plan's base. "
                             "Check it with awo staff list --ref BASE.")
        if seat not in roster or task["monitor"] not in roster or seat == task["monitor"]:
            raise ValueError(f"{key}: assign a roster seat and an independent roster monitor.")
        if not can_monitor(task["seat"], task["monitor"], roster):
            raise ValueError(f"{key}: use the reporting chain or assign CTO/TPM as monitor.")
        if task["mode"] not in MODES or task["status"] not in STATUSES:
            raise ValueError(f"{key}: invalid mode or status.")
        if "holds_assignment" in task and (
            task["status"] != "blocked" or type(task["holds_assignment"]) is not bool
        ):
            raise ValueError(f"{key}: holds_assignment is a boolean for blocked tasks only.")
        for field in ("writes", "needs"):
            if not isinstance(task[field], list) or any(not isinstance(item, str) for item in task[field]):
                raise ValueError(f"{key}: {field} must be a list of strings.")
        if len(task["needs"]) != len(set(task["needs"])):
            raise ValueError(f"{key}: needs must not contain duplicate dependencies.")
        validate_dispatch_metadata(task, roster)
        if task["writes"] and task["mode"] != "worktree":
            raise ValueError(f"{key}: tracked write ownership requires a worktree.")
        tasks[key] = {**task, "paths": tuple(map(relative_path, task["writes"]))}

    for key, task in tasks.items():
        missing = set(task["needs"]) - tasks.keys()
        if missing:
            raise ValueError(f"{key}: unknown dependencies: {', '.join(sorted(missing))}")
    critical = critical_path_minutes(tasks)

    accepted = {key for key, task in tasks.items() if task["status"] == "accepted"}
    for key in accepted:
        if not set(tasks[key]["needs"]) <= accepted:
            raise ValueError(f"{key}: accepted while a dependency is pending.")
    active = {
        key: task for key, task in tasks.items()
        if task["status"] == "active"
        or (task["status"] == "blocked" and task.get("holds_assignment", True))
    }
    held_seats = set()
    held_paths = []
    worktrees = 0
    for key, task in active.items():
        if not set(task["needs"]) <= accepted:
            raise ValueError(f"{key}: active while a dependency is pending.")
        if task["seat"] in held_seats:
            raise ValueError(f"{key}: seat already has an active task.")
        if overlaps(task["paths"], held_paths):
            raise ValueError(f"{key}: active write ownership overlaps another task.")
        held_seats.add(task["seat"])
        held_paths.extend(task["paths"])
        worktrees += task["mode"] == "worktree"

    qa = [task for task in tasks.values() if is_qa(task, roster)]
    if plan["parallel_implementation"] and not qa:
        raise ValueError("Parallel implementation needs a dedicated QA worktree task.")
    if worktrees > limit:
        raise ValueError(f"{worktrees} active worktrees exceed the limit of {limit}.")

    available = limit - worktrees
    worker_slots = (worker_limit - sum(task["mode"] == "worktree" and not is_qa(task, roster)
                                       for task in active.values()) if worker_limit is not None else None)
    qa_reserved = any(is_qa(task, roster) for task in active.values())
    hold_for_qa = (
        plan["parallel_implementation"] and not qa_reserved
        and any(task["status"] != "accepted" for task in qa)
    )

    def dispatch_order(key):
        task = tasks[key]
        return not is_qa(task, roster), -critical[key], -task.get("priority", 0)

    # The standalone checker can only trust explicit acceptance. The runner owns SHA-bound evidence.
    dispatchable = []
    for key in sorted(tasks, key=dispatch_order):
        task = tasks[key]
        if task["status"] != "queued" or not set(task["needs"]) <= accepted:
            continue
        if task["seat"] in held_seats or overlaps(task["paths"], held_paths):
            continue
        uses_worktree = task["mode"] == "worktree"
        is_qa_task = is_qa(task, roster)
        if uses_worktree and not is_qa_task and worker_slots is not None and worker_slots <= 0:
            continue
        if uses_worktree and available <= int(hold_for_qa and not is_qa_task and limit > 1):
            continue
        dispatchable.append(key)
        held_seats.add(task["seat"])
        held_paths.extend(task["paths"])
        if uses_worktree:
            available -= 1
            if not is_qa_task and worker_slots is not None:
                worker_slots -= 1
        if is_qa_task:
            hold_for_qa = False

    preview = {
        "run": plan["run"],
        "active_worktrees": worktrees,
        "worktree_limit": limit,
        "accepted": sorted(accepted),
        "dispatchable": dispatchable,
        "blocked": [key for key, task in tasks.items() if task["status"] == "blocked"],
    }
    retiring = [key for key, task in tasks.items() if task.get("retire_after_integration")]
    if retiring:
        preview["retire_after_integration"] = retiring
    return preview


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        roster = json.loads(ROSTER.read_text(encoding="utf-8"))
        result = validate(plan, roster)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Invalid plan: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
