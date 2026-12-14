"""Preflight removal of an owned, inactive checkout on its recorded revision."""

import os
from pathlib import Path
import stat
import subprocess
import sys

from . import git


def checkout_in_use(path):
    """Detect a local shell or worker whose current directory is in the checkout."""
    if sys.platform != "linux":
        return False
    path = Path(path)
    uid = os.geteuid()
    for process in Path("/proc").iterdir():
        if not process.name.isdecimal():
            continue
        try:
            if process.stat().st_uid != uid:
                continue
            cwd = Path(os.readlink(process / "cwd"))
        except OSError:
            continue
        if cwd.is_relative_to(path):
            return True
    return False


def safe_checkout(repo, path, identity, sha, branch=None, *, candidate_probe=None):
    """Return a retention reason, or None if Git can try unforced removal.

    A candidate probe can collect a file category for a separate checkout.
    A dirty checkout still returns a retention reason in every mode.
    The caller verifies integration, worker liveness, and the applicable cleanup gate and reservation.
    """
    if not identity:
        return "The run did not record checkout ownership."
    path = Path(path)
    try:
        if not path.is_absolute() or path.resolve(strict=True) != path:
            return "The checkout path is not canonical."
        root, common = git.layout(repo)
        if root.is_relative_to(path) or Path.cwd().resolve().is_relative_to(path):
            return "The checkout is in use by this command."
        entry = git.worktrees(root).get(path)
        if not entry or Path(entry["worktree"]) != path:
            return "Git does not register the expected checkout path."
        if "locked" in entry or "prunable" in entry:
            return "Git reports a locked or incomplete checkout."
        current = git.checkout_identity(path)
        if current != identity or Path(current["git_dir"]).parent != common / "worktrees":
            return "The registered checkout identity has changed."
        same_branch = entry.get("branch") == f"refs/heads/{branch}" if branch else "detached" in entry
        if entry.get("HEAD") != sha or not same_branch:
            return "The checkout is on a different branch or commit."
        for record in git.execute(path, "ls-files", "-v", "-z", text=False).stdout.split(b"\0"):
            if record.startswith(b"S ") or record[:1].islower():
                return "Index flags can hide working tree changes."
        for record in git.execute(path, "ls-files", "--stage", "-z", text=False).stdout.split(b"\0"):
            if record.startswith(b"160000 "):
                submodule = path / os.fsdecode(record.partition(b"\t")[2])
                if submodule.is_symlink() or (submodule.is_dir() and any(submodule.iterdir())):
                    return "The checkout contains submodule data."
        changes = git.execute(
            path, "--no-optional-locks", "status", "--porcelain", "-z", "--untracked-files=all",
            "--ignored=matching", "--ignore-submodules=none", text=False,
        ).stdout
        if git.head(path) != sha:
            return "The checkout revision changed during verification."
        if changes:
            if candidate_probe is None:
                return "The checkout contains changed, untracked, or ignored files."
            # Classify only after all ownership checks. Never trust or import cached bytecode.
            rows = changes.rstrip(b"\0").split(b"\0")
            if not all(row.startswith((b"!! ", b"?? ")) for row in rows):
                candidate_probe["blocker"] = "modified"
            elif any(row.startswith(b"?? ") for row in rows):
                candidate_probe["blocker"] = "untracked"
            elif all(row[3:].split(b"/")[-2:] == [b"__pycache__", b""] for row in rows):
                candidate_probe["blocker"] = "ignored_cache"
            else:
                candidate_probe["blocker"] = "ignored"
            return "The checkout contains changed, untracked, or ignored files."
    except FileNotFoundError:
        return "The recorded checkout or its metadata is missing."
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return "The checkout could not be verified for safe removal."
    return None


def _retirement_paths(path):
    path = Path(path)
    folder = path.parent / ".awo-retained" / path.name
    return folder, folder / "registered", folder / "files"


def _exists(path):
    return path.exists() or path.is_symlink()


def _private_directory(path, device):
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077
            or info.st_dev != device or path.resolve(strict=True) != path):
        raise RuntimeError("The retirement location is not a private directory on the checkout filesystem.")


def _same_directory(path, identity):
    try:
        current = path.lstat()
        return (stat.S_ISDIR(current.st_mode) and path.resolve(strict=True) == path
                and (current.st_dev, current.st_ino) == (identity["device"], identity["inode"]))
    except (OSError, KeyError, RuntimeError, TypeError):
        return False


