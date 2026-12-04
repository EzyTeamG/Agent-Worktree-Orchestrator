#!/usr/bin/env python3
"""Check for a stable skill release and install it with the Skills CLI after approval."""

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

if __package__:
    from .install_project import (
        managed_block, read_instruction_template, read_instructions, refresh_instruction_block, write_instructions,
    )
else:
    from install_project import (
        managed_block, read_instruction_template, read_instructions, refresh_instruction_block, write_instructions,
    )

DEFAULT_REPOSITORY = "EzyTeamG/Agent-Worktree-Orchestrator"
PREVIOUS_REPOSITORY = "ezyteamg/herdr-worktree-orchestrator"
SKILL_NAME = "agent-worktree-orchestrator"
LEGACY_SKILL_NAME = "herdr-worktree-orchestrator"
LEGACY_RELEASE_TAGS = {"0.0.2", "0.0.3", "0.0.4", "0.0.5"}
# Keep the existing release marker and Git metadata paths across the rename.
RELEASE_MARKER = ".herdr-release"
UPDATE_LOG_PATH = "herdr-worktree-orchestrator/update-check.json"
BACKUP_ROOT_PATH = "herdr-worktree-orchestrator/backups"
CHECK_INTERVAL = timedelta(hours=24)
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_NOTES_PREVIEW = 8_000

AGENT_DIRS = {
    "codex": (".agents", "skills"),
    "claude": (".claude", "skills"),
}


class UpdateError(Exception):
    """An expected update error with a user-facing explanation."""


def read_url(url):
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "agent-worktree-orchestrator-updater",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            data = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        if exc.code == 404:
            raise UpdateError(
                f"No published stable release was found for {url.split('/repos/')[-1].split('/releases')[0]}."
            ) from exc
        raise UpdateError(f"GitHub request failed with HTTP {exc.code}.") from exc
    except (URLError, TimeoutError) as exc:
        raise UpdateError(f"Could not reach GitHub: {exc}") from exc
    if len(data) > MAX_RESPONSE_BYTES:
        raise UpdateError("The GitHub release metadata response exceeds the allowed size.")
    return data


def latest_stable_release(repository):
    api_url = f"https://api.github.com/repos/{repository}/releases/latest"
    try:
        payload = json.loads(read_url(api_url))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise UpdateError("GitHub returned an invalid release response.") from exc

    if not isinstance(payload, dict):
        raise UpdateError("GitHub returned an invalid release response.")
    if payload.get("draft") or payload.get("prerelease"):
        raise UpdateError("The GitHub release endpoint returned a draft or prerelease; refusing to install it.")

    tag = payload.get("tag_name")
    if not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", tag):
        raise UpdateError("The GitHub release does not include a valid release tag.")

    release_url = payload.get("html_url")
    if not isinstance(release_url, str) or not release_url.startswith("https://github.com/"):
        raise UpdateError("The GitHub release URL is missing or invalid.")

    body = payload.get("body")
    if body is None:
        body = ""
    if not isinstance(body, str):
        raise UpdateError("The GitHub release notes are invalid.")

    return {
        "tag": tag,
        "url": release_url,
        "body": body,
        "published_at": payload.get("published_at"),
    }


def project_root(repo_path):
    result = subprocess.run(
        ["git", "-C", str(repo_path), "rev-parse", "--show-toplevel"],
        text=True,
        capture_output=True,
        check=False,
        timeout=15,
    )
    if result.returncode:
        detail = result.stderr.strip() or "not a Git repository"
        raise UpdateError(f"Invalid --repo path {repo_path}: {detail}")
    return Path(result.stdout.strip()).resolve()


def git_directory(root):
    result = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--absolute-git-dir"],
        text=True,
        capture_output=True,
        check=False,
        timeout=15,
    )
    if result.returncode or not result.stdout.strip():
        detail = result.stderr.strip() or "could not resolve the Git directory"
        raise UpdateError(f"Could not locate the Git metadata directory: {detail}")
    return Path(result.stdout.strip()).expanduser()


def update_log_path(root):
    return git_directory(root) / UPDATE_LOG_PATH


