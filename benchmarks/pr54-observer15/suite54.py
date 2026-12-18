"""External, serial Harbor runner for the pinned PR #54 observer study."""

import argparse
import csv
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

from awotest import v5

HERE = Path(__file__).resolve().parent
PIN = "e4b933f1a670b2a8a81427df3d3ff54e203e3104"
SKILL_SHA = "626d69b3a78e837b161e7cb2376059c42ee86141dab96c6080f1685e931bb22a"
REFERENCE = json.loads((HERE / "reference.json").read_text())
TASKS = REFERENCE["tasks"]


def package(folder):
    staged = folder / "stage"
    home = staged / "home"
    current = v5.passive.PIN, v5.passive.HASH
    try:
        v5.passive.PIN, v5.passive.HASH = PIN, SKILL_SHA
        v5.passive.install(
            v5.passive.skill_source(v5.core.BASE), home / "skills" / v5.passive.SKILL
        )
    finally:
        v5.passive.PIN, v5.passive.HASH = current
    home.mkdir(exist_ok=True)
    (home / "config.toml").write_text(
        '[projects."/app"]\ntrust_level="trusted"\n'
        '[projects."/workspace"]\ntrust_level="trusted"\n'
    )
    (staged / "bin").mkdir()
    launcher = staged / "bin/awo"
    launcher.write_text(
        "#!/bin/sh\nexport PYTHONPATH=/opt/mp/home/skills/agent-worktree-orchestrator\n"
        'exec python3 -P -m awo "$@"\n'
    )
    launcher.chmod(0o755)
    shutil.copyfile(HERE / "inside54.py", staged / "inside54.py")
    shutil.copyfile(
        Path(v5.__file__).with_name("v5_inside.py"), staged / "v5_inside.py"
    )
    bundle = folder / "awo54.tar"
    with tarfile.open(bundle, "w") as tar:
        tar.add(staged, arcname=".")
        tar.add(v5.cli406.binary(v5.CLI).resolve().parents[1], arcname="cli")
    return bundle


def launch(data, jobs, job_name, task, bundle, auth=None):
    checking = auth is None
    env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join((str(Path.cwd()), str(HERE))),
        SUITE54_BUNDLE=str(bundle.resolve()),
        SUITE54_PIN=PIN,
        SUITE54_CWD=TASKS[task]["cwd"],
        SUITE54_CHECK="1" if checking else "0",
    )
    for key in (
        "OPENAI_API_KEY",
        "CODEX_API_KEY",
        "CODEX_ACCESS_TOKEN",
        "AWOTEST_MP_KEY",
        "SUITE54_AUTH",
    ):
        env.pop(key, None)
    if auth:
        env["SUITE54_AUTH"] = str(auth.resolve())
    print(f"{'Checking' if checking else 'Running'} {task}", flush=True)
    subprocess.run(
        [
            "harbor",
            "run",
            "--path",
            str((data / task).resolve()),
            "--agent",
            "generic_agent:Agent",
            "--jobs-dir",
            str(jobs.resolve()),
            "--job-name",
            job_name,
            "--n-concurrent",
            "1",
            "--max-retries",
            "0",
        ]
        + (["--disable-verification"] if checking else []),
        env=env,
        check=True,
        umask=0o022,
    )
    return find_result(jobs / job_name)


def find_result(job_dir):
    attempts = list(job_dir.glob("*/result.json"))
    if len(attempts) != 1:
        raise ValueError(f"Expected one trial result under {job_dir}")
    path = attempts[0]
    return path, json.loads(path.read_text())


def manifest():
    files = [
        HERE / name
        for name in ("suite54.py", "reference.json", "generic_agent.py", "inside54.py")
    ]
    files += [
        Path(v5.__file__),
        Path(v5.__file__).with_name("v5_inside.py"),
        Path(v5.passive.__file__),
    ]
    return dict(
        task_dataset=v5.core.PIN,
        cli=v5.cli406.identity(v5.CLI),
        awo_commit=PIN,
        model="gpt-6-luna",
        effort="medium",
        observer_only=True,
        attempts_per_task=1,
        code_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
    )


