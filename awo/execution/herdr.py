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

from awo import git
from awo.agents import herdr_options

_MIN_VERSION = (0, 9, 5)
_PROBE_TIMEOUT = 5
_METADATA = "herdr.json"
_PENDING_PROMPT = "herdr-pending-prompt.json"
_VISIBLE_LIMIT = 1800
_PERMISSION_POLICY = "provider-managed-v1"


class HerdrError(RuntimeError):
    """A Herdr invocation failed or returned unverifiable results."""

    def __init__(self, message, *, code=None):
        super().__init__(message)
        self.code = code


class HerdrContinuationUnavailable(HerdrError):
    """The original turn could not be verified before recording a dispatch."""


class HerdrPermissionPolicyUnavailable(HerdrError):
    """A legacy worker has no recorded permission policy and cannot be resumed."""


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


def require_session(context):
    """Verify that the inherited Herdr endpoint still matches the selected session."""
    current = _context()
    if context is not None and current != context:
        raise HerdrError("The selected Herdr session changed. Return to the original session before dispatching.")
    return current


def _object(value):
    if not isinstance(value, dict):
        raise HerdrError("Herdr returned an unexpected response.")
    return value


def _invoke(binary, *args, timeout=_PROBE_TIMEOUT):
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
        raise HerdrError(f"Herdr {' '.join(args[:2])} failed ({code}).", code=code)
    return process.stdout


def _command(binary, *args, timeout=_PROBE_TIMEOUT):
    output = _invoke(binary, *args, timeout=timeout)
    try:
        return _object(json.loads(output))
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
    try:
        return isinstance(value, str) and Path(value).is_absolute() and Path(value).resolve() == checkout
    except (OSError, RuntimeError, ValueError):
        return False


