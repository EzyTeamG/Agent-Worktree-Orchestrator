"""Optional Herdr TUI adapter. Git and QA evidence are verified by the runner."""

import json
import math
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from awo.agents import model_options

_MIN_VERSION = (0, 9, 5)
_PROBE_TIMEOUT = 5
_METADATA = "herdr.json"


class HerdrError(RuntimeError):
    """A Herdr invocation failed or returned unverifiable results."""


def _context():
    if os.environ.get("HERDR_ENV") != "1":
        raise HerdrError("Run inside a Herdr-managed pane (HERDR_ENV=1).")
    socket_hint = os.environ.get("HERDR_SOCKET_PATH")
    if not socket_hint or not Path(socket_hint).is_absolute():
        raise HerdrError("Herdr did not supply an absolute socket path.")
    try:
        socket = Path(socket_hint).resolve(strict=True)
        info = socket.stat()
    except (OSError, RuntimeError) as exc:
        raise HerdrError("The inherited Herdr socket is unavailable.") from exc
    if not stat.S_ISSOCK(info.st_mode):
        raise HerdrError("The inherited Herdr endpoint is not a local Unix socket.")
    return {"path": str(socket), "device": info.st_dev, "inode": info.st_ino}


def _object(value):
    if not isinstance(value, dict):
        raise HerdrError("Herdr returned an unexpected response.")
    return value


def _command(binary, *args, timeout=_PROBE_TIMEOUT):
    try:
        process = subprocess.run(
            [binary, *args], stdin=subprocess.DEVNULL, capture_output=True,
            text=True, timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired:
        raise HerdrError(f"Herdr {' '.join(args[:2])} timed out.") from None
    except (OSError, ValueError, UnicodeError):
        raise HerdrError(f"Herdr {' '.join(args[:2])} could not run.") from None
    if process.returncode != 0:
        code = str(process.returncode)
        try:
            error = json.loads(process.stderr)
            candidate = error["error"]["code"]
        except (ValueError, KeyError, TypeError):
            candidate = None
        if isinstance(candidate, str) and re.fullmatch(r"[a-z0-9_]{1,64}", candidate):
            code = candidate
        raise HerdrError(f"Herdr {' '.join(args[:2])} failed ({code}).")
    try:
        return _object(json.loads(process.stdout))
    except ValueError as exc:
        raise HerdrError(f"Herdr {' '.join(args[:2])} returned invalid JSON.") from exc


def _result(binary, kind, *args, timeout=_PROBE_TIMEOUT):
    result = _object(_command(binary, *args, timeout=timeout).get("result"))
    if result.get("type") != kind:
        raise HerdrError("Herdr returned an unexpected result type.")
    return result


def _version_supported(value):
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:[+-].+)?", value or "")
    return bool(match and tuple(map(int, match.groups())) >= _MIN_VERSION)


def _executable(binary):
    detected = shutil.which(binary)
    if detected is None:
        raise HerdrError("The configured Herdr executable was not found.")
    return str(Path(detected).resolve())


def doctor(binary: str) -> dict:
    """Check the inherited local session without inspecting any pane."""
    try:
        context = _context()
        executable = _executable(binary)
        status = _command(executable, "status", "--json")
        client = _object(status.get("client"))
        server = _object(status.get("server"))
        version = client.get("version")
        server_version = server.get("version")
        if not all(isinstance(item, str) and _version_supported(item)
                   for item in (version, server_version)):
            raise HerdrError("Herdr client and server version 0.9.5 or later is required.")
        if server.get("running") is not True or server.get("compatible") is not True:
            raise HerdrError("The Herdr server is unavailable or incompatible with this client.")
        endpoint = server.get("socket")
        if not isinstance(endpoint, str) or Path(endpoint).resolve() != Path(context["path"]):
            raise HerdrError("Herdr reported a different socket than the inherited endpoint.")
    except HerdrError as exc:
        return {"available": False, "reason": str(exc)}
    return {
        "available": True, "reason": "Compatible local Herdr session is available.",
        "binary": executable, "version": version, "server_version": server_version,
    }


def _save(path, state):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(state, stream)
            stream.write("\n")
            stream.flush()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def _matches_checkout(value, checkout):
    return isinstance(value, str) and Path(value).is_absolute() and Path(value).resolve() == checkout


def _same_agent(agent, state):
    return all(agent.get(key) == state[field] for key, field in (
        ("name", "name"), ("agent", "provider"), ("workspace_id", "workspace_id"),
        ("pane_id", "pane_id"), ("terminal_id", "terminal_id"),
    ))


def _sequence(value):
    return value if type(value) is int and value >= 0 else 0


