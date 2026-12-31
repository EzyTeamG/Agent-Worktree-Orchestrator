"""Small goal-based tasks for a CTO case, and proof that every requirement has finished work."""

import json
import sqlite3

from . import decisions, project_memory, studio_plan
from .store import RunStore, project_lock, timestamp

GOAL_LIMIT = 300
OBJECTIVE_LIMIT = 3500  # Codex rejects a goal objective above 4,000 characters.
MAX_WRITES = 3
MAX_CRITERIA = 5
REVIEWS = {"plan": "role-assumption-auditor", "change": "role-change-reviewer", "stability": "role-stability-tester"}
ADVISORY_GROUPS = ("understanding", "challenge", "verification")
_ROSTER = json.loads(studio_plan.ROSTER.read_text(encoding="utf-8"))
# These roles read, question or measure. Their finished work shows no requirement by itself.
ADVISORY = {entry["skill"] for entry in _ROSTER.values() if entry["department"] in ADVISORY_GROUPS}
LEAD_REASONS = ("assembly", "irreversible", "worker_failed")
LEAD_FIELDS = {"id", "goal", "requirements", "done_when", "reason", "detail", "status"}


def _text(value, label, limit=1000):
    if not isinstance(value, str) or not value.strip() or not value.isprintable() or len(value) > limit:
        raise ValueError(f"{label} needs a nonempty single line up to {limit} characters")


def _lines(value, label, limit):
    if not isinstance(value, list) or not 1 <= len(value) <= limit:
        raise ValueError(f"{label} needs a list of 1 to {limit} items. Split a larger task")
    for item in value:
        _text(item, label)


def _requirements(value, label, first):
    if (not isinstance(value, list) or not value or any(not isinstance(item, str) for item in value)
            or len(set(value)) != len(value) or not set(value) <= set(first["requirements"])):
        raise ValueError(f"{label} must list one or more exact requirements of the CTO case")


def _history(db, case):
    exists = db and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cto_cases'").fetchone()
    rows = ([json.loads(row[0]) for row in db.execute(
        "SELECT body FROM cto_cases WHERE case_id=? ORDER BY revision", (case,))] if exists else [])
    if not rows:
        raise ValueError("Unknown CTO case")
    if rows[0].get("delivery") != "workers":
        raise ValueError('Start the CTO case with "delivery":"workers" before assigning its tasks')
    return rows


def _worker_tasks(common, case):
    """Read task state from the runs, so a lead cannot declare a worker's task finished."""
    base = common / "agent-worktree-orchestrator" / "runs"
    found = []
    for path in sorted(base.iterdir()) if base.is_dir() else ():
        if not (path / "state.json").is_file():
            continue
        state = RunStore(common, path.name).load()
        if state["plan"].get("case") != case:
            continue
        for spec in state["plan"]["tasks"]:
            if "goal" not in spec:
                continue
            task = state["tasks"][spec["id"]]
            # A seat hired during the run keeps the purpose of the planned one.
            role = _ROSTER.get(spec["seat"], {}).get("skill")
            found.append(dict(ref=f"{state['run']}/{spec['id']}", owner=task["seat"], goal=spec["goal"],
                              requirements=spec.get("requirements", []), done_when=spec["acceptance"],
                              status=task["status"], run_status=state["status"],
                              role=role, advisory=role in ADVISORY, run_created=state["created_at"],
                              done=task["status"] in ("integrated", "accepted"),
                              **({"replaces": spec["replaces"]} if "replaces" in spec else {})))
    return found


def _lead_tasks(db, case):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cto_lead_tasks'").fetchone():
        return []
    rows = db.execute("SELECT body FROM cto_lead_tasks t WHERE case_id=? AND revision=(SELECT MAX(revision) "
                      "FROM cto_lead_tasks WHERE case_id=t.case_id AND id=t.id) ORDER BY id", (case,))
    return [json.loads(row[0]) for row in rows]


def _tasks(db, common, case):
    lead = [dict(item, ref=f"cto:{item['id']}", owner="EMP-001", done=item["status"] == "done")
            for item in _lead_tasks(db, case)]
    return _worker_tasks(common, case) + lead


