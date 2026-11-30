#!/usr/bin/env python3
"""Optional task notes for one lead. Use worktree_slots.py for shared capacity."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile


def now():
    return datetime.now(timezone.utc).isoformat()


def write_atomic(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=".state-", delete=False) as f:
        temp = Path(f.name)
        json.dump(obj, f, indent=2, ensure_ascii=False, sort_keys=True)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    try:
        os.chmod(temp, 0o600)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--file", required=True, type=Path, help="A gitignored local path, such as .orchestration/state.json")
    sub = ap.add_subparsers(dest="action", required=True)
    init = sub.add_parser("init")
    init.add_argument("--repo", required=True)
    init.add_argument("--max-worktrees", type=int, choices=range(1, 51), default=50, metavar="1..50")
    t = sub.add_parser("task")
    t.add_argument("--id", required=True)
    t.add_argument("--status", choices=["queued", "working", "blocked", "review", "integrated", "done"], required=True)
    t.add_argument("--agent", default="")
    t.add_argument("--kind", choices=["codex", "claude", "none"], default="none")
    t.add_argument("--worktree", default="")
    t.add_argument("--branch", default="")
    t.add_argument("--sha", default="")
    t.add_argument("--next-action", default="")
    sub.add_parser("show")
    args = ap.parse_args()
    path = args.file.expanduser().resolve()
    if args.action == "init":
        if path.exists():
            print(f"ERROR already exists: {path}", file=sys.stderr)
            return 1
        board = {"schema_version": 1, "repository": str(Path(args.repo).resolve()), "max_worktrees": args.max_worktrees, "tasks": {}, "updated_at": now()}
        write_atomic(path, board)
        print(f"CREATED {path}")
        return 0
    if not path.is_file():
        print(f"ERROR missing board: {path}", file=sys.stderr)
        return 1
    board = json.loads(path.read_text(encoding="utf-8"))
    if args.action == "show":
        print(json.dumps(board, ensure_ascii=False, indent=2))
        return 0
    board.setdefault("tasks", {})[args.id] = {
        "status": args.status, "agent_name": args.agent, "kind": args.kind,
        "worktree": args.worktree, "branch": args.branch, "sha": args.sha,
        "next_action": args.next_action, "updated_at": now()
    }
    board["updated_at"] = now()
    write_atomic(path, board)
    print(f"UPDATED {args.id} in {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
