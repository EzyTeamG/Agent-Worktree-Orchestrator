#!/usr/bin/env python3
"""Compare the current CTO prompt with two-stage planning on pinned Arabic cases."""

import argparse
import json
import math
from pathlib import Path
import statistics
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "examples/cto-eval/cases.json"
ARMS = ("current", "two-stage")
INTERPRET = """Stage 1: Do not write a plan yet. Extract the goal, all constraints,
and unresolved choices from the original request and prior context. Inspect the
repository to resolve what you can. Record concise observations with paths and
symbols or lines, and identify any material ambiguity still requiring the CEO."""
PLAN = """Stage 2: Use the original request, prior context, and Stage 1 findings.
Give a concrete decision and plan. Tie material technical decisions to repository
evidence or explicitly flag what still requires inspection. Use the available
tools to check uncertain findings. Ask a focused question if material ambiguity
remains. Preserve all constraints even when the answer is a question."""
FINAL_FORMAT = """Conclude with the answer you would give the CEO in Arabic.
Where relevant, give filenames, symbols, or line references for your claims."""
SCOPE = """This is a planning evaluation. Read the pinned checkout and give advice.
Do not write files, dispatch workers, start runs, or execute a proposed plan."""


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()


def cli(provider, model):
    if provider == "codex":
        return [
            "codex", "--ask-for-approval", "never", "exec", "--ephemeral",
            "--json", "--sandbox", "read-only", "--model", model, "-",
        ]
    return [
        "claude", "--print", "--model", model, "--output-format", "stream-json",
        "--verbose", "--permission-mode", "plan", "--tools", "Read,Grep,Glob",
        "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
        "--no-session-persistence",
    ]


def read_events(provider, stdout):
    response = None
    usage = None
    cost = None
    model = None
    failure = None
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if provider == "codex":
            kind = event.get("type")
            if kind == "thread.started":
                model = event.get("model")
            elif kind == "item.completed" and event["item"]["type"] == "agent_message":
                response = event["item"]["text"]
            elif kind == "turn.completed":
                usage = event.get("usage")
            elif kind == "turn.failed":
                failure = event.get("error", {}).get("message", kind)
        elif event.get("type") == "system" and event.get("subtype") == "init":
            model = event.get("model")
        elif event.get("type") == "result":
            if event.get("is_error") or event.get("subtype") != "success":
                failure = event.get("result") or event.get("subtype") or "Claude Code reported an error"
            else:
                response = event.get("result")
                usage = event.get("usage")
                amount = event.get("total_cost_usd")
                if type(amount) in (float, int) and math.isfinite(amount) and amount >= 0:
                    cost = amount
    return response, usage, cost, model, failure


def invoke(provider, model, repo, prompt, timeout):
    started = time.monotonic()
    try:
        command = cli(provider, model)
        result = subprocess.run(
            command, cwd=repo, input=prompt, capture_output=True, text=True,
            timeout=timeout, check=False,
        )
        response, usage, cost, reported_model, failure = read_events(provider, result.stdout)
        error = None
        if result.returncode or failure or not response:
            lines = result.stderr.strip().splitlines()
            error = failure or (lines[-1] if lines else "No final response")
    except (OSError, subprocess.TimeoutExpired) as exc:
        response = usage = cost = reported_model = None
        error = str(exc)
    return {
        "seconds": round(time.monotonic() - started, 3), "usage": usage,
        "reported_cost_usd": cost, "reported_model": reported_model,
        "response": response, "error": error,
    }


def run_case(args, repo, instructions, case, arm):
    common = (
        f"{SCOPE}\n\nPinned CTO instructions:\n{instructions}\n\n"
        f"CEO request:\n{case['request']}\n\nPrior conversation:\n{case['context']}"
    )
    if arm == "current":
        return [invoke(args.provider, args.model, repo, f"{common}\n\n{FINAL_FORMAT}", args.timeout)]
    first = invoke(args.provider, args.model, repo, f"{common}\n\n{INTERPRET}", args.timeout)
    if first["error"]:
        return [first]
    second = invoke(
        args.provider, args.model, repo,
        f"{common}\n\n{PLAN}\n\nStage 1 findings:\n{first['response']}\n\n{FINAL_FORMAT}",
        args.timeout,
    )
    return [first, second]


