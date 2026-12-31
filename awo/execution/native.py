"""Launch and reconcile a supervised Linux process without a terminal backend."""

from collections import deque
from hashlib import sha256
import json
import math
import os
import re
import selectors
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from awo.agents import stdin_command, valid_model_id, valid_session_id


_TERMINAL = ("succeeded", "failed", "cancelled")
_COMPLETION_EVENTS = ("result.success", "turn.completed", "check.exit")
_FAILURE_KINDS = (
    "auth", "check_environment_error", "check_failed", "goal_stalled", "launch_error", "missing_receipt", "permission",
    "provider_error", "provider_transient", "session_unavailable", "rate_limit", "supervisor_error", "timeout",
)
_BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
_MAX_LINE = 1024 * 1024
_USAGE_KEYS = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
_STOP_GRACE = 0.5
# Codex starts another turn while a goal is open. Stop a worker that only talks.
_MAX_IDLE_TURNS = 3
_ANSI = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]")
_DURATION = re.compile(rb"(\b(?:in|took) )\d+(?:\.\d+)?s\b")
_CHECK_ENVIRONMENT_ERROR = re.compile(
    rb"^(?:\S+: No module named\b|ModuleNotFoundError:|ERROR: unrecognized arguments\b|PermissionError:)",
    re.IGNORECASE,
)
_SANDBOX_STARTUP_ERROR = re.compile(
    r"^bwrap: (?:No permissions to create a new namespace|Creating new namespace failed|"
    r"Failed to make / slave: Permission denied|setting up uid map: Permission denied)", re.MULTILINE,
)
_LAUNCHER = (
    "import sys; sys.path.insert(0, sys.argv[1]); "
    "from awo.execution.native import _worker; _worker()"
)


def _read(job: Path, name: str) -> dict:
    try:
        value = json.loads((job / name).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def _write(job: Path, name: str, value: dict) -> None:
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=job, delete=False) as output:
        temporary = Path(output.name)
        try:
            json.dump(value, output, sort_keys=True)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
            temporary.replace(job / name)
        finally:
            temporary.unlink(missing_ok=True)


def _launcher_command(job: Path) -> list[str]:
    return [sys.executable, "-I", "-c", _LAUNCHER, str(Path(__file__).resolve().parents[2]), str(job.resolve())]


def _identity(job: Path, pid: int) -> dict:
    if type(pid) is not int or pid < 2:
        return {}
    try:
        proc = Path(f"/proc/{pid}")
        if proc.stat().st_uid != os.geteuid():
            return {}
        argv = proc.joinpath("cmdline").read_bytes().rstrip(b"\0").split(b"\0")
        if argv != [os.fsencode(argument) for argument in _launcher_command(job)]:
            return {}
        fields = proc.joinpath("stat").read_text().rsplit(") ", 1)[1].split()
        state, group, session, start_time = fields[0], int(fields[2]), int(fields[3]), int(fields[19])
        boot = _BOOT_ID.read_text().strip()
    except (OSError, IndexError, ValueError):
        return {}
    if state in {"Z", "X", "x"} or group != pid or session != pid or not boot:
        return {}
    return {"pid": pid, "boot_id": boot, "start_time": start_time}


