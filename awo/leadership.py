"""Provider-neutral CTO checkpoints, including work that never starts a worker."""

import json
import re

from . import decisions, delivery, git, staffing
from .project_memory import ProjectMemory
from .recovery_scope import fingerprint
from .store import project_lock, timestamp


ROUTES = ("solo", "solo_review", "research", "parallel", "specialist")
STOPS = ("unsafe", "needs_input", "external_blocker", "no_safe_progress")


def _text(value, key):
    if not isinstance(value, str) or not value.strip() or not value.isprintable() or len(value) > 1000:
        raise ValueError(f"{key} needs a nonempty single line up to 1000 characters")


ASSESSMENT = {
    "complexity": ("low", "medium", "high"),
    "precision": ("ordinary", "strict"),
    "split": ("coupled", "independent"),
    "verification": ("direct", "independent", "unavailable"),
}

DIAGNOSIS = ("independent_check", "reviewer", "specialist", "unavailable")
ENVIRONMENTS = ("checkout", "runtime", "external")
STAFFING_DECISIONS = ("verify", "consult_existing", "request_hr", "defer")
VERIFICATION_STATES = ("available", "unavailable", "unknown")
# Catch explicit first-person promises in closing facts. This is a narrow
# wording check, separate from receipt-backed verification in claims.finish.
CONTINUATION = re.compile(
    r"(?:^|[.!?؟،,]\s+)(?:(?:i|we)(?:['’]ll| will)\s+"
    r"(?:continue|resume|keep working|keep trying|try again|finish(?: this| it)? later|follow up)\b"
    r"|(?:سوف\s+|س)(?:أواصل|نواصل|أتابع|نتابع|أستأنف|نستأنف|أكمل|نكمل)\b)",
    re.IGNORECASE,
)


def _observation(value, label, field, choices, details):
    if (not isinstance(value, dict) or set(value) != {field, *details}
            or value[field] not in choices):
        raise ValueError(f"Supply {label} with {field} ({', '.join(choices)}) and {', '.join(details)}")
    for key in details:
        _text(value[key], f"{label}.{key}")


def _closing_facts(*facts):
    if any(CONTINUATION.search(fact.strip()) for fact in facts):
        raise ValueError("Record current observations and unblock conditions without promising later work")


def _previous_route(history):
    return next((r["route"] for r in reversed(history) if "route" in r), None)


def _failure(data):
    value = data["failure"]
    if (not isinstance(value, dict) or not {"hypothesis", "check"} <= value.keys()
            or value.keys() - {"hypothesis", "check", "artifact_sha256", "expertise"}):
        raise ValueError("Supply a failed hypothesis and check, optionally artifact_sha256 and expertise")
    for key in value:
        _text(value[key], key)
    if "artifact_sha256" in value and not re.fullmatch("[0-9a-f]{64}", value["artifact_sha256"]):
        raise ValueError("Expected a lowercase artifact SHA-256")
    return fingerprint(value["hypothesis"]), fingerprint(value["check"]), value.get("artifact_sha256")


def _scope(first):
    if "memory_scope" in first:
        return first["memory_scope"]
    return first["goal"], sorted(first["requirements"])


def _related_failures(db, case, first, entry):
    """Read RC15 and newer records in place. Never copy other cases' facts into the response."""
    scope = _scope(first)
    current_hypothesis, current_check, current_artifact = (
        _failure(entry) if "failure" in entry else (None, None, None)
    )
    stats = dict(cases=0, attempts=0, same_hypothesis=False, same_check=False, same_artifact=False)
    starts = db.execute("SELECT case_id, body FROM cto_cases WHERE revision=1 AND case_id<>?", (case,))
    for other, start in starts:
        if _scope(json.loads(start)) != scope:
            continue
        rows = db.execute("SELECT body FROM cto_cases WHERE case_id=? AND revision>1", (other,))
        seen = False
        for row in rows:
            record = json.loads(row[0])
            if "failure" not in record:
                continue
            hypothesis, check, artifact = _failure(record)
            stats["attempts"] += 1
            stats["same_hypothesis"] |= current_hypothesis == hypothesis
            stats["same_check"] |= current_check == check
            stats["same_artifact"] |= bool(artifact and current_artifact == artifact)
            seen = True
        if seen:
            stats["cases"] += 1
    return stats


