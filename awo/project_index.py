"""CTO bootstrap and a project-local inventory of paths, without file contents."""

import os
from pathlib import Path, PurePosixPath

from . import git
from .project_memory import ProjectMemory
from .store import project_lock

EXCLUDED_DIRS = frozenset(
    {
        ".git",
        ".awo",
        ".venv",
        "venv",
        ".tox",
        "node_modules",
        "__pycache__",
        ".cache",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
    }
)
CREDENTIAL_NAMES = frozenset(
    {
        ".env",
        ".netrc",
        ".npmrc",
        ".pypirc",
        ".ssh",
        ".aws",
        "credentials",
        "credentials.json",
        "auth.json",
        ".git-credentials",
        ".gnupg",
        ".kube",
        "secrets",
        "secrets.json",
        "id_rsa",
        "id_ed25519",
    }
)


def excluded(name):
    lower = name.lower()
    return (
        lower in EXCLUDED_DIRS
        or lower in CREDENTIAL_NAMES
        or lower.startswith(".env.")
        or lower.endswith((".pem", ".key", ".p12", ".pfx"))
    )


def scan(root):
    paths = {}

    def fail(error):
        raise error

    for directory, directories, files in os.walk(root, followlinks=False, onerror=fail):
        parent = Path(directory)
        for name in directories[:]:
            if excluded(name):
                directories.remove(name)
                continue
            path = parent / name
            kind = "symlink" if path.is_symlink() else "directory"
            paths[os.fsencode(path.relative_to(root).as_posix())] = kind
            if kind == "symlink" or os.path.lexists(path / ".git"):
                directories.remove(name)
        for name in files:
            if excluded(name):
                continue
            path = parent / name
            if path.is_symlink() or path.is_file():
                paths[os.fsencode(path.relative_to(root).as_posix())] = (
                    "symlink" if path.is_symlink() else "file"
                )

    # Let Git handle repository, local and global ignore rules. Tracked paths
    # remain visible unless they match an explicit cache or credential exclusion.
    if paths:
        ignored = git.execute(
            root,
            "check-ignore",
            "-z",
            "--stdin",
            check=False,
            text=False,
            input_data=b"\0".join(paths) + b"\0",
        )
        if ignored.returncode not in (0, 1):
            raise RuntimeError(
                f"Cannot check ignored project paths: {os.fsdecode(ignored.stderr).strip()}"
            )
        ignored_paths = set(ignored.stdout.split(b"\0"))
        # Keep directory entries needed to locate tracked descendants in ignored trees.
        for path in paths.keys() - ignored_paths:
            parent = path.rpartition(b"/")[0]
            while parent:
                ignored_paths.discard(parent)
                parent = parent.rpartition(b"/")[0]
        for path in ignored_paths:
            paths.pop(path, None)
    return paths


def checkout_head(root):
    result = git.execute(root, "rev-parse", "--verify", "--quiet", "HEAD", check=False)
    if result.returncode == 1:
        return None
    if result.returncode:
        raise RuntimeError(f"Cannot read project HEAD: {result.stderr.strip()}")
    return result.stdout.strip()


def memory_for(repo):
    memory = ProjectMemory(repo)
    if memory.primary is None or repo.resolve() != memory.primary:
        raise ValueError("Use the primary project checkout to index project paths.")
    memory.verify(checkout_head(repo))
    return memory


def refresh(memory, db):
    root = memory.primary
    head = checkout_head(root)
    memory.verify(head)
    entries = scan(root)
    if head != checkout_head(root):
        raise RuntimeError(
            "Project HEAD changed during inventory. Retry on the current checkout."
        )

    # These optional tables are additive to the existing project memory schema.
    db.execute(
        "CREATE TABLE IF NOT EXISTS project_paths (path BLOB PRIMARY KEY, kind TEXT NOT NULL)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS project_index (id INTEGER PRIMARY KEY CHECK (id = 1), head TEXT)"
    )
    previous = {
        row["path"]: row["kind"]
        for row in db.execute("SELECT path, kind FROM project_paths")
    }
    added = entries.keys() - previous.keys()
    removed = previous.keys() - entries.keys()
    changed = {
        path
        for path in entries.keys() & previous.keys()
        if entries[path] != previous[path]
    }
    db.executemany(
        "DELETE FROM project_paths WHERE path = ?", ((path,) for path in removed)
    )
    db.executemany(
        "INSERT INTO project_paths (path, kind) VALUES (?, ?) "
        "ON CONFLICT(path) DO UPDATE SET kind = excluded.kind",
        ((path, entries[path]) for path in added | changed),
    )
    db.execute(
        "INSERT INTO project_index VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET head = excluded.head",
        (head,),
    )
    return {
        "head": head,
        "total": len(entries),
        "added": len(added),
        "removed": len(removed),
        "kind_changed": len(changed),
    }