def _terminal(job: Path) -> dict:
    result = _read(job, "receipt.json")
    if result.get("status") not in _TERMINAL:
        return {}
    sanitized = {"status": result["status"]}
    for key, allowed in (("completion_event", _COMPLETION_EVENTS), ("failure_kind", _FAILURE_KINDS)):
        if result.get(key) in allowed:
            sanitized[key] = result[key]
    if result.get("tool_failure_kind") == "sandbox_startup_failed":
        sanitized["tool_failure_kind"] = result["tool_failure_kind"]
    if type(result.get("exit_code")) is int:
        sanitized["exit_code"] = result["exit_code"]
    if result.get("review_verdict") in ("test_expectation", "implementation", "approve", "defect", "coverage_gap", "escalate"):
        sanitized["review_verdict"] = result["review_verdict"]
    if type(result.get("api_ms")) is int and result["api_ms"] > 0:
        sanitized["api_ms"] = result["api_ms"]
    if type(result.get("generation_ms")) is int and result["generation_ms"] > 0:
        sanitized["generation_ms"] = result["generation_ms"]
    pair = result.get("assertion")
    if isinstance(pair, list) and len(pair) == 2 and all(
            isinstance(x, str) and re.fullmatch(r"[a-z][a-z_]{0,23}|-?[0-9]{1,9}", x) for x in pair):
        sanitized["assertion"] = pair
    test = result.get("failed_test")
    if isinstance(test, str) and re.fullmatch(r"test_[a-zA-Z0-9_]{1,100}", test):
        sanitized["failed_test"] = test
    digest = result.get("diagnostic_sha256")
    if isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest):
        sanitized["diagnostic_sha256"] = digest
    if valid_session_id(result.get("session_id")):
        sanitized["session_id"] = result["session_id"]
    if result.get("reported_effort") in ("none", "minimal", "low", "medium", "high", "xhigh", "max", "mixed"):
        sanitized["reported_effort"] = result["reported_effort"]
    if valid_model_id(result.get("reported_model")):
        sanitized["reported_model"] = result["reported_model"]
    if usage := _usage(result.get("usage")):
        sanitized["usage"] = usage
    if (delay := result.get("retry_after_seconds")) is not None and _delay(delay):
        sanitized["retry_after_seconds"] = delay
    if (cost := result.get("reported_cost_usd")) is not None and type(cost) in (int, float) and 0 <= cost <= 1_000_000:
        sanitized["reported_cost_usd"] = cost
    if sanitized["status"] == "succeeded" and (
        sanitized.get("exit_code") != 0 or "completion_event" not in sanitized
    ):
        return {}
    if sanitized["status"] == "failed" and "failure_kind" not in sanitized:
        return {}
    if sanitized["status"] == "succeeded" and (text := _final_excerpt(result.get("final_response"))):
        sanitized["final_response"] = text
    return sanitized


def _session(job: Path) -> dict:
    value = _read(job, "observation.json").get("session_id")
    return {"session_id": value} if valid_session_id(value) else {}


def supervision_checks():
    checks = {"linux": sys.platform == "linux", "boot_id": _BOOT_ID.is_file(),
              "pidfd_send_signal": hasattr(signal, "pidfd_send_signal")}
    for name, arg in (("pidfd_open", os.getpid()), ("memfd_create", "awo-capability-check")):
        try:
            os.close(getattr(os, name)(arg))
            checks[name] = True
        except (AttributeError, OSError):
            checks[name] = False
    return checks


def supported() -> bool:
    """Check the kernel features required by native execution."""
    return all(supervision_checks().values())


def start(job: Path, cwd: Path, argv: list[str], timeout: float, provider: str, *, outcome_file=None, review=False) -> None:
    """Reserve a fresh attempt directory and start its independent supervisor.

    Existing launch claims are never recycled. An ambiguous attempt must be
    reconciled by the caller before it schedules another directory.
    """
    if provider not in {"codex", "claude", "check"} or not argv or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("invalid native execution parameters")
    if not supported():
        raise RuntimeError("native execution requires Linux /proc, pidfds, and memfd support")
    job = job.resolve()
    request = json.dumps({"cwd": str(cwd.resolve()), "argv": argv, "timeout": timeout,
                          "provider": provider, "outcome_file": outcome_file, "review": review})
    job.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (job / "identity.json").exists() or (job / "receipt.json").exists():
        raise FileExistsError("native attempt already has execution state")
    with (job / "launch.claim").open("x", encoding="utf-8"):
        pass

    env = {key: value for key, value in os.environ.items() if not key.startswith(("HERDR_", "AWO_OUTCOME_"))}
    if outcome_file:
        env.update(AWO_OUTCOME_FILE=outcome_file, AWO_OUTCOME_ROOT=str(cwd.resolve()), AWO_OUTCOME_JOB=str(job))
    try:
        worker = subprocess.Popen(
            _launcher_command(job),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            start_new_session=True,
        )
    except OSError:
        _write(job, "receipt.json", {"status": "failed", "failure_kind": "launch_error"})
        return

    threading.Thread(target=worker.wait, daemon=True).start()
    try:
        with worker.stdin:
            worker.stdin.write(request.encode())
    except BrokenPipeError:
        return
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and worker.returncode is None:
        if (job / "identity.json").exists() or (job / "receipt.json").exists():
            break
        time.sleep(0.01)