def skills_lock_path(root, scope):
    if scope == "global":
        return Path.home() / ".agents" / ".skill-lock.json"
    return root / "skills-lock.json"


def read_update_log(path):
    if path.is_symlink() or not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(record, dict):
        return None

    checked_at = record.get("checked_at")
    tag = record.get("latest_tag")
    repository = record.get("repository")
    if not isinstance(checked_at, str) or not isinstance(tag, str) or not tag:
        return None
    if not isinstance(repository, str) or not repository:
        return None
    try:
        parsed_at = datetime.fromisoformat(checked_at)
    except ValueError:
        return None
    if parsed_at.tzinfo is None:
        return None

    return {
        "checked_at": parsed_at.astimezone(timezone.utc),
        "latest_tag": tag,
        "repository": repository,
        "release_body": record.get("release_body", ""),
        "release_url": record.get("release_url", ""),
        "published_at": record.get("published_at"),
    }


def check_is_recent(record, now):
    if record is None:
        return False
    elapsed = now - record["checked_at"]
    return timedelta(0) <= elapsed < CHECK_INTERVAL


def write_update_log(path, repository, release, checked_at):
    if path.is_symlink():
        raise UpdateError(f"Refusing to overwrite symlinked update log: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, prefix=".update-check-", delete=False
        ) as temporary:
            json.dump(
                {
                    "checked_at": checked_at.astimezone(timezone.utc).isoformat(),
                    "latest_tag": release["tag"],
                    "repository": repository,
                    "release_body": release["body"],
                    "release_url": release["url"],
                    "published_at": release.get("published_at"),
                },
                temporary,
                ensure_ascii=False,
            )
            temporary.write("\n")
            temporary_path = Path(temporary.name)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def save_update_log(path, repository, release, checked_at):
    try:
        write_update_log(path, repository, release, checked_at)
    except (OSError, UpdateError) as exc:
        print(f"WARNING: could not save the 24-hour update check log: {exc}", file=sys.stderr)


def selected_installs(root, agents, scope, skill_name=SKILL_NAME):
    names = ("codex", "claude") if agents == "both" else (agents,)
    target_root = Path.home() if scope == "global" else root
    return [
        (name, target_root.joinpath(*AGENT_DIRS[name], skill_name))
        for name in names
    ]


def repository_key(repository):
    key = repository.casefold()
    return DEFAULT_REPOSITORY.casefold() if key == PREVIOUS_REPOSITORY else key


def release_skill_name(repository, tag):
    if repository_key(repository) == DEFAULT_REPOSITORY.casefold() and tag in LEGACY_RELEASE_TAGS:
        return LEGACY_SKILL_NAME
    return SKILL_NAME


def release_targets(root, agents, scope, repository, tag):
    renamed = selected_installs(root, agents, scope)
    legacy = selected_installs(root, agents, scope, LEGACY_SKILL_NAME)
    renamed_present = {path for _, path in renamed if path.is_symlink() or path.exists()}
    legacy_present = {path for _, path in legacy if path.is_symlink() or path.exists()}
    if release_skill_name(repository, tag) == LEGACY_SKILL_NAME:
        if renamed_present or not legacy_present:
            return renamed, (
                f"Release {tag} publishes only the legacy skill selector `{LEGACY_SKILL_NAME}`. "
                f"Wait for a stable release that includes `{SKILL_NAME}` for release-based updates."
            )
        return legacy, None
    if legacy_present:
        targets = [
            (name, path if path in renamed_present else old_path)
            for (name, path), (_, old_path) in zip(renamed, legacy)
        ]
        return targets, (
            f"Legacy skill copies detected. From a trusted checkout of the renamed skill, preview "
            f"with `python3 scripts/migrate_skill.py --repo PROJECT --scope {scope} "
            f"--agents {agents} --dry-run` before updating."
        )
    return renamed, None


def installed_release(path, repository):
    marker = path / RELEASE_MARKER
    if not path.is_dir() or not (path / "SKILL.md").is_file() or marker.is_symlink() or not marker.is_file():
        return None
    try:
        value = marker.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    source, separator, tag = value.rpartition("@")
    return tag if separator and repository_key(source) == repository_key(repository) else None


