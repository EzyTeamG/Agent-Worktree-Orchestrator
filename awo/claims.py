"""Evaluate claims against run records. Never treat prose as a receipt."""

import hashlib
import json

from .project_memory import ProjectMemory
from .store import RunStore, project_lock, timestamp


def verdict(status, basis):
    return {"status": status, "basis": basis}


def check(state, key, commands):
    record = state.get("checks", {}).get(key)
    if not record:
        return verdict("not_attempted", key)
    digest = hashlib.sha256(
        json.dumps(commands, ensure_ascii=False).encode()
    ).hexdigest()
    if (
        record.get("sha") != state["candidate_sha"]
        or record.get("commands_sha256") != digest
    ):
        return verdict("contradicted", "check_identity_mismatch")
    if record.get("status") == "failed":
        return verdict("contradicted", key)
    results = record.get("results", [])
    if (
        not commands
        or len(results) != len(commands)
        or record.get("status") != "passed"
    ):
        return verdict("unverified", key)
    for i, r in enumerate(results):
        proof = r.get("receipt") or {}
        if (
            r.get("index") != i
            or r.get("status") != "passed"
            or r.get("exit_code") != 0
            or proof.get("status") != "succeeded"
            or proof.get("exit_code") != 0
            or proof.get("completion_event") != "check.exit"
        ):
            return verdict(
                "contradicted"
                if proof.get("status") == "failed" or r.get("exit_code")
                else "unverified",
                key,
            )
    return verdict("verified", key)


def group(items, basis):
    if not items:
        return verdict("not_attempted", basis)
    for status in ("contradicted", "blocked", "unverified", "not_attempted"):
        for item in items:
            if item["status"] == status:
                return item
    return verdict("verified", basis)


def evidence(state):
    sha = state.get("candidate_sha")
    plan = state.get("plan", {})
    tasks = state.get("tasks", {})
    staff = state.get("staff_requests", [])
    actors = []
    workers = []
    qa = []
    checks = {}
    delegated = False
    permission = False
    for name, t in tasks.items():
        if t.get("qa"):
            status = (
                "verified"
                if t.get("status") == "verified" and t.get("verified_sha") == sha
                else (
                    "contradicted"
                    if t.get("status") in ("failed", "verified")
                    else "unverified"
                )
            )
            qa.append(verdict(status, name))
            continue
        if t.get("mode") != "worktree":
            continue
        attempts = t.get("attempts", [])
        item = verdict("not_attempted", name)
        for n, attempt in enumerate(attempts, 1):
            r = attempt.get("receipt") or {}
            delegated |= bool(r.get("status"))
            permission |= n == len(attempts) and r.get("failure_kind") == "permission"
            if r.get("failure_kind") == "permission":
                status = "blocked"
            elif r.get("status") in ("failed", "cancelled") or r.get(
                "exit_code"
            ) not in (None, 0):
                status = "contradicted"
            elif (
                n == len(attempts)
                and t.get("status") == "integrated"
                and t.get("integrated_sha")
                and r.get("status") == "succeeded"
                and not attempt.get("outcome_request")
                and (
                    not attempt.get("outcome_file")
                    or attempt.get("outcome_diagnostic") == "completed"
                )
            ):
                status = "verified"
            elif n == len(attempts) and t.get("status") == "failed":
                status = "contradicted"
            else:
                status = "unverified"
            item = verdict(status, name)
            actors.append(
                dict(
                    task=name,
                    attempt=n,
                    seat=t.get("seat"),
                    status=status,
                    candidate=t.get("integrated_sha") if n == len(attempts) else None,
                    receipt=r.get("status"),
                    outcome=attempt.get("outcome_diagnostic"),
                )
            )
        workers.append(item)
    final = f"final/{sha}"
    checks[final] = check(state, final, plan.get("final_checks", []))
    if plan.get("project_checks"):
        checks[f"qa/project/{sha}"] = check(
            state, f"qa/project/{sha}", plan["project_checks"]
        )
    for interface in plan.get("interfaces", []):
        if interface.get("checks"):
            key = f"qa/interface/{interface['id']}/{sha}"
            checks[key] = check(state, key, interface["checks"])
    for spec in plan.get("tasks", []):
        if spec["id"] not in tasks:
            workers.append(verdict("unverified", "missing_assignment"))
        if (
            tasks.get(spec["id"], {}).get("qa")
            and spec.get("checks")
            and spec["checks"] != plan.get("final_checks")
        ):
            key = f"qa/{spec['id']}/{sha}"
            checks[key] = check(state, key, spec["checks"])
    tests = group(list(checks.values()), "current_candidate_checks")
    gate = plan.get("quality_gate") or {}
    if "cto_recovery" in gate:
        cases = state.get("investigations") or [{}]
        case = cases[-1]
        confirmed = {
            r["role"]
            for r in state.get("consultations", [])
            if r.get("status") == "succeeded" and r.get("sha") == sha
        }
        ok = (
            case.get("sha") == sha
            and case.get("status") == "verified"
            and case.get("qa_review") == case.get("final_cto_review") == "approve"
            and {"reviewer", "final-cto"} <= confirmed
        )
        qa.append(verdict("verified" if ok else "unverified", "council"))
    elif gate.get("review_seconds"):
        review = state.get("independent_qa", {})
        ok = (
            review.get("sha") == sha
            and review.get("decision") == "approve"
            and review.get("status") == "succeeded"
        )
        qa.append(verdict("verified" if ok else "unverified", "independent_qa"))
    required = [tests, *qa, *workers]
    if not tasks or not sha:
        required.append(verdict("unverified", "missing_candidate_or_task"))
    for ticket in staff:
        if ticket.get("status") == "approved":
            roles = {
                r["role"]
                for r in state.get("consultations", [])
                if r.get("sha") == ticket.get("sha") and r.get("status") == "succeeded"
            }
            if not (
                ticket.get("profile_sha256")
                and ticket.get("seat")
                and {"EMP-051", "EMP-052", "EMP-053", "staff-qa", "staff-cto"} <= roles
            ):
                required.append(verdict("unverified", "staffing_receipts"))
    if state.get("pending_integration"):
        required.append(verdict("unverified", "pending_integration"))
    if state.get("status") != "accepted":
        required.append(
            verdict(
                "contradicted" if state.get("status") == "failed" else "unverified",
                "run_not_accepted",
            )
        )
    complete = group(required, "accepted_candidate")
    repaired = any(
        v.get("resolved_by") == sha
        and v.get("status") == "failed"
        and v.get("sha") != sha
        and k.rsplit("/", 1)[0] + "/" + str(sha) in checks
        and v.get("commands_sha256")
        == state["checks"]
        .get(k.rsplit("/", 1)[0] + "/" + str(sha), {})
        .get("commands_sha256")
        for k, v in state.get("checks", {}).items()
    )
    claims = dict(
        awo_used=verdict("verified", "run_record"),
        delegated=verdict(
            "verified" if delegated else "unverified" if actors else "not_attempted",
            "provider_receipt",
        ),
        worker_completed=group(workers, "integrated_assignments"),
        qa_passed=group([tests, *qa], "candidate_qa")
        if qa
        else verdict("not_attempted", "no_qa"),
        tests_passed=tests,
        completed=complete,
        fixed=complete if repaired else verdict("unverified", "no_matching_retest"),
        permission_blocked=verdict(
            "blocked" if permission else "unverified",
            "permission_receipt" if permission else "missing_permission_receipt",
        ),
        hr_approved=verdict(
            "verified"
            if any(t.get("status") == "approved" and t.get("seat") for t in staff)
            and not any(it["basis"] == "staffing_receipts" for it in required)
            else "contradicted"
            if staff and all(t.get("status") == "rejected" for t in staff)
            else "unverified"
            if staff
            else "not_attempted",
            "staffing_ticket",
        ),
    )
    return dict(
        run=state.get("run"),
        candidate=sha,
        claims=claims,
        workers=actors,
        checks=checks,
        remaining=[k for k, v in checks.items() if v["status"] != "verified"]
        + [r["basis"] for r in required[1:] if r["status"] != "verified"],
    )