def poll(job: Path) -> dict:
    """Read a semantic receipt or establish that the original worker is alive."""
    if result := _terminal(job):
        return result
    expected = _read(job, "identity.json")
    actual = _identity(job, expected.get("pid"))
    if actual and actual == expected:
        return {"status": "running", **_session(job)}
    return _terminal(job) or {"status": "unknown", **_session(job)}


def stop(job: Path) -> bool:
    """Request cancellation only from a verified worker and await its receipt."""
    if not supported() or _terminal(job):
        return False
    expected = _read(job, "identity.json")
    pid = expected.get("pid")
    if type(pid) is not int or pid < 2:
        return False
    try:
        descriptor = os.pidfd_open(pid)
    except (OSError, OverflowError):
        return False
    try:
        if _identity(job, pid) != expected or _terminal(job):
            return False
        signal.pidfd_send_signal(descriptor, signal.SIGTERM)
    except OSError:
        return False
    finally:
        os.close(descriptor)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if result := _terminal(job):
            return result["status"] == "cancelled"
        if _identity(job, pid) != expected:
            return _terminal(job).get("status") == "cancelled"
        time.sleep(0.025)
    return False


def _failure_kind(message: str) -> str:
    message = message.lower()
    if any(term in message for term in (
        "rate_limit", "rate limit", "too many requests", "insufficient_quota", "usage limit", "status 429",
    )):
        return "rate_limit"
    if any(term in message for term in (
        "authentication", "unauthorized", "invalid api key", "invalid_api_key", "not logged in",
        "please run /login", "status 401",
    )):
        return "auth"
    if any(term in message for term in (
        "permission denied", "permission_denied", "requires approval", "not trusted", "sandbox denied",
    )):
        return "permission"
    if any(term in message for term in ("overloaded_error", "service unavailable", "connection reset by peer",
                                        "status 502", "status 503", "status 504", "status 529")):
        return "provider_transient"
    return "provider_error"


def _error_text(event: dict) -> str:
    values = [event.get("message"), event.get("result")]
    for key in ("error", "errors"):
        error = event.get(key)
        if isinstance(error, dict):
            values.extend(error.get(field) for field in ("message", "code", "type"))
        elif isinstance(error, list):
            values.extend(error)
        else:
            values.append(error)
    return " ".join(value for value in values if isinstance(value, str))


def _review_answer(value):
    # Never turn a truncated excerpt or stripped control sequence into approval.
    return value.strip() if isinstance(value, str) and len(value) <= 80 else None


def _final_excerpt(value):
    if not isinstance(value, str):
        return None
    return "".join(char for char in value[-2000:] if char.isprintable() or char in "\n\t").strip()


def _usage(value):
    if not isinstance(value, dict):
        return {}
    return {key: value[key] for key in _USAGE_KEYS if type(value.get(key)) is int and 0 <= value[key] < 2**53}


def _delay(value):
    return type(value) in (int, float) and 0 <= value < float("inf")


