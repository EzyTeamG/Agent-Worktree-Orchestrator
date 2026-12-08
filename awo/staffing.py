"""Read CTO-approved project specialist seats and their pinned skill bundles from Git."""

import json
from pathlib import PurePosixPath
import re

from scripts import studio_plan

from . import git


MANIFEST = ".awo/staffing.json"
SKILLS = ".awo/skills"
DEPARTMENT = "project-specialist"
APPROVER = "EMP-001"
FIELDS = ("title", "reports_to", "request", "approved_by", "skills")
MAX_ID_LENGTH = 64
MAX_TITLE_LENGTH = 120
MAX_FILE_BYTES = 1024 * 1024
_SEAT = re.compile(r"PROJ-[a-z0-9]+(?:-[a-z0-9]+)*")
_SKILL = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_TREE = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_FILE_MODES = {"100644", "100755"}


def bundled_roster():
    return json.loads(studio_plan.ROSTER.read_text(encoding="utf-8"))


def _shown(value):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return repr(text if len(text) <= MAX_ID_LENGTH else text[:MAX_ID_LENGTH] + "…")


def _entries(repo, treeish, *pathspec, recursive=False):
    """Yield (mode, type, object ID, path) records from git ls-tree."""
    options = ["-r"] if recursive else []
    listing = git.output(repo, "ls-tree", "-z", *options, treeish, "--", *pathspec)
    for record in listing.split("\0"):
        if record:
            header, _, path = record.partition("\t")
            mode, kind, oid = header.split()
            yield mode, kind, oid, path


def _entry(repo, treeish, path):
    matches = [entry for entry in _entries(repo, treeish, f":(literal){path}") if entry[3] == path]
    return matches[0][:3] if matches else None


def _blob(repo, oid, label):
    if int(git.output(repo, "cat-file", "-s", oid)) > MAX_FILE_BYTES:
        raise ValueError(f"{label} exceeds {MAX_FILE_BYTES} bytes.")
    try:
        return git.execute(repo, "cat-file", "blob", oid, text=False).stdout.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"{label} must use UTF-8.") from error


def _unique_keys(pairs):
    keys = [key for key, _ in pairs]
    duplicate = next((key for index, key in enumerate(keys) if key in keys[:index]), None)
    if duplicate is not None:
        raise ValueError(f"duplicate key {_shown(duplicate)}")
    return dict(pairs)


def _manifest(repo, commit):
    entry = _entry(repo, commit, MANIFEST)
    if entry is None:
        return {}
    mode, kind, oid = entry
    if kind != "blob" or mode not in _FILE_MODES:
        raise ValueError("The manifest must be a regular file.")
    text = _blob(repo, oid, "The manifest")
    try:
        data = json.loads(text, object_pairs_hook=_unique_keys)
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSON at line {error.lineno}, column {error.colno}.") from error
    except (ValueError, RecursionError) as error:
        raise ValueError(f"Invalid manifest: {error}.") from error
    if not isinstance(data, dict):
        raise ValueError("The manifest must be a JSON object of project seats.")
    return data