def start(job: Path, cwd: Path, provider: str, prompt: str, binary: str,
          repo: Path, *, timeout: float, startup_timeout: float = 30, request_timeout: float = 5,
          model: str | None = None) -> None:
    """Open a dedicated workspace for an existing checkout and submit one turn."""
    if not all(math.isfinite(value) and value > 0 for value in (timeout, startup_timeout, request_timeout)):
        raise HerdrError("Herdr timeouts must be positive and finite.")
    if provider not in {"codex", "claude"}:
        raise HerdrError("The Herdr adapter supports Codex and Claude.")
    agent_args = ["--", *model_options(model)] if model is not None else []
    if not prompt.strip() or "\0" in prompt:
        raise HerdrError("A nonempty Herdr prompt without NUL characters is required.")
    capability = doctor(binary)
    if not capability["available"]:
        raise HerdrError(capability["reason"])
    binary = capability["binary"]
    context = _context()
    checkout = cwd.resolve(strict=True)
    source = repo.resolve(strict=True)
    worktrees = _result(binary, "worktree_list", "worktree", "list", "--cwd", str(source))
    entries = worktrees.get("worktrees")
    if not isinstance(entries, list):
        raise HerdrError("Herdr returned an invalid worktree inventory.")
    matching = [
        entry for entry in map(_object, entries)
        if _matches_checkout(entry.get("path"), checkout)
    ]
    if len(matching) != 1 or matching[0].get("is_linked_worktree") is not True:
        raise HerdrError("Herdr requires an existing linked Git checkout for this job.")
    if matching[0].get("open_workspace_id"):
        raise HerdrError("This checkout is already open in Herdr. Its existing workspace was preserved.")

    job.mkdir(parents=True, exist_ok=True)
    path = job / _METADATA
    name = "awo-" + uuid.uuid4().hex[:28]
    state = {
        "stage": "opening", "binary": binary, "context": context, "name": name,
        "provider": provider, "deadline": time.time() + timeout,
    }
    # Reserve dispatch before any mutation. A crash or timeout cannot trigger an automatic replay.
    try:
        with path.open("x", encoding="utf-8") as stream:
            json.dump(state, stream)
            stream.write("\n")
    except FileExistsError as exc:
        raise HerdrError("This job already has a Herdr dispatch record.") from exc

    opened = _result(
        binary, "worktree_opened", "worktree", "open", "--cwd", str(source),
        "--path", str(checkout), "--label", name, "--no-focus",
    )
    workspace = _object(opened.get("workspace"))
    worktree = _object(opened.get("worktree"))
    pane = _object(opened.get("root_pane"))
    workspace_id = workspace.get("workspace_id")
    pane_id = pane.get("pane_id")
    terminal_id = pane.get("terminal_id")
    if (opened.get("already_open") is not False
            or not _matches_checkout(worktree.get("path"), checkout)
            or not all(isinstance(item, str) and item and not item.startswith("-")
                       for item in (workspace_id, pane_id, terminal_id))
            or pane.get("workspace_id") != workspace_id
            or not _matches_checkout(pane.get("cwd"), checkout)):
        raise HerdrError("Herdr did not verify a newly opened job pane in the expected checkout.")

    state.update(stage="starting", pane_id=pane_id, terminal_id=terminal_id,
                 workspace_id=workspace_id)
    _save(path, state)
    startup_timeout = min(startup_timeout, timeout)
    started = _result(
        binary, "agent_started", "agent", "start", name, "--kind", provider,
        "--pane", pane_id, "--timeout", str(math.ceil(startup_timeout * 1000)), *agent_args,
        timeout=startup_timeout + 2,
    )
    agent = _object(started.get("agent"))
    if (not _same_agent(agent, state) or agent.get("agent_status") not in {"idle", "done"}
            or agent.get("interactive_ready") is not True):
        raise HerdrError("Herdr did not verify the job agent was ready for input.")

    baseline = max(_sequence(agent.get("completion_seq")), _sequence(agent.get("state_change_seq")))
    state.update(stage="submitting", baseline=baseline)
    _save(path, state)
    # Address the unique live agent instead of the raw pane. Never retry a prompt on timeout.
    submitted = _result(binary, "agent_prompted", "agent", "prompt", name, prompt, timeout=min(request_timeout, timeout))
    if not _same_agent(_object(submitted.get("agent")), state):
        raise HerdrError("Herdr did not verify prompt acknowledgement from the job agent.")
    state["stage"] = "dispatched"
    _save(path, state)


def poll(job: Path, *, binary: str | None = None) -> dict:
    """Observe a completed interactive turn without using pane output as evidence."""
    evidence = {}
    try:
        state = _object(json.loads((job / _METADATA).read_text(encoding="utf-8")))
        evidence = {key: state[key] for key in ("name", "pane_id", "workspace_id") if key in state}
        if state.get("stage") != "dispatched":
            raise HerdrError("Herdr dispatch could not be confirmed. Inspect the job workspace.")
        if _context() != state["context"]:
            raise HerdrError("The original Herdr session is unavailable. Inspect the job workspace.")
        executable = _executable(binary or os.environ.get("HERDR_BIN_PATH") or "herdr")
        if executable != state["binary"]:
            raise HerdrError("The configured Herdr executable differs from the original job.")
        if not re.fullmatch(r"awo-[0-9a-f]{28}", state["name"]):
            raise HerdrError("The Herdr job name is invalid.")
        result = _result(executable, "agent_info", "agent", "get", state["name"])
        agent = _object(result.get("agent"))
        if not _same_agent(agent, state):
            raise HerdrError("Herdr could not verify the original job agent.")
        agent_status = agent.get("agent_status")
        evidence["agent_status"] = agent_status
        completion = _sequence(agent.get("completion_seq"))
        if (agent_status in {"idle", "done"} and completion > state["baseline"]
                and completion == _sequence(agent.get("state_change_seq"))):
            return {"status": "succeeded", "completion_seq": completion, **evidence}
        if agent_status == "blocked":
            raise HerdrError("The Herdr job agent is waiting for input.")
        if agent_status not in {"idle", "done", "working"}:
            raise HerdrError("Herdr could not classify the job agent.")
        if time.time() >= state["deadline"]:
            raise HerdrError("Herdr did not confirm completion before the job deadline.")
        return {"status": "running", **evidence}
    except HerdrError as exc:
        return {"status": "unknown", "reason": str(exc), **evidence}
    except (OSError, ValueError, TypeError, KeyError):
        return {"status": "unknown", "reason": "Missing or invalid Herdr job metadata.", **evidence}


def stop(job: Path) -> bool:
    """Herdr 0.9.5 has no verified stop operation for the original agent."""
    return False