class _Observation:
    """Reduce provider output to lifecycle events and a fixed set of error categories."""

    def __init__(self, provider: str):
        self.provider = provider
        self.failed_test = self.assertion = self.api_ms = self.generation_ms = None
        self.check_lines = {name: deque(maxlen=12) for name in ("stdout", "stderr")} if provider == "check" else None
        self.check_environment_error = False
        self.session_id = None
        self.reported_model = None
        self.reported_effort = None
        self.review_answer = None
        self.case_answer = None
        self.completion = None
        self.failure = None
        self.failure_hint = None
        self.tool_failure_kind = None
        self.usage = {}
        self.reported_cost = None
        self.retry_after = None
        self.final_response = None
        self.turn_started = False
        self.turn_worked = False
        self.idle_turns = 0

    def feed(self, line: bytes, stream: str) -> None:
        if self.provider == "check":
            line = _ANSI.sub(b"", line[-2048:]).strip()
            # Some unittest wrappers append subTest parameters. Never forward their repr.
            match = re.fullmatch(rb"AWO_FAILED_TEST=(test_[a-zA-Z0-9_]{1,100})(?: \([^\r\n]*\))?", line)
            if match and not self.failed_test:
                self.failed_test = match[1].decode("ascii")
            label = rb"([a-z][a-z_]{0,23}|-?[0-9]{1,9})"
            pair = re.fullmatch(rb"AWO_ASSERTION=" + label + b"," + label, line)
            if self.failed_test and pair and not self.assertion:
                self.assertion = [x.decode("ascii") for x in pair.groups()]
            if _CHECK_ENVIRONMENT_ERROR.match(line):
                self.check_environment_error = True
            normalized = _DURATION.sub(rb"\1<elapsed>", line).split()
            if normalized:
                self.check_lines[stream].append(b" ".join(normalized))
            return
        if stream == "stderr":
            message = line.decode(errors="replace")
            if _SANDBOX_STARTUP_ERROR.search(message):
                self.tool_failure_kind = "sandbox_startup_failed"
            if (self.provider == "codex" and not self.turn_started
                    and message.startswith("Error: thread/resume: thread/resume failed: no rollout found for thread id ")):
                self.failure_hint = "session_unavailable"
                return
            kind = _failure_kind(message)
            if kind != "provider_error":
                self.failure_hint = kind
            return
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            return
        if not isinstance(event, dict):
            return
        event_type = event.get("type")
        if self.provider == "codex" and event_type in {"thread.started", "turn.started", "turn.completed"}:
            for source in (event, event.get("turn")):
                if not isinstance(source, dict):
                    continue
                model = source.get("model")
                if valid_model_id(model):
                    self.reported_model = model if self.reported_model in (None, model) else "multiple_models"
                reasoning = source.get("reasoning")
                effort = (source.get("reasoning_effort") or source.get("model_reasoning_effort")
                          or (reasoning.get("effort") if isinstance(reasoning, dict) else None))
                if effort in ("none", "minimal", "low", "medium", "high", "xhigh", "max"):
                    self.reported_effort = effort if self.reported_effort in (None, effort) else "mixed"
        if event_type in {"turn.completed", "result"}:
            self.generation_ms = event.get("generation_ms")
            if self.provider != "codex" and valid_model_id(event.get("model")):
                self.reported_model = event["model"]
        if event_type in {"turn.started", "item.started", "item.completed", "assistant", "user"}:
            self.turn_started = True
            if self.failure_hint == "session_unavailable":
                self.failure_hint = None
        if ((self.provider == "codex" and event_type == "thread.started")
                or (self.provider == "claude" and event_type == "system" and event.get("subtype") == "init")):
            if self.provider != "codex" and valid_model_id(event.get("model")):
                self.reported_model = event["model"]
        if event_type in {"turn.failed", "error", "result"}:
            details = event.get("error")
            values = (details, event) if isinstance(details, dict) else (event,)
            for value in values:
                delay = value.get("retry_after_seconds", value.get("retry_after"))
                if _delay(delay):
                    self.retry_after = max(self.retry_after or 0, delay)
        if self.provider == "codex":
            if event_type == "item.completed":
                item = event.get("item")
                if isinstance(item, dict) and item.get("type") not in ("agent_message", "reasoning"):
                    self.turn_worked = True
                if isinstance(item, dict) and item.get("type") == "agent_message":
                    self.final_response = _final_excerpt(item.get("text"))
                    self.review_answer = _review_answer(item.get("text"))
                    self.case_answer = item.get("text")
                if isinstance(item, dict) and item.get("type") == "command_execution":
                    output = item.get("aggregated_output")
                    if (item.get("exit_code") not in (None, 0) and isinstance(output, str)
                            and _SANDBOX_STARTUP_ERROR.search(output)):
                        self.tool_failure_kind = "sandbox_startup_failed"
            if event_type == "thread.started" and valid_session_id(event.get("thread_id")):
                self.session_id = event["thread_id"]
            if event_type == "turn.completed":
                self.completion = "turn.completed"
                # An active goal runs several turns in one process. Each turn reports its own usage.
                for key, value in _usage(event.get("usage")).items():
                    self.usage[key] = self.usage.get(key, 0) + value
                self.idle_turns = 0 if self.turn_worked else self.idle_turns + 1
                self.turn_worked = False
            if event_type == "turn.failed":
                self.failure = _failure_kind(_error_text(event))
            if event_type == "error":
                kind = _failure_kind(_error_text(event))
                if kind != "provider_error":
                    self.failure_hint = kind
        if self.provider == "claude":
            if (event_type == "result" or (event_type == "system" and event.get("subtype") == "init")):
                if valid_session_id(event.get("session_id")):
                    self.session_id = event["session_id"]
            if event_type == "result":
                self.usage = _usage(event.get("usage"))
                self.reported_cost = event.get("total_cost_usd")
                self.api_ms = event.get("duration_api_ms")
                if event.get("subtype") == "success" and event.get("is_error") is False:
                    self.completion = "result.success"
                    self.final_response = _final_excerpt(event.get("result"))
                    self.review_answer = _review_answer(event.get("result"))
                    self.case_answer = event.get("result")
                elif (not self.turn_started and event.get("startup_failure_reason") == "resume_target_not_found"
                      and event.get("num_turns") == 0 and event.get("duration_api_ms") == 0):
                    self.failure = "session_unavailable"
                else:
                    self.failure = _failure_kind(_error_text(event))

    def snapshot(self) -> dict:
        return {
            key: value for key, value in (
                ("session_id", self.session_id),
                ("completion_event", self.completion),
                ("failure_kind", self.failure or self.failure_hint),
            ) if value is not None
        }

    def result(self, exit_code: int) -> dict:
        if self.provider == "check":
            if exit_code == 0:
                return {"status": "succeeded", "exit_code": exit_code, "completion_event": "check.exit"}
            kind = "check_environment_error" if self.check_environment_error else "check_failed"
            failure = {"status": "failed", "exit_code": exit_code, "failure_kind": kind}
            if self.failed_test:
                failure["failed_test"] = self.failed_test
                if self.assertion:
                    failure["assertion"] = self.assertion
            if any(self.check_lines.values()):
                streams = [b"\n".join(lines) for lines in self.check_lines.values()]
                failure["diagnostic_sha256"] = sha256(b"\0".join(streams)).hexdigest()
            return failure
        if self.completion and not self.failure and exit_code == 0:
            return {"status": "succeeded", "exit_code": exit_code, "completion_event": self.completion}
        failure = self.failure or self.failure_hint
        if failure in {None, "provider_error"} and self.failure_hint:
            failure = self.failure_hint
        if not failure:
            failure = "provider_error" if exit_code else "missing_receipt"
        return {"status": "failed", "exit_code": exit_code, "failure_kind": failure}


