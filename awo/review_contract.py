"""Role-specific verdicts and failure evidence. Never infer acceptance from prose."""

from . import git
from .store import replace_json

DETAILS = ("owner", "expected", "actual", "reproduction", "severity", "specialist", "regression")
DECISIONS = ("approve", "defect", "coverage_gap")


def schema(owners):
    def shape(**props):
        return dict(type="object", properties=props, required=list(props), additionalProperties=False)
    text = dict(type="string", minLength=1, maxLength=700)
    return dict(oneOf=[shape(), shape(decision=dict(const="approve")),
                       shape(decision=dict(enum=DECISIONS[1:]), owner=dict(enum=sorted(owners)),
                             **{k: text for k in DETAILS[1:]})])


def error_code(value, owners):
    if not isinstance(value, dict) or "_malformed" in value:
        return "malformed_json"
    if not value:
        return "escalate"
    if value.get("decision") not in DECISIONS:
        return "invalid_decision"
    required = () if value["decision"] == "approve" else DETAILS
    for k in required:
        if k not in value:
            return "missing_" + k
        v = value[k]
        if type(v) is not str or not v.strip() or len(v) > 700 or not v.isprintable():
            return "invalid_" + k
    if len(value) != 1 + len(required):
        return "extra_fields"
    if required and value["owner"] not in owners:
        return "unknown_owner"


def review(ask, incident, role, instruction, summary):
    key = "qa_review" if role == "reviewer" else "final_cto_review"
    owners = summary["owners"]
    packet = dict(summary, response_schema=schema(owners))
    incident["review"] = incident[key] = "pending"
    for attempt in range(2):
        event = dict(role=role, correction=bool(attempt), status="pending")
        incident.setdefault("review_events", []).append(event)
        try:
            value = ask(role, instruction + " Follow response_schema exactly. Use an original owner ID.", packet)
        except (ValueError, RuntimeError, OSError, RecursionError):
            event["status"] = incident[key] = incident["review"] = "unavailable"
            raise
        error = error_code(value, owners)
        if not error and attempt and value["decision"] != prior and (prior or value["decision"] == "approve"):
            error = "decision_changed"
        if not error:
            event["status"] = incident[key] = incident["review"] = value["decision"]
            return value
        event["reason"] = error
        event["status"] = incident[key] = incident["review"] = "escalate" if error == "escalate" else "invalid"
        if error == "escalate":
            raise ValueError("review_escalated")
        if attempt:
            raise ValueError("invalid_review")
        prior = value.get("decision") if isinstance(value, dict) else None
        if prior not in DECISIONS:
            # An unrecognizable verdict cannot be reformatted into approval.
            prior = None
        packet.update(format_error=error, original_decision=prior,
                      previous_fields={k: v for k, v in value.items() if k in DETAILS
                                       and type(v) is str and len(v) <= 700} if isinstance(value, dict) else {})
        instruction += " Correct formatting only. Keep the original decision. If unknown, report only a supported finding or return {}."


def preserve(store, state, repo, case):
    sha = case["sha"]
    ref = f"refs/awo/escalated/{state['run']}/{sha}"
    git.output(repo, "update-ref", "--no-deref", ref, sha, "0" * len(sha))
    case["candidate_ref"] = ref
    memory = store.memory
    if memory.primary:
        git.verify_untracked_storage(memory.primary, ".awo/recovery", sha)
        git.ignore_local_storage(memory.primary, memory.common, ".awo/recovery")
    folder = memory.folder.parent / "recovery" / state["run"]
    if folder.resolve() != folder:
        raise ValueError("unsafe_recovery_directory")
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    files = dict(candidate=dict(sha=sha, ref=ref, accepted=False),
                 reviews=[dict(sha=c["sha"], events=c.get("review_events", [])) for c in state["investigations"]],
                 diagnostics=dict(reason=case["reason"], checks=[v["status"] for v in state["checks"].values()
                                                                if v["sha"] == sha]),
                 recovery=dict(run=state["run"], calls=len(state.get("consultations", [])),
                               repairs=list(state.get("_repairs", {})), status="escalated"))
    for name, body in files.items():
        replace_json(folder / (name + ".json"), body)
    case["snapshot"] = "saved"
