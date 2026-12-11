#!/usr/bin/env python3
"""Install this portable skill into a Git project for Codex, Claude or both."""
import argparse
import ast
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

if __package__:
    from .skill_installation import (
        AGENT_DIRS, DEFAULT_REPOSITORY, InstallationError, backup_installs, remove_path,
        restore_backup, run_skills, skills_cli_base, skills_command, verify_skill,
    )
else:
    from skill_installation import (
        AGENT_DIRS, DEFAULT_REPOSITORY, InstallationError, backup_installs, remove_path,
        restore_backup, run_skills, skills_cli_base, skills_command, verify_skill,
    )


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
INSTRUCTION_TEMPLATE = Path("assets/AGENTS_ORCHESTRATION_SNIPPET.md")
MAX_DISTRIBUTION_FILE_BYTES = 16_384
VERSION_LINE = "AWO instructions version: "
VERSION_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


def git_root(p: Path) -> Path:
    result = subprocess.run(
        ["git", "-C", str(p), "rev-parse", "--show-toplevel"],
        text=True, capture_output=True, check=False, timeout=15,
    )
    if result.returncode:
        raise ValueError(f"Not a readable Git repository: {p}: {result.stderr.strip()}")
    return Path(result.stdout.strip()).resolve()


def read_instructions(file):
    try:
        mode = file.lstat().st_mode
    except FileNotFoundError:
        return ""
    if stat.S_ISLNK(mode):
        raise ValueError(f"Refusing to edit symlinked instruction file: {file}")
    if not stat.S_ISREG(mode):
        raise ValueError(f"Refusing to edit a non-regular instruction file: {file}")
    return file.read_bytes().decode("utf-8")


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


def _read_distribution_file(distribution: Path, relative: Path) -> str:
    file = distribution.absolute() / relative
    try:
        resolved = file.resolve(strict=True)
    except RuntimeError as exc:
        raise ValueError(f"Cannot resolve the skill distribution file: {file}") from exc
    if resolved != file or not stat.S_ISREG(file.lstat().st_mode):
        raise ValueError(f"Expected a regular file inside the skill distribution: {file}")
    with file.open("rb") as source:
        value = source.read(MAX_DISTRIBUTION_FILE_BYTES + 1)
    if len(value) > MAX_DISTRIBUTION_FILE_BYTES:
        raise ValueError(f"Skill distribution file is too large: {file}")
    return value.decode("utf-8")


def _template_body(file: Path, snippet: str) -> str:
    block = managed_block(file, snippet)
    if (not block or block[0] != NAME or block[1].strip() or block[3].strip()
            or not block[2].strip() or "\x00" in snippet
            or not block[2].startswith(("\n", "\r\n")) or not block[2].endswith("\n")):
        raise ValueError(f"Expected only the canonical AWO managed block in {file}")
    return block[2].replace("\r\n", "\n").strip("\n")


def read_instruction_template(distribution: Path) -> str:
    """Read the packaged managed block as validated data."""
    snippet = _read_distribution_file(distribution, INSTRUCTION_TEMPLATE)
    _template_body(distribution / INSTRUCTION_TEMPLATE, snippet)
    return snippet


def _source_version(distribution: Path) -> str:
    relative = Path("awo/__init__.py")
    try:
        statements = ast.parse(_read_distribution_file(distribution, relative)).body
    except SyntaxError as exc:
        raise ValueError(f"Invalid package metadata in {distribution / relative}") from exc
    values = [
        statement.value for statement in statements
        if isinstance(statement, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "__version__" for target in statement.targets)
    ]
    version = values[0].value if len(values) == 1 and isinstance(values[0], ast.Constant) else None
    if not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version):
        raise ValueError(f"Missing or invalid static AWO version in {distribution / relative}")
    return version


def _versioned_block(snippet: str, version: str, newline: str) -> str:
    if not VERSION_PATTERN.fullmatch(version):
        raise ValueError("Invalid AWO instructions version")
    body = _template_body(INSTRUCTION_TEMPLATE, snippet)
    lines = [line for line in body.split("\n") if not line.startswith(VERSION_LINE)]
    first = lines[0] if lines else ""
    heading, content = (first, lines[1:]) if first.startswith("#") else ("", lines)
    paragraphs = (heading, f"{VERSION_LINE}`{version}`.", "\n".join(content).strip("\n"))
    body = "\n\n".join(part for part in paragraphs if part)
    return f"{START}\n{body}\n{END}".replace("\n", newline)