class _Lines:
    def __init__(self):
        self.buffer = bytearray()
        self.discarding = False

    def feed(self, data: bytes):
        parts = data.split(b"\n")
        for index, part in enumerate(parts):
            if len(self.buffer) + len(part) > _MAX_LINE:
                self.discarding = True
            if not self.discarding:
                self.buffer.extend(part)
            if index < len(parts) - 1:
                if not self.discarding:
                    yield bytes(self.buffer)
                self.buffer.clear()
                self.discarding = False

    def finish(self):
        if self.buffer and not self.discarding:
            yield bytes(self.buffer)


def _drain(selector: selectors.BaseSelector, observation: _Observation, delay: float) -> bool:
    ready = selector.select(delay)
    for key, _ in ready:
        stream, lines = key.data
        data = os.read(key.fd, 65536)
        if not data:
            selector.unregister(key.fileobj)
        for line in lines.feed(data) if data else lines.finish():
            observation.feed(line, stream)
    return bool(ready)


def _signal_group(pid: int, signum: signal.Signals) -> None:
    try:
        os.killpg(pid, signum)
    except ProcessLookupError:
        pass


def _supervise(job: Path, child: subprocess.Popen, timeout: float, observation: _Observation, cancelled) -> dict:
    deadline = time.monotonic() + timeout
    reason = None
    previous = {}
    with selectors.DefaultSelector() as selector:
        try:
            for name in ("stdout", "stderr"):
                selector.register(getattr(child, name), selectors.EVENT_READ, (name, _Lines()))
            while True:
                _drain(selector, observation, 0.05)
                snapshot = observation.snapshot()
                if snapshot != previous:
                    _write(job, "observation.json", snapshot)
                    previous = snapshot
                if cancelled():
                    reason = "cancelled"
                    break
                if os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT | os.WNOHANG):
                    break
                if observation.idle_turns >= _MAX_IDLE_TURNS:
                    reason = "goal_stalled"
                    break
                if time.monotonic() >= deadline:
                    reason = "timeout"
                    break
        finally:
            # Retain the direct child until after signaling its group. Even if
            # it exits first, its PID cannot be reused while it is unreaped.
            try:
                _signal_group(child.pid, signal.SIGTERM)
                grace = time.monotonic() + _STOP_GRACE
                while (selector.get_map() or reason) and time.monotonic() < grace:
                    _drain(selector, observation, 0.05)
            finally:
                _signal_group(child.pid, signal.SIGKILL)
                exit_code = child.wait()
            for _ in range(32):
                if not selector.get_map() or not _drain(selector, observation, 0):
                    break
    if reason == "cancelled":
        return {"status": "cancelled", "exit_code": exit_code}
    if reason in ("timeout", "goal_stalled"):
        return {"status": "failed", "exit_code": exit_code, "failure_kind": reason}
    return observation.result(exit_code)


