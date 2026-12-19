"""Private run records, atomic snapshots, and a single foreground supervisor."""

from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
import stat
from pathlib import Path
from statistics import median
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


@contextmanager
def project_lock(common, *, exclusive=False):
    """Coordinate project decision writes with all active AWO supervisors."""
    folder = common / "agent-worktree-orchestrator"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not stat.S_ISDIR(folder.lstat().st_mode):
        raise ValueError("AWO project state must be a real directory.")
    path = folder / "project.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Unsafe AWO project lock file.")
        operation = fcntl.LOCK_EX | fcntl.LOCK_NB if exclusive else fcntl.LOCK_SH
        try:
            fcntl.flock(fd, operation)
        except BlockingIOError as exc:
            raise RuntimeError("Cannot record project decisions while an AWO run is active. Retry after it exits.") from exc
        yield
    finally:
        os.close(fd)


class RunStore:
    def __init__(self, common, run_id):
        self.common = common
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
        with project_lock(self.common):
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
        state.get("dispatch_waits", {}).pop(task["id"], None)
        self.record(state, "task", task=task["id"], status=phase)


def _worker_timeline(history):
    running = set()
    settling = {}
    integration_seconds = []
    peak = 0
    for event in history:
        if event["event"] != "task":
            continue
        task_id, phase = event["task"], event["status"]
        if phase == "running":
            running.add(task_id)
            peak = max(peak, len(running))
        else:
            running.discard(task_id)
        if phase == "settling":
            settling.setdefault(task_id, datetime.fromisoformat(event["time"]))
        elif phase == "integrated":
            started = settling.pop(task_id, None)
            if started is not None:
                seconds = (datetime.fromisoformat(event["time"]) - started).total_seconds()
                if seconds >= 0:
                    integration_seconds.append(seconds)
        elif phase in {"queued", "reserved", "starting", "running", "retry_wait", "cancelled", "failed"}:
            settling.pop(task_id, None)

    return {
        "peak_recorded_running_workers": peak,
        "settle_to_integrate_samples": len(integration_seconds),
        "median_settle_to_integrate_seconds": round(median(integration_seconds), 3) if integration_seconds else None,
    }


