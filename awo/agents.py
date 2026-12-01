"""Build non-interactive commands for the supported agent providers."""

import re


_SESSION_ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


def valid_session_id(value):
    return isinstance(value, str) and _SESSION_ID.fullmatch(value) is not None


def command(
    provider: str, binary: str, prompt: str, session_id: str | None = None, *, read_only: bool = False,
) -> list[str]:
    """Return an argv that can run directly or be sent to the native supervisor."""
    if session_id is not None and not valid_session_id(session_id):
        raise ValueError("provider session ID must be a UUID")
    if provider == "codex":
        sandbox = "read-only" if read_only else "workspace-write"
        argv = [binary, "exec"]
        if session_id:
            argv += ["resume", "-c", f'sandbox_mode="{sandbox}"']
        else:
            argv += ["--sandbox", sandbox]
        argv += ["-c", 'approval_policy="never"', "--json", "--"]
        return argv + ([session_id] if session_id else []) + [prompt]
    if provider == "claude":
        argv = [
            binary, "--print", "--output-format", "stream-json", "--verbose",
            "--permission-mode", "plan" if read_only else "acceptEdits", "--permission-prompts", "none",
        ]
        if session_id:
            argv += ["--resume", session_id]
        return argv + ["--", prompt]
    raise ValueError("unsupported agent provider")


def stdin_command(provider: str, argv: list[str]) -> tuple[list[str], bytes | None]:
    """Keep adapter-generated prompts off the provider command line."""
    if provider == "codex" and argv[1:2] == ["exec"]:
        if argv[-3:-2] == ["--"] and argv[2:3] == ["resume"]:
            return argv[:-1] + ["-"], argv[-1].encode()
        if argv[-2:-1] == ["--"]:
            return argv[:-1] + ["-"], argv[-1].encode()
    if provider == "claude" and argv[1:2] == ["--print"] and argv[-2:-1] == ["--"]:
        return argv[:-2], argv[-1].encode()
    return argv, None