def _safe_id(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", value)


def _worktree_inventory(binary, selector):
    return _result(binary, "worktree_list", "worktree", "list", *selector)


def _worktree_entry(inventory, checkout):
    entries = inventory.get("worktrees")
    if not isinstance(entries, list):
        raise HerdrError("Herdr returned an invalid worktree inventory.")
    matching = [entry for entry in map(_object, entries) if _matches_checkout(entry.get("path"), checkout)]
    if (len(matching) != 1 or matching[0].get("is_linked_worktree") is not True
            or matching[0].get("is_prunable") is not False or matching[0].get("is_bare") is not False):
        raise HerdrError("Herdr requires an existing linked Git checkout for this job.")
    return matching[0]


def _primary_locations(repo, common):
    # Git lists the primary checkout before linked worktrees, even from a linked checkout.
    primary, entry = next(iter(git.worktrees(repo).items()), (None, {}))
    if primary is not None and "prunable" not in entry and primary.is_dir():
        if "bare" not in entry and git.layout(primary) == (primary, common):
            return primary, {primary}
        if "bare" in entry and primary == common:
            locations = {primary}
            if primary.name in {".git", ".bare"}:
                container = git.execute(primary.parent, "rev-parse", "--absolute-git-dir", check=False)
                if container.returncode == 0 and _matches_checkout(container.stdout.rstrip("\n"), common):
                    locations.add(primary.parent)
            return primary, locations
    raise HerdrError("The requested repository has no verifiable primary Git source for Herdr.",
                     code="unsupported_source")


def _matches_source(source, locations, common):
    return (_matches_checkout(source.get("repo_key"), common)
            and any(_matches_checkout(source.get("repo_root"), path)
                    and _matches_checkout(source.get("source_checkout_path"), path) for path in locations))


def _placement_source(binary, repo, common, *, source_workspace=None):
    primary, locations = _primary_locations(repo, common)
    inventory = None
    queried_workspace = None
    if source_workspace is not None:
        if not _safe_id(source_workspace):
            raise HerdrError("The requested Herdr source workspace ID is invalid.")
        inventory = _worktree_inventory(binary, ("--workspace", source_workspace))
        queried_workspace = source_workspace
    elif _safe_id(caller := os.environ.get("HERDR_WORKSPACE_ID")):
        try:
            current = _worktree_inventory(binary, ("--workspace", caller))
        except HerdrError as exc:
            if exc.code not in {"not_git_worktree", "workspace_not_found"}:
                raise
        else:
            if _matches_source(_object(current.get("source")), locations, common):
                inventory = current
                queried_workspace = caller
    if inventory is None:
        inventory = _worktree_inventory(binary, ("--cwd", str(primary)))
    source = _object(inventory.get("source"))
    parent = source.get("source_workspace_id")
    if source_workspace is not None and (parent != source_workspace or not _matches_source(source, locations, common)):
        raise HerdrError("The requested Herdr source workspace is not the verified primary for this repository.")
    if not _matches_source(source, locations, common) or (parent is not None and not _safe_id(parent)):
        raise HerdrError("Herdr could not verify the source workspace for the assigned repository.")
    selector = ("--workspace", parent) if parent else ("--cwd", str(Path(source["source_checkout_path"]).resolve()))
    if parent and parent != queried_workspace:
        inventory = _worktree_inventory(binary, selector)
        source = _object(inventory.get("source"))
        if source.get("source_workspace_id") != parent or not _matches_source(source, locations, common):
            raise HerdrError("Herdr redirected the discovered source workspace; no worktree was opened.")
    return selector, parent, Path(source["source_checkout_path"]).resolve(), inventory


def preview_placement(repo, binary, *, source_workspace=None):
    """Resolve the primary Git checkout and Herdr group without opening a workspace."""
    context = require_session(None)
    capability = doctor(binary)
    if not capability["available"]:
        raise HerdrError(capability["reason"])
    executable = capability["binary"]
    root, common = git.layout(Path(repo))
    selector, parent, primary, _ = _placement_source(executable, root, common, source_workspace=source_workspace)
    warnings = []
    if parent is None:
        warnings.append("Herdr may create a primary workspace for the canonical checkout when the first worktree opens.")
    workspaces = _inventory(executable, "workspace_list", "workspaces", "workspace")
    primary_ids = {parent} if parent else set()
    for workspace in workspaces:
        membership = workspace.get("worktree")
        if (isinstance(membership, dict) and membership.get("is_linked_worktree") is False
                and _matches_checkout(membership.get("repo_key"), common)
                and _safe_id(workspace.get("workspace_id"))):
            primary_ids.add(workspace["workspace_id"])
    if len(primary_ids) > 1:
        warnings.append("Multiple Herdr primary rows share this repository group. Herdr controls their sidebar order.")
    require_session(context)
    return {"source_workspace_id": parent, "source_checkout_path": str(primary),
            "selector": selector[0].removeprefix("--"), "warnings": warnings}


def _in_checkout(entity, checkout):
    foreground = entity.get("foreground_cwd")
    return (_matches_checkout(entity.get("cwd"), checkout)
            and (foreground is None or _matches_checkout(foreground, checkout)))


def _get_workspace(binary, workspace_id):
    return _object(_result(binary, "workspace_info", "workspace", "get", workspace_id).get("workspace"))


def _check_placement_workspace(state, workspace, checkout, common, source):
    worktree = _object(workspace.get("worktree"))
    if (workspace.get("workspace_id") != state["workspace_id"] or workspace.get("active_tab_id") != state["tab_id"]
            or worktree.get("is_linked_worktree") is not True
            or not _matches_checkout(worktree.get("repo_key"), common)
            or not _matches_checkout(worktree.get("repo_root"), source)
            or not _matches_checkout(worktree.get("checkout_path"), checkout)):
        raise HerdrError("Herdr's live workspace does not match the assigned checkout.")


def _live_placement(binary, state, checkout, common, source, selector, expected_branch):
    workspace_id = state["workspace_id"]
    current = _worktree_inventory(binary, selector)
    resolved = _object(current.get("source"))
    parent = resolved.get("source_workspace_id")
    entry = _worktree_entry(current, checkout)
    if (not _matches_checkout(resolved.get("repo_key"), common)
            or not _matches_checkout(resolved.get("source_checkout_path"), source)
            or not _safe_id(parent) or parent == workspace_id
            or (state["source_workspace_id"] is not None
                and parent != state["source_workspace_id"])
            or entry.get("open_workspace_id") != workspace_id or entry.get("branch") != expected_branch):
        raise HerdrError("Herdr's live inventory does not link the job to the expected repository and workspace.")
    workspace = _get_workspace(binary, workspace_id)
    _check_placement_workspace(state, workspace, checkout, common, source)
    pane = _object(_result(binary, "pane_info", "pane", "get", state["pane_id"]).get("pane"))
    if (any(pane.get(field) != state[field] for field in ("workspace_id", "tab_id", "pane_id", "terminal_id"))
            or not _in_checkout(pane, checkout)):
        raise HerdrError("Herdr's live pane does not match the assigned workspace and checkout.")
    if _context() != state["context"]:
        raise HerdrError("The Herdr session changed during workspace verification.")
    return parent, workspace.get("label")


def _same_agent(agent, state):
    return all(agent.get(key) == state[field] for key, field in (
        ("name", "name"), ("agent", "provider"), ("workspace_id", "workspace_id"),
        ("pane_id", "pane_id"), ("terminal_id", "terminal_id"),
    ))


def _sequence(value):
    return value if type(value) is int and value >= 0 else 0


def _create_record(path, state):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Reserve dispatch before any mutation. A crash or timeout cannot replay the prompt.
    try:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                       "w", encoding="utf-8") as stream:
            json.dump(state, stream)
            stream.write("\n")
    except FileExistsError as exc:
        raise HerdrError("This job already has a Herdr dispatch record.") from exc


