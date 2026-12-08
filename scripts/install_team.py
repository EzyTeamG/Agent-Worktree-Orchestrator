#!/usr/bin/env python3
"""Install the orchestrator and department skills globally for both CLIs."""
import argparse
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory, mkdtemp

SKILL_ROOT = Path(__file__).resolve().parents[1]
NAME = "agent-worktree-orchestrator"
LEGACY_NAME = "herdr-worktree-orchestrator"
DEPARTMENT_GUIDES = {
    "studio-cto-office": Path("references/technical-research.md"),
    "studio-technical-staffing": Path("references/technical-staffing.md"),
}


def bundled_guide(source):
    relative = DEPARTMENT_GUIDES.get(source.stem)
    if relative is None:
        return None
    guide = source.parent / relative
    if not guide.is_file() or guide.resolve() != guide:
        raise ValueError(f"The department skill guide must be a regular file in the local distribution: {guide}")
    return guide


def stage_copy(source, staged):
    if source.is_dir():
        ignore_generated = shutil.ignore_patterns(".git", "__pycache__", "*.pyc")

        def ignore_local_files(directory, names):
            folder = Path(directory)
            ignored = ignore_generated(directory, names)
            ignored.update(name for name in names if (folder / name).is_symlink())
            if folder == source:
                ignored.update({"docs", ".agents", ".claude", ".codex"}.intersection(names))
            if folder == staged.parent.parent:
                ignored.add(staged.parent.name)
            return ignored

        shutil.copytree(source, staged, symlinks=True, ignore=ignore_local_files)
    else:
        staged.mkdir()
        shutil.copyfile(source, staged / "SKILL.md")
        guide = bundled_guide(source)
        if guide is not None:
            destination = staged / guide.relative_to(source.parent)
            destination.parent.mkdir(parents=True)
            shutil.copyfile(guide, destination)


def install(source, target, backup_root, replace):
    if target.resolve() == source.resolve():
        print(f"Already installed: {target}")
        return
    if target.is_relative_to(source.resolve()):
        raise ValueError(f"Installation would recurse into its source: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".studio-install-", dir=target.parent) as staging:
        staged = Path(staging) / target.name
        stage_copy(source, staged)
        previous = None
        retired = None
        if target.exists() or target.is_symlink():
            if not replace:
                raise FileExistsError(f"{target} already exists. Use --replace after review.")
            backup_root.mkdir(parents=True, exist_ok=True)
            previous = Path(mkdtemp(prefix="studio-", dir=backup_root)) / target.name
            retired = previous
            if previous.parent.stat().st_dev != target.parent.stat().st_dev:
                # Copy across filesystems before changing the active installation.
                if target.is_dir() and not target.is_symlink():
                    shutil.copytree(target, previous, symlinks=True)
                else:
                    shutil.copy2(target, previous, follow_symlinks=False)
                retired = Path(staging) / ".previous"
        try:
            if retired is not None:
                target.rename(retired)
            staged.rename(target)
        except (OSError, KeyboardInterrupt):
            backup_exists = retired is not None and (retired.exists() or retired.is_symlink())
            if backup_exists and not (target.exists() or target.is_symlink()):
                retired.rename(target)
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
    department_root = SKILL_ROOT / "assets" / "team-skills"
    if department_root.resolve() != department_root:
        parser.error("The department skill directory must be part of the local distribution.")
    team_skills = sorted(
        path for path in department_root.glob("studio-*.md")
        if path.is_file() and not path.is_symlink()
    )
    if len(team_skills) != 8:
        parser.error("The distribution must include all eight department skills.")
    sources = [(NAME, SKILL_ROOT), *((path.stem, path) for path in team_skills)]
    copies = [(source, home / root / name) for root in (".agents/skills", ".claude/skills")
              for name, source in sources]
    try:
        legacy = [
            target.with_name(LEGACY_NAME) for _, target in copies if target.name == NAME
        ]
        installed_legacy = [str(path) for path in legacy if path.exists() or path.is_symlink()]
        if installed_legacy:
            raise FileExistsError(
                "Legacy skills found. Preview migration with scripts/migrate_skill.py "
                "--repo PROJECT --scope global --dry-run (pass the same --home if used):\n"
                + "\n".join(installed_legacy)
            )
        conflicts = [str(target) for source, target in copies
                     if (target.exists() or target.is_symlink()) and target.resolve() != source.resolve()]
        if conflicts and not args.replace and not args.dry_run:
            raise FileExistsError("Existing skills. Review and use --replace to upgrade:\n" + "\n".join(conflicts))
        for source in team_skills:
            bundled_guide(source)
        for source, target in copies:
            if args.dry_run:
                print(target)
            else:
                install(source, target, home / ".skill-backups", args.replace)
    except KeyboardInterrupt:
        print("Installation interrupted.", file=sys.stderr)
        return 130
    except (OSError, ValueError) as error:
        print(f"Install error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