def refresh_instruction_block(file: Path, original: str, snippet: str, version: str) -> str:
    """Refresh an opted-in canonical block, preserving all project-owned text."""
    block = managed_block(file, original)
    if not block or block[0] != NAME:
        return original
    _, before, body, after = block
    newline = "\r\n" if "\r\n" in body else "\n"
    return before + _versioned_block(snippet, version, newline) + after


def write_instructions(file, contents, *, expected=None):
    file.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", newline="", dir=file.parent, prefix=".herdr-write-", delete=False
        ) as tmp:
            temp = Path(tmp.name)
            tmp.write(contents)
        try:
            mode = file.lstat().st_mode
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISREG(mode):
                raise ValueError(f"Refusing to replace a non-regular instruction file: {file}")
            os.chmod(temp, stat.S_IMODE(mode))
        if expected is not None and read_instructions(file) != expected:
            raise ValueError(f"{file.name} changed before the managed refresh. The newer file was preserved.")
        temp.replace(file)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def append_block(file: Path, snippet: str, version: str | None, *, dry_run: bool) -> str:
    old = read_instructions(file)
    block = managed_block(file, old)
    if block:
        if block[0] == LEGACY_NAME:
            raise ValueError(
                "Legacy managed instructions found. Preview migration with scripts/migrate_skill.py "
                "--repo PROJECT --scope project --dry-run"
            )
        if version is None:
            return f"ALREADY LINKED {file}"
        new = refresh_instruction_block(file, old, snippet, version)
    else:
        newline = "\r\n" if "\r\n" in old else "\n"
        prefix = old or "# Project agent instructions"
        if not prefix.endswith(newline):
            prefix += newline
        if not prefix.endswith(newline * 2):
            prefix += newline
        new = prefix + _versioned_block(snippet, version or "unrecorded", newline) + newline
    if new == old:
        return f"ALREADY LINKED {file}"
    if dry_run:
        return f"WOULD UPDATE {file}"
    write_instructions(file, new, expected=old)
    return f"UPDATED {file}"


def add_claude_import(file: Path, *, dry_run: bool) -> str:
    existing = read_instructions(file)
    if any(line.strip() == "@AGENTS.md" for line in existing.splitlines()):
        return f"ALREADY IMPORTS {file}"
    newline = "\r\n" if "\r\n" in existing else "\n"
    separator = newline if existing and not existing.endswith(newline) else ""
    if dry_run:
        return f"WOULD UPDATE {file}"
    write_instructions(file, existing + separator + f"@AGENTS.md{newline}", expected=existing)
    return f"UPDATED {file}"


def install_directory(dest: Path, *, source: Path = SKILL_ROOT, force: bool, dry_run: bool) -> tuple[str, bool]:
    if dest.resolve() == source:
        return f"ALREADY SOURCE {dest}", True
    if dest.exists() or dest.is_symlink():
        if not force:
            return f"SKIPPED EXISTS {dest} (use --force to upgrade and retain backup)", False
        if dry_run:
            return f"WOULD BACK UP AND UPDATE {dest}", True
    else:
        if dry_run:
            return f"WOULD INSTALL {dest}", True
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
            if folder == source:
                ignored.update({"docs", ".agents", ".claude", ".codex"}.intersection(names))
            if folder == dest.parent and dest.name in names:
                ignored.add(dest.name)
            return ignored

        # Finish copying before moving the currently installed directory.
        shutil.copytree(source, staged, symlinks=True, ignore=ignore_local_files)
        if dest.exists() or dest.is_symlink():
            if not force:
                return f"SKIPPED EXISTS {dest} (use --force to upgrade and retain backup)", False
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
    return f"INSTALLED {dest}{backup_note}", True


