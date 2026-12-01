"""Private run records, atomic snapshots, and a single foreground supervisor."""

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def replace_json(path, value):
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
        try:
            json.dump(value, temp, indent=2, ensure_ascii=False)
            temp.write("\n")
            temp.flush()
            os.fsync(temp.fileno())
            os.replace(temp.name, path)
        finally:
            Path(temp.name).unlink(missing_ok=True)


class RunStore:
    def __init__(self, common, run_id):
        self.path = common / "agent-worktree-orchestrator" / "runs" / run_id
        self.state_file = self.path / "state.json"
        self.stop_file = self.path / "stop-requested"

    def load(self):
        try:
            state = json.loads(self.state_file.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise ValueError(f"Unknown run: {self.path.name}") from exc
        if state.get("version") != 1:
            raise ValueError("Unsupported run state version.")
        return state

    def save(self, state):
        state["updated_at"] = timestamp()
        replace_json(self.state_file, state)

    def record(self, state, event, **evidence):
        state["history"].append({"time": timestamp(), "event": event, **evidence})
        self.save(state)

    @contextmanager
    def supervisor(self, *, create=False):
        if create:
            self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not self.path.is_dir():
            raise ValueError(f"Unknown run: {self.path.name}")
        fd = os.open(self.path / "supervisor.lock", os.O_CREAT | os.O_RDWR, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("This run already has an active supervisor.") from exc
            yield
        finally:
            os.close(fd)

    def request_stop(self):
        fd = os.open(self.stop_file, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)

    def write_progress(self, state, task, phase, **evidence):
        task.update(evidence)
        task["status"] = phase
        self.record(state, "task", task=task["id"], status=phase)


def public_report(state):
    """Return evidence and identities without serializing prompts or config into reports."""
    report = {key: value for key, value in state.items() if key not in {"plan", "config"}}
    tasks = list(state["tasks"].values())
    attempts = [attempt.get("receipt", {}) for task in tasks for attempt in task["attempts"]]
    usage = {}
    for attempt in attempts:
        for key, value in attempt.get("usage", {}).items():
            usage[key] = usage.get(key, 0) + value
    start = datetime.fromisoformat(state["created_at"])
    end = datetime.fromisoformat(state["updated_at"])
    report["metrics"] = {
        "elapsed_seconds": round((end - start).total_seconds(), 3),
        "worker_attempts": len(attempts), "failed_tasks": sum(task["status"] == "failed" for task in tasks),
        "reported_usage": usage or None,
        "reported_cost_usd": sum(attempt["reported_cost_usd"] for attempt in attempts)
        if attempts and all("reported_cost_usd" in attempt for attempt in attempts) else None,
    }
    return report
