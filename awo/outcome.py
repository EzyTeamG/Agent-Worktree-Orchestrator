"""Attempt-bound reporting and bounded correction of worker metadata."""

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile

from . import git, worker_input
from .store import RunStore


def publish(repo, status, *, question=None, reason=None, handoff=None):
    """Never guess a target or replace an earlier report."""
    if os.environ.get("AWO_OUTCOME_ROOT") != str(repo):
        raise ValueError("Run inside the assigned Native worker checkout or use the assigned JSON file.")
    path = worker_input._outcome_path(repo, os.environ.get("AWO_OUTCOME_FILE", ""))
    job = Path(os.environ.get("AWO_OUTCOME_JOB", ""))
    _, common = git.layout(repo)
    if not job.is_absolute() or len(job.parents) < 4 or ".." in job.parts:
        raise ValueError("Missing Native attempt binding.")
    store = RunStore(common, job.parents[2].name)
    if job.parent.parent != store.path / "jobs":
        raise ValueError("Invalid Native job directory.")
    state = store.load()
    task = state["tasks"].get(job.parent.name, {})
    attempts = task.get("attempts", [])
    if (state.get("backend") != "native" or task.get("status") not in ("starting", "running")
            or task.get("worktree") != str(repo) or not attempts or attempts[-1]["job"] != str(job)
            or attempts[-1].get("outcome_file") != path.name or (job / "receipt.json").exists()):
        raise ValueError("The worker attempt is no longer active in this checkout.")
    payload = {"status": status}
    if status == "waiting-input" and worker_input._valid_text(question, 2000) and reason is None:
        payload = {"status": "waiting_input", "question": question, "kind": "text"}
    elif status in ("blocked", "failed") and worker_input._valid_text(reason, 2000) and question is None:
        payload["reason"] = reason
    elif status != "completed" or question is not None or reason is not None:
        raise ValueError("Use completed alone, waiting-input --question, or blocked/failed --reason.")
    if handoff is not None:
        if not worker_input.valid_handoff(handoff):
            raise ValueError("Invalid handoff fields.")
        payload["handoff"] = handoff
    content = json.dumps(payload, ensure_ascii=False).encode()
    if len(content) > worker_input._LIMIT:
        raise ValueError("Outcome exceeds the size limit.")
    with NamedTemporaryFile(dir=repo, delete=False) as stream:
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            os.link(stream.name, path)
        finally:
            os.unlink(stream.name)
    return {"recorded": status}


def files(path):
    return {p.name for p in path.glob(".awo-outcome-*.json")}


def diagnose(path, task, attempt, identity):
    """Nearby names can explain a missing report, never establish completion."""
    filename = attempt["outcome_file"]
    others = files(path) - {filename}
    if len(others) > 1 or (identity and others):
        return "outcome_ambiguous"
    if not others:
        return "outcome_invalid" if identity else "outcome_missing"
    other = others.pop()
    if other in attempt.get("prior_outcomes", ()) or any(
        a.get("outcome_file") == other for a in task["attempts"][:-1]
    ):
        return "outcome_stale"
    if re.fullmatch(worker_input._OUTCOME, other):
        indices = [i for i, c in enumerate(filename) if other[i] != c]
        if len(indices) == 2 and indices[1] == indices[0] + 1:
            i, j = indices
            info = (path / other).lstat()
            if (other[i:j+1] == filename[i:j+1][::-1] and stat.S_ISREG(info.st_mode)
                    and info.st_nlink == 1 and info.st_size <= worker_input._LIMIT
                    and git.output(path, "ls-files", "--others", "--exclude-standard", "--", other) == other):
                attempt["misnamed_outcome"] = other
    return "outcome_mismatch"


def fingerprint(path, ignore=None):
    """Bind correction to the existing HEAD, index and nonignored working changes."""
    digest = sha256(git.head(path).encode())
    for args in (("ls-files", "--stage", "-z"), ("diff", "--binary", "--no-ext-diff", "--no-textconv")):
        digest.update(git.execute(path, *args, text=False).stdout)
    names = git.execute(path, "ls-files", "--others", "--exclude-standard", "-z", text=False).stdout
    for name in sorted(names.split(b"\0")):
        if not name or os.fsdecode(name) == ignore:
            continue
        file = path / os.fsdecode(name)
        info = file.lstat()
        digest.update(name + b"\0" + str(info.st_mode).encode() + b"\0")
        if stat.S_ISLNK(info.st_mode):
            digest.update(sha256(os.fsencode(os.readlink(file))).digest())
        elif stat.S_ISREG(info.st_mode):
            with file.open("rb") as stream:
                content = sha256()
                while chunk := stream.read(131072):
                    content.update(chunk)
                digest.update(content.digest())
        else:
            raise ValueError("Cannot verify special files during outcome correction.")
    return digest.hexdigest()


def can_correct(state, task, attempt):
    code = attempt.get("outcome_diagnostic")
    if attempt.get("possible_question") or attempt["receipt"].get("tool_failure_kind"):
        return False
    if code not in ("outcome_missing", "outcome_invalid") and not attempt.get("misnamed_outcome"):
        return False
    if not state.get("outcome_protocol") or not state["config"]["supervision"].get("outcome_retries", 0):
        return False
    if any("correction_from" in item for item in task["attempts"]):
        return False
    if state.get("worker_access") == "full" or task.get("recovery", {}).get("decision") == "repair":
        return False
    receipt = attempt["receipt"]
    return receipt["status"] == "succeeded" and (
        bool(receipt.get("session_id")) if state["backend"] == "native"
        else state.get("worker_access") == "provider-managed" and bool(receipt.get("pane_id"))
    )


def correction_prompt(branch, previous):
    prompt = (
        f"Work only in this assigned checkout on branch {branch}, reporting the prior turn. "
        "Outcome correction only. Do not repeat implementation, change project files, run tests, commit, "
        "or expand permissions. Report the actual previous outcome including any unresolved question. "
        "If unsure, ask for input. Use only the NEW assigned outcome below. "
    )
    if typo := previous.get("misnamed_outcome"):
        prompt += (f"If {typo} is your own misnamed report, move it to the new assigned filename "
                   "after confirming its content. Otherwise leave it and ask for input. ")
    return prompt
