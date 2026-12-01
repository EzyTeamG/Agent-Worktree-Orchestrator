#!/usr/bin/env python3
"""Install the orchestrator and department skills globally for both CLIs."""
import argparse
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory, mkdtemp

SKILL_ROOT = Path(__file__).resolve().parents[1]
NAME = "herdr-worktree-orchestrator"


def install(source, target, backup_root, replace):
    if target.resolve() == source.resolve():
        print(f"Already installed: {target}")
        return
    if target.is_relative_to(source.resolve()):
        raise ValueError(f"Installation would recurse into its source: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".studio-install-", dir=target.parent) as staging:
        staged = Path(staging) / target.name
        if source.is_dir():
            ignore_cache = shutil.ignore_patterns("__pycache__", "*.pyc")

            def ignore_local_files(directory, names):
                ignored = ignore_cache(directory, names)
                if Path(directory) == source and "docs" in names:
                    ignored.add("docs")
                return ignored

            shutil.copytree(source, staged, ignore=ignore_local_files)
        else:
            staged.mkdir()
            shutil.copyfile(source, staged / "SKILL.md")
        previous = None
        if target.exists() or target.is_symlink():
            if not replace:
                raise FileExistsError(f"{target} already exists. Use --replace after review.")
            backup_root.mkdir(parents=True, exist_ok=True)
            previous = Path(mkdtemp(prefix="studio-", dir=backup_root)) / target.name
            shutil.move(str(target), previous)
        try:
            staged.rename(target)
        except OSError:
            if previous is not None:
                shutil.move(str(previous), target)
            raise
        if previous is not None:
            print(f"Backup: {previous}")
        print(f"Installed: {target}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replace", action="store_true", help="Back up and update existing copies.")
    parser.add_argument("--dry-run", action="store_true", help="Print destinations without writing.")
    parser.add_argument("--home", type=Path, default=Path.home(), help="Target home directory.")
    args = parser.parse_args()
    home = args.home.expanduser().resolve()
    team_skills = sorted((SKILL_ROOT / "assets" / "team-skills").glob("studio-*.md"))
    if len(team_skills) != 7:
        parser.error("The distribution must include all seven department skills.")
    sources = [(NAME, SKILL_ROOT), *((path.stem, path) for path in team_skills)]
    copies = [(source, home / root / name) for root in (".agents/skills", ".claude/skills")
              for name, source in sources]
    try:
        conflicts = [str(target) for source, target in copies
                     if (target.exists() or target.is_symlink()) and target.resolve() != source.resolve()]
        if conflicts and not args.replace and not args.dry_run:
            raise FileExistsError("Existing skills. Review and use --replace to upgrade:\n" + "\n".join(conflicts))
        for source, target in copies:
            if args.dry_run:
                print(target)
            else:
                install(source, target, home / ".skill-backups", args.replace)
    except (OSError, ValueError) as error:
        print(f"Install error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