def _check_seat(seat, entry, bundled):
    if not isinstance(seat, str) or len(seat) > MAX_ID_LENGTH or not _SEAT.fullmatch(seat):
        raise ValueError(f"Seat {_shown(seat)}: use PROJ- followed by lowercase letters, digits and single hyphens.")
    if not isinstance(entry, dict):
        raise ValueError(f"{seat}: describe the seat as a JSON object.")
    if unknown := sorted(set(entry) - set(FIELDS)):
        raise ValueError(f"{seat}: unknown field {_shown(unknown[0])}.")
    if missing := [field for field in FIELDS if field not in entry]:
        raise ValueError(f"{seat}: missing field {missing[0]!r}.")
    title = entry["title"]
    if (not isinstance(title, str) or not 1 <= len(title) <= MAX_TITLE_LENGTH or title != title.strip()
            or not title.isprintable()):
        raise ValueError(f"{seat}: title must be 1–{MAX_TITLE_LENGTH} printable characters without outer spaces.")
    if not isinstance(entry["reports_to"], str) or entry["reports_to"] not in bundled:
        raise ValueError(f"{seat}: reports_to must name a bundled roster seat.")
    request = entry["request"]
    if not studio_plan.identifier(request) or len(request) > MAX_ID_LENGTH:
        raise ValueError(f"{seat}: request must be a case ID of letters, digits, dots, underscores or hyphens.")
    if entry["approved_by"] != APPROVER:
        raise ValueError(f"{seat}: approved_by must be {APPROVER}, the CTO.")
    skills = entry["skills"]
    if not isinstance(skills, dict) or not skills:
        raise ValueError(f"{seat}: skills must map at least one skill name to its Git tree ID.")
    for name, tree in skills.items():
        if len(name) > MAX_ID_LENGTH or not _SKILL.fullmatch(name):
            raise ValueError(f"{seat}: skill {_shown(name)} must use lowercase letters, digits and single hyphens.")
        if not isinstance(tree, str) or not _TREE.fullmatch(tree):
            raise ValueError(f"{seat}: skill {name} needs the full Git tree ID from git write-tree, not {_shown(tree)}.")


def _scalar(value, key):
    """Read a one-line plain, single-quoted or double-quoted YAML value."""
    if value[:1] in {"|", ">"}:
        raise ValueError(f"write the frontmatter {key} on one line")
    if value[:1] not in {'"', "'"}:
        return re.split(r"\s+#", value, maxsplit=1)[0].strip()
    parsed, end = None, None
    if value[0] == '"':
        try:
            parsed, end = json.JSONDecoder().raw_decode(value)
        except ValueError:
            pass
    else:
        characters, index = [], 1
        while index < len(value):
            if value[index] == "'" and value[index + 1:index + 2] == "'":
                characters.append("'")
                index += 2
            elif value[index] == "'":
                parsed, end = "".join(characters), index + 1
                break
            else:
                characters.append(value[index])
                index += 1
    rest = value[end:].strip() if end is not None else None
    if not isinstance(parsed, str) or (rest and not rest.startswith("#")):
        raise ValueError(f"use a one-line quoted or plain frontmatter {key}")
    return parsed


def _frontmatter(text):
    """Read the name and description from a SKILL.md YAML frontmatter block."""
    lines = text.removeprefix("\ufeff").splitlines()
    if not lines or lines[0].rstrip() != "---":
        raise ValueError("SKILL.md must start with YAML frontmatter")
    end = next((index for index in range(1, len(lines)) if lines[index].rstrip() == "---"), None)
    if end is None:
        raise ValueError("SKILL.md frontmatter is not closed")
    fields = {}
    current = None
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0] in " \t":
            if current in {"name", "description"}:
                raise ValueError(f"write the frontmatter {current} on one line")
            continue
        current, separator, value = (part.strip() for part in line.partition(":"))
        if not separator:
            raise ValueError("SKILL.md frontmatter must contain key: value lines")
        if current in {"name", "description"}:
            if current in fields:
                raise ValueError(f"SKILL.md frontmatter repeats {current}")
            fields[current] = _scalar(value, current)
    return fields


def bundle_problem(repo, tree, name):
    """Return why a skill tree cannot be assigned, or None."""
    skill = None
    for mode, kind, oid, path in _entries(repo, tree, recursive=True):
        if mode == "120000":
            return f"{path} is a symbolic link"
        if kind == "commit":
            return f"{path} is a submodule"
        if path == "SKILL.md":
            skill = (mode, oid)
    if skill is None or skill[0] not in _FILE_MODES:
        return "SKILL.md is missing"
    try:
        fields = _frontmatter(_blob(repo, skill[1], "SKILL.md"))
    except ValueError as error:
        return str(error)
    if fields.get("name") != name:
        return f"SKILL.md names {_shown(fields.get('name', ''))}; use the directory name {name!r}"
    if not fields.get("description", "").strip():
        return "SKILL.md needs a description"
    return None