def _advice(entry, history, matches, gaps, related):
    """Return decision support. No route change, permission grant or provider call."""
    first = history[0] if history else entry
    assessment = first.get("assessment", {})
    risk = (first["risks"] or assessment.get("complexity") == "high"
            or assessment.get("precision") == "strict"
            or assessment.get("verification") in ("independent", "unavailable"))
    previous = _previous_route(history)
    review = bool(entry["route"] == "solo" and (risk or history))
    advice = dict(consider_review=review, consider_hr=bool(gaps), prior_route=previous,
                  related_failures=related, unmatched_expertise=gaps,
                  repeated_artifact=False, repeated_hypothesis=False)
    if "failure" in entry:
        hypothesis, check, artifact = _failure(entry)
        prior = [_failure(r) for r in history if "failure" in r]
        advice.update(hypothesis_sha256=hypothesis, check_sha256=check,
                      repeated_artifact=bool(artifact and any(a == artifact for _, _, a in prior)),
                      repeated_hypothesis=any(h == hypothesis for h, _, _ in prior),
                      consider_review=bool(previous == "solo" or review or assessment.get("precision") == "strict"))
    steps = []
    if related["attempts"]:
        steps.append("compare_prior_failures")
    if (advice["repeated_artifact"] or advice["repeated_hypothesis"]
            or related["same_hypothesis"] or related["same_artifact"]):
        steps.append("change_hypothesis_or_owner")
    if assessment.get("precision") == "strict":
        steps.append("cross_check_against_independent_reference")
        steps.append("record_contested_decisions")
    if advice["consider_review"]:
        steps.append("independent_check")
    if matches:
        steps.append("assess_existing_seats")
    if gaps:
        steps.append("brief_hr_on_skill_gap")
    elif matches and "failure" in entry:
        steps.append("consult_qualified_specialist")
    if first.get("delivery") == "workers":
        steps.append("assign_small_goal_tasks")
    elif not history and entry["route"] in ("solo", "solo_review") and assessment.get("split") == "independent":
        steps.append("reconsider_delivery_by_workers")
    if assessment.get("split") == "independent":
        steps.append("evaluate_parallel_scopes")
    if (assessment.get("verification") == "unavailable"
            or entry.get("diagnosis", {}).get("method") == "unavailable"):
        steps.append("identify_validation_blocker")
    if gap := entry.get("skill_gap"):
        recommendation = "assess_verification"
        if gap["verification"] == "available":
            recommendation = "verify_requirement"
        elif gap["verification"] == "unavailable":
            recommendation = "brief_hr_on_skill_gap" if gaps else "verify_specialist_availability"
        advice["staffing_assessment"] = {
            **gap, "recommendation": recommendation, "decision_owner": "cto",
        }
        steps = [step for step in steps if step != "brief_hr_on_skill_gap"]
        if recommendation not in steps:
            steps.append(recommendation)
    advice["options"] = steps
    return advice