def archive(db, report):
    db.execute(
        "CREATE TABLE IF NOT EXISTS claim_audits (run_id TEXT,candidate TEXT,recorded TEXT,body TEXT NOT NULL)"
    )
    db.execute(
        "INSERT INTO claim_audits VALUES (?,?,?,?)",
        (report["run"], report["candidate"], timestamp(), json.dumps(report)),
    )


def settle(store, state):
    if not state.get("claim_protocol") or not state.get("project_memory"):
        return
    report = evidence(state)
    if (
        state["status"] == "accepted"
        and report["claims"]["completed"]["status"] != "verified"
    ):
        state.update(
            status="blocked",
            reason="CTO must reconcile missing or conflicting evidence before acceptance.",
        )
    with store.memory.connect(write=True) as db:
        archive(db, report)


def load(common, run):
    from .engine import name

    state = RunStore(common, name(run)).load()
    if state["run"] != run or state["plan"]["run"] != run:
        raise ValueError("Run identity mismatch")
    return evidence(state)


def audit(repo, run, requested):
    memory = ProjectMemory(repo)
    memory.verify()
    with project_lock(memory.common, exclusive=True), memory.connect(write=True) as db:
        report = load(memory.common, run)
        if (
            not isinstance(requested, dict)
            or not requested
            or any(
                k not in report["claims"] or v is not True for k, v in requested.items()
            )
        ):
            raise ValueError(
                "Supply supported positive claims as a nonempty JSON object of true values"
            )
        report["requested"] = sorted(requested)
        report["needs_correction"] = [
            k
            for k in requested
            if report["claims"][k]["status"]
            != ("blocked" if k == "permission_blocked" else "verified")
        ]
        report["ok"] = not report["needs_correction"]
        archive(db, report)
        return report


def finish(common, data):
    if "run" not in data:
        return dict(source="lead_attestation", verification="unverified")
    report = load(common, data["run"])
    if (
        report["candidate"] != data["candidate"]
        or report["claims"]["completed"]["status"] != "verified"
        or any(
            report["checks"].get(row["check"], {}).get("status") != "verified"
            for row in data["evidence"].values()
        )
    ):
        raise ValueError(
            "CTO correction required: supply accepted candidate and passing check keys for this run"
        )
    return dict(
        source="run_receipts", verification="verified", scope="candidate_checks"
    )
