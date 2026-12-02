"""Establish when a local lead session can delegate full worker access."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import stat
import sys

from .agents import valid_session_id


_PROC = Path("/proc")
_MAX_ANCESTORS = 64
_MAX_ARGUMENT_BYTES = 256 * 1024
_MAX_TRANSCRIPT_BYTES = 4 * 1024 * 1024
_CODEX_BYPASS_FLAGS = {"--yolo", "--dangerously-bypass-approvals-and-sandbox"}
_CODEX_SWITCHES = {
    "--all", "--ephemeral", "--ignore-user-config", "--json", "--last",
    "--skip-git-repo-check", "--strict-config",
}
_CODEX_VALUE_OPTIONS = {
    "-c", "--config", "-m", "--model", "-p", "--profile", "-C", "--cd",
    "--color", "--output-schema", "-o", "--output-last-message",
}


@dataclass(frozen=True)
class _Lead:
    provider: str
    pid: int
    cwd: Path
    arguments: tuple[str, ...]


def _local_home():
    import pwd

    return Path(pwd.getpwuid(os.geteuid()).pw_dir)


def _installed_provider_ids():
    # Descendant environment overrides cannot decide which executable proves lead identity.
    directories = (_local_home() / ".local" / "bin", Path("/usr/local/bin"), Path("/usr/bin"), Path("/bin"))
    identities = {"codex": set(), "claude": set()}
    for provider, installed in identities.items():
        for directory in directories:
            try:
                metadata = (directory / provider).stat()
            except FileNotFoundError:
                continue
            if (stat.S_ISREG(metadata.st_mode) and metadata.st_uid in (0, os.geteuid())
                    and metadata.st_mode & stat.S_IXUSR and not metadata.st_mode & (stat.S_IWGRP | stat.S_IWOTH)):
                installed.add((metadata.st_dev, metadata.st_ino))
    return identities


def _provider_lead():
    executables = _installed_provider_ids()
    pid = os.getppid()
    for _ in range(_MAX_ANCESTORS):
        if pid <= 1:
            break
        process = _PROC / str(pid)
        if process.stat().st_uid != os.geteuid():
            break
        fields = (process / "stat").read_text().rsplit(") ", 1)[1].split()
        identity = (process / "exe").stat()
        for provider, installed in executables.items():
            if (identity.st_dev, identity.st_ino) not in installed:
                continue
            with (process / "cmdline").open("rb") as stream:
                argv = stream.read(_MAX_ARGUMENT_BYTES + 1)
            if not argv or len(argv) > _MAX_ARGUMENT_BYTES:
                return None
            arguments = tuple(os.fsdecode(argument) for argument in argv.rstrip(b"\0").split(b"\0")[1:])
            return _Lead(provider, pid, (process / "cwd").resolve(strict=True), arguments)
        pid = int(fields[1])
    return None


def _option_values(arguments, option):
    return [
        argument.partition("=")[2] if argument.startswith(option + "=")
        else arguments[index + 1] if index + 1 < len(arguments) else None
        for index, argument in enumerate(arguments)
        if argument == option or argument.startswith(option + "=")
    ]


def _codex_batch_bypass(arguments):
    if arguments[:1] != ("exec",):
        return False
    options = iter(arguments[2:] if arguments[1:2] == ("resume",) else arguments[1:])
    bypass = False
    for argument in options:
        if argument in {"-", "--"} or not argument.startswith("-"):
            break
        if argument in _CODEX_BYPASS_FLAGS:
            if bypass:
                return False
            bypass = True
        elif argument not in _CODEX_SWITCHES:
            # An unknown option may consume the next word. Never infer authority from it.
            option, separator, value = argument.partition("=")
            if option not in _CODEX_VALUE_OPTIONS:
                return False
            if not separator:
                value = next(options, "")
            if not value or (not separator and value.startswith("-")):
                return False
    return bypass


def _claude_batch_bypass(arguments):
    if "--" in arguments:
        arguments = arguments[:arguments.index("--")]
    if not {"--print", "-p"}.intersection(arguments):
        return False
    # Stream-json SDK callers can change the permission mode while the CLI is running.
    if _option_values(arguments, "--input-format") not in ([], ["text"]):
        return False
    if any(argument.split("=", 1)[0] in {
        "--allowedTools", "--allowed-tools", "--disallowedTools", "--disallowed-tools", "--tools",
        "--settings", "--setting-sources",
    } for argument in arguments):
        return False
    modes = _option_values(arguments, "--permission-mode")
    if modes not in ([], ["bypassPermissions"]):
        return False
    return "--dangerously-skip-permissions" in arguments or modes == ["bypassPermissions"]


def _claude_transcript_mode(cwd, session_id):
    encoded = re.sub(r"[^A-Za-z0-9-]", "-", str(cwd))
    transcript = _local_home() / ".claude" / "projects" / encoded / f"{session_id}.jsonl"
    with os.fdopen(os.open(transcript, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH)):
            return None
        offset = max(0, info.st_size - _MAX_TRANSCRIPT_BYTES)
        stream.seek(offset)
        lines = stream.read(_MAX_TRANSCRIPT_BYTES).splitlines()
    if offset:
        lines = lines[1:]
    for line in reversed(lines):
        try:
            record = json.loads(line)
        except (UnicodeError, ValueError, RecursionError):
            continue
        if (isinstance(record, dict) and record.get("type") == "user"
                and record.get("sessionId") == session_id and record.get("cwd") == str(cwd)
                and "permissionMode" in record):
            return record["permissionMode"]
    return None


def verified_full_access(lead_provider) -> bool:
    """Recognize verifiable full-access native lead contexts on Linux."""
    if sys.platform != "linux" or lead_provider not in {"codex", "claude"}:
        return False
    try:
        lead = _provider_lead()
        if lead is None or lead.provider != lead_provider:
            return False
        if lead_provider == "codex":
            sessions = [os.environ[name] for name in ("CODEX_SESSION_ID", "CODEX_THREAD_ID") if name in os.environ]
            return (
                bool(sessions)
                and all(valid_session_id(session) and session == session.lower() for session in sessions)
                and os.environ.get("CODEX_PERMISSION_PROFILE") == ":danger-full-access"
                and _codex_batch_bypass(lead.arguments)
            )
        session_id = os.environ.get("CLAUDE_CODE_SESSION_ID")
        return (
            os.environ.get("CLAUDECODE") == "1"
            and os.environ.get("CLAUDE_PID") == str(lead.pid)
            and not os.environ.get("CLAUDE_CONFIG_DIR")
            and valid_session_id(session_id)
            and _claude_batch_bypass(lead.arguments)
            and _claude_transcript_mode(lead.cwd, session_id) == "bypassPermissions"
        )
    except (OSError, ValueError, LookupError, RuntimeError):
        return False
