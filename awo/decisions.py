"""Contested decisions for a CTO case, and the worker doubts that must reach one."""

import json
from pathlib import Path

from . import project_memory
from .store import project_lock, timestamp

ACTIONS = ("keep", "change", "fill", "withhold")
STATUSES = ("settled", "open")
REQUIRED = {"id", "question", "recorded", "chosen", "action", "status"}
OPTIONAL = {"evidence", "resolution", "ruled_out", "still_possible", "inference", "doubt", "review", "settles"}
MAX_DECISIONS = 10
SOURCE_LIMIT = 5 * 1024 * 1024


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or not value.isprintable() or len(value) > 1000:
        raise ValueError(f"{label} needs a nonempty single line up to 1000 characters")


def _object(value, label, keys):
    if not isinstance(value, dict) or value.keys() != keys:
        raise ValueError(f"{label} needs exactly: {', '.join(sorted(keys))}")


def _flat(text):
    return " ".join(text.split())


def quote(repo, value, label):
    """Match a quote against a readable text file. Anything else stays unchecked."""
    _object(value, label, {"source", "quote"})
    for key in ("source", "quote"):
        _text(value[key], f"{label}.{key}")
    path = Path(repo) / value["source"]
    try:
        if not path.is_file() or path.stat().st_size > SOURCE_LIMIT:
            return "unchecked"
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return "unchecked"
    if _flat(value["quote"]) not in _flat(content):
        raise ValueError(f"{label}: the quote is not in {value['source']}. Copy the words from the source.")
    return "found"


def _doubts(db, after=0):
    found = {}
    for row in db.execute("SELECT body FROM records WHERE kind='update' AND rowid>? ORDER BY rowid", (after,)):
        record = json.loads(row[0])
        handoff = record.get("handoff")
        for number, text in enumerate(handoff.get("doubts", []) if isinstance(handoff, dict) else [], 1):
            found[f"{record['run']}/{record['task']}/{record['attempt']}/{number}"] = text
    return found


def watermark(db):
    """Doubts reported before a case started belong to earlier work."""
    return db.execute("SELECT COALESCE(MAX(rowid), 0) FROM records").fetchone()[0]


