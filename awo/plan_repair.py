"""Revise the goal and unstarted work while preserving a run's evidence and authority."""

from copy import deepcopy
from pathlib import Path

from . import studio_plan, worktree_slots

from . import commit_policy, engine, git, staffing
from .store import RunStore


EDITABLE_PLAN_FIELDS = {"goal", "tasks", "parallel_implementation", "final_checks", "worker_limit", "worktree_limit"}
FINISHING_STATES = {"accepted", "failed"}


def _saved_plan(state):
    return {**state["plan"], "base_sha": state["base_sha"]}


def export_plan(repo, run_id):
    _, common = git.layout(repo)
    state = RunStore(common, engine.name(run_id)).load()
    return {"run": state["run"], "revision": state.get("plan_revision", 1), "plan": _saved_plan(state)}


def _check_gate_changes(state, revised, old_specs, new_specs):
    old = engine._gate_requirements(state["plan"])
    new = engine._gate_requirements(revised)
    for task_id, task in state["tasks"].items():
        required = new.get(task_id, set())
        receipts = task.get("gates", {})
        if "handoff_verified" in required and task["status"] == "integrated" and "handoff_verified" not in receipts:
            raise ValueError(f"{task_id}: the handoff check was not recorded before integration. Use integrated evidence.")
        for gate in old.get(task_id, set()) - required:
            prefix = f"{gate}/{task_id}/"
            if any(key.startswith(prefix) and item["status"] == "running" for key, item in state["checks"].items()):
                raise ValueError(f"{task_id}: keep the {gate} check while it is in progress.")
    if state.get("baseline_complete"):
        for task_id, required in new.items():
            if "contract_verified" not in required:
                continue
            state_task = state["tasks"].get(task_id, {})
            receipt = state_task.get("gates", {}).get("contract_verified", {})
            before = old_specs.get(task_id, {})
            after = new_specs[task_id]
            if (any(before.get(field) != after.get(field) for field in ("contract_paths", "contract_checks"))
                    or ("contract_verified" not in old.get(task_id, ())
                        and (receipt.get("status") != "passed" or receipt.get("sha") != state["base_sha"]))):
                raise ValueError(f"{task_id}: the finalized baseline has no matching contract check. Start a follow-up run.")


def _specs(plan):
    return {item["id"]: item for item in plan["tasks"]}


def _check_changes(root, common, state, current, revised, planned):
    old, new = _specs(current), _specs(revised)
    fields = {key for key in current.keys() | revised.keys() if current.get(key) != revised.get(key)}
    if invalid := fields - EDITABLE_PLAN_FIELDS:
        raise ValueError(f"Keep these run fields fixed: {', '.join(sorted(invalid))}.")
    if "worktree_limit" in fields:
        if revised["worktree_limit"] < current["worktree_limit"]:
            raise ValueError("Keep the existing worktree limit or raise it. Use a follow-up run to lower its budget.")
        cap = state["config"]["capacity"]["max_worktrees"]
        if revised["worktree_limit"] > cap:
            raise ValueError(f"The revised worktree_limit exceeds the run's configured maximum of {cap}.")
    current_final = current["final_checks"]
    if revised["final_checks"][:len(current_final)] != current_final:
        raise ValueError("Keep the existing final checks in their original order.")
    final_started = any(key.startswith(("qa/", "final/")) for key in state["checks"])
    if final_started and fields - {"goal"}:
        raise ValueError("Final QA has started. Use a follow-up run to change its scope.")

    changed = sorted(task_id for task_id in old.keys() & new.keys() if old[task_id] != new[task_id])
    removed, added = sorted(old.keys() - new.keys()), sorted(new.keys() - old.keys())
    reservations = worktree_slots.read_slots(common) if changed or removed or added else []
    reserved_ids = {slot["task"] for slot in reservations}
    reserved_paths = {slot["path"] for slot in reservations}
    checked_contracts = {key.split("/", 2)[1] for key in state["checks"] if key.startswith("contract_verified/")}
    for task_id in changed + removed + added:
        task = state["tasks"].get(task_id)
        if task and (task["status"] not in {"queued", "blocked"} or task["attempts"] or task.get("worktree")
                     or task.get("gates") or task_id in checked_contracts):
            raise ValueError(f"{task_id}: preserve the specification for work that has already started.")
        if task and task["qa"]:
            previous_checks = old[task_id].get("checks", [])
            next_qa = planned.get(task_id, {})
            if not next_qa.get("qa") or new[task_id].get("checks", [])[:len(previous_checks)] != previous_checks:
                raise ValueError(f"{task_id}: preserve the independent QA assignment and its checks.")
        path = Path(state["checkouts"]) / task_id
        if f"{state['run']}/{task_id}" in reserved_ids or str(path.resolve()) in reserved_paths:
            raise ValueError(f"{task_id}: reconcile the existing worktree reservation before revising this assignment.")
        branch = commit_policy.worker_branch(state["config"], state["run"], task_id)
        if path.exists() or path.is_symlink() or git.ref_value(root, branch):
            raise ValueError(f"{task_id}: reconcile the existing checkout or branch before revising this assignment.")
    _check_gate_changes(state, revised, old, new)
    return {"added": added, "changed": changed, "removed": removed, "fields": sorted(fields)}