def _check_prompt(prompt, *timeouts):
    if not all(math.isfinite(value) and value > 0 for value in timeouts):
        raise HerdrError("Herdr timeouts must be positive and finite.")
    if not prompt.strip() or "\0" in prompt:
        raise HerdrError("A nonempty Herdr prompt without NUL characters is required.")


def _verified_executable(state, binary):
    if _context() != state["context"]:
        raise HerdrError("The original Herdr session is unavailable. Inspect the job workspace.")
    executable = _executable(binary or os.environ.get("HERDR_BIN_PATH") or "herdr")
    if executable != state["binary"]:
        raise HerdrError("The configured Herdr executable differs from the original job.")
    if not re.fullmatch(r"awo-[0-9a-f]{28}", state["name"]):
        raise HerdrError("The Herdr job name is invalid.")
    return executable


def _verified_agent(binary, state):
    result = _result(binary, "agent_info", "agent", "get", state["name"])
    agent = _object(result.get("agent"))
    if (not _same_agent(agent, state) or agent.get("tab_id") != state["tab_id"]
            or not _in_checkout(agent, Path(state["checkout"]))
            or _context() != state["context"]):
        raise HerdrError("Herdr could not verify the original job agent.")
    return agent


def _ready(agent):
    return (agent.get("agent_status") in {"idle", "done"}
            and agent.get("interactive_ready") is True and agent.get("launch_pending") is not True)


def _submit(path, state, binary, agent, prompt, request_timeout, *, pending=None):
    baseline = max(_sequence(agent.get("completion_seq")), _sequence(agent.get("state_change_seq")))
    state.update(stage="submitting", baseline=baseline)
    _save(path, state)
    if pending is not None:
        pending.unlink()
    # Address the unique live agent instead of the raw pane. Never retry a prompt on timeout.
    submitted = _result(binary, "agent_prompted", "agent", "prompt", state["name"], prompt,
                        timeout=request_timeout)
    if not _same_agent(_object(submitted.get("agent")), state):
        raise HerdrError("Herdr did not verify prompt acknowledgement from the job agent.")
    state["stage"] = "dispatched"
    _save(path, state)


def _visible_text(binary, state):
    try:
        output = _invoke(binary, "agent", "read", state["name"], "--source", "visible", "--format", "text",
                         timeout=2)
    except HerdrError:
        return None
    # Keep only the useful end of the plain terminal snapshot and discard control characters.
    lines = ["".join(char for char in line.expandtabs(4) if char.isprintable()).strip()
             for line in output[-4 * _VISIBLE_LIMIT:].splitlines()]
    excerpt = "\n".join(line for line in lines if line)[-_VISIBLE_LIMIT:]
    return excerpt or None