def _pointer(path):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as pointer:
        if not stat.S_ISREG(os.fstat(pointer.fileno()).st_mode):
            raise RuntimeError("The Git metadata pointer is not a regular file.")
        return os.fsdecode(pointer.read(8192).rstrip(b"\n"))


def _same_checkout_files(path, identity):
    if not _same_directory(path, identity):
        return False
    try:
        prefix = "gitdir: "
        original = path / ".git"
        saved = path.parent / "git-pointer"
        if _exists(original) and _exists(saved):
            return False
        link = _pointer(saved if _exists(saved) else original)
        # A relative Git pointer is still interpreted from its original parent.
        return link.startswith(prefix) and (path / link.removeprefix(prefix)).resolve() == Path(identity["git_dir"])
    except (OSError, KeyError, RuntimeError, TypeError):
        return False


def retirement_started(path, identity):
    """Detect an owned checkout relocated during a prior cleanup attempt."""
    _, registered, retained = _retirement_paths(path)
    return _same_directory(registered, identity) or _same_directory(retained, identity)


def retained_checkout(path, identity):
    """Return the identified archive path, even before Git unregisters an interrupted retirement."""
    _, _, retained = _retirement_paths(path)
    return retained if _same_checkout_files(retained, identity) else None


def _unregister(repo, folder, registered, identity):
    admin = Path(identity["git_dir"])
    entry = git.worktrees(repo).get(registered)
    if entry is None:
        # Git can assign this admin directory name to a different checkout after removal.
        if _exists(admin) and (admin / _pointer(admin / "gitdir")).resolve() == registered / ".git":
            raise RuntimeError("The retired checkout has an unexpected Git registration.")
        return
    info = admin.lstat()
    if (Path(entry["worktree"]) != registered or "prunable" not in entry or "locked" in entry
            or (info.st_dev, info.st_ino) != (identity["git_device"], identity["git_inode"])
            or (admin / _pointer(admin / "gitdir")).resolve() != registered / ".git"):
        raise RuntimeError("Git does not register the expected empty retirement path.")
    # Only the retired bytes may receive late writes through already open file descriptors.
    # Prevent ordinary processes from recreating the Git removal target during the command.
    folder.chmod(0o500)
    try:
        if _exists(registered):
            raise RuntimeError("The retirement path was recreated before unregistering Git.")
        git.remove_checkout(repo, registered)
    finally:
        folder.chmod(0o700)


def retire_checkout(repo, path, identity):
    """Close the Git registration and keep all checkout bytes in a private local archive."""
    path = Path(path)
    folder, registered, retained = _retirement_paths(path)
    if not identity or not path.is_absolute() or path.parent.resolve(strict=True) != path.parent:
        raise RuntimeError("The original checkout has no canonical retirement location.")
    if _exists(path):
        if _exists(registered) or _exists(retained) or git.checkout_identity(path) != identity:
            raise RuntimeError("The original checkout or its retirement location has changed.")
        _private_directory(folder.parent, identity["device"])
        _private_directory(folder, identity["device"])
        git.move_checkout(repo, path, registered)
    else:
        if not retirement_started(path, identity):
            raise RuntimeError("The checkout has no verified retirement data.")
        _private_directory(folder.parent, identity["device"])
        _private_directory(folder, identity["device"])
    if _exists(registered):
        if _exists(retained) or not _same_checkout_files(registered, identity):
            raise RuntimeError("The relocated checkout does not match its original Git registration.")
        if checkout_in_use(registered):
            raise RuntimeError("A local process still uses the relocated checkout.")
        pointer = registered / ".git"
        if _exists(pointer):
            if git.checkout_identity(registered) != identity or registered not in git.worktrees(repo):
                raise RuntimeError("The relocated checkout does not match its original Git registration.")
            # Save the original pointer bytes before the checkout becomes an archive.
            pointer.rename(folder / "git-pointer")
        registered.rename(retained)
    if not _same_checkout_files(retained, identity):
        raise RuntimeError("The retained checkout data could not be verified.")
    pointer = retained / ".git"
    if _exists(pointer):
        # Resume archives created before retirement detached Git metadata.
        pointer.rename(folder / "git-pointer")
    _unregister(repo, folder, registered, identity)
    return retained