def _prepared_revision(root, common, state, plan, expected_revision):
    if state.get("investigations"):
        raise ValueError("Keep the investigated plan pinned. Use a follow-up run for new scope.")
    revision = state.get("plan_revision", 1)
    if expected_revision != revision:
        raise ValueError(f"Expected revision {expected_revision}, but the current revision is {revision}. Export it again.")
    if state["status"] in FINISHING_STATES:
        raise ValueError("This run is already closed. Export its plan to prepare a follow-up run.")
    current = _saved_plan(state)
    config = deepcopy(state["config"])
    for provider, binary in state["executables"].items():
        config["agents"][f"{provider}_bin"] = binary
    preview = engine.validate_plan(root, plan, config, runnable=True, lead_provider=state.get("lead_provider"),
                                   allow_mixed_providers=state.get("allow_mixed_providers", False),
                                   inherit_full_access=state.get("worker_access") == "full",
                                   existing_run=state,
                                   pinned_fallbacks=state.get("provider_fallbacks", {}))
    roster = staffing.plan_roster(root, state["base_sha"], plan["tasks"])
    planned = engine._planned_tasks(plan, preview["providers"], {}, roster)
    providers = {task["provider"] for task in state["tasks"].values() if task["mode"] == "worktree" and not task["qa"]}
    revised_providers = {task["provider"] for task in planned.values() if task["mode"] == "worktree" and not task["qa"]}
    if revised_providers - providers or any(state["executables"].get(key) != value for key, value in preview["executables"].items()):
        raise ValueError("Keep the run's existing worker providers and executables. Authorize a new run to change them.")
    changes = _check_changes(root, common, state, current, plan, planned)
    return revision, changes, planned, preview


def _updated_tasks(root, state, planned, preview, changes):
    edited = set(changes["added"] + changes["changed"])
    pinned = {task["provider"]: task["model"] for task in state["tasks"].values() if task.get("model")}
    models = {task_id: model for task_id, model in preview["engineering_models"].items() if task_id in edited}
    for task_id, model in models.items():
        if model == "latest-luna":
            models[task_id] = pinned.get(planned[task_id]["provider"], model)
    resolved = engine._pin_models(root, {**preview, "engineering_models": models})
    for task_id, model in resolved.items():
        planned[task_id]["model"] = model
    return {task_id: task if task_id in edited else state["tasks"][task_id] for task_id, task in planned.items()}


def repair(repo, run_id, plan, expected_revision, *, apply=False):
    root, common = git.layout(repo)
    store = RunStore(common, engine.name(run_id))
    if not apply:
        state = store.load()
        revision, changes, _, preview = _prepared_revision(root, common, state, plan, expected_revision)
        return {"run": run_id, "revision": revision, "applied": False, "changes": changes, "goal": plan.get("goal"),
                **engine._capacity_limits(plan, state["config"], preview["worktree_limit"])}

    with store.supervisor():
        state = store.load()
        revision, changes, planned, preview = _prepared_revision(root, common, state, plan, expected_revision)
        limits = engine._capacity_limits(plan, state["config"], preview["worktree_limit"])
        if changes["fields"]:
            state["tasks"] = _updated_tasks(root, state, planned, preview, changes)
            state["plan"] = plan
            state.update(limits)
            state["plan_revision"] = revision + 1
            if set(changes["fields"]) - {"goal"}:
                state.pop("dispatch_waits", None)
            state.setdefault("scheduler", {})["critical_path_minutes"] = studio_plan.critical_path_minutes(_specs(plan))
            store.record(state, "plan-revised", revision=revision + 1, changes=changes)
        return {"run": run_id, "revision": state.get("plan_revision", 1),
                "applied": bool(changes["fields"]), "changes": changes, "goal": plan.get("goal"), **limits}