def _request_input(path, state, binary, agent, evidence):
    sequence = _sequence(agent.get("state_change_seq"))
    if "waiting_since" not in state or sequence != state.get("waiting_sequence"):
        text = _visible_text(binary, state)
        if _context() != state["context"]:
            raise HerdrError("The Herdr session changed during the input check.")
        state.setdefault("waiting_since", time.time())
        state.update(waiting_sequence=sequence, waiting_question=text or
                     "Inspect the original Herdr pane for the question or permission dialog.")
        _save(path, state)
    return {"status": "waiting_input", "reason": "The Herdr job agent is waiting for input.",
            "input_request": {"kind": "interactive", "question": state["waiting_question"],
                              "turn_in_progress": state["stage"] == "dispatched"}, **evidence}


def _end_wait(path, state):
    if "waiting_since" in state:
        state["deadline"] += max(0, time.time() - state.pop("waiting_since"))
        del state["waiting_sequence"], state["waiting_question"]
        _save(path, state)


def start(job: Path, cwd: Path, provider: str, prompt: str, binary: str,
          repo: Path, *, timeout: float, startup_timeout: float = 30, request_timeout: float = 5,
          model: str | None = None, source_workspace: str | None = None,
          source_context: dict | None = None, policy: str | None = None) -> None:
    """Open a dedicated workspace for an existing checkout and submit one turn."""
    _check_prompt(prompt, timeout, startup_timeout, request_timeout)
    if provider not in {"codex", "claude"}:
        raise HerdrError("The Herdr adapter supports Codex and Claude.")
    agent_args = ["--", *herdr_options(provider, model, policy=policy)]
    path = job / _METADATA
    if path.exists():
        raise HerdrError("This job already has a Herdr dispatch record.")
    context = require_session(source_context)
    capability = doctor(binary)
    if not capability["available"]:
        raise HerdrError(capability["reason"])
    binary = capability["binary"]
    checkout = cwd.resolve(strict=True)
    repo_root, common = git.layout(repo)
    if git.layout(checkout) != (checkout, common):
        raise HerdrError("The assigned checkout does not belong to the requested Git repository.")
    selector, parent, source, inventory = _placement_source(binary, repo_root, common,
                                                            source_workspace=source_workspace)
    target = _worktree_entry(inventory, checkout)
    if target.get("open_workspace_id"):
        raise HerdrError("This checkout is already open in Herdr. Its existing workspace was preserved.")
    require_session(context)

    name = "awo-" + uuid.uuid4().hex[:28]
    state = {
        "stage": "opening", "binary": binary, "context": context, "name": name,
        "provider": provider, "permission_policy": _PERMISSION_POLICY, "deadline": time.time() + timeout,
        "source_workspace_id": parent, "source_checkout_path": str(source), "checkout": str(checkout),
        "repo_key": str(common), "branch": target.get("branch"),
    }
    _create_record(path, state)

    opened = _result(
        binary, "worktree_opened", "worktree", "open", *selector,
        "--path", str(checkout), "--label", name, "--no-focus",
    )
    workspace = _object(opened.get("workspace"))
    worktree = _object(opened.get("worktree"))
    pane = _object(opened.get("root_pane"))
    workspace_id = workspace.get("workspace_id")
    tab_id = pane.get("tab_id")
    pane_id = pane.get("pane_id")
    terminal_id = pane.get("terminal_id")
    if (opened.get("already_open") is not False
            or not _matches_checkout(worktree.get("path"), checkout)
            or not all(map(_safe_id, (workspace_id, tab_id, pane_id, terminal_id)))
            or workspace_id == parent
            or pane.get("workspace_id") != workspace_id
            or not _in_checkout(pane, checkout)):
        raise HerdrError("Herdr did not verify a newly opened job pane in the expected checkout.")

    state.update(stage="verifying", pane_id=pane_id, terminal_id=terminal_id,
                 workspace_id=workspace_id, tab_id=tab_id)
    _save(path, state)
    verified_parent, label = _live_placement(binary, state, checkout, common, source, selector, state["branch"])
    if label != name:
        raise HerdrError("Herdr's live workspace does not match the assigned checkout label.")
    state.update(stage="starting", source_workspace_id=verified_parent)
    _save(path, state)
    startup_timeout = min(startup_timeout, timeout)
    try:
        started = _result(
            binary, "agent_started", "agent", "start", name, "--kind", provider,
            "--pane", pane_id, "--timeout", str(math.ceil(startup_timeout * 1000)), *agent_args,
            timeout=startup_timeout + 2,
        )
    except HerdrError as exc:
        if exc.code != "agent_not_ready":
            raise
        agent = _verified_agent(binary, state)
        if agent.get("agent_status") != "blocked":
            raise
        _save(job / _PENDING_PROMPT, {"prompt": prompt})
        state.update(stage="startup_waiting", startup_completion=_sequence(agent.get("completion_seq")),
                     request_timeout=min(request_timeout, timeout))
        _save(path, state)
        return
    agent = _object(started.get("agent"))
    if (not _same_agent(agent, state) or agent.get("tab_id") != tab_id or not _in_checkout(agent, checkout)
            or _context() != context or not _ready(agent)):
        raise HerdrError("Herdr did not verify the job agent was ready for input.")

    _submit(path, state, binary, agent, prompt, min(request_timeout, timeout))


