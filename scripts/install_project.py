#!/usr/bin/env python3
"""Install this portable skill into a Git project for Codex, Claude or both.

No Herdr session, Git worktree, network, or external account changes occur here.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

NAME = "herdr-worktree-orchestrator"
START = "<!-- herdr-worktree-orchestrator:start -->"
END = "<!-- herdr-worktree-orchestrator:end -->"
LEGACY_CAP = ("Default cap: five additional worktrees (four workers and one integration worktree), "
              "subject to resource checks; this is a maximum, not a target.")
CURRENT_CAP = ("Use at most 50 concurrently assigned worktrees per repository, including a dedicated QA "
               "worktree and any separate integration worktree. Apply project and host limits and "
               "reserve capacity through the skill before dispatch.")
SKILL_ROOT = Path(__file__).resolve().parents[1]


def git_root(p: Path) -> Path:
    result = subprocess.run(
        ["git", "-C", str(p), "rev-parse", "--show-toplevel"],
        text=True, capture_output=True, check=False, timeout=15,
    )
    if result.returncode:
        raise ValueError(f"Not a readable Git repository: {p}: {result.stderr.strip()}")
    return Path(result.stdout.strip()).resolve()


def append_block(file: Path, addition: str, *, dry_run: bool) -> str:
    if file.is_symlink():
        raise ValueError(f"Refusing to edit symlinked instruction file: {file}")
    old = file.read_text(encoding="utf-8") if file.exists() else ""
    if START in old:
        before, start, rest = old.partition(START)
        block, end, after = rest.partition(END)
        if not end:
            raise ValueError(f"Unclosed Herdr section in {file}, resolve manually")
        if LEGACY_CAP not in block:
            return f"ALREADY LINKED {file}"
        new = before + start + block.replace(LEGACY_CAP, CURRENT_CAP, 1) + end + after
    else:
        if END in old:
            raise ValueError(f"Unexpected ending marker in {file}")
        head = old.rstrip("\n") or "# Project agent instructions"
        new = head + "\n\n" + addition.strip() + "\n"
    if dry_run:
        return f"WOULD UPDATE {file}"
    file.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=file.parent, prefix=".herdr-write-", delete=False
    ) as tmp:
        tmp.write(new)
        temp = Path(tmp.name)
    try:
        if file.exists():
            os.chmod(temp, file.stat().st_mode & 0o777)
        temp.replace(file)
    finally:
        temp.unlink(missing_ok=True)
    return f"UPDATED {file}"


def add_claude_import(file: Path, *, dry_run: bool) -> str:
    if file.is_symlink():
        raise ValueError(f"Refusing to edit symlinked instruction file: {file}")
    existing = file.read_text(encoding="utf-8") if file.exists() else ""
    if any(line.strip() == "@AGENTS.md" for line in existing.splitlines()):
        return f"ALREADY IMPORTS {file}"
    addition = "\n@AGENTS.md\n" if existing.strip() else "@AGENTS.md\n"
    if dry_run:
        return f"WOULD UPDATE {file}"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(existing.rstrip("\n") + addition, encoding="utf-8")
    return f"UPDATED {file}"


def install_directory(dest: Path, *, force: bool, dry_run: bool) -> str:
    if dest.resolve() == SKILL_ROOT:
        return f"ALREADY SOURCE {dest}"
    if dest.exists():
        if not force:
            return f"SKIPPED EXISTS {dest} (use --force to upgrade and retain backup)"
        if dry_run:
            return f"WOULD BACK UP AND UPDATE {dest}"
    else:
        if dry_run:
            return f"WOULD INSTALL {dest}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    with tempfile.TemporaryDirectory(prefix=".herdr-install-", dir=dest.parent) as staging:
        staging_root = Path(staging)
        staged = staging_root / dest.name
        ignore_generated = shutil.ignore_patterns(".git", "__pycache__", "*.pyc", staging_root.name)

        def ignore_local_files(directory, names):
            folder = Path(directory)
            ignored = ignore_generated(directory, names)
            ignored.update(name for name in names if (folder / name).is_symlink())
            if folder == SKILL_ROOT:
                ignored.update({"docs", ".agents", ".claude", ".codex"}.intersection(names))
            if folder == dest.parent and dest.name in names:
                ignored.add(dest.name)
            return ignored

        # Finish copying before moving the currently installed directory.
        shutil.copytree(SKILL_ROOT, staged, symlinks=True, ignore=ignore_local_files)
        if dest.exists():
            if not force:
                return f"SKIPPED EXISTS {dest} (use --force to upgrade and retain backup)"
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            backup = dest.parent / f"{NAME}.backup-{stamp}"
            i = 1
            while backup.exists():
                i += 1
                backup = dest.parent / f"{NAME}.backup-{stamp}-{i}"
        try:
            if backup is not None:
                dest.rename(backup)
            staged.rename(dest)
        except (OSError, KeyboardInterrupt):
            if backup is not None and backup.exists() and not dest.exists():
                backup.rename(dest)
            raise
    backup_note = f" (backup: {backup})" if backup is not None else ""
    return f"INSTALLED {dest}{backup_note}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", required=True, type=Path, help="Any directory inside target Git repo")
    ap.add_argument("--agents", choices=["both", "codex", "claude"], default="both")
    ap.add_argument("--link-instructions", action="store_true", help="Append short AGENTS.md directive and CLAUDE.md import, preserving existing content")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="Upgrade existing skill folders, keeping timestamped backups")
    args = ap.parse_args()
    try:
        root = git_root(args.repo.expanduser().resolve())
        if args.link_instructions:
            snippet_file = SKILL_ROOT / "assets" / "AGENTS_ORCHESTRATION_SNIPPET.md"
            if snippet_file.resolve() != snippet_file:
                raise ValueError("The instruction snippet must be part of the local distribution.")
            snippet = snippet_file.read_text(encoding="utf-8")
        print(f"REPOSITORY {root}")
        targets = []
        if args.agents in ("both", "codex"):
            targets.append(root / ".agents" / "skills" / NAME)
        if args.agents in ("both", "claude"):
            targets.append(root / ".claude" / "skills" / NAME)
        for target in targets:
            print(install_directory(target, force=args.force, dry_run=args.dry_run))
        if args.link_instructions:
            print(append_block(root / "AGENTS.md", snippet, dry_run=args.dry_run))
            if args.agents in ("both", "claude"):
                print(add_claude_import(root / "CLAUDE.md", dry_run=args.dry_run))
        print("No Herdr worktrees or sessions created. New agent sessions may be needed to load skills.")
        return 0
    except KeyboardInterrupt:
        print("Installation interrupted.", file=sys.stderr)
        return 130
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
