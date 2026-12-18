"""Run one original task prompt and collect evidence after the Codex session."""

from collections import deque
import json
import os
from pathlib import Path
import re
import runpy
import sqlite3
import subprocess
import time

INSTALL = Path("/opt/mp")
HOME = INSTALL / "home"
LOGS = Path("/logs/agent")


def memory_evidence(root):
    summary = {
        "readme": any(
            (root / name).is_file()
            for name in (
                "README.md",
                "README",
                "README.rst",
                "README.txt",
                "README.adoc",
            )
        ),
        "agents_md": (root / "AGENTS.md").is_file(),
        "index_rows": None,
        "cto_events": [],
        "memory_paths_command_seen": False,
    }
    db = root / ".awo/memory/project.sqlite3"
    if db.is_file() and db.resolve() == db:
        try:
            with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as connection:
                connection.execute("PRAGMA trusted_schema=OFF")
                tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
                if "project_paths" in tables:
                    summary["index_rows"] = connection.execute(
                        "SELECT count(*) FROM project_paths"
                    ).fetchone()[0]
                if "cto_cases" in tables:
                    for (body,) in connection.execute(
                        "SELECT body FROM cto_cases ORDER BY case_id, revision"
                    ):
                        summary["cto_events"].append(json.loads(body).get("event"))
        except (OSError, sqlite3.Error, ValueError):
            summary["inventory_read_error"] = True

    for rollout in (HOME / "sessions").rglob("*.jsonl"):
        with rollout.open(errors="replace") as lines:
            for line in lines:
                if "memory" not in line or "paths" not in line:
                    continue
                try:
                    item = json.loads(line).get("payload") or {}
                except ValueError:
                    continue
                arguments = item.get("arguments", "")
                if item.get("type") == "function_call" and isinstance(arguments, str):
                    if re.search(r"\bawo\s+memory\s+paths\b", arguments):
                        summary["memory_paths_command_seen"] = True
    return summary


def main():
    common = runpy.run_path(str(INSTALL / "v5_inside.py"))
    auth_file = HOME / "auth.json"
    secrets = common["auth_secrets"](auth_file)
    ready = memory_evidence(Path.cwd())
    start = time.monotonic()
    recent = deque(maxlen=24)
    answer = ""
    lead = None
    completed = False
    with (INSTALL / "prompt").open("rb") as prompt, (INSTALL / "codex-stderr").open(
        "w"
    ) as stderr:
        with subprocess.Popen(
            [
                str(INSTALL / "cli/bin/codex"),
                "exec",
                "--sandbox",
                "danger-full-access",
                "--json",
                "-c",
                'approval_policy="never"',
                "-m",
                "gpt-6-luna",
                "-c",
                'model_reasoning_effort="medium"',
                "-",
            ],
            stdin=prompt,
            stdout=subprocess.PIPE,
            stderr=stderr,
            text=True,
        ) as child:
            for line in child.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("type") == "thread.started":
                    lead = event.get("thread_id")
                if event.get("type") == "turn.completed":
                    completed = True
                if event.get("type") != "item.completed":
                    continue
                item = event.get("item") or {}
                if item.get("type") == "agent_message":
                    answer = item.get("text", "")
                if item.get("type") == "command_execution":
                    known = secrets + common["auth_secrets"](auth_file)
                    recent.append(
                        {
                            "command": common["redact"](
                                item.get("command") or "", known
                            )[-1200:],
                            "exit_code": item.get("exit_code"),
                            "output_tail": common["redact"](
                                item.get("aggregated_output") or "", known
                            )[-1600:],
                        }
                    )
            rc = child.wait()
    elapsed = round(time.monotonic() - start, 3)
    done = memory_evidence(Path.cwd())
    report = {
        "completed": completed,
        "exit_code": rc,
        "agent_seconds": elapsed,
        "sessions": common["evidence"](HOME, lead),
        "project_before": ready,
        "project_after": done,
        "awo_job_dirs": len(
            list(Path(".git/agent-worktree-orchestrator/runs").glob("*/jobs/*/*"))
        ),
    }
    secrets += common["auth_secrets"](auth_file)
    LOGS.mkdir(parents=True, exist_ok=True)
    log = LOGS / "observer-delivery.json"
    try:
        fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as stream:
            json.dump(
                {
                    **report,
                    "final_answer": common["redact"](answer, secrets)[-16000:],
                    "recent_commands": list(recent),
                },
                stream,
                indent=2,
            )
    except OSError:
        report["delivery_log_error"] = True
    print(json.dumps(report))


if __name__ == "__main__":
    main()