def _replaceable(ref, tasks, label):
    row = next((item for item in tasks if item["ref"] == ref), None)
    if row is None or row["done"]:
        raise ValueError(f"{label}: replaces must name an unfinished task of this case, as shown by `awo cto show`")
    return row


def validate_reviews(value):
    if (not isinstance(value, list) or any(not isinstance(item, str) for item in value)
            or len(set(value)) != len(value) or "plan" not in value or not set(value) <= REVIEWS.keys()):
        raise ValueError('reviews must list "plan", and also "change" when existing code or files change '
                         'and "stability" when timing, order, load or speed matters')


def with_defaults(data):
    """Workers deliver unless the lead chooses a solo or research route, or says that it delivers itself."""
    if not isinstance(data, dict) or data.get("route") not in ("parallel", "specialist"):
        return data
    data = {"delivery": "workers", **data}
    return {"reviews": ["plan"], **data} if data["delivery"] == "workers" else data


def _unbound_cases(db):
    """Open cases whose work only counts in a plan that names them."""
    if not db or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cto_cases'").fetchone():
        return []
    cases = {}
    for case, body in db.execute("SELECT case_id, body FROM cto_cases ORDER BY case_id, revision"):
        cases.setdefault(case, []).append(json.loads(body))
    return [case for case, rows in cases.items()
            if rows[0].get("delivery") == "workers" and rows[-1]["event"] not in ("finish", "stop")]


def _upstream(tasks, key):
    needs = {task["id"]: task["needs"] for task in tasks}
    found, queue = set(), list(needs[key])
    while queue:
        item = queue.pop()
        if item not in found:
            found.add(item)
            queue.extend(needs.get(item, ()))
    return found


def _run(row):
    return row["ref"].partition("/")[0]


def _open_reviews(rows, reviews):
    """A review counts only for work that existed when it ran, so a later change needs a new one."""
    replaced = {row["replaces"]: row for row in rows if "replaces" in row}
    built = [row for row in rows if "run_created" in row and not row["advisory"] and row["done"]]
    latest = max((row["run_created"] for row in built), default="")
    missing = []
    for name in reviews:
        done = [row for row in rows if row.get("role") == REVIEWS[name]
                and (row["done"] or replaced.get(row["ref"], {}).get("reason") == "worker_failed"
                     and replaced[row["ref"]]["done"])
                and (name == "plan" or built and row["run_created"] >= latest)]
        if not done:
            missing.append(name)
    return missing


def _validate_order(root, plan, builders, roster, others, reviews):
    """Audit the plan before building, review the result after it, and tie late changes to the task text."""
    started = any("run_created" in row and not row["advisory"] for row in others)
    for task in builders:
        repairer = roster[task["seat"]]["skill"] == "role-repairer"
        if "correction" in task:
            decisions.quote(root, task["correction"], f"{task['id']}.correction")
        elif (repairer or started) and "replaces" not in task:
            raise ValueError(f"{task['id']}: work after the first build needs a correction with the source and quote of the "
                             "task text that the current result breaks. When the task leaves a case open, keep the simplest "
                             "behaviour and mention it in your report")
    names = {task["id"] for task in builders}
    for name in ("change", "stability"):
        for task in plan["tasks"]:
            if builders and roster[task["seat"]]["skill"] == REVIEWS[name] and not names <= _upstream(plan["tasks"], task["id"]):
                raise ValueError(f"{task['id']}: list every task that builds something in needs, so that it sees the whole result")
    if builders and "plan" in _open_reviews(others, reviews):
        raise ValueError("The plan is otherwise valid. Before any worker builds, run a plan of its own with an Assumption Auditor "
                         "(EMP-111) that compares this plan with the task text, and settle its findings")


