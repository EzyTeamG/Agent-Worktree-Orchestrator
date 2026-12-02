"""Read the active Codex CLI model catalog without starting an agent turn."""

import json
import os
import re
import selectors
import subprocess
from tempfile import TemporaryDirectory
import time


CATALOG_TIMEOUT = 15
_PAGE_LIMIT = 64
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_LUNA = re.compile(r"gpt-([0-9]{1,4}(?:\.[0-9]{1,4}){0,3})-luna")
_INVALID_RESPONSE = "Codex returned an invalid model catalog response."


def _remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise ValueError("The Codex model catalog query timed out.")
    return seconds


def _send(stdin, message, deadline):
    pending = memoryview(json.dumps(message).encode("ascii") + b"\n")
    if len(pending) > 2048:
        raise ValueError(_INVALID_RESPONSE)
    with selectors.DefaultSelector() as selector:
        selector.register(stdin, selectors.EVENT_WRITE)
        while pending:
            if not selector.select(_remaining(deadline)):
                raise ValueError("The Codex model catalog query timed out.")
            try:
                written = os.write(stdin.fileno(), pending)
            except BlockingIOError:
                continue
            pending = pending[written:]


def _messages(stdout, deadline):
    pending = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(stdout, selectors.EVENT_READ)
        while True:
            remaining = _remaining(deadline)
            if b"\n" in pending:
                line, _, pending = pending.partition(b"\n")
                if len(line) > _MAX_RESPONSE_BYTES:
                    raise ValueError(_INVALID_RESPONSE)
                try:
                    message = json.loads(line)
                except (UnicodeError, ValueError, RecursionError):
                    raise ValueError(_INVALID_RESPONSE) from None
                if not isinstance(message, dict):
                    raise ValueError(_INVALID_RESPONSE)
                yield message
                continue
            if len(pending) > _MAX_RESPONSE_BYTES:
                raise ValueError(_INVALID_RESPONSE)
            if selector.select(remaining):
                chunk = os.read(stdout.fileno(), 65536)
                if not chunk:
                    raise ValueError("Codex closed the model catalog connection before responding.")
                pending.extend(chunk)


def _result(messages, request_id):
    for message in messages:
        identifier = message.get("id")
        if type(identifier) is not int or identifier != request_id or "method" in message:
            continue
        if "error" in message:
            raise ValueError("Codex could not list available models. Check its authentication and configuration.")
        result = message.get("result")
        if not isinstance(result, dict):
            raise ValueError(_INVALID_RESPONSE)
        return result
    raise ValueError(_INVALID_RESPONSE)


def _visible_models(stdin, messages, deadline):
    _send(stdin, {"id": 1, "method": "initialize", "params": {
        "clientInfo": {"name": "awo", "version": "1"},
    }}, deadline)
    _result(messages, 1)
    _send(stdin, {"method": "initialized"}, deadline)
    params = {"limit": 100, "includeHidden": False}
    cursors = set()
    for request_id in range(2, _PAGE_LIMIT + 2):
        _send(stdin, {"id": request_id, "method": "model/list", "params": params}, deadline)
        page = _result(messages, request_id)
        models = page.get("data")
        if not isinstance(models, list):
            raise ValueError(_INVALID_RESPONSE)
        for entry in models:
            if not isinstance(entry, dict) or entry.get("hidden", False) is not False:
                continue
            model = entry.get("model")
            if isinstance(model, str):
                yield model
        cursor = page.get("nextCursor")
        if cursor is None:
            return
        if not isinstance(cursor, str) or not cursor or cursor in cursors:
            raise ValueError(_INVALID_RESPONSE)
        cursors.add(cursor)
        params["cursor"] = cursor
    raise ValueError("The Codex model catalog exceeded its page limit.")


def _close_process(process):
    try:
        process.stdin.close()
    finally:
        process.stdout.close()
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=1)


def latest_codex_luna(binary: str) -> str:
    """Return the newest visible, general GPT Luna model in the local Codex catalog."""
    latest = None
    try:
        with TemporaryDirectory(prefix="awo-model-catalog-") as work:
            deadline = time.monotonic() + CATALOG_TIMEOUT
            process = subprocess.Popen(
                [binary, "app-server", "--listen", "stdio://"], cwd=work,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
            messages = _messages(process.stdout, deadline)
            try:
                os.set_blocking(process.stdin.fileno(), False)
                for model in _visible_models(process.stdin, messages, deadline):
                    match = _LUNA.fullmatch(model)
                    if match:
                        version = tuple(map(int, match[1].split(".")))
                        candidate = (version, model)
                        if latest is None or candidate > latest:
                            latest = candidate
            finally:
                messages.close()
                _close_process(process)
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError("Could not communicate with the configured Codex CLI to list models.") from None
    if latest is None:
        raise ValueError("No visible GPT Luna model is available in the current Codex catalog.")
    return latest[1]
