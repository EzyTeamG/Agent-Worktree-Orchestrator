"""Load and validate the public AWO configuration."""

from copy import deepcopy
import math
import os
from pathlib import Path
import re
import stat
import tomllib

from . import commit_policy, git
from .agents import valid_model_id


BACKENDS = ("native", "herdr", "auto")
PROVIDERS = ("codex", "claude")
WORKER_PROVIDERS = ("lead", *PROVIDERS, "plan")
FALLBACK_PROVIDERS = ("none", *PROVIDERS)
WORK_METHODS = ("auto", "direct", "plan", "verify", "project")
EXECUTABLE_FIELDS = ("agents.codex_bin", "agents.claude_bin", "herdr.binary")
ENGINEERING_MODEL_FIELDS = ("agents.codex_engineering_model", "agents.claude_engineering_model")
DEFAULTS = {
    "schema_version": 1,
    "execution": {"backend": "auto", "work_method": "auto"},
    "commit_policy": commit_policy.DEFAULTS,
    "agents": {
        "worker_provider": "lead", "fallback_provider": "none",
        "delegation_policy": "luna-medium",
        "default": "codex", "codex_bin": "codex", "claude_bin": "claude",
        "codex_engineering_model": "latest-luna", "claude_engineering_model": "sonnet",
    },
    "capacity": {
        "max_worktrees": 50, "initial_parallelism": 2, "min_free_disk_gib": 5,
        "min_free_memory_mib": 0, "max_checkout_disk_gib": 0,
    },
    "supervision": {
        "poll_seconds": 1,
        "timeout_seconds": 900,
        "max_transient_retries": 0,
        "outcome_retries": 1,
        "retry_backoff_seconds": 10,
    },
    "herdr": {"binary": "herdr", "startup_timeout_seconds": 30, "request_timeout_seconds": 5},
}


def user_config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    directory = Path(base).expanduser() if base else Path.home() / ".config"
    return directory / "awo" / "config.toml"


def _read_config(path: Path) -> dict:
    if path.is_symlink():
        raise ValueError(f"Config file must not be a symlink: {path}")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        descriptor = os.open(path, flags)
    except FileNotFoundError:
        return {}
    with os.fdopen(descriptor, "rb") as stream:
        mode = os.fstat(stream.fileno()).st_mode
        if not stat.S_ISREG(mode) or (os.name == "posix" and mode & stat.S_IWOTH):
            raise ValueError(f"Config file must be a regular file without world write access: {path}")
        try:
            return tomllib.load(stream)
        except (UnicodeError, tomllib.TOMLDecodeError) as error:
            line, column = getattr(error, "lineno", None), getattr(error, "colno", None)
            position = f" at line {line}, column {column}" if line is not None else ""
            raise ValueError(f"Invalid TOML in {path}{position}") from error


def _choice(value, choices):
    if value not in choices:
        raise ValueError(f"must be one of {', '.join(choices)}")
    return value


def _integer(value, minimum, maximum=None):
    if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
        bounds = f"between {minimum} and {maximum}" if maximum is not None else f"at least {minimum}"
        raise ValueError(f"must be an integer {bounds}")
    return value


def _number(value, *, allow_zero):
    if (type(value) not in (int, float)
            or (type(value) is float and not math.isfinite(value))
            or value < 0 or (not allow_zero and value == 0)):
        details = "nonnegative" if allow_zero else "positive"
        raise ValueError(f"must be a finite {details} number")
    return value


def _binary(value, directory):
    if not isinstance(value, str) or not value.strip() or any(ord(char) < 32 for char in value):
        raise ValueError("must be an executable name or path")
    if os.sep in value or (os.altsep and os.altsep in value) or value.startswith("~"):
        executable = Path(value).expanduser()
        return os.path.abspath(directory / executable)
    return value