def validate_plan(root, common, plan, roster, *, existing=False):
    """Check goals, and for a plan bound to a case, the size and purpose of every worker task."""
    for task in plan["tasks"]:
        if "goal" in task:
            _text(task["goal"], f"{task['id']}.goal", GOAL_LIMIT)
    if "case" not in plan:
        try:
            with project_memory.ProjectMemory(root).connect() as db:
                unbound = _unbound_cases(db)
        except (OSError, ValueError, sqlite3.Error):
            return None  # Only a hint. Unreadable memory must not stop a plan that does not use it.
        return {"plan_names_no_case": unbound} if unbound else None
    case = plan["case"]
    if not isinstance(case, str) or not studio_plan.identifier(case):
        raise ValueError("The plan's case must be a CTO case ID")
    with project_memory.ProjectMemory(root).connect() as db:
        history = _history(db, case)
        if history[-1]["event"] == "finish" and not existing:
            raise ValueError("Closed CTO case. Start a follow-up case.")
        others = [row for row in _tasks(db, common, case) if not row["ref"].startswith(f"{plan['run']}/")]
    first = history[0]
    reviews = first.get("reviews", [])  # Cases opened by an earlier version have none.
    builders = []
    for task in plan["tasks"]:
        key = task["id"]
        if task["mode"] != "worktree" or studio_plan.is_qa(task, roster):
            if "goal" in task:
                raise ValueError(f"{key}: a goal belongs to a worker task in its own worktree")
            continue
        _text(task.get("goal"), f"{key}.goal", GOAL_LIMIT)
        _lines(task.get("acceptance"), f"{key}.acceptance", MAX_CRITERIA)
        advisory = roster[task["seat"]]["skill"] in ADVISORY
        if not advisory or "requirements" in task:
            _requirements(task.get("requirements"), f"{key}.requirements", first)
        if not advisory:
            builders.append(task)
        if not 1 <= len(task["writes"]) <= MAX_WRITES:
            raise ValueError(f"{key}: write 1 to {MAX_WRITES} paths in one task. Split a larger task")
        if not task.get("checks"):
            raise ValueError(f"{key}: add a check that shows whether the goal was reached")
        if "replaces" in task and not existing:
            _replaceable(task["replaces"], others, key)
    if reviews and not existing:
        _validate_order(root, plan, builders, roster, others, reviews)
    planned = [row for row in others if row["done"] and not row.get("advisory")] + builders
    covered = {name for row in planned for name in row["requirements"]}
    seats = {roster[task["seat"]]["skill"] for task in plan["tasks"]}
    unplanned = [name for name in ("change", "stability") if name in reviews and REVIEWS[name] not in seats] if builders else []
    return dict(case=case, tasks=sum("goal" in task for task in plan["tasks"]),
                **({"reviews_without_a_task": unplanned} if reviews else {}),
                requirements_without_a_task=[name for name in first["requirements"] if name not in covered])


def objective(spec):
    text = f"{spec['goal']} Done when: "
    full = text + " ".join(f"({n}) {item}" for n, item in enumerate(spec.get("acceptance", []), 1))
    if not spec.get("acceptance") or len(full) > OBJECTIVE_LIMIT:
        full = text + "every acceptance criterion and check in the assignment is met."
    return full


def goal_prompt(spec):
    if "goal" not in spec:
        return ""
    return (
        f"\nGoal: {json.dumps(objective(spec), ensure_ascii=False)}\n"
        "This assignment explicitly asks you to work with a goal. If a goal tool such as create_goal is available, "
        "call it first with exactly that objective and no token budget. If this session already has a goal, continue it. "
        "Without the tool, treat the text as your goal.\n"
        "Keep working until current evidence shows that every criterion is met. Do not replace the goal with an easier one. "
        "Then record your outcome, and mark the goal complete as your last action. "
        "If you need a decision, a missing fact or a permission, record that question as your outcome and mark the goal "
        "blocked at once. This assignment allows that the first time. "
        "Close the goal before you end your turn, because an open goal starts another turn.\n"
    )


def summary(db, common, case, first):
    tasks = _tasks(db, common, case)
    replaced = {row["replaces"] for row in tasks if "replaces" in row}
    live = [row for row in tasks if row["ref"] not in replaced]
    # Assembling parts shows no requirement by itself. The parts need their own finished tasks.
    covered = {name for row in live if row["done"] and row.get("reason") != "assembly"
               and not row.get("advisory") for name in row["requirements"]}
    unfinished = [row["ref"] for row in live if not row["done"]]
    missing = [name for name in first["requirements"] if name not in covered]
    reviews = _open_reviews(tasks, first.get("reviews", []))
    return dict(tasks=tasks, open_tasks=unfinished, open_requirements=missing, open_reviews=reviews,
                delivery_ready=not unfinished and not missing and not reviews)