def _completed_turn(executable, state, receipt):
    completion = _sequence(receipt.get("completion_seq"))
    revision = receipt.get("revision")
    if (state.get("stage") != "dispatched" or receipt.get("status") != "succeeded"
            or any(state[field] != receipt.get(field) for field in ("name", "pane_id", "workspace_id"))
            or completion <= _sequence(state.get("baseline"))
            or type(revision) is not int or revision < 0):
        raise HerdrError("Herdr could not verify the completed turn.")
    agent = _verified_agent(executable, state)
    if (not _ready(agent) or agent.get("revision") != revision
            or _sequence(agent.get("completion_seq")) != completion
            or _sequence(agent.get("state_change_seq")) != completion):
        raise HerdrError("The Herdr worker has changed or become active since the verified turn.")
    return agent


def visible_outcome(job: Path, *, binary: str, receipt: dict) -> str | None:
    """Return a visible excerpt only while the same verified completed turn is current."""
    try:
        state = _object(json.loads((job / _METADATA).read_text(encoding="utf-8")))
        executable = _verified_executable(state, binary)
        receipt = _object(receipt)
        _completed_turn(executable, state, receipt)
        text = _visible_text(executable, state)
        if text:
            _completed_turn(executable, state, receipt)
        return text
    except (HerdrError, OSError, ValueError, TypeError, KeyError):
        return None


def continue_turn(job: Path, previous_job: Path, prompt: str, *, binary: str, checkout: Path,
                  timeout: float, request_timeout: float, receipt: dict) -> None:
    """Submit one follow-up to the exact verified worker that requested input."""
    _check_prompt(prompt, timeout, request_timeout)
    path = job / _METADATA
    if path.exists():
        raise HerdrError("This job already has a Herdr dispatch record.")
    try:
        state = _object(json.loads((previous_job / _METADATA).read_text(encoding="utf-8")))
        if state.get("permission_policy") != _PERMISSION_POLICY:
            raise HerdrPermissionPolicyUnavailable(
                "This legacy Herdr worker has no recorded permission policy. AWO will not send it a "
                "follow-up prompt; inspect and stop it manually before starting a replacement run."
            )
        receipt = _object(receipt)
        executable = _verified_executable(state, binary)
        if state.get("checkout") != str(checkout.resolve(strict=True)):
            raise HerdrError("Herdr could not verify the checkout that requested input.")
        agent = _completed_turn(executable, state, receipt)
    except HerdrPermissionPolicyUnavailable:
        raise
    except HerdrError as exc:
        raise HerdrContinuationUnavailable(str(exc)) from exc
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise HerdrContinuationUnavailable("The original Herdr workspace and completion could not be verified.") from exc
    state.update(stage="continuing", deadline=time.time() + timeout)
    _create_record(path, state)
    _submit(path, state, executable, agent, prompt, min(request_timeout, timeout))


