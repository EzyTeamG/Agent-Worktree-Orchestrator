#!/usr/bin/env python3
"""Install the latest stable GitHub release of this skill into a project."""
import argparse
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tempfile
import zipfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


DEFAULT_REPOSITORY = "EzyTeamG/herdr-worktree-orchestrator"
MAX_DOWNLOAD_BYTES = 32 * 1024 * 1024
MAX_EXTRACTED_BYTES = 128 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 10_000
RELEASE_MARKER = ".herdr-release"
UPDATE_LOG_PATH = "herdr-worktree-orchestrator/update-check.json"
CHECK_INTERVAL = timedelta(hours=24)


class UpdateError(Exception):
    """An expected update error with a user-facing explanation."""


def read_url(url, *, limit):
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "herdr-worktree-orchestrator-updater",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    data = bytearray()
    try:
        with urlopen(request, timeout=30) as response:
            while True:
                chunk = response.read(min(1024 * 1024, limit + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > limit:
                    raise UpdateError(f"Download is larger than the allowed {limit} bytes.")
    except HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("GitHub returned 404 while looking up the release.") from exc
        raise UpdateError(f"GitHub request failed with HTTP {exc.code}.") from exc
    except (URLError, TimeoutError) as exc:
        raise UpdateError(f"Could not reach GitHub: {exc}") from exc
    return bytes(data)


def latest_stable_release(repository):
    api_url = f"https://api.github.com/repos/{repository}/releases/latest"
    try:
        payload = json.loads(read_url(api_url, limit=1024 * 1024))
    except UpdateError as exc:
        if "404" in str(exc):
            raise UpdateError(
                f"No published stable release was found for {repository}. "
                "GitHub excludes drafts and prereleases from /releases/latest; "
                "publish a non-prerelease release first."
            ) from exc
        raise
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise UpdateError("GitHub returned an invalid release response.") from exc

    if not isinstance(payload, dict):
        raise UpdateError("GitHub returned an invalid release response.")
    if payload.get("draft") or payload.get("prerelease"):
        raise UpdateError("The GitHub release endpoint returned a draft or prerelease; refusing to install it.")
    tag = payload.get("tag_name")
    archive_url = payload.get("zipball_url")
    if not isinstance(tag, str) or not tag.strip():
        raise UpdateError("The GitHub release does not include a valid tag name.")
    if not isinstance(archive_url, str) or not archive_url:
        raise UpdateError("The GitHub release archive URL is missing or invalid.")
    parsed_url = urlsplit(archive_url)
    if parsed_url.scheme != "https" or parsed_url.hostname != "api.github.com":
        raise UpdateError("The GitHub release archive URL is missing or is not a trusted GitHub API URL.")
    return tag, archive_url


def extract_release(archive, destination):
    try:
        zipped = zipfile.ZipFile(io.BytesIO(archive))
    except zipfile.BadZipFile as exc:
        raise UpdateError("The GitHub release archive is not a valid ZIP file.") from exc

    with zipped:
        entries = zipped.infolist()
        if len(entries) > MAX_ARCHIVE_ENTRIES:
            raise UpdateError("The release archive contains too many files.")

        root_name = None
        extracted_size = 0
        parsed_entries = []
        seen = set()
        for info in entries:
            if "\\" in info.filename:
                raise UpdateError("The release archive contains an invalid path.")
            archive_path = PurePosixPath(info.filename)
            if archive_path.is_absolute() or not archive_path.parts or any(
                part in ("", ".", "..") for part in archive_path.parts
            ):
                raise UpdateError("The release archive contains an unsafe path.")
            if root_name is None:
                root_name = archive_path.parts[0]
            elif archive_path.parts[0] != root_name:
                raise UpdateError("The release archive does not have a single project root.")

            unix_mode = info.external_attr >> 16
            if stat.S_ISLNK(unix_mode):
                raise UpdateError("The release archive contains a symbolic link; refusing to extract it.")
            if not info.is_dir():
                extracted_size += info.file_size
                if extracted_size > MAX_EXTRACTED_BYTES:
                    raise UpdateError("The release archive expands beyond the allowed size.")

            relative_parts = archive_path.parts[1:]
            if not relative_parts and not info.is_dir():
                raise UpdateError("The release archive root is not a directory.")
            relative_key = tuple(relative_parts)
            if relative_key in seen and relative_parts:
                raise UpdateError("The release archive contains duplicate file paths.")
            if relative_parts:
                seen.add(relative_key)
            parsed_entries.append((info, relative_parts, unix_mode))

        if not root_name:
            raise UpdateError("The release archive is empty.")
        root = destination / root_name
        root.mkdir(parents=True, exist_ok=True)

        for info, relative_parts, unix_mode in parsed_entries:
            target = root.joinpath(*relative_parts)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zipped.open(info) as source, target.open("wb") as output:
                remaining = info.file_size
                while remaining:
                    chunk = source.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise UpdateError("The release archive ended before a file was fully extracted.")
                    output.write(chunk)
                    remaining -= len(chunk)
                if source.read(1):
                    raise UpdateError("The release archive contains a file larger than its declared size.")
            permissions = stat.S_IMODE(unix_mode)
            if permissions:
                os.chmod(target, permissions)

    return root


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


def installed_paths(root, agents):
    paths = []
    if agents in ("both", "codex"):
        paths.append(root / ".agents" / "skills" / "herdr-worktree-orchestrator")
    if agents in ("both", "claude"):
        paths.append(root / ".claude" / "skills" / "herdr-worktree-orchestrator")
    return paths


def already_current(root, agents, repository, tag):
    targets = installed_paths(root, agents)
    return bool(targets) and all(
        (target / RELEASE_MARKER).is_file()
        and (target / RELEASE_MARKER).read_text(encoding="utf-8").strip() == f"{repository}@{tag}"
        for target in targets
    )


def update_log_path(root):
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
    git_directory = Path(result.stdout.strip()).expanduser()
    return git_directory / UPDATE_LOG_PATH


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
    if (
        not isinstance(checked_at, str)
        or not isinstance(tag, str)
        or not tag
        or not isinstance(repository, str)
        or not repository
    ):
        return None
    try:
        parsed_at = datetime.fromisoformat(checked_at)
    except ValueError:
        return None
    if parsed_at.tzinfo is None:
        return None
    return parsed_at.astimezone(timezone.utc), tag, repository


def check_is_recent(record, now):
    if record is None:
        return False
    checked_at = record[0]
    elapsed = now - checked_at
    return timedelta(0) <= elapsed < CHECK_INTERVAL


def write_update_log(path, repository, tag, checked_at):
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
                    "latest_tag": tag,
                    "repository": repository,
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


def save_update_log(path, repository, tag, checked_at):
    try:
        write_update_log(path, repository, tag, checked_at)
    except (OSError, UpdateError) as exc:
        print(f"WARNING: could not save the 24-hour update check log: {exc}", file=sys.stderr)


def validate_skill_root(root):
    required = (
        root / "SKILL.md",
        root / "scripts" / "install_project.py",
        root / "assets" / "AGENTS_ORCHESTRATION_SNIPPET.md",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise UpdateError("The release archive is missing required skill files: " + ", ".join(missing))
    if "name: herdr-worktree-orchestrator" not in (root / "SKILL.md").read_text(encoding="utf-8")[:1000]:
        raise UpdateError("The GitHub release archive does not contain the expected skill.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path, help="Git project where the skill is installed")
    parser.add_argument("--agents", choices=("both", "codex", "claude"), default="both")
    parser.add_argument("--link-instructions", action="store_true", help="Also add the optional AGENTS.md / CLAUDE.md links")
    parser.add_argument("--dry-run", action="store_true", help="Download the release and preview changes without installing")
    parser.add_argument("--force-check", action="store_true", help="Ignore the 24-hour check log and query GitHub now")
    parser.add_argument(
        "--github-repository",
        default=DEFAULT_REPOSITORY,
        help=f"GitHub owner/repository to update from (default: {DEFAULT_REPOSITORY})",
    )
    args = parser.parse_args()

    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.github_repository):
        parser.error("--github-repository must use the OWNER/REPOSITORY format")

    try:
        root = project_root(args.repo.expanduser().resolve())
        log_path = update_log_path(root)
        now = datetime.now(timezone.utc)
        cached_check = read_update_log(log_path)
        if (
            not args.force_check
            and check_is_recent(cached_check, now)
            and cached_check is not None
            and cached_check[2] == args.github_repository
            and already_current(root, args.agents, args.github_repository, cached_check[1])
            and not args.link_instructions
        ):
            next_check = cached_check[0] + CHECK_INTERVAL
            print(
                f"Up to date: {cached_check[1]} (checked {cached_check[0].isoformat()}). "
                f"Next GitHub check after {next_check.isoformat()} UTC. Use --force-check to check now."
            )
            return 0

        tag, archive_url = latest_stable_release(args.github_repository)
        check_completed_at = datetime.now(timezone.utc)
        save_update_log(log_path, args.github_repository, tag, check_completed_at)
        if already_current(root, args.agents, args.github_repository, tag) and not args.link_instructions:
            print(f"Already up to date: {tag}")
            if not args.dry_run:
                save_update_log(log_path, args.github_repository, tag, datetime.now(timezone.utc))
            return 0

        print(f"Preparing stable release {tag} from {args.github_repository}...")
        archive = read_url(archive_url, limit=MAX_DOWNLOAD_BYTES)
        with tempfile.TemporaryDirectory(prefix="herdr-skill-update-") as temporary:
            skill_root = extract_release(archive, Path(temporary))
            validate_skill_root(skill_root)
            (skill_root / RELEASE_MARKER).write_text(
                f"{args.github_repository}@{tag}\n", encoding="utf-8"
            )

            command = [
                sys.executable,
                str(skill_root / "scripts" / "install_project.py"),
                "--repo",
                str(root),
                "--agents",
                args.agents,
                "--force",
            ]
            if args.link_instructions:
                command.append("--link-instructions")
            if args.dry_run:
                command.append("--dry-run")
            result = subprocess.run(command, check=False)
            if result.returncode == 0 and not args.dry_run:
                save_update_log(log_path, args.github_repository, tag, datetime.now(timezone.utc))
            return result.returncode
    except (OSError, subprocess.SubprocessError, UpdateError, UnicodeDecodeError, zipfile.BadZipFile) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
