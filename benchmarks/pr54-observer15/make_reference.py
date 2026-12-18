"""Extract the pinned task baselines from the two public Harbor job pages."""

from collections import defaultdict
from datetime import datetime
import json
from pathlib import Path
import re
from statistics import mean
import sys

TASKS = {
    "layout-config-recreation2": "/app",
    "fin-saccr-rwa": "/app",
    "biped-contact-dynamics": "/app",
    "photonic-waveguide-routing": "/app",
    "sound-change-cascade": "/app",
    "freecad-spring-clip": "/app",
    "hof-topology-interpenetration": "/app",
    "legacy-utility-triage": "/workspace",
    "freight-dispatch-shift": "/workspace",
    "html-js-filter": "/app",
    "music-harmony": "/app",
    "ks-solver-cpp": "/app",
    "ontology-kg-querying": "/app",
    "cumulative-layout-shift": "/app",
    "embedding-drift-monitor": "/app",
}
REGRADES = "a95aea31-986c-53d7-8d2c-9abb3d6d688d"
ORIGINAL = "38bcca13-9ed9-5cf2-a864-d777ae4c76d1"


def parse(path, job):
    dec = json.JSONDecoder()
    html = Path(path).read_text()
    data = "".join(
        dec.raw_decode(html[m.end() :])[0][1]
        for m in re.finditer(r"self\.__next_f\.push\(", html)
        if html[m.end() : m.end() + 2] == "[1"
    )
    grouped = defaultdict(dict)
    for m in re.finditer(r'\{"id":"[^"]+","name":"[^"]+__[^"]+","task_name":', data):
        row, _ = dec.raw_decode(data[m.start() :])
        if row["job_id"] != job or row["model_name"] != "gpt-6-luna":
            continue
        grouped[row["task_name"].split("/")[-1]][row["id"]] = row
    return grouped


def timestamp(value):
    return datetime.fromisoformat(value.removeprefix("$D"))


if __name__ == "__main__":
    regrades, original = parse(sys.argv[1], REGRADES), parse(sys.argv[2], ORIGINAL)
    tasks = {}
    for task, cwd in TASKS.items():
        scores = list(regrades[task].values())
        usage = list(original[task].values())
        if (
            len(scores) != 5
            or len(usage) != 5
            or any(r["reward"] not in (0, 1) for r in scores)
        ):
            raise ValueError(task)
        tasks[task] = {
            "cwd": cwd,
            "passes": sum(r["reward"] for r in scores),
            "trials": len(scores),
            "mean_original_total_tokens": round(
                mean(r["input_tokens"] + r["output_tokens"] for r in usage), 3
            ),
            "mean_original_usd": round(mean(r["cost_usd"] for r in usage), 9),
            "mean_original_trial_elapsed_seconds": round(
                mean(
                    (
                        timestamp(r["finished_at"]) - timestamp(r["started_at"])
                    ).total_seconds()
                    for r in usage
                ),
                3,
            ),
            "regrade_trial_ids": sorted(regrades[task]),
            "original_trial_ids": sorted(original[task]),
        }
    print(
        json.dumps(
            {
                "reference": "GPT-6 Luna Max, Codex 0.159.0",
                "scores_source": f"https://hub.harborframework.com/orgs/terminal-bench-development/jobs/{REGRADES}/outcomes",
                "usage_source": f"https://hub.harborframework.com/orgs/harbor-hub-bot/jobs/{ORIGINAL}/outcomes",
                "tasks": tasks,
            },
            indent=2,
        )
    )
