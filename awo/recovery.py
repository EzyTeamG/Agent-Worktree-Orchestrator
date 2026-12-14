"""Bounded repair decisions derived from recorded verification receipts."""

from hashlib import sha256
import json


def checkpoint(task):
    return next((attempt["repair_from"] for attempt in reversed(task["attempts"]) if "repair_from" in attempt), None)


def task_failure(state, task, spec, key, *, clean):
    record = state["checks"][key]
    result = next((item for item in record["results"] if item["status"] != "passed"), {})
    receipt = result.get("receipt", {})
    kind = receipt.get("failure_kind")
    code = receipt.get("exit_code")
    fingerprint = sha256(json.dumps([
        record["commands_sha256"], result.get("index"), kind, code, receipt.get("diagnostic_sha256"),
    ]).encode()).hexdigest()
    occurrences = 1 + sum(
        attempt.get("recovery", {}).get("fingerprint") == fingerprint for attempt in task["attempts"][:-1]
    )
    used = sum("repair_from" in attempt for attempt in task["attempts"])
    budget = spec.get("repair_attempts", 0)
    observed_check_failure = kind == "check_failed" and code == 1
    if not clean:
        reason = "checkout_changed"
    elif not observed_check_failure:
        reason = "unverified_check_failure"
    elif occurrences >= 2:
        reason = "repeated_failure"
    elif not budget:
        reason = "repair_disabled"
    elif state["backend"] != "native" or state.get("worker_access") == "full":
        reason = "manual_execution_required"
    elif used >= budget:
        reason = "repair_budget_exhausted"
    else:
        reason = "new_check_failure"
    return {
        "decision": "repair" if reason == "new_check_failure" else "escalate",
        "reason": reason,
        "stage": "task_check",
        "sha": record["sha"],
        "check": key,
        "command_index": result.get("index"),
        "exit_code": code,
        "failure_kind": kind,
        "fingerprint": fingerprint,
        "occurrences": occurrences,
        "attempts_used": used,
        "attempt_limit": budget,
    }


def repair_context(failure, checks):
    command = checks[failure["command_index"]]
    return (
        "\n\nGuided repair. The runner observed a failing focused check on "
        f"checkpoint {failure['sha']}. Start from that checkpoint and keep it in history.\n"
        f"Observed command: {json.dumps(command)}; exit code: {failure['exit_code']}.\n"
        "First state a plausible cause, a competing cause, and the observation that distinguishes them. "
        "Inspect the existing check and relevant code before editing. Use a scoped diagnostic action "
        "that can disprove the first explanation. Change only the assigned paths based on that evidence. "
        "Keep the check and acceptance criteria intact. Explain which approach was rejected and why. "
        "If evidence is insufficient or permissions are needed, record a structured request with the "
        "observed symptom and the decision needed. Do not repeat a check without changed inputs or a "
        "specific diagnostic purpose. Report observations and outcomes only.\n"
    )


def candidate_commands(plan, key):
    if key.startswith("qa/project/"):
        return plan["project_checks"]
    return next(c["checks"] for c in plan["interfaces"] if c["id"] == key.split("/")[2])


def review_packet(state, owner, decision):
    """Route evidence to the lead without granting any worker new paths or permissions."""
    spec = next(t for t in state["plan"]["tasks"] if t["id"] == owner)
    return dict(owner=owner, upstream=spec["needs"], writes=spec["writes"],
                check=decision["check"], sha=decision["sha"], assertion=decision.get("assertion"), failed_test=decision.get("failed_test"),
                action="review_scope" if decision.get("failed_test") else "collect_diagnostic")


def candidate_failure(store, state, key, clean, *, inspect_failure=None):
    """One opt-in retry on the actual merged SHA. Never rebase a worker or expand ownership."""
    plan = state["plan"]
    owner = plan.get("candidate_repair_owner")
    record = state["checks"][key]
    result = next((r for r in record["results"] if r["status"] != "passed"), {})
    receipt = result.get("receipt", {})
    code = receipt.get("exit_code")
    kind = receipt.get("failure_kind")
    category = ("checkout_changed" if not clean else
                "assertion" if code == 1 and kind == "check_failed" else
                "timeout" if code == 124 or kind == "timeout" else
                "environment" if code in (125, 126, 127) or kind == "check_environment_error" else "unknown")
    record["category"] = category
    if not owner or category != "assertion" or state.get("worker_access") != "scoped":
        return False
    task = state["tasks"][owner]
    if task.get("result_sha") != state["candidate_sha"] or task.get("status") != "integrated":
        record["repair_skipped"] = "owner_not_at_candidate"
        return False
    if key.startswith("qa/interface/"):
        contract = next(c for c in plan["interfaces"] if c["id"] == key.split("/")[2])
        if owner not in [contract["producer"], *contract["consumers"]]:
            return False
    decision = task_failure(state, task, {"repair_attempts": 1}, key, clean=clean)
    if decision["decision"] != "repair":
        record["repair_skipped"] = decision["reason"]
        return False
    decision["stage"] = "candidate_check"
    decision["owner"] = owner
    decision["diagnostic_available"] = bool(receipt.get("failed_test"))
    if receipt.get("failed_test"):
        decision["failed_test"] = receipt["failed_test"]
        if receipt.get("assertion"):
            decision["assertion"] = receipt["assertion"]
    elif plan.get("require_repair_hint"):
        record["repair_skipped"] = "missing_test_identifier"
        record["cto_review"] = review_packet(state, owner, decision)
        return False
    if inspect_failure and not inspect_failure(task, decision):
        record["cto_review"] = review_packet(state, owner, decision)
        return False
    task["attempts"][-1]["recovery"] = decision
    store.write_progress(state, task, "repair_pending", recovery=decision, reason="candidate_check_failed")
    return True
