"""Build non-interactive commands for the supported agent providers."""

import re


_SESSION_ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
_MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,127}")


def valid_session_id(value):
    return isinstance(value, str) and _SESSION_ID.fullmatch(value) is not None


def valid_model_id(value):
    return isinstance(value, str) and _MODEL_ID.fullmatch(value) is not None


def model_options(model):
    if model is None:
        return []
    if not valid_model_id(model):
        raise ValueError("Expected a provider model name or alias.")
    return ["--model", model]


def lead_delegation_options(provider):
    """Control built-in delegation at lead startup without changing its model."""
    if provider == "codex":
        return ["-c", "features.multi_agent=false", "-c", "features.multi_agent_v2=false"]
    if provider == "claude":
        return ["--disallowedTools", "Agent,Task"]
    raise ValueError("Unsupported lead provider")


def worker_model_options(provider, model, policy):
    if policy == "luna-medium":
        if provider != "codex":
            raise ValueError("Luna Medium workers require Codex")
        return ["--model", "gpt-6-luna", "-c", 'model_reasoning_effort="medium"',
                *lead_delegation_options(provider)]
    return model_options(model)


def herdr_options(provider, model=None, *, policy=None):
    """Set explicit permission behavior for an interactive Herdr worker."""
    if provider == "codex":
        options = ["--sandbox", "workspace-write", "--ask-for-approval", "on-request"]
    elif provider == "claude":
        options = ["--permission-mode", "manual"]
    else:
        raise ValueError("unsupported agent provider")
    return [*options, *worker_model_options(provider, model, policy)]


def full_access_options(provider):
    if provider == "codex":
        return ["--dangerously-bypass-approvals-and-sandbox"]
    if provider == "claude":
        return ["--dangerously-skip-permissions"]
    raise ValueError("unsupported agent provider")


def command(
    provider: str, binary: str, prompt: str, session_id: str | None = None, *,
    read_only: bool = False, model: str | None = None, full_access: bool = False, policy: str | None = None,
) -> list[str]:
    """Return an argv that can run directly or be sent to the native supervisor."""
    if session_id is not None and not valid_session_id(session_id):
        raise ValueError("provider session ID must be a UUID")
    if read_only and full_access:
        raise ValueError("read-only workers cannot inherit full access")
    if provider == "codex":
        sandbox = "read-only" if read_only else "workspace-write"
        argv = [binary, "exec"]
        if session_id:
            argv.append("resume")
        if full_access:
            argv += full_access_options(provider)
        else:
            argv += ["-c", f'sandbox_mode="{sandbox}"'] if session_id else ["--sandbox", sandbox]
        argv += worker_model_options(provider, model, policy)
        if not full_access:
            argv += ["-c", 'approval_policy="never"']
        argv += ["--json", "--"]
        return argv + ([session_id] if session_id else []) + [prompt]
    if provider == "claude":
        argv = [binary, "--print", "--output-format", "stream-json", "--verbose"]
        if full_access:
            argv += full_access_options(provider)
        else:
            argv += ["--permission-mode", "plan" if read_only else "acceptEdits", "--permission-prompts", "none"]
        if session_id:
            argv += ["--resume", session_id]
        return argv + worker_model_options(provider, model, policy) + ["--", prompt]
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