def readme_text(root, goal):
    lines = [
        "# " + " ".join(root.name.split()),
        "",
        "## Project goal",
        "",
        (
            " ".join(goal.split())
            if goal
            else "Use the current task and project requirements to establish the goal."
        ),
        "",
        "## Project layout",
        "",
        "Query the live checkout inventory with `awo memory paths --repo .`.",
        "",
    ]
    for name in (
        "src",
        "app",
        "framework",
        "reference_model",
        "tests",
        "checkpoints",
        "reference_output",
        "output",
        "package.json",
        "pyproject.toml",
        "Makefile",
    ):
        if (root / name).exists() and not (root / name).is_symlink():
            lines.append(f"- `{name}`")
    lines.extend(
        [
            "",
            "## Verification",
            "",
            "Use the checks provided by the project or the current task. Record the commands actually verified.",
            "",
        ]
    )
    return "\n".join(lines)


def init(repo, goal=""):
    memory = memory_for(repo)
    root = memory.primary
    created = []
    with project_lock(memory.common, exclusive=True), memory.connect(write=True) as db:
        existing = {path.name.casefold() for path in root.iterdir()}
        readme_present = bool(
            existing
            & {"readme", "readme.md", "readme.rst", "readme.txt", "readme.adoc"}
        )
        drafts = {}
        if not readme_present:
            drafts["README.md"] = readme_text(root, goal)
        if "agents.md" not in existing:
            drafts["AGENTS.md"] = (
                "# Project instructions\n\n"
                "- Follow the current task and any applicable scoped project instructions.\n"
                "- Use the current checkout and `awo memory paths --repo .` to locate task files.\n"
                "- Keep assumptions separate from verified project behavior.\n"
                "- Record the actual checks and their outcomes in the handoff.\n"
            )
        for name, content in drafts.items():
            try:
                with (root / name).open("x", encoding="utf-8") as stream:
                    stream.write(content)
            except FileExistsError:
                continue
            created.append(name)
        result = refresh(memory, db)
    return {"created": created, "inventory": result}


def project_path(value):
    if not value:
        return b""
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or "\0" in value or not path.parts:
        raise ValueError("Use a checkout-relative project path.")
    return os.fsencode(path.as_posix())


def list_paths(repo, prefix="", after="", limit=100):
    if not 1 <= limit <= 1000:
        raise ValueError("Path limit must be between 1 and 1000.")
    prefix = project_path(prefix)
    try:
        cursor = bytes.fromhex(after)
    except ValueError as exc:
        raise ValueError("Pass the next_after cursor from the preceding page.") from exc
    memory = memory_for(repo)
    with memory.connect(write=True) as db:
        status = refresh(memory, db)
        if prefix:
            rows = db.execute(
                "SELECT path, kind FROM project_paths WHERE path > ? AND "
                "(path = ? OR substr(path, 1, ?) = ?) ORDER BY path LIMIT ?",
                (cursor, prefix, len(prefix) + 1, prefix + b"/", limit + 1),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT path, kind FROM project_paths WHERE path > ? ORDER BY path LIMIT ?",
                (cursor, limit + 1),
            ).fetchall()
    # Unix filenames can contain non-UTF8 bytes. Keep exact bytes in SQLite and
    # use a JSON-safe display only for those exceptional filenames.
    entries = [
        {
            "path": os.fsdecode(row["path"])
            .encode("utf-8", "backslashreplace")
            .decode("utf-8"),
            "kind": row["kind"],
        }
        for row in rows[:limit]
    ]
    return {
        "inventory": status,
        "paths": entries,
        "next_after": rows[limit - 1]["path"].hex() if len(rows) > limit else None,
    }