def poll(job: Path, *, binary: str | None = None, allow_submit: bool = False) -> dict:
    """Observe a completed interactive turn without using pane output as evidence."""
    evidence = {}
    try:
        path = job / _METADATA
        state = _object(json.loads(path.read_text(encoding="utf-8")))
        evidence = {key: state[key] for key in ("name", "pane_id", "workspace_id") if key in state}
        legacy_policy = state.get("permission_policy") != _PERMISSION_POLICY
        if legacy_policy and state.get("stage") != "dispatched":
            raise HerdrPermissionPolicyUnavailable(
                "This legacy Herdr worker has no recorded permission policy. AWO cannot safely submit "
                "its pending prompt; inspect and stop it manually, then start a new run."
            )
        if state.get("stage") not in {"dispatched", "startup_waiting"}:
            raise HerdrError("Herdr dispatch could not be confirmed. Inspect the job workspace.")
        executable = _verified_executable(state, binary)
        evidence.update({key: state[key] for key in ("source_workspace_id", "source_checkout_path") if key in state})
        agent = _verified_agent(executable, state)
        agent_status = agent.get("agent_status")
        evidence["agent_status"] = agent_status
        if agent_status == "blocked":
            if legacy_policy:
                raise HerdrPermissionPolicyUnavailable(
                    "This legacy Herdr worker has no recorded permission policy and is awaiting input. "
                    "AWO will not send it a follow-up prompt; inspect and stop it manually."
                )
            return _request_input(path, state, executable, agent, evidence)
        completion = _sequence(agent.get("completion_seq"))
        if state["stage"] == "startup_waiting":
            if completion != state["startup_completion"] or agent_status == "working":
                raise HerdrError("The Herdr worker changed before the initial prompt was submitted.")
            if _ready(agent) and not allow_submit:
                return _request_input(path, state, executable, agent, evidence)
            _end_wait(path, state)
            if not _ready(agent):
                if time.time() >= state["deadline"]:
                    raise HerdrError("Herdr did not finish startup before the job deadline.")
                return {"status": "running", **evidence}
            pending = job / _PENDING_PROMPT
            prompt = _object(json.loads(pending.read_text(encoding="utf-8")))["prompt"]
            _check_prompt(prompt, state["request_timeout"])
            _submit(path, state, executable, agent, prompt, state["request_timeout"], pending=pending)
            return {"status": "running", **evidence}
        _end_wait(path, state)
        if (agent_status in {"idle", "done"} and completion > state["baseline"]
                and completion == _sequence(agent.get("state_change_seq"))):
            if type(agent.get("revision")) is int and agent["revision"] >= 0:
                evidence["revision"] = agent["revision"]
            return {"status": "succeeded", "completion_seq": completion, **evidence}
        # Herdr can briefly lose status classification while the same pane is active.
        if agent_status not in {"idle", "done", "working", "unknown"}:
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


def _managed_labels(state):
    labels = {state.get("workspace_label", state["name"])}
    if "pending_workspace_label" in state:
        labels.add(state["pending_workspace_label"])
    return labels