def _table(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cto_decisions'").fetchone())


def _current(db, case=None):
    if not _table(db):
        return []
    rows = db.execute("SELECT body FROM cto_decisions d WHERE revision=(SELECT MAX(revision) FROM cto_decisions "
                      "WHERE case_id=d.case_id AND id=d.id) AND (? IS NULL OR case_id=?) ORDER BY case_id, id",
                      (case, case))
    return [json.loads(row[0]) for row in rows]


def _validate(repo, item, doubts):
    if not isinstance(item, dict) or not REQUIRED <= item.keys() or item.keys() - REQUIRED - OPTIONAL:
        raise ValueError("A decision needs " + ", ".join(sorted(REQUIRED))
                         + ". Optional: " + ", ".join(sorted(OPTIONAL)))
    key, recorded, chosen, action = (item[k] for k in ("id", "recorded", "chosen", "action"))
    if not isinstance(key, str) or not project_memory.KEY.fullmatch(key):
        raise ValueError("Invalid decision id")
    _text(item["question"], f"{key}.question")
    for name in ("recorded", "chosen"):
        if item[name] is not None:
            _text(item[name], f"{key}.{name}")
    if action not in ACTIONS or item["status"] not in STATUSES:
        raise ValueError(f"{key}: use action {'/'.join(ACTIONS)} and status {'/'.join(STATUSES)}")
    fits = {"keep": recorded is not None and chosen == recorded,
            "change": recorded is not None and chosen is not None and chosen != recorded,
            "fill": recorded is None and chosen is not None,
            "withhold": chosen is None}
    if not fits[action]:
        raise ValueError(f"{key}: {action} does not match the recorded and chosen values")
    for name in ("doubt", "still_possible", "inference"):
        if name in item:
            _text(item[name], f"{key}.{name}")
    disagrees = False
    if "review" in item:
        review = item["review"]
        _object(review, f"{key}.review", {"reviewer", "chosen", "evidence"})
        for name in ("reviewer", "evidence"):
            _text(review[name], f"{key}.review.{name}")
        if review["chosen"] is not None:
            _text(review["chosen"], f"{key}.review.chosen")
        disagrees = review["chosen"] != chosen
    settles = item.get("settles", [])
    if not isinstance(settles, list) or any(not isinstance(ref, str) or ref not in doubts for ref in settles):
        raise ValueError(f"{key}: settles must list doubt references from `awo cto show`")
    checks = {name: quote(repo, item[name], f"{key}.{name}") for name in ("evidence", "resolution", "ruled_out") if name in item}
    contested = bool("doubt" in item or settles or disagrees)
    if item["status"] == "settled" and action == "keep":
        if "ruled_out" in item:
            raise ValueError(f"{key}: a source rules out the recorded value. Use change with the best supported value")
        if contested and "still_possible" not in item:
            raise ValueError(f"{key}: say in still_possible how the recorded value fits this item's facts. "
                             "If a source rules it out, use change with the best supported value")
    if item["status"] == "settled" and action != "keep":
        if "evidence" not in item:
            raise ValueError(f"{key}: {action} needs evidence with a source and its words. "
                             "Without it, keep a recorded value that is still possible and state the doubt")
        if "inference" in item and action == "withhold":
            raise ValueError(f"{key}: a missing record cannot justify withholding. Quote the source that requires it")
        if "inference" in item and action == "change" and "ruled_out" not in item:
            raise ValueError(f"{key}: an inference replaces a recorded value only when ruled_out quotes "
                             "the source that excludes that value")
        if contested and action != "fill":
            support = [item[n] for n in ("resolution", "ruled_out")
                       if n in item and (n == "resolution" or action == "change")]
            if not support:
                raise ValueError(f"{key}: {action} is contested. Quote the source that resolves it"
                                 + (", or in ruled_out the source that excludes the recorded value" if action == "change" else "")
                                 + ". Otherwise deliver the recorded value if it is still possible and state the doubt")
            if all(_flat(row["quote"]) == _flat(item["evidence"]["quote"]) for row in support):
                raise ValueError(f"{key}: the second quote repeats the contested evidence")
    return dict(item, contested=contested, quote_checks=checks)


def _start(db, case):
    exists = db and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cto_cases'").fetchone()
    rows = ([json.loads(row[0]) for row in db.execute(
        "SELECT body FROM cto_cases WHERE case_id=? ORDER BY revision", (case,))] if exists else [])
    if not rows:
        raise ValueError("Unknown CTO case")
    return rows


def summary(db, case, first):
    decisions = _current(db, case)
    # Cases opened before this ledger have no starting point for worker doubts.
    reported = _doubts(db, first["doubts_after"]) if "doubts_after" in first else {}
    addressed = {ref for item in _current(db) for ref in item.get("settles", []) if item["status"] == "settled"}
    pending = {ref: text for ref, text in reported.items() if ref not in addressed}
    unsettled = [item["id"] for item in decisions if item["status"] == "open"]
    return dict(decisions=decisions, open_decisions=unsettled, open_doubts=pending,
                ready_to_finish=not unsettled and not pending)


def record(repo, case, data):
    """Validate every item before writing any of them."""
    if (not isinstance(data, dict) or data.keys() != {"decisions"} or not isinstance(data["decisions"], list)
            or not 1 <= len(data["decisions"]) <= MAX_DECISIONS):
        raise ValueError("Supply an object with a decisions list of 1 to 10 items")
    memory = project_memory.ProjectMemory(repo)
    memory.verify()
    with project_lock(memory.common, exclusive=True), memory.connect(write=True) as db:
        history = _start(db, case)
        if history[-1]["event"] == "finish":
            raise ValueError("Closed CTO case. Start a follow-up case.")
        doubts = _doubts(db)
        items = [_validate(repo, item, doubts) for item in data["decisions"]]
        if len({item["id"] for item in items}) != len(items):
            raise ValueError("Duplicate decision id")
        db.execute("CREATE TABLE IF NOT EXISTS cto_decisions (case_id TEXT, id TEXT, revision INTEGER, "
                   "body TEXT NOT NULL, PRIMARY KEY(case_id, id, revision))")
        existing = {item["id"]: item for item in _current(db, case)}
        if len(existing.keys() | {item["id"] for item in items}) > MAX_DECISIONS:
            raise ValueError(f"A case holds up to {MAX_DECISIONS} decisions. Record those that could change the result, "
                             "and join items that turn on the same question")
        for item in items:
            prior = existing.get(item["id"])
            if prior and {k: v for k, v in prior.items() if k not in ("revision", "time")} == item:
                continue
            item.update(revision=prior["revision"] + 1 if prior else 1, time=timestamp())
            db.execute("INSERT INTO cto_decisions VALUES (?,?,?,?)",
                       (case, item["id"], item["revision"], json.dumps(item, ensure_ascii=False)))
        return dict(case=case, **summary(db, case, history[0]))


def close(db, case, first):
    """Refuse to close over an open question. This checks the record, never the answer."""
    state = summary(db, case, first)
    if not state["ready_to_finish"]:
        raise ValueError("Settle these before finishing with `awo cto decide`. Open decisions: "
                         + (", ".join(state["open_decisions"]) or "none") + ". Worker doubts: "
                         + ("; ".join(f"{k}: {v}" for k, v in state["open_doubts"].items()) or "none"))
    rows = state["decisions"]
    return dict(recorded=len(rows),
                kept_with_doubt=[r["id"] for r in rows if r["contested"] and r["action"] == "keep"],
                changed_with_doubt=[r["id"] for r in rows if r["contested"] and r["action"] == "change"],
                filled_with_doubt=[r["id"] for r in rows if r["contested"] and r["action"] == "fill"],
                withheld=[r["id"] for r in rows if r["action"] == "withhold"],
                unchecked_quotes=[r["id"] for r in rows if "unchecked" in r["quote_checks"].values()])