def install_with_skills(root, targets, cli, *, force, dry_run, link_instructions):
    pending = []
    source_linked = False
    for agent, path in targets:
        if path.resolve() == SKILL_ROOT:
            print(f"ALREADY SOURCE {path}")
            source_linked = True
        elif (path.exists() or path.is_symlink()) and not force:
            print(f"SKIPPED EXISTS {path} (use --force to upgrade and retain backup)")
        else:
            pending.append((agent, path))
    if not pending:
        return source_linked, None
    if dry_run:
        for _, path in pending:
            action = "BACK UP AND UPDATE" if path.exists() or path.is_symlink() else "INSTALL"
            print(f"WOULD {action} {path} with Skills CLI")
        return True, None

    command = skills_command(cli, DEFAULT_REPOSITORY, NAME, (agent for agent, _ in pending), "project")
    # Snapshot only the selected skill paths and the project's lockfile.
    backup, states, lock = backup_installs(root, pending, DEFAULT_REPOSITORY, None, "project")
    changed = []
    try:
        for agent, path in pending:
            if not force and (path.exists() or path.is_symlink()):
                raise InstallationError(f"A skill appeared at {path} before installation. Its files were preserved.")
            if force:
                changed.append((agent, path))
                remove_path(path)
        changed = pending
        run_skills(command, root)
        for _, path in pending:
            verify_skill(path)
        metadata = None
        if link_instructions:
            versions = {(read_instruction_template(path), _source_version(path)) for _, path in pending}
            if len(versions) != 1:
                raise InstallationError("The installed skill copies disagree on their instructions or version.")
            metadata = versions.pop()
    except (OSError, ValueError, subprocess.SubprocessError, InstallationError, KeyboardInterrupt):
        restore_backup(root, backup, changed, states, "project", lock)
        print(f"Previous skill files were restored from {backup}.", file=sys.stderr)
        raise
    for _, path in pending:
        print(f"INSTALLED {path} with Skills CLI")
    if any(state["kind"] != "missing" for state in states.values()) or lock["kind"] != "missing":
        print(f"Previous skill files and lockfile backed up at {backup}.")
    return True, metadata


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", required=True, type=Path, help="Any directory inside target Git repo")
    ap.add_argument("--agents", choices=["both", "codex", "claude"], default="both")
    ap.add_argument("--link-instructions", action="store_true", help="Link or refresh the managed AGENTS.md directive and CLAUDE.md import")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="Upgrade existing skill folders, keeping timestamped backups")
    ap.add_argument("--use-npx", action="store_true", help="Run Skills CLI with npx for installation")
    args = ap.parse_args(argv)
    try:
        root = git_root(args.repo.expanduser().resolve())
        if args.link_instructions:
            snippet = read_instruction_template(SKILL_ROOT)
            version = _source_version(SKILL_ROOT)
        print(f"REPOSITORY {root}")
        agents = AGENT_DIRS if args.agents == "both" else (args.agents,)
        targets = [(agent, root.joinpath(*AGENT_DIRS[agent], NAME)) for agent in agents]
        for _, target in targets:
            legacy = target.with_name(LEGACY_NAME)
            if legacy.exists() or legacy.is_symlink():
                raise FileExistsError(
                    f"Legacy skill found at {legacy}. Preview migration with scripts/migrate_skill.py "
                    "--repo PROJECT --scope project --dry-run"
                )
        if args.link_instructions:
            append_block(root / "AGENTS.md", snippet, version, dry_run=True)
            if "claude" in agents:
                claude = root / "CLAUDE.md"
                block = managed_block(claude, read_instructions(claude))
                if block and block[0] == LEGACY_NAME:
                    raise ValueError(
                        "Legacy managed Claude instructions found. Preview migration with "
                        "scripts/migrate_skill.py --repo PROJECT --scope project --dry-run"
                    )

        cli = skills_cli_base(use_npx=args.use_npx)
        if cli:
            source_linked, metadata = install_with_skills(
                root, targets, cli, force=args.force, dry_run=args.dry_run,
                link_instructions=args.link_instructions,
            )
            if metadata is not None:
                snippet, version = metadata
        else:
            source_linked = False
            for _, target in targets:
                message, uses_source = install_directory(target, force=args.force, dry_run=args.dry_run)
                print(message)
                source_linked |= uses_source
        if args.link_instructions:
            print(append_block(root / "AGENTS.md", snippet, version if source_linked else None, dry_run=args.dry_run))
            if "claude" in agents:
                print(add_claude_import(root / "CLAUDE.md", dry_run=args.dry_run))
        print("No Herdr worktrees or sessions created. New agent sessions may be needed to load skills.")
        return 0
    except KeyboardInterrupt:
        print("Installation interrupted.", file=sys.stderr)
        return 130
    except (OSError, ValueError, subprocess.SubprocessError, InstallationError) as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
