"""Select bounded project observations against a specific Git checkout."""

import json

from . import git, interfaces, studio_plan
from .store import RunStore


def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def file_pin(repo, sha, path):
    if (not isinstance(path, str) or not path.isprintable() or len(path) > 512
            or str(studio_plan.relative_path(path)) != path or path.split("/")[0] == ".awo"):
        raise ValueError("Expected a literal project file path.")
    entry = git.output(repo, "ls-tree", "-z", sha, "--", f":(literal){path}")
    if not entry.startswith(("100644 blob ", "100755 blob ")):
        return None
    mode, _, blob = entry.partition("\t")[0].split()
    return {"path": path, "mode": mode, "blob": blob}


def require_pin(repo, sha, path):
    pin = file_pin(repo, sha, path)
    if not pin:
        raise ValueError(f"Expected a tracked regular file at {sha}: {path}")
    return pin


def validate(repo, sha, spec):
    paths = spec.get("context_paths", [])
    if not isinstance(paths, list) or len(paths) > 12:
        raise ValueError("context_paths must list up to 12 tracked files.")
    for path in paths:
        require_pin(repo, sha, path)
    if len(set(paths)) != len(paths):
        raise ValueError("Duplicate context_paths.")
    if type(spec.get("memory_dependencies", False)) is not bool:
        raise ValueError("memory_dependencies must be a boolean.")
    limit = spec.get("context_budget_bytes", 8192)
    if type(limit) is not int or not 512 <= limit <= 16384:
        raise ValueError("context_budget_bytes must be an integer from 512 to 16384.")


def decision(db, row):
    item = dict(row)
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='decision_pins'").fetchone():
        pin = db.execute("SELECT body FROM decision_pins WHERE key=? AND revision=?",
                         (item["key"], item["revision"])).fetchone()
        if pin:
            item["pin"] = json.loads(pin[0])
    return item


def packet(memory, state, spec, evidence, sha):
    run, task = state["run"], spec["id"]
    limit = spec.get("context_budget_bytes", 8192)
    data = {}
    pins, skipped = [], []
    repo = memory.repo

    def add(group, label, item):
        if item in data.get(group, []):
            return
        candidate = {**data, group: [*data.get(group, []), item]}
        if len(encode(candidate).encode()) > limit:
            skipped.append([label, "budget"])
        else:
            data.update(candidate)

    def current(pin):
        return file_pin(repo, sha, pin["path"]) == pin

    previous = state["tasks"].get(task, {}).get("attempts", [])
    if previous and (failure := previous[-1].get("recovery")):
        add("prior_failures", task, {k: failure[k] for k in
            ("stage", "sha", "failure_kind", "fingerprint", "occurrences", "exit_code", "failed_test", "assertion", "owner", "diagnostic_available") if k in failure})

    if previous and previous[-1].get("retry_reason"):
        add("prior_failures", task, {"stage": "provider", "kind": previous[-1]["retry_reason"]})
    shared = state.get("plan", {}).get("quality_gate", {}).get("shared_paths", [])
    paths = list(dict.fromkeys([*spec.get("context_paths", []), *shared]))
    if state.get("plan", {}).get("quality_gate"):
        add("verification", task, {"risks": state["plan"]["quality_gate"]["risks"]})
    for path in paths:
        pin = file_pin(repo, sha, path)
        if pin:
            pins.append(pin)
            add("files", path, pin)
        else:
            skipped.append([path, "unavailable_at_dispatch"])

    with memory.connect() as db:
        for key in dict.fromkeys(spec.get("memory_keys", [])):
            row = db.execute("SELECT * FROM decisions WHERE key=? ORDER BY revision DESC LIMIT 1",
                             (key,)).fetchone() if db else None
            if not row:
                skipped.append([key, "missing_decision"])
                continue
            item = decision(db, row)
            if "pin" in item and not current(item["pin"]):
                skipped.append([key, "changed_source"])
                continue
            add("decisions", key, item)

        refs = [(run, task)] if previous else []
        if spec.get("memory_dependencies"):
            refs.extend((run, name) for name in spec["needs"])
        refs.extend((ref["run"], ref["task"]) for ref in spec.get("memory_from", []))
        for source, name in dict.fromkeys(refs):
            label = f"{source}/{name}"
            if source == run:
                origin = state
            else:
                store = RunStore(memory.common, source)
                origin = store.load() if store.state_file.is_file() else {"tasks": {}}
            producer = origin["tasks"].get(name, {})
            attempt = len(producer.get("attempts", []))
            own = (source, name) == (run, task)
            if source == run and not own:
                gate = evidence.get(name, {})
                if (gate.get("gate") not in ("integrated", "accepted")
                        or git.execute(repo, "merge-base", "--is-ancestor", gate["sha"], sha,
                                       check=False).returncode):
                    skipped.append([label, "pending_dependency"])
                    continue
            if not own and producer.get("status") not in ("integrated", "verified"):
                skipped.append([label, "unverified_task"])
                continue
            records = db.execute("SELECT kind, body FROM records WHERE run=? AND task=? AND attempt=?",
                                 (source, name, attempt)) if db else []
            pair = {row["kind"]: json.loads(row["body"]) for row in records}
            if source != run:
                review = pair.get("quality-failure")
                if review:
                    if sha in (review["candidate_sha"], origin.get("base_sha")):
                        add("prior_failures", label, review)
                    else:
                        skipped.append([label, "changed_failure_base"])
                failure = pair.get("project-failure")
                commands = state.get("plan", {}).get("project_checks")
                if (failure and commands and failure["commands_sha256"] == interfaces.digest(commands)
                        and sha in (failure["candidate_sha"], origin.get("base_sha"))):
                    add("prior_failures", label, failure)
                for contract in interfaces.assigned(state.get("plan", {}), task):
                    failure = pair.get("interface-" + contract["id"])
                    if failure and failure["contract_sha256"] == contract["sha256"]:
                        if sha in (failure["candidate_sha"], origin.get("base_sha")):
                            add("prior_failures", label, failure)
                        else:
                            skipped.append([label, "changed_failure_base"])
            if "update" not in pair or "task" not in pair:
                skipped.append([label, "missing_report"])
                continue
            assignment = pair["task"]
            audit = assignment.get("context_audit", {})
            inputs = audit.get("pins", [])
            if (audit.get("missing_inputs") or not all(map(current, inputs))
                    or (not inputs and (source != run or own) and assignment["base_sha"] != sha)):
                skipped.append([label, "changed_inputs"])
                continue
            add("worker_reports", label, pair["update"])

    return {"context": data, "context_audit": {
        "version": 2, "base_sha": sha, "budget_bytes": limit, "bytes": len(encode(data).encode()),
        "pins": pins, "missing_inputs": len(pins) != len(paths), "skipped": skipped,
    }}
