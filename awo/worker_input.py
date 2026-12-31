"""Record explicit worker outcomes and deliver replies to the exact attempt."""

import json
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile
from uuid import uuid4


_LIMIT = 16 * 1024
_OUTCOME = r"\.awo-outcome-[a-f0-9]{32}\.json"


def new_outcome():
    return f".awo-outcome-{uuid4().hex}.json"


def instructions(filename, *, recovery=False, memory=False):
    prompt = (
        f"\nOutcome file: {filename}\n"
        "Before ending the turn, write one JSON object to that exact file in the checkout. "
        "It is runner metadata and the only exception to the assigned write paths. Keep it out of Git. Use "
        '{"status":"completed"} only when the assignment is ready for verification. '
        'If a decision is needed, use {"status":"waiting_input","kind":"text","question":"..."} '
        'or use kind "choice" with an "options" array of option strings. '
        'For an unavailable permission, use kind "permission" and describe the exact action needed in "question". '
        "Keep all work and wait for a reply. Never assume that a reply expands your permissions.\n"
    )
    if memory:
        prompt += (
            'Include a "handoff" object with four short text fields: "completed", "checks", '
            '"remaining", and "reference" (file, test or commit). Use "none" where appropriate. '
            "Record observed work only. Omit secrets and raw transcripts. "
            'Add a "doubts" list of up to ten short strings when you delivered a value you could not settle. '
            "Name the item, the value you used and what would settle it. The lead must address each one.\n"
        )
    if recovery:
        prompt += (
            'You may add "recovery_evidence" to a completed outcome with these three brief text fields: '
            '"hypothesis", "observation", and "rejected_approach". Record the falsifiable claim and what '
            "you observed or ruled out. Leave out secrets, raw output, and private reasoning.\n"
        )
    return prompt


def _valid_text(value, limit):
    return (isinstance(value, str) and 0 < len(value.strip()) <= limit and len(value) <= limit
            and all(char.isprintable() or char in "\n\t" for char in value))


def _outcome_path(checkout, filename):
    if re.fullmatch(_OUTCOME, filename) is None:
        raise ValueError("Invalid worker outcome path.")
    return checkout / filename


def _identity(info):
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]


def valid_handoff(value):
    if not isinstance(value, dict) or value.keys() - {"doubts"} != {"completed", "checks", "remaining", "reference"}:
        return False
    doubts = value.get("doubts", [])
    return (isinstance(doubts, list) and len(doubts) <= 10
            and all(_valid_text(item, 500) for item in [*doubts, *(v for k, v in value.items() if k != "doubts")]))


def _unique_object(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError("Duplicate field in worker outcome.")
    return obj


def read_outcome(checkout, filename, *, recovery=False, memory=False, preserve_request=False):
    """Read the assigned sidecar and return its request, identity, and optional evidence."""
    path = _outcome_path(checkout, filename)
    fallback = {"kind": "unclassified",
                "question": "The worker ended without confirming completion or recording a structured question. "
                            "Review the worker and provide instructions to continue."}
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return fallback, None, None, None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("The worker outcome is not an independent regular file.")
        content = stream.read(_LIMIT + 1)
    identity = _identity(info)
    try:
        outcome = json.loads(content, object_pairs_hook=_unique_object) if len(content) <= _LIMIT else None
    except (ValueError, RecursionError):
        outcome = None
    handoff = None
    if not isinstance(outcome, dict):
        return fallback, identity, None, None
    if memory and "handoff" in outcome:
        handoff = outcome.pop("handoff")
        if (preserve_request and outcome.get("status") in ("waiting_input", "failed", "blocked")
                and not valid_handoff(handoff)):
            # A malformed optional observation cannot turn a decision into a correction.
            handoff = None
        elif not valid_handoff(handoff):
            return {**fallback, "question": "Invalid handoff. Provide the four required short text fields. Optional doubts is a list of up to ten short strings."}, identity, None, None
    if outcome == {"status": "completed"}:
        return None, identity, None, handoff
    if recovery and outcome.get("status") == "completed" and outcome.keys() == {"status", "recovery_evidence"}:
        evidence = outcome["recovery_evidence"]
        if (isinstance(evidence, dict) and evidence.keys() == {"hypothesis", "observation", "rejected_approach"}
                and all(_valid_text(value, 400) for value in evidence.values())):
            return None, identity, {**evidence, "source": "worker_reported"}, handoff
        return None, identity, None, handoff
    if (outcome.keys() == {"status", "reason"} and outcome["status"] in ("blocked", "failed")
            and _valid_text(outcome["reason"], 2000)):
        return {"kind": outcome["status"], "question": outcome["reason"]}, identity, None, handoff
    kind = outcome.get("kind")
    question = outcome.get("question")
    if (outcome.get("status") != "waiting_input" or kind not in ("text", "choice", "permission")
            or not _valid_text(question, 2000)):
        return fallback, identity, None, None
    request = {"kind": kind, "question": question.strip()}
    if kind == "choice":
        options = outcome.get("options")
        if (not isinstance(options, list) or not 2 <= len(options) <= 10
                or any(not _valid_text(option, 300) or "\n" in option for option in options)):
            return fallback, identity, None, None
        request["options"] = [option.strip() for option in options]
        if len(set(request["options"])) != len(options):
            return fallback, identity, None, None
    return request, identity, None, handoff


def remove_outcome(checkout, filename, identity):
    path = _outcome_path(checkout, filename)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISREG(info.st_mode) or _identity(info) != identity:
        raise ValueError("The worker outcome changed after verification.")
    path.unlink()


def resolve_reply(request, text=None, choice=None):
    kind = request["kind"]
    if kind == "interactive" or request.get("manual"):
        raise ValueError("This request needs a response in the original Herdr pane.")
    if kind == "choice":
        options = request["options"]
        if text is not None or type(choice) is not int or not 1 <= choice <= len(options):
            raise ValueError(f"Select a listed choice from 1 to {len(options)} with --choice.")
        return options[choice - 1]
    if choice is not None or not _valid_text(text, 4000):
        raise ValueError("Provide a nonempty response with --text (up to 4000 characters).")
    return text.strip()


def save_reply(job, reply):
    """Publish a complete reply once, without contending with the run supervisor."""
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=job, delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(reply, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
            os.link(temp, job / "reply.json")
        except FileExistsError as exc:
            raise ValueError("A reply is already recorded for this request.") from exc
        finally:
            temp.unlink(missing_ok=True)


def load_reply(job):
    try:
        return json.loads((job / "reply.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