def close(db, common, case, first):
    state = summary(db, common, case, first)
    if not state["delivery_ready"]:
        raise ValueError("Finish or replace these tasks first. Open tasks: " + (", ".join(state["open_tasks"]) or "none")
                         + ". Requirements without finished work: " + ("; ".join(state["open_requirements"]) or "none")
                         + ". Reviews still needed for the latest work: " + (", ".join(state["open_reviews"]) or "none"))
    done = [row for row in state["tasks"] if row["done"]]
    lead = [row for row in done if "reason" in row]
    roles = sorted({_ROSTER[row["owner"]]["title"] for row in done if row.get("owner") in _ROSTER and "reason" not in row})
    return dict(worker_tasks=len(done) - len(lead), worker_roles=roles, lead_tasks={row["id"]: row["reason"] for row in lead})


def _validate_lead(item, first, tasks):
    if not isinstance(item, dict) or not LEAD_FIELDS <= item.keys() or item.keys() - LEAD_FIELDS - {"replaces", "evidence"}:
        raise ValueError("A lead task needs " + ", ".join(sorted(LEAD_FIELDS)) + ". Optional: evidence, replaces")
    key = item["id"]
    if not isinstance(key, str) or not project_memory.KEY.fullmatch(key):
        raise ValueError("Invalid lead task id")
    _text(item["goal"], f"{key}.goal", GOAL_LIMIT)
    _text(item["detail"], f"{key}.detail")
    _lines(item["done_when"], f"{key}.done_when", MAX_CRITERIA)
    _requirements(item["requirements"], f"{key}.requirements", first)
    if item["reason"] not in LEAD_REASONS:
        raise ValueError(f"{key}: the lead takes a task only for {', '.join(LEAD_REASONS)}. Assign other work to a worker")
    if item["status"] not in ("open", "done"):
        raise ValueError(f"{key}: use status open or done")
    if (item["reason"] == "worker_failed") != ("replaces" in item):
        raise ValueError(f"{key}: worker_failed and replaces belong together")
    if "replaces" in item:
        row = _replaceable(item["replaces"], tasks, key)
        if "reason" in row or row["status"] not in ("failed", "blocked", "cancelled"):
            raise ValueError(f"{key}: replaces must name a worker task that failed, was blocked or was cancelled")
    if item["status"] == "done":
        evidence = item.get("evidence")
        if not isinstance(evidence, dict) or evidence.keys() != {"check", "result"}:
            raise ValueError(f"{key}: a finished task needs evidence with check and result")
        for name in evidence:
            _text(evidence[name], f"{key}.evidence.{name}")


def take(repo, case, data):
    """Record the tasks the lead does itself. Validate all of them before writing any."""
    if (not isinstance(data, dict) or data.keys() != {"tasks"} or not isinstance(data["tasks"], list)
            or not 1 <= len(data["tasks"]) <= 20):
        raise ValueError("Supply an object with a tasks list of 1 to 20 items")
    memory = project_memory.ProjectMemory(repo)
    memory.verify()
    with project_lock(memory.common, exclusive=True), memory.connect(write=True) as db:
        history = _history(db, case)
        if history[-1]["event"] == "finish":
            raise ValueError("Closed CTO case. Start a follow-up case.")
        tasks = _tasks(db, memory.common, case)
        for item in data["tasks"]:
            _validate_lead(item, history[0], tasks)
        if len({item["id"] for item in data["tasks"]}) != len(data["tasks"]):
            raise ValueError("Duplicate lead task id")
        db.execute("CREATE TABLE IF NOT EXISTS cto_lead_tasks (case_id TEXT, id TEXT, revision INTEGER, "
                   "body TEXT NOT NULL, PRIMARY KEY(case_id, id, revision))")
        existing = {item["id"]: item["revision"] for item in _lead_tasks(db, case)}
        for item in data["tasks"]:
            body = dict(item, revision=existing.get(item["id"], 0) + 1, time=timestamp())
            db.execute("INSERT INTO cto_lead_tasks VALUES (?,?,?,?)",
                       (case, item["id"], body["revision"], json.dumps(body, ensure_ascii=False)))
        return dict(case=case, **summary(db, memory.common, case, history[0]))
