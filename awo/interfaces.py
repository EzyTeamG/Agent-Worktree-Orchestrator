"""Operator-defined boundaries shared by workers and verified on the candidate."""

from graphlib import TopologicalSorter
from hashlib import sha256
import json

from . import studio_plan


def validate(plan, roster, name, check_commands):
    contracts = plan.get("interfaces", [])
    if not isinstance(contracts, list) or len(contracts) > 32:
        raise ValueError("interfaces must list up to 32 contracts.")
    workers = {t["id"] for t in plan["tasks"] if t["mode"] == "worktree" and not studio_plan.is_qa(t, roster)}
    seen = set()
    for contract in contracts:
        if not isinstance(contract, dict) or contract.keys() != {"id", "producer", "consumers", "inputs", "outputs", "checks"}:
            raise ValueError("Each interface requires id, producer, consumers, inputs, outputs and checks.")
        key = name(contract["id"])
        if key in seen:
            raise ValueError(f"Duplicate interface {key}.")
        seen.add(key)
        consumers = contract["consumers"]
        if not isinstance(consumers, list) or not consumers:
            raise ValueError(f"{key}: name at least one interface consumer.")
        participants = [contract["producer"], *consumers]
        if (any(not isinstance(t, str) or t not in workers for t in participants)
                or len(set(participants)) != len(participants)):
            raise ValueError(f"{key}: assign distinct implementation workers to this interface.")
        for field in ("inputs", "outputs"):
            text = contract[field]
            if not isinstance(text, str) or not text.strip() or len(text) > 1000 or "\0" in text:
                raise ValueError(f"{key}: describe {field} in 1 to 1000 characters.")
        check_commands(contract["checks"])
        if not contract["checks"]:
            raise ValueError(f"{key}: supply a candidate integration check.")
    if type(plan.get("adaptive_parallelism", False)) is not bool:
        raise ValueError("adaptive_parallelism must be a boolean.")
    return sorted(seen)


def digest(contract):
    return sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest()


def assigned(plan, task):
    return [{**{k: v for k, v in c.items() if k != "checks"}, "sha256": digest(c)}
            for c in plan.get("interfaces", []) if task == c["producer"] or task in c["consumers"]]


def wave_limit(plan):
    """Maximum independent worker set via chain cover, including staggered fan-outs."""
    tasks = {t["id"]: t for t in plan["tasks"]}
    deps = {key: [dep for dep in t["needs"] if t.get("dependency_gates", {}).get(dep) != "contract_verified"]
            for key, t in tasks.items()}
    workers = {k for k, t in tasks.items() if t["mode"] == "worktree" and t["writes"]}
    graph = TopologicalSorter(deps)
    # Keep planning bounded for very large plans. Runtime dependency and capacity gates still apply.
    if len(tasks) > 256:
        graph.prepare()
        width = 1
        while graph.is_active():
            wave = graph.get_ready()
            width = max(width, len(workers.intersection(wave)))
            graph.done(*wave)
        return width
    ancestors = {}
    for node in graph.static_order():
        ancestors[node] = set(deps[node]).union(*(ancestors[d] for d in deps[node]))
    matched = {}

    def augment(node, seen):
        for parent in ancestors[node] & workers:
            if parent in seen:
                continue
            seen.add(parent)
            if parent not in matched or augment(matched[parent], seen):
                matched[parent] = node
                return True
        return False

    for node in workers:
        augment(node, set())
    return max(1, len(workers) - len(matched))


def remember_failure(store, state, contract, key):
    """Keep only the failed boundary and candidate identity, never logs or commands."""
    for task_id in [contract["producer"], *contract["consumers"]]:
        task = state["tasks"][task_id]
        number = len(task["attempts"])
        folder = store.path / "memory" / task_id / str(number)
        store.memory.import_record(folder, "interface-" + contract["id"], {
            "run": state["run"], "task": task_id, "attempt": number, "interface": contract["id"],
            "contract_sha256": digest(contract), "candidate_sha": state["candidate_sha"],
            "stage": "interface_check", "check": key, "status": "failed",
        })