def current_version(installs, repository):
    states = []
    for name, path in installs:
        if not path.exists() and not path.is_symlink():
            states.append((name, "missing"))
            continue
        version = installed_release(path, repository)
        states.append((name, version or "unrecorded"))

    versions = {version for _, version in states}
    if len(states) == 1 and states[0][1] not in ("missing", "unrecorded"):
        return states[0][1]
    if states and all(version == states[0][1] for _, version in states) and states[0][1] not in ("missing", "unrecorded"):
        return states[0][1]
    if all(version == "missing" for _, version in states):
        return "not installed"
    if len(versions) == 1:
        return next(iter(versions))
    detail = ", ".join(f"{name}: {version}" for name, version in states)
    return f"mixed/unrecorded ({detail})"


def is_current(installs, repository, tag):
    return bool(installs) and all(
        path.is_dir()
        and (path / "SKILL.md").is_file()
        and installed_release(path, repository) == tag
        for _, path in installs
    )


def cached_or_latest(repository, log_path, force_check):
    now = datetime.now(timezone.utc)
    cached = read_update_log(log_path)
    if (
        not force_check
        and check_is_recent(cached, now)
        and repository_key(cached["repository"]) == repository_key(repository)
        and isinstance(cached.get("release_body"), str)
        and isinstance(cached.get("release_url"), str)
        and cached["release_url"]
    ):
        return {
            "tag": cached["latest_tag"],
            "url": cached["release_url"],
            "body": cached["release_body"],
            "published_at": cached.get("published_at"),
        }, True

    release = latest_stable_release(repository)
    save_update_log(log_path, repository, release, datetime.now(timezone.utc))
    return release, False


def print_release_details(current, release, repository):
    print(f"Current version: {current}")
    print(f"Latest stable version: {release['tag']}")
    print(f"Release: {release['url']}")
    notes = release["body"].strip()
    if notes:
        if len(notes) > MAX_NOTES_PREVIEW:
            notes = notes[:MAX_NOTES_PREVIEW].rstrip() + "\n\n[Release notes truncated; open the release link for the full notes.]"
        print("Changes:")
        print(notes)
    else:
        print("Changes: No release notes were published.")


def remove_path(path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def backup_installs(root, installs, repository, tag, scope, *, project_instructions=None):
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%S%fZ")
    backup_root = git_directory(root) / BACKUP_ROOT_PATH / f"{stamp}-{tag}"
    backup_root.mkdir(mode=0o700, parents=True, exist_ok=False)
    states = {}
    try:
        for name, path in installs:
            state = {"kind": "missing"}
            if path.is_symlink():
                link_target = os.readlink(path)
                state = {"kind": "symlink", "link_target": link_target}
                resolved = path.resolve()
                if resolved.is_dir() and (resolved / "SKILL.md").is_file():
                    destination = backup_root / "installs" / name
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(resolved, destination, symlinks=True)
                    state["backup"] = str(destination.relative_to(backup_root))
            elif path.is_dir():
                destination = backup_root / "installs" / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(path, destination, symlinks=True)
                state = {"kind": "directory", "backup": str(destination.relative_to(backup_root))}
            elif path.exists():
                destination = backup_root / "installs" / f"{name}.file"
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, destination)
                state = {"kind": "file", "backup": str(destination.relative_to(backup_root))}
            states[name] = state

        lock_path = skills_lock_path(root, scope)
        lock_backup_name = lock_path.name
        lock_state = {"kind": "missing"}
        if lock_path.is_file() and not lock_path.is_symlink():
            destination = backup_root / lock_backup_name
            shutil.copy2(lock_path, destination)
            lock_state = {"kind": "file", "backup": lock_backup_name}
        elif lock_path.is_symlink():
            destination = backup_root / lock_backup_name
            destination.write_text(os.readlink(lock_path), encoding="utf-8")
            lock_state = {"kind": "symlink", "link_target": os.readlink(lock_path)}

        manifest = {
            "created_at": now.isoformat(),
            "repository": repository,
            "approved_release": tag,
            "targets": states,
            "skills_lock": lock_state,
        }
        if project_instructions is not None:
            (backup_root / "AGENTS.md").write_bytes(project_instructions.encode("utf-8"))
            manifest["project_instructions"] = "AGENTS.md"
        (backup_root / "backup-manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    except Exception:
        shutil.rmtree(backup_root, ignore_errors=True)
        raise
    return backup_root, states, lock_state


def restore_backup(root, backup_root, installs, states, scope, lock_state):
    for name, path in installs:
        remove_path(path)
        state = states.get(name, {"kind": "missing"})
        if state["kind"] == "directory":
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(backup_root / state["backup"], path, symlinks=True)
        elif state["kind"] == "file":
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup_root / state["backup"], path)
        elif state["kind"] == "symlink":
            path.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(state["link_target"], path, target_is_directory=True)

    lock_path = skills_lock_path(root, scope)
    remove_path(lock_path)
    if lock_state["kind"] == "file":
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup_root / lock_state["backup"], lock_path)
    elif lock_state["kind"] == "symlink":
        os.symlink(lock_state["link_target"], lock_path)


