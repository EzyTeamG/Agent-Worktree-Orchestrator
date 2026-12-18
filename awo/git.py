"""Git operations for isolated task checkouts and a single candidate ref."""

import fcntl
from hashlib import sha256
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys

from . import worktree_slots


class CommitRejected(RuntimeError):
    """Git rejected a commit. The checkout is retained for correction and retry."""


class IntegrationConflict(RuntimeError):
    """Git reported a merge conflict while building the candidate."""


def execute(repo, *args, check=True, text=True, input_data=None):
    env = os.environ.copy()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"):
        env.pop(key, None)
    env["GIT_TERMINAL_PROMPT"] = "0"
    result = subprocess.run(
        ["git", "-C", str(repo), *args], text=text,
        capture_output=True, timeout=120, env=env, input=input_data,
    )
    if check and result.returncode:
        raise RuntimeError(f"Git {args[0]} failed: {os.fsdecode(result.stderr).strip()}")
    return result


def output(repo, *args):
    return os.fsdecode(execute(repo, *args, text=False).stdout.removesuffix(b"\n"))


def layout(repo):
    root = Path(output(repo, "rev-parse", "--show-toplevel")).resolve()
    common = Path(output(root, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    return root, common


def version(repo):
    match = re.search(r"git version (\d+)\.(\d+)(?:\.(\d+))?", output(repo, "--version"))
    return tuple(int(part or 0) for part in match.groups()) if match else (0, 0, 0)


def legacy_checkout_parent(root, common):
    # Normal linked checkouts share the parent of the primary repository as well as its registry.
    primary_parent = common.parent.parent if common.name == ".git" else root.parent
    identity = sha256(os.fsencode(common)).hexdigest()[:12]
    return primary_parent / f".awo-worktrees-{identity}"


PROJECT_WORKTREES = ".awo/worktrees"


def checkout_placement(repo, common, run):
    primary, entry = next(iter(worktrees(repo).items()))
    if "bare" in entry:
        return "legacy", legacy_checkout_parent(repo, common) / run
    return "project", primary / PROJECT_WORKTREES / run


def verify_project_worktrees(repo, run_path, base):
    primary = primary_checkout(repo)
    parent = primary / PROJECT_WORKTREES
    if run_path.parent != parent or run_path.resolve() != run_path:
        raise ValueError(f"Invalid or linked AWO worktree path: {run_path}")
    for folder in (parent.parent, parent):
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            raise ValueError(f"AWO worktree storage requires a real directory: {folder}")

    verify_untracked_storage(primary, PROJECT_WORKTREES, base)


def verify_untracked_storage(primary, directory, base):
    indexed = output(primary, "ls-files", "-z", "--", ":(literal).awo").split("\0")
    if any(path in {".awo", directory} or path.startswith(directory + "/") for path in indexed):
        raise ValueError(f"The project index tracks files at {directory} or its parent.")
    if base is None:
        return  # An unborn checkout has only an index to validate.
    base_awo = output(primary, "ls-tree", base, "--", ".awo")
    if ((base_awo and not base_awo.startswith("040000 tree "))
            or output(primary, "ls-tree", base, "--", directory)):
        raise ValueError(f"The selected base tracks files at {directory} or uses a non-directory .awo.")


def _storage_ignored(primary, directory):
    result = execute(primary, "check-ignore", "--quiet", "--no-index", "--", f"{directory}/", check=False)
    if result.returncode not in (0, 1):
        raise RuntimeError(f"Git could not check the /{directory}/ exclusion. {result.stderr.strip()}")
    return result.returncode == 0


def ignore_project_worktrees(repo, common):
    ignore_local_storage(primary_checkout(repo), common, PROJECT_WORKTREES)


def ignore_local_storage(primary, common, directory):
    """Keep generated storage out of the primary index using a repository-local rule."""
    if _storage_ignored(primary, directory):
        return
    info = common / "info"
    info.mkdir(exist_ok=True)
    if info.resolve() != info:
        raise ValueError("Git's info directory is a symbolic link.")
    exclude = info / "exclude"
    flags = os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(exclude, flags, 0o666), "a+b") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise ValueError("Git's local exclude path must be a regular file.")
        fcntl.flock(file, fcntl.LOCK_EX)
        if not _storage_ignored(primary, directory):
            rule = f"/{directory}/".encode()
            file.seek(0)
            rules = file.read()
            if rule not in rules.splitlines():
                if rules and not rules.endswith(b"\n"):
                    file.write(b"\n")
                file.write(rule + b"\n")
                file.flush()
    if not _storage_ignored(primary, directory):
        raise ValueError(f"Git does not ignore /{directory}/. Check the project's ignore rules.")


def commit_id(repo, revision):
    return output(repo, "rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}")


def head(repo):
    return commit_id(repo, "HEAD")


def valid_branch(repo, branch):
    output(repo, "check-ref-format", f"refs/heads/{branch}")


def ref_value(repo, branch):
    result = execute(repo, "show-ref", "--verify", "--hash", f"refs/heads/{branch}", check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def update_branch(repo, branch, new, old):
    output(repo, "update-ref", f"refs/heads/{branch}", new, old or "0" * len(new))


def worktrees(repo):
    data = os.fsdecode(execute(repo, "worktree", "list", "--porcelain", "-z", text=False).stdout)
    entries = {}
    for record in data.split("\0\0"):
        fields = dict(line.partition(" ")[::2] for line in record.split("\0") if line)
        if "worktree" in fields:
            entries[Path(fields["worktree"]).resolve()] = fields
    return entries


def primary_checkout(repo):
    primary, entry = next(iter(worktrees(repo).items()))
    return primary if "bare" not in entry else layout(repo)[0]


def ensure_checkout(repo, path, sha, branch=None):
    """Ensure the expected checkout exists and report a new registration."""
    if path.resolve() != path:
        raise RuntimeError(f"Refusing to create or reuse a noncanonical checkout path: {path}")
    entry = worktrees(repo).get(path)
    if entry:
        if branch is not None and entry.get("branch") != f"refs/heads/{branch}":
            raise RuntimeError(f"Checkout is assigned to another branch: {path}")
        if branch is None and "detached" not in entry:
            raise RuntimeError(f"Expected a dedicated detached QA checkout: {path}")
        if not path.is_dir():
            raise RuntimeError(f"Registered checkout is unavailable: {path}")
        return False
    if path.exists() or path.is_symlink():
        raise RuntimeError(f"Checkout path already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if branch is None:
        output(repo, "worktree", "add", "--detach", str(path), sha)
    else:
        previous = ref_value(repo, branch)
        if previous and previous != sha:
            raise RuntimeError(f"Existing branch does not match the recorded start: {branch}")
        if previous:
            output(repo, "worktree", "add", str(path), branch)
        else:
            output(repo, "worktree", "add", "-b", branch, str(path), sha)
    return True


def checkout_identity(path):
    """Capture the identity of a canonical linked checkout and its Git metadata."""
    path = Path(path)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise RuntimeError("The checkout path is not canonical.")
    if not stat.S_ISREG((path / ".git").lstat().st_mode):
        raise RuntimeError("The checkout does not have a linked Git metadata file.")
    root, common = layout(path)
    admin = Path(output(path, "rev-parse", "--absolute-git-dir"))
    if root != path or admin.parent != common / "worktrees" or admin.resolve(strict=True) != admin:
        raise RuntimeError("Git did not return the expected linked checkout metadata.")
    folder_stat = path.stat()
    admin_stat = admin.stat()
    return {
        "device": folder_stat.st_dev, "inode": folder_stat.st_ino, "git_dir": str(admin),
        "git_device": admin_stat.st_dev, "git_inode": admin_stat.st_ino,
    }


def remove_checkout(repo, path):
    """Remove a checked linked checkout without forcing Git or deleting its branch."""
    output(repo, "worktree", "remove", "--", str(path))


def move_checkout(repo, path, target):
    """Move a linked checkout and update its Git registration."""
    output(repo, "worktree", "move", "--", str(path), str(target))


def status(repo):
    return execute(repo, "status", "--porcelain", "-z", "--untracked-files=all", text=False).stdout


def checkout_candidate(path, sha):
    if status(path):
        raise RuntimeError(f"QA checkout contains changes: {path}")
    if head(path) != sha:
        output(path, "checkout", "--detach", "--no-overwrite-ignore", sha)


def changed_paths(path, base):
    tracked = execute(path, "diff", "--name-only", "--no-renames", "-z", base, "--", text=False).stdout
    untracked = execute(path, "ls-files", "--others", "--exclude-standard", "-z", text=False).stdout
    committed = execute(path, "log", "--format=", "--name-only", "--no-renames", "-m", "-z", f"{base}..HEAD", "--", text=False).stdout
    return sorted(os.fsdecode(file) for file in set((tracked + untracked + committed).split(b"\0")) if file)


def stage_result(path, base, branch, allowed, task):
    if output(path, "symbolic-ref", "--short", "HEAD") != branch:
        raise RuntimeError("The worker switched away from its assigned branch.")
    if execute(path, "merge-base", "--is-ancestor", base, "HEAD", check=False).returncode:
        raise RuntimeError("The worker rewrote the assigned base history.")
    owned = [PurePosixPath(value) for value in allowed]
    def verify_ownership():
        for file in changed_paths(path, base):
            rel = PurePosixPath(file)
            if not any(p == rel or p in rel.parents for p in owned):
                raise RuntimeError(f"Worker modified a path outside its assignment: {file}")

    verify_ownership()
    if status(path):
        output(path, "add", "-A", "--")
        if execute(path, "diff", "--cached", "--quiet", check=False).returncode == 1:
            commit(path, f"AWO task {task}")
        verify_ownership()
    if status(path):
        raise RuntimeError("Uncommitted changes remain after collecting task output.")
    return head(path)


def commit(path, message):
    result = execute(path, "commit", "-m", message, check=False)
    if result.returncode:
        branch = output(path, "symbolic-ref", "--short", "HEAD")
        detail = "\n".join(part.strip() for part in (result.stderr, result.stdout) if part.strip())
        raise CommitRejected(f"Git rejected commit on {branch}: {detail or result.returncode}")


def plan_merge(repo, before, proposed, task):
    if before == proposed or execute(repo, "merge-base", "--is-ancestor", proposed, before, check=False).returncode == 0:
        return {"after": before}
    if execute(repo, "merge-base", "--is-ancestor", before, proposed, check=False).returncode == 0:
        return {"after": proposed}
    result = execute(repo, "merge-tree", "--write-tree", before, proposed, check=False)
    if result.returncode == 1:
        raise IntegrationConflict(f"Cannot integrate {task} cleanly. Both branches are preserved.")
    if result.returncode:
        raise RuntimeError(f"Git merge-tree failed for {task}: {result.stderr.strip() or result.returncode}")
    return {"tree": result.stdout.splitlines()[0], "proposed": proposed, "message": f"Integrate AWO task {task}"}


def apply_merge(path, branch, operation):
    """Create or reconcile a journaled merge on the actual destination branch."""
    before, proposed = operation["before"], operation["proposed"]
    if output(path, "symbolic-ref", "--short", "HEAD") != branch:
        raise RuntimeError(f"Expected the checkout to be on {branch}.")
    if head(path) == before:
        merge_head = execute(path, "rev-parse", "--verify", "MERGE_HEAD", check=False)
        if merge_head.returncode:
            if status(path):
                raise RuntimeError(f"Checkout has changes before merging on {branch}.")
            output(path, "merge", "--no-ff", "--no-commit", "--no-edit", "--no-overwrite-ignore", proposed)
        elif merge_head.stdout.strip() != proposed:
            raise RuntimeError(f"An unexpected merge is in progress on {branch}.")
        unstaged = execute(path, "diff", "--quiet", check=False)
        untracked = output(path, "ls-files", "--others", "--exclude-standard")
        if output(path, "write-tree") != operation["tree"] or unstaged.returncode or untracked:
            raise RuntimeError(f"Merge contents differ from the reviewed tree on {branch}.")
        commit(path, operation["message"])
    return reconcile_merge(path, branch, operation)


def reconcile_merge(repo, branch, operation):
    sha = ref_value(repo, branch)
    if sha is None:
        raise RuntimeError(f"The destination branch {branch} is missing.")
    info = output(repo, "show", "-s", "--format=%T%n%P", sha)
    expected = f"{operation['tree']}\n{operation['before']} {operation['proposed']}"
    if info != expected:
        raise RuntimeError(f"The merge commit on {branch} does not match the recorded tree and parents.")
    return sha


def reservation(repo, verb, *args):
    import json

    result = subprocess.run(
        [sys.executable, "-B", worktree_slots.__file__, "--repo", str(repo), verb, *args],
        capture_output=True, text=True, timeout=30,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout)