def _validated(field, value, directory):
    if field.startswith("commit_policy."):
        return commit_policy.validate_setting(field.split(".", 1)[1], value)
    if field == "execution.backend":
        return _choice(value, BACKENDS)
    if field == "execution.work_method":
        return _choice(value, WORK_METHODS)
    if field == "agents.delegation_policy":
        return _choice(value, ("luna-medium", "configured"))
    if field == "agents.worker_provider":
        return _choice(value, WORKER_PROVIDERS)
    if field == "agents.fallback_provider":
        return _choice(value, FALLBACK_PROVIDERS)
    if field == "agents.default":
        return _choice(value, PROVIDERS)
    if field in ("agents.codex_bin", "agents.claude_bin", "herdr.binary"):
        return _binary(value, directory)
    if field in ENGINEERING_MODEL_FIELDS:
        if value == "latest-luna" and field != "agents.codex_engineering_model":
            raise ValueError("latest-luna is only a Codex selector")
        if value == "" or valid_model_id(value):
            return value
        raise ValueError("must be a provider model name, alias, or empty string")
    if field in ("capacity.max_worktrees", "capacity.initial_parallelism"):
        return _integer(value, 1, 50)
    if field == "supervision.outcome_retries":
        return _integer(value, 0, 1)
    if field == "supervision.max_transient_retries":
        return _integer(value, 0, 10)
    return _number(value, allow_zero=field in (
        "capacity.min_free_disk_gib", "capacity.min_free_memory_mib",
        "capacity.max_checkout_disk_gib", "supervision.retry_backoff_seconds",
    ))


def _known_key(key, allowed):
    if key not in allowed:
        label = repr(key) if re.fullmatch(r"[a-z][a-z0-9_]{0,63}", key) else "(redacted)"
        raise ValueError(f"Unknown config key {label}")


def _merge(config: dict, values: dict, source: Path, *, project=False):
    try:
        for section, table in values.items():
            _known_key(section, config)
            if section == "schema_version":
                if type(table) is not int or table != DEFAULTS["schema_version"]:
                    raise ValueError("schema_version must be 1")
                continue
            if section == "commit_policy" and not project:
                raise ValueError("commit_policy belongs in the project awo.toml")
            if not isinstance(table, dict):
                raise ValueError(f"{section} must be a table")
            for key, value in table.items():
                _known_key(key, config[section])
                field = f"{section}.{key}"
                if project and field in (*EXECUTABLE_FIELDS, *ENGINEERING_MODEL_FIELDS, "agents.delegation_policy"):
                    if value != DEFAULTS[section][key]:
                        raise ValueError(f"{field} overrides belong in the user configuration")
                    continue
                try:
                    config[section][key] = _validated(field, value, source.parent)
                except (ValueError, RuntimeError) as error:
                    raise ValueError(f"{field} {error}") from error
    except ValueError as error:
        raise ValueError(f"{source}: {error}") from error


def load_config(repo: Path, *, backend: str | None = None) -> dict:
    """Return a fresh config, applying user, project and explicit settings in order."""
    config = deepcopy(DEFAULTS)
    user = user_config_path()
    primary = git.primary_checkout(repo) if (repo / ".git").exists() else repo
    project = primary / "awo.toml"
    _merge(config, _read_config(user), user)
    _merge(config, _read_config(project), project, project=True)
    environment_backend = os.environ.get("AWO_BACKEND")
    if environment_backend is not None and backend is None:
        config["execution"]["backend"] = _choice(environment_backend, BACKENDS)
    if backend is not None:
        config["execution"]["backend"] = _choice(backend, BACKENDS)
    config["worker_session_policy"] = config["agents"]["delegation_policy"]
    return config


def project_commit_policy(repo):
    project = git.primary_checkout(repo) / "awo.toml"
    policy = _read_config(project)
    config = {"commit_policy": deepcopy(commit_policy.DEFAULTS)}
    if "commit_policy" in policy:
        _merge(config, {"commit_policy": policy["commit_policy"]}, project, project=True)
    return config["commit_policy"]