def run(args):
    commit = git("rev-parse", "--verify", f"{args.ref}^{{commit}}")
    instructions = "\n\n".join(
        git("show", f"{commit}:{path}")
        for path in ("references/studio-operations.md", "assets/team-skills/studio-cto-office.md")
    )
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    cases = [case for case in cases if not args.case or case["id"] in args.case]
    if not cases or args.repeat < 1 or args.timeout < 1:
        raise SystemExit("Select at least one case and use positive repeat and timeout values.")
    with args.output.open("x", encoding="utf-8") as output, tempfile.TemporaryDirectory() as scratch:
        repo = Path(scratch) / "repo"
        git("worktree", "add", "--detach", str(repo), commit)
        try:
            for repeat in range(args.repeat):
                for index, case in enumerate(cases):
                    arms = ARMS if (repeat + index) % 2 == 0 else ARMS[::-1]
                    for arm in arms:
                        stages = run_case(args, repo, instructions, case, arm)
                        row = {
                            "provider": args.provider, "model": args.model, "commit": commit,
                            "case": case["id"], "repeat": repeat + 1, "arm": arm, "stages": stages,
                        }
                        print(json.dumps(row, ensure_ascii=False), file=output, flush=True)
                        print(f"{case['id']} {repeat + 1} {arm}: "
                              f"{'failed' if stages[-1]['error'] else 'completed'}", flush=True)
                        if stages[-1]["error"] and not args.keep_going:
                            raise SystemExit("Provider call failed. See the output JSONL for diagnostics.")
        finally:
            git("worktree", "remove", str(repo))


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def summarize(args):
    rows = read_jsonl(args.runs)
    audit = {
        (row["case"], row["repeat"], row["arm"]): row for row in read_jsonl(args.audit)
    }
    case_constraints = {
        case["id"]: set(case["constraints"]) for case in json.loads(CASES.read_text(encoding="utf-8"))
    }
    if not rows or len({(row["provider"], row["model"], row["commit"]) for row in rows}) != 1:
        raise SystemExit("Summarize one provider, model and pinned commit at a time.")
    completed = {}
    for row in rows:
        key = (row["case"], row["repeat"], row["arm"])
        if any(stage["error"] for stage in row["stages"]):
            continue
        if key not in audit:
            raise SystemExit(f"Missing audit for {key}.")
        missed = audit[key]["missed_constraints"]
        if len(missed) != len(set(missed)) or set(missed) - case_constraints[row["case"]]:
            raise SystemExit(f"Invalid missed constraint IDs for {key}.")
        completed[key] = row
    pairs = {(case, repeat) for case, repeat, arm in completed
             if all((case, repeat, candidate) in completed for candidate in ARMS)}
    summary = {}
    for arm in ARMS:
        keys = [(case, repeat, arm) for case, repeat in sorted(pairs)]
        seconds = [sum(s["seconds"] for s in completed[key]["stages"]) for key in keys]
        costs = [s["reported_cost_usd"] for key in keys for s in completed[key]["stages"]]
        summary[arm] = {
            "attempts": sum(row["arm"] == arm for row in rows),
            "failed_attempts": sum(row["arm"] == arm and any(s["error"] for s in row["stages"])
                                   for row in rows),
            "missed_constraints": sum(len(audit[key]["missed_constraints"]) for key in keys) if keys else None,
            "unsupported_decisions": sum(len(audit[key]["unsupported_decisions"]) for key in keys) if keys else None,
            "total_seconds": round(sum(seconds), 3) if seconds else None,
            "median_seconds": round(statistics.median(seconds), 3) if seconds else None,
            "reported_cost_usd": round(sum(costs), 8) if costs and None not in costs else None,
        }
    delta = {}
    for metric in ("missed_constraints", "unsupported_decisions", "total_seconds",
                   "median_seconds", "reported_cost_usd"):
        current, candidate = (summary[arm][metric] for arm in ARMS)
        delta[metric] = round(candidate - current, 8) if None not in (current, candidate) else None
    print(json.dumps({
        "provider": rows[0]["provider"], "model": rows[0]["model"], "commit": rows[0]["commit"],
        "completed_pairs": len(pairs), **summary, "two_stage_minus_current": delta,
    }, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    runner = commands.add_parser("run")
    runner.add_argument("--provider", choices=["codex", "claude"], required=True)
    runner.add_argument("--model", required=True)
    runner.add_argument("--ref", required=True)
    runner.add_argument("--output", type=Path, required=True)
    runner.add_argument("--case", action="append")
    runner.add_argument("--repeat", type=int, default=1)
    runner.add_argument("--timeout", type=int, default=180)
    runner.add_argument("--keep-going", action="store_true")
    scorer = commands.add_parser("summarize")
    scorer.add_argument("--runs", type=Path, required=True)
    scorer.add_argument("--audit", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "run":
        run(args)
    else:
        summarize(args)


if __name__ == "__main__":
    main()