def _worker() -> None:
    job = Path(sys.argv[2])
    cancelled = False

    def cancel(signum, frame):
        nonlocal cancelled
        cancelled = True

    signal.signal(signal.SIGTERM, cancel)
    observation = None
    try:
        identity = _identity(job, os.getpid())
        if not identity:
            raise RuntimeError("could not establish supervisor identity")
        _write(job, "identity.json", identity)
        request = json.load(sys.stdin)
        observation = _Observation(request["provider"])
        argv, prompt = stdin_command(request["provider"], request["argv"])
        # A seekable, memory-backed stdin avoids blocking output collection
        # while a provider is still consuming a long prompt.
        with os.fdopen(os.memfd_create("awo-prompt"), "w+b") as input_stream:
            if prompt is not None:
                input_stream.write(prompt)
                input_stream.seek(0)
            if cancelled:
                _write(job, "receipt.json", {"status": "cancelled"})
                return
            try:
                child = subprocess.Popen(
                    argv, cwd=request["cwd"], stdin=input_stream, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, process_group=0,
                )
            except (OSError, ValueError):
                _write(job, "receipt.json", {"status": "failed", "failure_kind": "launch_error"})
                return
            with child.stdout, child.stderr:
                result = _supervise(job, child, request["timeout"], observation, lambda: cancelled)
    except Exception:
        result = {"status": "failed", "failure_kind": "supervisor_error"}
    if observation is not None and observation.tool_failure_kind:
        result["tool_failure_kind"] = observation.tool_failure_kind
    if observation is not None and observation.session_id:
        result["session_id"] = observation.session_id
    if observation is not None and observation.reported_effort:
        result["reported_effort"] = observation.reported_effort
    if observation is not None and observation.reported_model:
        result["reported_model"] = observation.reported_model
    if observation is not None and observation.usage:
        result["usage"] = observation.usage
    if observation is not None and type(observation.generation_ms) is int and observation.generation_ms > 0:
        result["generation_ms"] = observation.generation_ms
    if observation is not None and type(observation.api_ms) is int and observation.api_ms > 0:
        result["api_ms"] = observation.api_ms
    if observation is not None and request.get("review") and result.get("status") == "succeeded":
        if request["review"] == "case":
            raw = observation.case_answer
            if isinstance(raw, str) and len(raw) <= 8192:
                try:
                    def unique(items):
                        if len(dict(items)) != len(items):
                            raise ValueError("Duplicate decision field")
                        return dict(items)
                    answer = json.loads(raw, object_pairs_hook=unique)
                    if isinstance(answer, dict) and all(isinstance(v, str) for v in answer.values()):
                        _write(job, "case.json", answer)
                except (ValueError, RecursionError):
                    pass
        verdict = observation.review_answer
        result["review_verdict"] = verdict if verdict in ("test_expectation", "implementation", "approve", "defect", "coverage_gap") else "escalate"
    if (observation is not None and observation.final_response and result.get("status") == "succeeded"
            and request.get("outcome_file") and not (Path(request["cwd"]) / request["outcome_file"]).exists()):
        result["final_response"] = observation.final_response
    if observation is not None and observation.retry_after is not None:
        result["retry_after_seconds"] = observation.retry_after
    if observation is not None and type(observation.reported_cost) in (int, float) and 0 <= observation.reported_cost <= 1_000_000:
        result["reported_cost_usd"] = observation.reported_cost
    _write(job, "receipt.json", result)