def _check(event, data, history):
    current = bool(history and history[0].get("checkpoint_version") == 16)
    if event == "start":
        text = {"goal", "route", "reason"}
        lists = {"requirements", "risks", "expertise"}
    elif event == "reassess":
        text = {"observation", "strategy", "route", "reason", "next_check"}
        lists = set()
    elif event == "stop":
        text = {"reason", "observation", "alternatives", "unblock"}
        lists = set()
    else:
        text = {"candidate"}
        lists = set()
    required = text | lists
    if not isinstance(data, dict):
        raise ValueError("Supply a CTO checkpoint object")
    if event == "finish":
        required.add("evidence")
        if "run" in data:
            _text(data["run"], "run")
            required.add("run")
    if event == "start" and "assessment" in data:
        factors = data["assessment"]
        if (not isinstance(factors, dict) or factors.keys() != ASSESSMENT.keys()
                or any(factors[key] not in choices for key, choices in ASSESSMENT.items())):
            raise ValueError("Invalid assessment of complexity, precision, split or verification")
        required.add("assessment")
    if event == "start" and "delivery" in data:
        if data["delivery"] not in ("workers", "lead"):
            raise ValueError('Use delivery "workers" or "lead"')
        required.add("delivery")
        if data["delivery"] == "workers":
            if data.get("route") in ("solo", "solo_review"):
                raise ValueError("Delivery by workers needs a route other than solo")
            delivery.validate_reviews(data.get("reviews"))
            required.add("reviews")
    if event == "start" and "memory_scope" in data:
        _text(data["memory_scope"], "memory_scope")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}", data["memory_scope"]):
            raise ValueError("Invalid project memory_scope")
        required.add("memory_scope")
    if event == "reassess" and "failure" in data:
        _failure(data)
        required.add("failure")
        assessment = history[0].get("assessment")
        needs_diagnosis = assessment and (
            assessment["precision"] == "strict" or _previous_route(history) == "solo"
        )
        if current and ("diagnosis" in data or needs_diagnosis):
            _observation(data.get("diagnosis"), "diagnosis", "method", DIAGNOSIS, ("evidence",))
            required.add("diagnosis")
    if event == "reassess" and "skill_gap" in data:
        gap = data["skill_gap"]
        _observation(gap, "skill_gap", "verification", VERIFICATION_STATES,
                     ("requirement", "evidence", "next_check"))
        if gap["requirement"] not in history[0]["requirements"]:
            raise ValueError("Link the skill gap to an original requirement")
        required.add("skill_gap")
    if event == "reassess" and "staffing_decision" in data:
        _observation(data["staffing_decision"], "staffing_decision", "action",
                     STAFFING_DECISIONS, ("reason", "next_check"))
        required.add("staffing_decision")
    if current and event == "stop" and "review" in data:
        _observation(data["review"], "review", "environment", ENVIRONMENTS, ("check", "result"))
        required.add("review")
    if set(data) != required:
        raise ValueError("Expected fields: " + ", ".join(sorted(required)))
    for key in text:
        _text(data[key], key)
    for key in lists:
        items = data[key]
        if not isinstance(items, list) or (key == "requirements" and not items):
            raise ValueError(f"Supply {key} as a list. At least one requirement is needed.")
        for item in items:
            _text(item, key)
        if len(items) != len(set(items)):
            raise ValueError(f"Duplicate {key}")
    if "route" in data and data["route"] not in ROUTES:
        raise ValueError("Choose a route: " + ", ".join(ROUTES))
    if event == "reassess":
        def signature(row):
            evidence = _failure(row) if "failure" in row else fingerprint(row["observation"])
            return (evidence, fingerprint(row["strategy"]), fingerprint(row["next_check"]),
                    row["route"], row.get("skill_gap"), row.get("staffing_decision"))
        if any(signature(data) == signature(r) for r in history if r["event"] == "reassess"):
            raise ValueError("Repeated attempt without a changed observation, strategy, route or check")
    if event == "stop":
        if data["reason"] not in STOPS:
            raise ValueError("Choose a stop reason: " + ", ".join(STOPS))
        if data["reason"] == "no_safe_progress" and not any(r["event"] == "reassess" for r in history):
            raise ValueError("Reassess routing and alternatives before declaring no safe progress")
        if current:
            if data["reason"] in ("external_blocker", "no_safe_progress"):
                if "review" not in data:
                    raise ValueError("Supply a blocker review with environment, check and result")
                if data["observation"].strip().casefold() == data["alternatives"].strip().casefold():
                    raise ValueError("Explain what alternatives were assessed separately from the observation")
            _closing_facts(data["observation"], data["alternatives"], data["unblock"],
                           data.get("review", {}).get("result", ""))
    if event == "finish":
        evidence = data["evidence"]
        if not isinstance(evidence, dict) or set(evidence) != set(history[0]["requirements"]):
            raise ValueError("Map every original requirement to current evidence")
        for key, row in evidence.items():
            if not isinstance(row, dict) or set(row) != {"check", "result", "passed"} or row["passed"] is not True:
                raise ValueError(f"Missing passing evidence for {key}")
            _text(row["check"], "check")
            _text(row["result"], "result")
            if current:
                _closing_facts(row["result"])


