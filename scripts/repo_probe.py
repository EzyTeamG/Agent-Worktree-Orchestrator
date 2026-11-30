#!/usr/bin/env python3
"""Read-only Git/Herdr/Codex/Claude environment probe; no recursive disk scanning."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def run(args, cwd=None, timeout=15):
    try:
        p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
        return {"ok": p.returncode == 0, "out": p.stdout.strip(), "err": p.stderr.strip(), "code": p.returncode}
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "out": "", "err": str(exc), "code": None}


def parse_worktrees(text):
    entries = []
    curr = None
    for line in text.splitlines() + [""]:
        if not line:
            if curr:
                entries.append(curr)
                curr = None
            continue
        key, sep, val = line.partition(" ")
        if key == "worktree":
            if curr:
                entries.append(curr)
            curr = {"path": val}
        elif curr is not None:
            if key in ("HEAD", "branch", "locked", "prunable"):
                curr[key] = val or True
            elif key == "detached":
                curr["detached"] = True
    return entries


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", required=True, type=Path)
    ap.add_argument("--json", action="store_true", help="JSON result (also default)")
    args = ap.parse_args()
    repo = args.repo.expanduser().resolve()
    res = run(["git", "rev-parse", "--show-toplevel"], cwd=repo)
    if not res["ok"]:
        print(json.dumps({"error": "Not a Git repository", "detail": res["err"]}, ensure_ascii=False))
        return 1
    root = Path(res["out"]).resolve()
    works = run(["git", "worktree", "list", "--porcelain"], cwd=root, timeout=30)
    branch = run(["git", "branch", "--show-current"], cwd=root)
    head = run(["git", "rev-parse", "HEAD"], cwd=root)
    disk = shutil.disk_usage(root)
    tool_versions = {}
    for name in ("herdr", "codex", "claude", "git"):
        installed = shutil.which(name)
        ver = run([name, "--version"], cwd=root) if installed else None
        tool_versions[name] = {"installed": bool(installed), "version": ver["out"].splitlines()[0] if ver and ver["ok"] and ver["out"] else None}
    out = {
        "repository_root": str(root),
        "branch": branch["out"] if branch["ok"] else None,
        "head_sha": head["out"] if head["ok"] else None,
        "worktrees": parse_worktrees(works["out"]) if works["ok"] else [],
        "git_worktree_probe_error": None if works["ok"] else works["err"],
        "free_disk_gib": round(disk.free / 1024**3, 2),
        "total_disk_gib": round(disk.total / 1024**3, 2),
        "herdr_env": os.environ.get("HERDR_ENV") == "1",
        "can_control_herdr": os.environ.get("HERDR_ENV") == "1" and bool(shutil.which("herdr")),
        "tools": tool_versions,
        "instruction_files": {name: (root / name).is_file() for name in ("AGENTS.md", "CLAUDE.md", "CLAUDE.local.md")},
        "note": "Read-only probe; no deep directory scan, secret inspection, worktree creation, or Herdr mutation."
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