def report(study):
    comparison = []
    for task, baseline in TASKS.items():
        row = dict(
            task=task,
            status="not_started",
            award=None,
            official_passes=baseline["passes"],
            official_trials=baseline["trials"],
            official_pass_rate=baseline["passes"] / baseline["trials"],
            official_mean_tokens=baseline["mean_original_total_tokens"],
            official_mean_usd=baseline["mean_original_usd"],
            official_mean_trial_seconds=baseline["mean_original_trial_elapsed_seconds"],
        )
        job = study / "trials" / task
        if job.exists():
            try:
                path, result = find_result(job)
            except (ValueError, OSError):
                row["status"] = "attempt_incomplete"
            else:
                row["result"] = str(path.relative_to(study))
                error = result.get("exception_info") or {}
                metadata = (result.get("agent_result") or {}).get("metadata") or {}
                reward = (
                    (result.get("verifier_result") or {}).get("rewards") or {}
                ).get("reward")
                sessions = metadata.get("sessions") or []
                lead_settings = [s.get("settings") for s in sessions if s.get("lead")]
                settings_ok = lead_settings == [[["gpt-6-luna", "medium"]]]
                scored = (
                    not error
                    and metadata.get("awo_commit") == PIN
                    and result.get("task_name") in (task, "terminal-bench/" + task)
                    and settings_ok
                    and reward in (0, 1)
                    and type(reward) is not bool
                )
                if scored:
                    row.update(
                        status="scored",
                        award=reward,
                        delta_reward=round(reward - row["official_pass_rate"], 4),
                    )
                else:
                    row["status"] = error.get("exception_type") or "unverified_attempt"
                if metadata:
                    row.update(
                        agent_seconds=metadata.get("agent_seconds"),
                        observed_sessions=len(sessions),
                        awo_job_dirs=metadata.get("awo_job_dirs"),
                        settings_ok=settings_ok,
                        project_before=metadata.get("project_before"),
                        project_after=metadata.get("project_after"),
                    )
                    usages = [s.get("usage") or {} for s in sessions]
                    if usages and all(
                        all(k in u for k in ("input_tokens", "output_tokens"))
                        for u in usages
                    ):
                        row["observed_session_tokens"] = sum(
                            u["input_tokens"] + u["output_tokens"] for u in usages
                        )
                        row["tokens_delta_pct"] = round(
                            100
                            * (
                                row["observed_session_tokens"]
                                / row["official_mean_tokens"]
                                - 1
                            ),
                            3,
                        )
                timings = result.get("started_at"), result.get("finished_at")
                if all(isinstance(t, str) for t in timings):
                    from datetime import datetime

                    start, finish = map(datetime.fromisoformat, timings)
                    row["trial_seconds"] = round((finish - start).total_seconds(), 3)
                    row["trial_elapsed_delta_pct"] = round(
                        100
                        * (
                            row["trial_seconds"] / row["official_mean_trial_seconds"]
                            - 1
                        ),
                        3,
                    )
        elif (study / "checks" / task / "failure.txt").exists() and not (
            study / "checks" / task / "ready.json"
        ).is_file():
            row["status"] = "setup_failed"
        comparison.append(row)
    scored_rows = [row for row in comparison if row["status"] == "scored"]
    summary = dict(
        planned=len(TASKS),
        evaluated=len(scored_rows),
        passes=sum(row["award"] == 1 for row in scored_rows),
        official_passes_all=sum(b["passes"] for b in TASKS.values()),
        official_trials_all=sum(b["trials"] for b in TASKS.values()),
        official_pass_rate_on_evaluated_tasks=(
            round(
                sum(row["official_pass_rate"] for row in scored_rows)
                / len(scored_rows),
                4,
            )
            if scored_rows
            else None
        ),
        scores_source=REFERENCE["scores_source"],
        usage_source=REFERENCE["usage_source"],
        rows=comparison,
    )
    (study / "comparison.json").write_text(json.dumps(summary, indent=2) + "\n")
    fields = list(
        dict.fromkeys(
            k
            for row in comparison
            for k in row
            if k not in ("project_before", "project_after")
        )
    )
    with (study / "comparison.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(comparison)
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=2))
    print(study / "comparison.csv")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("preview", "check", "run", "report"))
    parser.add_argument("--study", default="tb41-pr54-observer15-01")
    parser.add_argument("--task", action="append", choices=TASKS)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch("[a-z0-9][a-z0-9-]*", args.study):
        parser.error("Invalid study name")
    selected = list(dict.fromkeys(args.task or TASKS))
    study = (v5.core.BASE / args.study).resolve()
    if args.action == "preview":
        for name in selected:
            row = TASKS[name]
            print(f"{name:32} Max {row['passes']}/{row['trials']}  cwd {row['cwd']}")
        print(f"{len(selected)} planned, one attempt each, serial")
        return
    study.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (study / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("This study is already running")
        if args.action == "report":
            return report(study)
        if args.action == "run" and not args.live:
            parser.error("run requires --live")
        expected = manifest()
        marker = study / "manifest.json"
        if marker.exists() and json.loads(marker.read_text()) != expected:
            parser.error("Study configuration changed. Use a new --study name")
        marker.write_text(json.dumps(expected, indent=2))
        pending = []
        for name in selected:
            ready = study / "checks" / name / "ready.json"
            checked = ready.is_file() and json.loads(ready.read_text()) == expected
            started = (study / "trials" / name).exists()
            if (
                args.action == "check"
                and not checked
                and not started
                or args.action == "run"
                and checked
                and not started
            ):
                pending.append(name)
        if not pending:
            return report(study)
        data = v5.core.prepare(tuple(pending))
        v5.cli406.prepare(v5.CLI)
        with tempfile.TemporaryDirectory(prefix=".mp54-", dir=study) as temp:
            folder = Path(temp)
            bundle = package(folder)
            auth = v5.codex_device_auth(folder) if args.action == "run" else None
            for name in pending:
                try:
                    if auth is None:
                        check = study / "checks" / name
                        check.mkdir(mode=0o700, parents=True, exist_ok=True)
                        jobs = Path(tempfile.mkdtemp(prefix="check-", dir=check))
                        _, result = launch(data, jobs, "infra", name, bundle)
                        metadata = (result.get("agent_result") or {}).get(
                            "metadata"
                        ) or {}
                        if (
                            result.get("exception_info")
                            or not metadata.get("ready")
                            or metadata.get("awo_commit") != PIN
                        ):
                            raise ValueError(
                                "Setup did not pass. See the Harbor result."
                            )
                        (check / "failure.txt").unlink(missing_ok=True)
                        (check / "ready.json").write_text(json.dumps(expected))
                    else:
                        trials = study / "trials"
                        trials.mkdir(mode=0o700, exist_ok=True)
                        launch(data, trials, name, name, bundle, auth)
                except (ValueError, OSError, subprocess.SubprocessError) as error:
                    print(f"{name}: {error}", flush=True)
                    if auth is None:
                        (check / "failure.txt").write_text(str(error))
                if auth:
                    report(study)
        report(study)


if __name__ == "__main__":
    main()
