"""Resolve branch names and check the target project's declared commit policy."""

from fnmatch import fnmatchcase
import os
from pathlib import Path

from . import git


DEFAULTS = {
    "worker_prefix": "awo",
    "candidate_prefix": "awo",
    "worker_branches": None,
    "candidate_branches": None,
}


def validate_setting(key, value):
    if key.endswith("_prefix"):
        if (not isinstance(value, str) or not value or value.startswith(("refs/", "-", "/"))
                or value.endswith("/") or any(char.isspace() for char in value)):
            raise ValueError("must be a Git branch prefix without leading or trailing slashes")
        return value
    if (not isinstance(value, list) or any(not isinstance(pattern, str) or not pattern
                                           or any(char.isspace() for char in pattern) for pattern in value)):
        raise ValueError("must be an array of nonempty branch patterns")
    return value


def worker_branch(config, run, task):
    return f"{config.get('commit_policy', DEFAULTS)['worker_prefix']}/{run}/{task}"


def branches(config, run, workers):
    return {
        "workers": {task: worker_branch(config, run, task) for task in workers},
        "candidate": f"{config.get('commit_policy', DEFAULTS)['candidate_prefix']}/{run}/integration",
    }


def assess(repo, config, planned):
    policy = config.get("commit_policy", DEFAULTS)
    declared = policy != DEFAULTS
    report = {"source": "awo.toml" if declared else "awo-default", "branches": planned, "conflicts": []}
    assignments = [("worker collection and dependency preparation", branch, policy["worker_branches"])
                   for branch in planned["workers"].values()]
    assignments.append(("candidate integration", planned["candidate"], policy["candidate_branches"]))
    for stage, branch, patterns in assignments:
        git.valid_branch(repo, branch)
        if patterns is not None and not any(fnmatchcase(branch, pattern) for pattern in patterns):
            report["conflicts"].append({"stage": stage, "branch": branch, "allowed": patterns})

    primary = git.primary_checkout(repo)
    hooks = {}
    for hook in ("pre-commit", "prepare-commit-msg", "commit-msg"):
        path = Path(git.output(primary, "rev-parse", "--path-format=absolute", "--git-path", f"hooks/{hook}"))
        if path.is_file() and os.access(path, os.X_OK):
            hooks[hook] = str(path)
    if hooks:
        report["hooks"] = hooks
        report["warning"] = ("Git hook compatibility is unverified. Git will run the active hooks "
                             "when each commit is created.")
    return report


def require_allowed(report):
    if report["conflicts"]:
        violations = "\n".join(
            f"{item['stage']}: {item['branch']} (allowed: {', '.join(item['allowed']) or 'none'})"
            for item in report["conflicts"]
        )
        raise ValueError(f"Commit policy conflict in {report['source']}. {violations}.")
