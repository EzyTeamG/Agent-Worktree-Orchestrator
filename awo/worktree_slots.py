#!/usr/bin/env python3
"""Reserve worktree capacity across orchestrators that share a Git repository."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

MAX_WORKTREES = 50
DATABASE = "herdr-worktree-slots.sqlite3"


def git_output(repo, *command):
    result = subprocess.run(
        ["git", "-C", str(repo), *command],
        check=True, text=True, capture_output=True, timeout=15,
    )
    return result.stdout


def uses_primary_git_dir(path, common):
    if not path.is_dir():
        return False
    try:
        git_dir = git_output(path, "rev-parse", "--absolute-git-dir")
    except subprocess.CalledProcessError:
        return False
    return Path(git_dir.rstrip("\n")).resolve() == common


def check_coverage(slots, run_id, group_file):
    groups = json.loads(group_file.read_text(encoding="utf-8"))
    if not isinstance(groups, dict):
        raise ValueError("Coverage file must be an object of monitor names and task lists.")
    assigned = {slot["task"] for slot in slots if slot["task"].startswith(f"{run_id}/")}
    covered = set()
    duplicate = set()
    for monitor, tasks in groups.items():
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", monitor):
            raise ValueError(f"Invalid Herdr monitor name: {monitor}")
        if not isinstance(tasks, list) or not tasks or any(not isinstance(task, str) for task in tasks):
            raise ValueError(f"Monitor {monitor} needs a nonempty list of task IDs.")
        for task in tasks:
            if task in covered:
                duplicate.add(task)
            covered.add(task)
    missing = sorted(assigned - covered)
    unexpected = sorted(covered - assigned)
    return {
        "run": run_id, "reserved": len(assigned), "monitors": len(groups),
        "missing": missing, "duplicate": sorted(duplicate), "unexpected": unexpected,
        "complete": not (missing or duplicate or unexpected),
    }


def list_slots(database):
    rows = database.execute("SELECT task, path, role FROM slots ORDER BY task")
    return [dict(row) for row in rows]


def read_slots(common):
    """Read a reservation snapshot without creating or modifying the registry."""
    path = common / DATABASE
    try:
        path.stat()
    except FileNotFoundError:
        return []
    try:
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=15)) as database:
            database.row_factory = sqlite3.Row
            exists = database.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'slots'").fetchone()
            return list_slots(database) if exists else []
    except sqlite3.Error as error:
        raise RuntimeError(f"Cannot read worktree reservations: {error}") from error


def run(args, database, common):
    database.row_factory = sqlite3.Row
    # Serialize the count, validation and mutation across processes and linked checkouts.
    database.execute("BEGIN IMMEDIATE")
    database.execute(
        "CREATE TABLE IF NOT EXISTS slots ("
        "task TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL, role TEXT NOT NULL)"
    )
    if args.action == "reserve":
        path = str(args.path.expanduser().resolve())
        if uses_primary_git_dir(Path(path), common):
            raise ValueError("The primary repository directory is reserved for the lead.")
        if database.execute(
            "SELECT 1 FROM slots WHERE task = ? OR path = ?", (args.task, path)
        ).fetchone():
            raise ValueError("Task ID or worktree path already reserved. Reconcile using list.")
        count = database.execute("SELECT COUNT(*) FROM slots").fetchone()[0]
        if count >= args.limit:
            raise ValueError(f"Worktree capacity reached ({count}/{args.limit}). Keep the task queued.")
        database.execute(
            "INSERT INTO slots VALUES (?, ?, ?)", (args.task, path, args.role)
        )
    if args.action == "release":
        if args.expected_path is None:
            removed = database.execute("DELETE FROM slots WHERE task = ?", (args.task,))
            if not removed.rowcount:
                raise ValueError("No reservation found for this task. Reconcile using list.")
        else:
            database.execute("DELETE FROM slots WHERE task = ? AND path = ? AND role = ?",
                             (args.task, str(args.expected_path), args.expected_role))
    slots = list_slots(database)
    if args.action == "coverage":
        return check_coverage(slots, args.run, args.groups)
    return {"active": len(slots), "maximum": MAX_WORKTREES, "slots": slots}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    commands = parser.add_subparsers(dest="action", required=True)
    reserve = commands.add_parser("reserve")
    reserve.add_argument("task", help="Unique repository-wide ID, preferably RUN-ID/task")
    reserve.add_argument("--path", type=Path, required=True)
    reserve.add_argument("--role", choices=("implementation", "qa", "integration"), required=True)
    reserve.add_argument("--limit", type=int, required=True, metavar="1..50",
                         help="Effective repository/host cap, including QA and integration")
    release = commands.add_parser("release")
    release.add_argument("task")
    release.add_argument("--verified-inactive", action="store_true", required=True,
                         help="Confirm no worker or command can still run under this assignment")
    release.add_argument("--expected-path", type=Path, help="Only release a matching canonical path and role.")
    release.add_argument("--expected-role", choices=("implementation", "qa", "integration"))
    commands.add_parser("list")
    coverage = commands.add_parser("coverage", help="Check monitor coverage for one run.")
    coverage.add_argument("--run", required=True, help="Prefix before the slash in each task ID")
    coverage.add_argument("--groups", type=Path, required=True, help="JSON mapping monitor names to task IDs")
    args = parser.parse_args()
    if args.action == "reserve" and not 1 <= args.limit <= MAX_WORKTREES:
        parser.error(f"--limit must be between 1 and {MAX_WORKTREES}")
    if args.action == "release" and (args.expected_path is None) != (args.expected_role is None):
        parser.error("--expected-path and --expected-role must be used together")
    try:
        common_path = git_output(args.repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
        common = Path(common_path.rstrip("\n")).resolve()
        with sqlite3.connect(common / DATABASE, timeout=15) as database:
            result = run(args, database, common)
    except (OSError, sqlite3.Error, subprocess.SubprocessError, ValueError) as error:
        print(f"ERROR {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("complete", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