def skills_cli_base():
    installed_cli = shutil.which("skills")
    if installed_cli:
        return [installed_cli]
    npx = shutil.which("npx")
    if npx:
        return [npx, "--yes", "skills"]
    raise UpdateError("Skills CLI is unavailable; install Node.js/npm or add `skills` to PATH.")


def skills_add_command(repository, tag, agents, scope, cli_base=None):
    command = list(cli_base if cli_base is not None else skills_cli_base())
    command.extend(["add", f"{repository}@{tag}", "--skill", release_skill_name(repository, tag)])
    selected = ("codex", "claude-code") if agents == "both" else (("codex",) if agents == "codex" else ("claude-code",))
    for agent in selected:
        command.extend(["--agent", agent])
    command.extend(["--copy", "--yes"])
    if scope == "global":
        command.append("--global")
    return command


def linked_project_instructions(path):
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(mode):
        print(f"Skipping the AGENTS.md refresh for a non-regular file: {path}", file=sys.stderr)
        return None
    content = read_instructions(path)
    block = managed_block(path, content)
    return content if block and block[0] == SKILL_NAME else None


def apply_approved_release(root, agents, scope, repository, approved_tag, log_path):
    release = latest_stable_release(repository)
    installs, blocked = release_targets(root, agents, scope, repository, release["tag"])
    if release["tag"] != approved_tag:
        save_update_log(log_path, repository, release, datetime.now(timezone.utc))
        current = current_version(installs, repository)
        print_release_details(current, release, repository)
        print(
            f"The latest release changed after approval (approved {approved_tag}); "
            "no files were changed. Review this release and approve it separately."
        )
        return 2
    if blocked:
        raise UpdateError(blocked)

    instructions = root / "AGENTS.md"
    original = None
    if scope == "project" and release_skill_name(repository, approved_tag) == SKILL_NAME:
        original = linked_project_instructions(instructions)

    command = skills_add_command(repository, approved_tag, agents, scope)
    backup_root, states, lock_state = backup_installs(
        root, installs, repository, approved_tag, scope, project_instructions=original,
    )

    updated_instructions = None
    try:
        for _, path in installs:
            remove_path(path)
        print(f"Installing {repository}@{approved_tag} with Skills CLI...")
        result = subprocess.run(command, cwd=str(root), check=False, timeout=600)
        if result.returncode:
            raise UpdateError(f"Skills CLI exited with status {result.returncode}.")

        for name, path in installs:
            if path.is_symlink() or not path.is_dir() or not (path / "SKILL.md").is_file():
                raise UpdateError(f"Skills CLI did not install the expected skill for {name}: {path}")
            marker = path / RELEASE_MARKER
            if marker.is_symlink() or (marker.exists() and not marker.is_file()):
                raise UpdateError(f"Skills CLI installed an invalid release marker for {name}: {marker}")
            marker.write_text(f"{repository}@{approved_tag}\n", encoding="utf-8")
        if original is not None:
            templates = {read_instruction_template(path) for _, path in installs}
            if len(templates) != 1:
                raise UpdateError("The approved skill copies contain different AGENTS.md templates.")
            updated = refresh_instruction_block(instructions, original, templates.pop(), approved_tag)
            if updated != original:
                updated_instructions = updated
                write_instructions(instructions, updated, expected=original)
    except (OSError, ValueError, subprocess.SubprocessError, UpdateError, KeyboardInterrupt) as exc:
        try:
            restore_backup(root, backup_root, installs, states, scope, lock_state)
            if updated_instructions is not None and read_instructions(instructions) == updated_instructions:
                write_instructions(instructions, original, expected=updated_instructions)
        except (OSError, ValueError) as restore_exc:
            raise UpdateError(
                f"Update failed ({exc}); restore also failed ({restore_exc}). "
                f"The previous skill backup is retained at {backup_root}."
            ) from restore_exc
        if isinstance(exc, KeyboardInterrupt):
            print(f"The previous installation was restored from {backup_root}.", file=sys.stderr)
            raise
        raise UpdateError(
            f"Update failed ({exc}); the previous installation was restored. "
            f"Its backup is retained at {backup_root}."
        ) from exc

    save_update_log(log_path, repository, release, datetime.now(timezone.utc))
    if updated_instructions is not None:
        print(f"Refreshed the managed AGENTS.md instructions to {approved_tag}.")
    print(f"Updated to {approved_tag}. Previous skill files are backed up at {backup_root}.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path, help="Git project containing the skill installation")
    parser.add_argument("--agents", choices=("both", "codex", "claude"), default="both")
    parser.add_argument("--scope", choices=("project", "global"), default="project", help="Update project skill copies or user-wide copies")
    parser.add_argument("--check-only", action="store_true", help="Check and display release details without prompting or installing")
    parser.add_argument("--approved-version", help="Install this exact release after the user has approved it")
    parser.add_argument("--force-check", action="store_true", help="Ignore the 24-hour check log and query GitHub now")
    parser.add_argument(
        "--github-repository",
        default=DEFAULT_REPOSITORY,
        help=f"GitHub owner/repository to update from (default: {DEFAULT_REPOSITORY})",
    )
    args = parser.parse_args(argv)
    if args.check_only and args.approved_version:
        parser.error("--check-only cannot be combined with --approved-version")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.github_repository):
        parser.error("--github-repository must use the OWNER/REPOSITORY format")
    if args.approved_version and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", args.approved_version):
        parser.error("--approved-version must be a valid release tag")

    try:
        root = project_root(args.repo.expanduser().resolve())
        log_path = update_log_path(root)
        if args.approved_version:
            return apply_approved_release(
                root,
                args.agents,
                args.scope,
                args.github_repository,
                args.approved_version,
                log_path,
            )

        release, from_cache = cached_or_latest(
            args.github_repository, log_path, args.force_check
        )
        installs, blocked = release_targets(root, args.agents, args.scope, args.github_repository, release["tag"])
        current = current_version(installs, args.github_repository)
        if blocked:
            print_release_details(current, release, args.github_repository)
            print(blocked)
            return 0
        if is_current(installs, args.github_repository, release["tag"]):
            print(f"Current version: {current}")
            print(f"Up to date with latest stable release {release['tag']}.")
            if from_cache:
                record = read_update_log(log_path)
                if record:
                    next_check = record["checked_at"] + CHECK_INTERVAL
                    print(f"Next GitHub check after {next_check.isoformat()} UTC; use --force-check to check now.")
            return 0

        print_release_details(current, release, args.github_repository)
        print("No skill files were changed by this check.")
        if args.check_only:
            print(
                f"After the user approves, run again with --approved-version {release['tag']}."
            )
            return 0

        if not sys.stdin.isatty():
            print(
                f"Approval is required. Ask the user before updating, then pass "
                f"--approved-version {release['tag']}."
            )
            return 0

        answer = input(f"Update from {current} to {release['tag']} with Skills CLI? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            print("Update declined; no files were changed.")
            return 0
        return apply_approved_release(
            root,
            args.agents,
            args.scope,
            args.github_repository,
            release["tag"],
            log_path,
        )
    except KeyboardInterrupt:
        print("Update interrupted.", file=sys.stderr)
        return 130
    except (OSError, ValueError, subprocess.SubprocessError, UpdateError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
