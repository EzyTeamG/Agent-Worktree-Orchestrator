"""Provider-neutral CTO checkpoints, including work that never starts a worker."""

import json
import re

from . import git, staffing
from .project_memory import ProjectMemory
from .recovery_scope import fingerprint
from .store import project_lock, timestamp


ROUTES = ("solo", "solo_review", "research", "parallel", "specialist")
STOPS = ("unsafe", "needs_input", "external_blocker", "no_safe_progress")


def _text(value, key):
    if not isinstance(value, str) or not value.strip() or not value.isprintable() or len(value) > 1000:
        raise ValueError(f"{key} needs a nonempty single line up to 1000 characters")


def _check(event, data, history):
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
    if event == "finish":
        required.add("evidence")
    if not isinstance(data, dict) or set(data) != required:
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
            return tuple(fingerprint(row[k]) for k in ("observation", "strategy", "next_check")) + (row["route"],)
        if any(signature(data) == signature(r) for r in history if r["event"] == "reassess"):
            raise ValueError("Repeated attempt without a changed observation, strategy, route or check")
    if event == "stop":
        if data["reason"] not in STOPS:
            raise ValueError("Choose a stop reason: " + ", ".join(STOPS))
        if data["reason"] == "no_safe_progress" and len(history) < 2:
            raise ValueError("Reassess routing and alternatives before declaring no safe progress")
    if event == "finish":
        evidence = data["evidence"]
        if not isinstance(evidence, dict) or set(evidence) != set(history[0]["requirements"]):
            raise ValueError("Map every original requirement to current evidence")
        for key, row in evidence.items():
            if not isinstance(row, dict) or set(row) != {"check", "result", "passed"} or row["passed"] is not True:
                raise ValueError(f"Missing passing evidence for {key}")
            _text(row["check"], "check")
            _text(row["result"], "result")


def _candidates(db, roster, expertise):
    """Show lexical matches and project experience separately. Neither implies qualification."""
    terms = set(re.findall(r"\w+", " ".join(expertise).casefold()))
    counts = {}
    for row in db.execute("SELECT body FROM records WHERE kind='cto-verified'"):
        seat = json.loads(row[0])["seat"]
        counts[seat] = counts.get(seat, 0) + 1
    ranked = []
    for seat, entry in roster.items():
        if seat in {"EMP-001", "EMP-002", "EMP-051", "EMP-052", "EMP-053"}:
            continue
        names = [entry["title"], entry["department"], *entry.get("skills", {})]
        matches = sorted(terms.intersection(re.findall(r"\w+", " ".join(names).casefold())))
        if matches:
            ranked.append(dict(seat=seat, title=entry["title"], terms=matches,
                               verified_repairs=counts.get(seat, 0)))
    return sorted(ranked, key=lambda r: (-len(r["terms"]), -r["verified_repairs"], r["seat"]))


def checkpoint(repo, case, event, revision=None, data=None):
    if event not in ("start", "show", "reassess", "stop", "finish"):
        raise ValueError("Unknown CTO checkpoint")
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
        if event in ("start", "reassess"):
            first = history[0] if history else entry
            matches = _candidates(db, staffing.roster(repo, head), first["expertise"])
            result["seat_matches"] = matches
            result["consider_hr"] = bool(first["expertise"] and not matches)
            result["consider_review"] = data["route"] == "solo" and bool(first["risks"] or event == "reassess")
        if event == "finish":
            entry["source"] = "lead_attestation"
        result["revision"] += 1
        db.execute("INSERT INTO cto_cases VALUES (?,?,?)", (case, result["revision"], json.dumps(entry)))
        history.append(entry)
        return result