def _approved_seats(repo, commit, bundled):
    seats = {}
    trees = {}
    for seat, entry in _manifest(repo, commit).items():
        _check_seat(seat, entry, bundled)
        for name, approved in entry["skills"].items():
            if name not in trees:
                found = _entry(repo, commit, f"{SKILLS}/{name}")
                if found is None or found[1] != "tree":
                    trees[name] = (None, f"{SKILLS}/{name} is not a directory at this revision")
                else:
                    trees[name] = (found[2], bundle_problem(repo, found[2], name))
            tree, problem = trees[name]
            if tree is not None and tree != approved:
                raise ValueError(f"{seat}: approved tree {approved} for {name} does not match {tree} at this "
                                 "revision. Record an updated approval.")
            if problem:
                raise ValueError(f"{seat}: {SKILLS}/{name}: {problem}.")
        seats[seat] = entry
    return seats


def _load(repo, commit, bundled):
    try:
        return _approved_seats(repo, commit, bundled)
    except ValueError as error:
        raise ValueError(f"{MANIFEST} at {commit[:12]}: {error}") from error


def roster(repo, commit):
    """Return the bundled roster with the project seats approved at a commit."""
    combined = bundled_roster()
    for seat, entry in _load(repo, commit, combined).items():
        combined[seat] = {
            "title": entry["title"], "department": DEPARTMENT, "skill": None,
            "reports_to": entry["reports_to"], "request": entry["request"],
            "approved_by": entry["approved_by"], "skills": dict(entry["skills"]),
        }
    return combined


def uses_project_seats(tasks):
    return isinstance(tasks, list) and any(
        isinstance(task, dict) and isinstance(task.get(field), str) and task[field].startswith("PROJ-")
        for task in tasks for field in ("seat", "monitor", "reviewer")
    )


def plan_roster(repo, commit, tasks):
    """Read the manifest only for plans that name a project seat."""
    return roster(repo, commit) if uses_project_seats(tasks) else bundled_roster()


def assignment(seat, entry):
    return {"seat": seat, "title": entry["title"], "request": entry["request"], "skills": dict(entry["skills"])}


def protected_paths(roster, seats):
    """Return the manifest and the approved bundles that assigned project seats load from the base."""
    return [MANIFEST, *sorted({f"{SKILLS}/{name}" for seat in seats for name in roster[seat]["skills"]})]


def listing(repo, ref="HEAD"):
    root, _ = git.layout(repo)
    commit = git.commit_id(root, ref)
    bundled = bundled_roster()
    seats = _load(root, commit, bundled)
    bundles = {}
    for _, kind, tree, path in _entries(root, commit, f":(literal){SKILLS}/"):
        if kind != "tree":
            continue
        name = PurePosixPath(path).name
        pinned = sorted(seat for seat, entry in seats.items() if name in entry["skills"])
        problem = None
        if not pinned:
            valid_name = len(name) <= MAX_ID_LENGTH and _SKILL.fullmatch(name)
            problem = bundle_problem(root, tree, name) if valid_name else "the directory name is not a valid skill name"
        bundles[name] = {"tree": tree, "seats": pinned, "valid": problem is None}
        if problem:
            bundles[name]["problem"] = problem
    return {
        "ref": commit,
        "bundled_seats": len(bundled),
        "project_seats": len(seats),
        "combined_seats": len(bundled) + len(seats),
        "seats": seats,
        "bundles": bundles,
    }


def verify_checkout(path, skills):
    """Confirm the task checkout holds each approved skill tree without local changes."""
    for name, tree in sorted(skills.items()):
        bundle = f"{SKILLS}/{name}"
        found = _entry(path, "HEAD", bundle)
        if found is None or found[1:] != ("tree", tree):
            raise RuntimeError(f"{bundle} in the assigned checkout does not match approved tree {tree}. "
                               "The checkout was preserved.")
        changes = git.execute(path, "status", "--porcelain", "-z", "--untracked-files=all", "--",
                              f":(literal){bundle}", text=False).stdout
        if changes:
            changed = changes.split(b"\0", 1)[0][3:].decode("utf-8", "replace")
            raise RuntimeError(f"{bundle} has local changes in the assigned checkout ({changed}). "
                               "The checkout was preserved.")
