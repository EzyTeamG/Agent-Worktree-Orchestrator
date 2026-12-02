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

NAME = "agent-worktree-orchestrator"
LEGACY_NAME = "herdr-worktree-orchestrator"
START = f"<!-- {NAME}:start -->"
END = f"<!-- {NAME}:end -->"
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


def read_instructions(file):
    if file.is_symlink():
        raise ValueError(f"Refusing to edit symlinked instruction file: {file}")
    return file.read_bytes().decode("utf-8") if file.exists() else ""


def managed_block(file, contents):
    blocks = []
    for name in (NAME, LEGACY_NAME):
        start, end = f"<!-- {name}:start -->", f"<!-- {name}:end -->"
        before, found_start, rest = contents.partition(start)
        if found_start or end in contents:
            body, found_end, after = rest.partition(end)
            if not (found_start and found_end) or contents.count(start) != 1 or contents.count(end) != 1:
                raise ValueError(f"Unbalanced or duplicate managed instruction markers in {file}")
            blocks.append((name, before, body, after))
    if len(blocks) > 1:
        raise ValueError(f"Both legacy and current managed instruction blocks exist in {file}")
    return blocks[0] if blocks else None


def write_instructions(file, contents):
    file.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", newline="", dir=file.parent, prefix=".herdr-write-", delete=False
    ) as tmp:
        tmp.write(contents)
        temp = Path(tmp.name)
    try:
        if file.exists():
            os.chmod(temp, file.stat().st_mode & 0o777)
        temp.replace(file)
    finally:
        temp.unlink(missing_ok=True)


def append_block(file: Path, addition: str, *, dry_run: bool) -> str:
    old = read_instructions(file)
    block = managed_block(file, old)
    if block:
        name, before, body, after = block
        if name == LEGACY_NAME:
            raise ValueError(
                "Legacy managed instructions found. Preview migration with scripts/migrate_skill.py "
                "--repo PROJECT --scope project --dry-run"
            )
        if LEGACY_CAP not in body:
            return f"ALREADY LINKED {file}"
        new = before + START + body.replace(LEGACY_CAP, CURRENT_CAP, 1) + END + after
    else:
        newline = "\r\n" if "\r\n" in old else "\n"
        head = old.rstrip("\r\n") or "# Project agent instructions"
        new = head + newline * 2 + addition.strip().replace("\n", newline) + newline
    if dry_run:
        return f"WOULD UPDATE {file}"
    write_instructions(file, new)
    return f"UPDATED {file}"


def add_claude_import(file: Path, *, dry_run: bool) -> str:
    existing = read_instructions(file)
    if any(line.strip() == "@AGENTS.md" for line in existing.splitlines()):
        return f"ALREADY IMPORTS {file}"
    newline = "\r\n" if "\r\n" in existing else "\n"
    addition = f"{newline}@AGENTS.md{newline}" if existing.strip() else f"@AGENTS.md{newline}"
    if dry_run:
        return f"WOULD UPDATE {file}"
    write_instructions(file, existing.rstrip("\r\n") + addition)
    return f"UPDATED {file}"


def install_directory(dest: Path, *, force: bool, dry_run: bool) -> str:
    if dest.resolve() == SKILL_ROOT:
        return f"ALREADY SOURCE {dest}"
    if dest.exists() or dest.is_symlink():
        if not force:
            return f"SKIPPED EXISTS {dest} (use --force to upgrade and retain backup)"
        if dry_run:
            return f"WOULD BACK UP AND UPDATE {dest}"
    else:
        if dry_run:
            return f"WOULD INSTALL {dest}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    retired = None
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
        if dest.exists() or dest.is_symlink():
            if not force:
                return f"SKIPPED EXISTS {dest} (use --force to upgrade and retain backup)"
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            # Store previous copies outside the agents' skill discovery directories.
            backup_parent = dest.parent.parent / ".skill-backups"
            backup_parent.mkdir(parents=True, exist_ok=True)
            backup = backup_parent / f"{NAME}.backup-{stamp}"
            i = 1
            while backup.exists() or backup.is_symlink():
                i += 1
                backup = backup_parent / f"{NAME}.backup-{stamp}-{i}"
            retired = backup
            if backup_parent.stat().st_dev != dest.parent.stat().st_dev:
                if dest.is_dir() and not dest.is_symlink():
                    shutil.copytree(dest, backup, symlinks=True)
                else:
                    shutil.copy2(dest, backup, follow_symlinks=False)
                retired = staging_root / ".previous"
        try:
            if retired is not None:
                dest.rename(retired)
            staged.rename(dest)
        except (OSError, KeyboardInterrupt):
            if (retired is not None and (retired.exists() or retired.is_symlink())
                    and not (dest.exists() or dest.is_symlink())):
                retired.rename(dest)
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
            legacy = target.with_name(LEGACY_NAME)
            if legacy.exists() or legacy.is_symlink():
                raise FileExistsError(
                    f"Legacy skill found at {legacy}. Preview migration with scripts/migrate_skill.py "
                    "--repo PROJECT --scope project --dry-run"
                )
        if args.link_instructions:
            append_block(root / "AGENTS.md", snippet, dry_run=True)
            if args.agents in ("both", "claude"):
                claude = root / "CLAUDE.md"
                block = managed_block(claude, read_instructions(claude))
                if block and block[0] == LEGACY_NAME:
                    raise ValueError(
                        "Legacy managed Claude instructions found. Preview migration with "
                        "scripts/migrate_skill.py --repo PROJECT --scope project --dry-run"
                    )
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