def update_workspace_label(job, *, binary, checkout, label):
    """Show a label on the verified job workspace. Return False for a user rename."""
    if (not isinstance(label, str) or not 1 <= len(label) <= 120 or not label.isprintable()
            or label != label.strip() or label.startswith("-")):
        raise HerdrError("Herdr display labels must contain 1–120 printable characters and cannot start with a dash.")
    path = Path(job) / _METADATA
    try:
        state = _object(json.loads(path.read_text(encoding="utf-8")))
        executable = _verified_executable(state, binary)
        checkout = Path(checkout).resolve(strict=True)
        if (state.get("stage") not in {"starting", "startup_waiting", "continuing", "submitting", "dispatched"}
                or state.get("checkout") != str(checkout)
                or not all(_safe_id(state.get(field)) for field in
                           ("source_workspace_id", "workspace_id", "tab_id", "pane_id", "terminal_id"))):
            raise HerdrError("The original Herdr workspace could not be verified for labeling.")
        root, common = git.layout(checkout)
        if (root != checkout or state.get("repo_key") != str(common)
                or not isinstance(state.get("source_checkout_path"), str)):
            raise HerdrError("The original Herdr repository could not be verified for labeling.")
        source = Path(state["source_checkout_path"])
        _, current = _live_placement(executable, state, checkout, common, source,
                                     ("--workspace", state["source_workspace_id"]), state["branch"])
        if state.get("workspace_label_overridden"):
            return False
        if not isinstance(current, str) or current not in _managed_labels(state):
            state["workspace_label_overridden"] = True
            _save(path, state)
            return False
        # Reconcile an interrupted rename against live state before making another one.
        if "pending_workspace_label" in state:
            state["workspace_label"] = current
            del state["pending_workspace_label"]
            _save(path, state)
        if current == label:
            return True
        state["pending_workspace_label"] = label
        _save(path, state)
        workspace_id = state["workspace_id"]
        latest = _get_workspace(executable, workspace_id)
        _check_placement_workspace(state, latest, checkout, common, source)
        if latest.get("label") != current:
            state["workspace_label_overridden"] = True
            del state["pending_workspace_label"]
            _save(path, state)
            return False
        require_session(state["context"])
        result = _result(executable, "workspace_info", "workspace", "rename", workspace_id, label)
        require_session(state["context"])
        workspace = _object(result.get("workspace"))
        if workspace.get("workspace_id") != workspace_id or workspace.get("label") != label:
            raise HerdrError("Herdr did not confirm the workspace rename.")
        state["workspace_label"] = state.pop("pending_workspace_label")
        _save(path, state)
        return True
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        if isinstance(exc, HerdrError):
            raise
        raise HerdrError("The original Herdr workspace could not be verified for labeling.") from None


def _inventory(binary, result_type, field, entity):
    values = _result(binary, result_type, entity, "list").get(field)
    if not isinstance(values, list):
        raise HerdrError("Herdr returned an invalid workspace inventory.")
    objects = list(map(_object, values))
    if any(not _safe_id(value.get("workspace_id")) for value in objects):
        raise HerdrError("Herdr returned an invalid workspace inventory.")
    return objects


def _check_other_users(workspaces, panes, checkout, *, own_workspace=None):
    for workspace in workspaces:
        if workspace.get("workspace_id") == own_workspace:
            continue
        worktree = workspace.get("worktree")
        if worktree is not None and _matches_checkout(_object(worktree).get("checkout_path"), checkout):
            raise HerdrError("Another Herdr workspace refers to the checkout.")
    for pane in panes:
        if pane.get("workspace_id") == own_workspace:
            continue
        for field in ("cwd", "foreground_cwd"):
            here = pane.get(field)
            if isinstance(here, str) and Path(here).is_absolute() and Path(here).resolve().is_relative_to(checkout):
                raise HerdrError("Another Herdr pane is using the checkout.")


def ensure_checkout_closed(checkout, *, binary):
    """Refuse to remove a checkout still visible in this local Herdr session."""
    context = _context()
    executable = _executable(binary)
    workspaces = _inventory(executable, "workspace_list", "workspaces", "workspace")
    panes = _inventory(executable, "pane_list", "panes", "pane")
    if _context() != context:
        raise HerdrError("The Herdr session changed during the checkout check.")
    _check_other_users(workspaces, panes, Path(checkout).resolve())


def _verify_idle_workspace(state, workspace, checkout):
    worktree = _object(workspace.get("worktree"))
    label = workspace.get("label")
    if (state.get("workspace_label_overridden") or not isinstance(label, str) or label not in _managed_labels(state)):
        raise HerdrError("The original Herdr workspace label was changed outside AWO.")
    if (workspace.get("workspace_id") != state["workspace_id"] or workspace.get("active_tab_id") != state["tab_id"]
            or workspace.get("focused") is not False or workspace.get("pane_count") != 1
            or workspace.get("tab_count") != 1 or worktree.get("is_linked_worktree") is not True
            or ("repo_key" in state and not _matches_checkout(worktree.get("repo_key"), Path(state["repo_key"])))
            or ("source_checkout_path" in state and not _matches_checkout(worktree.get("repo_root"),
                                                                         Path(state["source_checkout_path"])))
            or not _matches_checkout(worktree.get("checkout_path"), checkout)):
        raise HerdrError("The original Herdr workspace no longer matches the idle job checkout.")