def public_report(state):
    """Return evidence and identities without serializing prompts or config into reports."""
    report = {key: value for key, value in state.items() if not key.startswith("_") and key not in {"plan", "config", "dispatch_waits"}}
    if state.get("claim_protocol"):
        from .claims import evidence
        report["claim_audit"] = evidence(state)
    if state.get("backend") == "herdr" and state.get("worker_access") != "provider-managed":
        report["worker_access"] = "legacy-unverified"
        report["worker_access_warning"] = (
            "This Herdr run predates recorded permission modes. AWO can monitor dispatched work but "
            "will not send legacy workers follow-up prompts. Manually stop any legacy worker still active."
        )
    waits = state.get("dispatch_waits", {})
    if waits:
        report["tasks"] = {key: dict(task, dispatch_wait=waits[key]) if key in waits else task
                           for key, task in state["tasks"].items()}
    tasks = list(state["tasks"].values())
    actions = {"permission": "check_authority_or_escalate", "interactive": "inspect_verified_pane",
               "choice": "resolve_scoped_choice"}
    pending = []
    for tid, task in state["tasks"].items():
        req = task.get("input_request")
        if task["status"] == "waiting_input" and req:
            kind = req.get("kind", "unclassified")
            pending.append({"task": tid, "request_id": req.get("id"), "kind": kind,
                            "owner": "EMP-001", "action": actions.get(kind, "investigate_or_escalate")})
    for tid, task in state["tasks"].items():
        attempts = task["attempts"]
        if task["status"] in {"failed", "waiting_input"} and attempts and (failure := attempts[-1].get("worker_failure")):
            # One inbox item owns both the worker's question (if any) and its evidence.
            item = next((row for row in pending if row["task"] == tid), None)
            if item is None:
                item = {"task": tid, "owner": "EMP-001", "kind": "worker_failure"}
                pending.append(item)
            item.update(action="review_worker_failure", attempt=len(attempts), reason=failure["reason"],
                        options=["review_and_recover", "reassign", "assess_skill_gap", "stop"])
    if pending:
        report["cto_inbox"] = pending
    workers = [task for task in tasks if task["mode"] == "worktree" and not task["qa"]]
    attempts = [attempt.get("receipt", {}) for task in tasks for attempt in task["attempts"]]
    repairs = [task for task in workers if any("repair_from" in attempt for attempt in task["attempts"])]
    escalations = [
        {"task": task["id"], **task["recovery"]} for task in tasks
        if task.get("recovery", {}).get("decision") == "escalate"
    ]
    reported_checks = {item.get("check") for item in escalations}
    gate_prefixes = ("qa/", "final/", "accepted/", "contract_verified/", "handoff_verified/")
    escalations.extend(
        {"decision": "escalate", "stage": key.split("/", 1)[0], "reason": "required_check_failed",
         "sha": item["sha"], "check": key, **({"cto_review": item["cto_review"]} if "cto_review" in item else {})}
        for key, item in state.get("checks", {}).items()
        if item["status"] == "failed" and not item.get("resolved_by") and key not in reported_checks
        and (key == "baseline" or key.startswith(gate_prefixes))
    )
    report["recovery"] = {
        "guided_attempts": sum("repair_from" in attempt for task in repairs for attempt in task["attempts"]),
        "tasks_integrated_after_repair": sum(task["status"] == "integrated" for task in repairs),
        "escalations": escalations,
    }
    usage = {}
    billable = attempts + ([state["technical_review"]] if "technical_review" in state else [])
    billable.extend(state.get("consultations", []))
    for investigation in state.get("investigations", []):
        if investigation["status"] == "escalated":
            escalations.append(dict(stage="cto", sha=investigation["sha"], decision="escalate",
                                    reason=investigation["reason"]))
    if review := state.get("independent_qa"):
        billable.append(review)
        if review["decision"] != "approve":
            escalations.append(dict(stage="independent_qa", sha=review["sha"], decision="escalate",
                                    reason=review["decision"]))
    for attempt in billable:
        for key, value in attempt.get("usage", {}).items():
            usage[key] = usage.get(key, 0) + value
    start = datetime.fromisoformat(state["created_at"])
    end = datetime.fromisoformat(state["updated_at"])
    gate_receipts = [receipt for task in tasks for receipt in task.get("gates", {}).values()]
    critical_path = state.get("scheduler", {}).get("critical_path_minutes", {})
    planned_tasks = state.get("plan", {}).get("tasks")
    report["metrics"] = {
        "elapsed_seconds": round((end - start).total_seconds(), 3),
        "run_accepted": state["status"] == "accepted",
        "integrated_worker_tasks": sum(task["status"] == "integrated" for task in workers),
        "failed_tasks": sum(task["status"] == "failed" for task in tasks),
        "planned_seats": len({task["seat"] for task in tasks}),
        "worker_attempt_seats": len({task["seat"] for task in workers if task["attempts"]}),
        "worker_attempts": len(attempts),
        "observed_worker_attempts": sum(bool(receipt) for receipt in attempts),
        "qa_evaluation_seats": len({task["seat"] for task in tasks if task["qa"] and task["status"] in {"verified", "failed"}}),
        "planned_dependency_edges": sum(len(task["needs"]) for task in planned_tasks) if planned_tasks is not None else None,
        "dependency_edges_with_evidence": sum(len(task.get("dependency_evidence", {})) for task in tasks),
        "gate_outcomes": {phase: sum(receipt["status"] == phase for receipt in gate_receipts) for phase in ("passed", "failed")},
        "estimated_critical_path_minutes": max(critical_path.values(), default=None),
        **_worker_timeline(state.get("history", [])),
        "reported_usage": usage or None,
        "reported_cost_usd": sum(attempt["reported_cost_usd"] for attempt in billable)
        if billable and all("reported_cost_usd" in attempt for attempt in billable) else None,
    }
    if state.get("outcome_protocol") in (2, 3):
        corrections = [a for task in workers for a in task["attempts"] if "correction_from" in a]
        report["metrics"].update(
            outcome_corrections=len(corrections),
            outcome_corrections_completed=sum(a.get("outcome_diagnostic") == "completed" for a in corrections),
        )
    return report