def _candidates(db, roster, expertise):
    """Show lexical matches and project experience separately. Neither implies qualification."""
    requested = {item: set(re.findall(r"\w+", item.casefold())) for item in expertise}
    terms = set().union(*requested.values())
    counts = {}
    for row in db.execute("SELECT body FROM records WHERE kind='cto-verified'"):
        seat = json.loads(row[0])["seat"]
        counts[seat] = counts.get(seat, 0) + 1
    ranked = []
    for seat, entry in roster.items():
        if seat in {"EMP-001", "EMP-002", "EMP-051", "EMP-052", "EMP-053"}:
            continue
        names = [entry["title"], entry["department"], entry.get("skill") or "", *entry.get("skills", {})]
        matches = sorted(terms.intersection(re.findall(r"\w+", " ".join(names).casefold())))
        if matches:
            ranked.append(dict(seat=seat, title=entry["title"], terms=matches,
                               expertise=[label for label, words in requested.items() if words and words.issubset(matches)],
                               verified_repairs=counts.get(seat, 0)))
    ranked.sort(key=lambda r: (-len(r["expertise"]), -len(r["terms"]), -r["verified_repairs"], r["seat"]))
    return ranked, [item for item in expertise if not any(item in seat["expertise"] for seat in ranked)]


def _next_actions(entry):
    if entry["event"] == "finish":
        return []
    if entry["event"] == "stop":
        return ["reassess_after_unblock"]
    return entry.get("advice", {}).get("options", [])


def checkpoint(repo, case, event, revision=None, data=None):
    if event not in ("start", "show", "reassess", "stop", "finish"):
        raise ValueError("Unknown CTO checkpoint")
    if event == "start":
        data = delivery.with_defaults(data)
    memory = ProjectMemory(repo)
    memory.verify()
    writing = event != "show"
    with project_lock(memory.common, exclusive=writing), memory.connect(write=writing) as db:
        if writing:
            db.execute("CREATE TABLE IF NOT EXISTS cto_cases (case_id TEXT, revision INTEGER, "
                       "body TEXT NOT NULL, PRIMARY KEY(case_id, revision))")
        if db is None or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cto_cases'").fetchone():
            raise ValueError("Unknown CTO case")
        rows = db.execute("SELECT body FROM cto_cases WHERE case_id=? ORDER BY revision", (case,))
        history = [json.loads(row[0]) for row in rows]
        if not history and event != "start":
            raise ValueError("Unknown CTO case")
        result = dict(case=case, revision=len(history), history=history)
        if not writing:
            result["next_actions"] = _next_actions(history[-1])
            result.update(decisions.summary(db, case, history[0]))
            if history[0].get("delivery") == "workers":
                result.update(delivery.summary(db, memory.common, case, history[0]))
                result["ready_to_finish"] = result["ready_to_finish"] and result["delivery_ready"]
            return result
        if (event == "start" and history) or (event != "start" and revision != len(history)):
            raise ValueError("Read the current CTO case before revising it")
        if history and history[-1]["event"] == "finish":
            raise ValueError("Closed CTO case. Start a follow-up case.")
        if history and history[-1]["event"] == "stop" and event != "reassess":
            raise ValueError("Reassess the blocker before resuming")
        _check(event, data, history)
        head = git.head(repo)
        entry = dict(data, event=event, head=head, time=timestamp())
        if event == "start":
            entry["checkpoint_version"] = 16
            entry["doubts_after"] = decisions.watermark(db)
        if event in ("start", "reassess"):
            first = history[0] if history else entry
            specialty = entry.get("failure", {}).get("expertise")
            expertise = [specialty] if specialty else first["expertise"]
            matches, gaps = _candidates(db, staffing.roster(repo, head), expertise)
            result["seat_matches"] = matches
            related = _related_failures(db, case, first, entry)
            entry["advice"] = _advice(entry, history, matches, gaps, related)
            result.update(entry["advice"])
        if event == "finish":
            from .claims import finish
            if history[0].get("delivery") == "workers":
                entry["delivered_by"] = delivery.close(db, memory.common, case, history[0])
            entry["decisions"] = decisions.close(db, case, history[0])
            entry.update(finish(memory.common, data))
        result["revision"] += 1
        db.execute("INSERT INTO cto_cases VALUES (?,?,?)", (case, result["revision"], json.dumps(entry)))
        history.append(entry)
        result["next_actions"] = _next_actions(entry)
        return result