def _finished_workspace(binary, state, receipt, checkout):
    workspace_id = state["workspace_id"]
    workspaces = _inventory(binary, "workspace_list", "workspaces", "workspace")
    panes = _inventory(binary, "pane_list", "panes", "pane")
    _check_other_users(workspaces, panes, checkout, own_workspace=workspace_id)
    matching = [workspace for workspace in workspaces if workspace.get("workspace_id") == workspace_id]
    own_panes = [pane for pane in panes if pane.get("workspace_id") == workspace_id]
    if not matching and not own_panes:
        return None
    if len(matching) != 1 or len(own_panes) != 1:
        raise HerdrError("The original Herdr workspace or pane layout changed.")
    workspace, = matching
    pane, = own_panes
    _verify_idle_workspace(state, workspace, checkout)
    if (pane.get("focused") is not False or not _in_checkout(pane, checkout)
            or any(pane.get(field) != state[field] for field in ("tab_id", "pane_id", "terminal_id"))):
        raise HerdrError("The original Herdr workspace no longer matches the idle job checkout.")
    result = _result(binary, "agent_info", "agent", "get", state["name"])
    agent = _object(result.get("agent"))
    if (not _same_agent(agent, state) or agent.get("tab_id") != state["tab_id"]
            or not _matches_checkout(agent.get("cwd"), checkout)
            or (agent.get("foreground_cwd") is not None and not _matches_checkout(agent["foreground_cwd"], checkout))
            or agent.get("agent_status") not in {"idle", "done"}
            or agent.get("interactive_ready") is not True or agent.get("launch_pending") is True
            or agent.get("focused") is not False or agent.get("revision") != receipt["revision"]
            or _sequence(agent.get("completion_seq")) != receipt["completion_seq"]
            or _sequence(agent.get("state_change_seq")) != receipt["completion_seq"]):
        raise HerdrError("The Herdr worker has changed or become active since the verified turn.")
    return workspace_id


def close_finished(job, receipt, *, binary, checkout, dry_run=False):
    """Close only the exact Herdr workspace opened for an unchanged finished turn."""
    try:
        state = _object(json.loads((Path(job) / _METADATA).read_text(encoding="utf-8")))
        receipt = _object(receipt)
        context = _context()
        executable = _executable(binary)
        checkout = Path(checkout).resolve()
        if (state.get("stage") != "dispatched" or state.get("context") != context
                or state.get("binary") != executable or state.get("checkout") != str(checkout)
                or not re.fullmatch(r"awo-[a-f0-9]{28}", state["name"])
                or not all(_safe_id(state.get(field)) for field in ("workspace_id", "tab_id", "pane_id", "terminal_id"))
                or receipt.get("status") != "succeeded"
                or any(state[field] != receipt.get(field) for field in ("name", "pane_id", "workspace_id"))
                or _sequence(receipt.get("completion_seq")) <= _sequence(state.get("baseline"))
                or type(receipt.get("revision")) is not int or receipt["revision"] < 0):
            raise HerdrError("The original Herdr workspace and completion could not be verified.")
        workspace = _finished_workspace(executable, state, receipt, checkout)
        if _context() != context:
            raise HerdrError("The Herdr session changed during workspace verification.")
        if workspace is not None and not dry_run:
            _verify_idle_workspace(state, _get_workspace(executable, workspace), checkout)
            require_session(context)
            _result(executable, "ok", "workspace", "close", workspace)
            ensure_checkout_closed(checkout, binary=executable)
            if _context() != context:
                raise HerdrError("The Herdr session changed during workspace cleanup.")
    except (OSError, ValueError, RuntimeError, TypeError, KeyError) as exc:
        if isinstance(exc, HerdrError):
            raise
        raise HerdrError("The original Herdr workspace and completion could not be verified.") from None
