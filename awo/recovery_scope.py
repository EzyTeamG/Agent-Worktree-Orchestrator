"""Durable bounded counters shared by related runs in one project."""

from hashlib import sha256
import json
import re
import unicodedata


DEFAULTS = {"rounds": 3, "calls": 14, "repairs": 2, "staffing": 1}


def fingerprint(text):
    words = re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())
    if not words:
        raise ValueError("empty_strategy")
    return sha256(" ".join(words).encode()).hexdigest()


def snapshot(store, state, *, claim=None, repairs=()):
    """BEGIN IMMEDIATE serializes admission. Ambiguous launches keep their charge."""
    policy = state["plan"]["quality_gate"]["cto_recovery"]
    if "scope" not in policy:
        return {}
    scope = policy["scope"]
    limits = {k: policy.get(k, v) for k, v in DEFAULTS.items()}
    with store.memory.connect(write=True) as db:
        db.execute("CREATE TABLE IF NOT EXISTS recovery_scopes (scope TEXT PRIMARY KEY, body TEXT NOT NULL)")
        row = db.execute("SELECT body FROM recovery_scopes WHERE scope=?", (scope,)).fetchone()
        data = json.loads(row[0]) if row else dict(limits=limits, calls=0, staffing=0, repairs=[])
        data["limits"].setdefault("rounds", 3)
        data.setdefault("rounds", len(data["repairs"]))
        if limits != data["limits"]:
            raise ValueError("scope_limits_changed")
        if claim:
            if data[claim] >= limits[claim]:
                raise ValueError("shared_" + claim + "_budget")
            data[claim] += 1
        if repairs:
            if len(data["repairs"]) + len(repairs) > limits["repairs"]:
                raise ValueError("shared_repair_budget")
            if data["rounds"] >= limits["rounds"]:
                raise ValueError("shared_round_budget")
            data["rounds"] += 1
            for repair in repairs:
                if any(r["paths"] == repair["paths"] and r["strategy"] == repair["strategy"]
                       for r in data["repairs"]):
                    raise ValueError("strategy_repeated")
                data["repairs"].append(repair)
        db.execute("INSERT OR REPLACE INTO recovery_scopes VALUES (?,?)", (scope, json.dumps(data)))
    state["recovery_scope"] = dict(scope=scope, **data)
    return data


def reserve(store, state, incident, specs):
    items = [incident]
    if "partner" in incident:
        items.append(incident["partner"])
    snapshot(store, state, repairs=[
        dict(run=state["run"], task=c["task"], seat=c["seat"], category=c["review"],
             paths=sorted(specs[c["owner"]]["writes"]), strategy=c["strategy"])
        for c in items
    ])


def rank(seats, history, experience):
    """Keep approved seats only. Prefer proven seats over recently unsuccessful assignments."""
    prior = [r["seat"] for r in history]
    good = [r["seat"] for r in experience]
    return {s: seats[s] for s in sorted(seats, key=lambda s: (prior.count(s), -good.count(s), s))}
