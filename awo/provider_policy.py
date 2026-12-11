"""Select worker providers using lead context and explicit run authorization."""

import os
from pathlib import Path
import shutil

from scripts.studio_plan import is_qa

from .config import PROVIDERS, WORKER_PROVIDERS


def detect_lead_provider(explicit=None, *, environ=None):
    """Return a lead provider when the current client can be identified."""
    if explicit is not None and explicit not in PROVIDERS:
        raise ValueError("Lead provider must be codex or claude.")
    if environ is None:
        environ = os.environ
    codex = bool(environ.get("CODEX_SESSION_ID") or environ.get("CODEX_THREAD_ID"))
    claude = environ.get("CLAUDECODE") == "1"
    if codex and claude:
        if explicit is not None:
            return explicit
        raise ValueError("Both Codex and Claude Code session markers are set. Specify --lead-provider.")
    detected = "codex" if codex else "claude" if claude else None
    if explicit is not None and detected is not None and explicit != detected:
        raise ValueError(f"--lead-provider {explicit} conflicts with the detected {detected} session.")
    return detected or explicit


def default_worker(preference, lead_provider, default):
    if preference in PROVIDERS:
        return preference
    return lead_provider or default


def resolve_worker_cli(requested, agents, backend, root, *, pinned=None):
    """Resolve a local executable before launch. Repairs reuse the run's original routing."""
    provider = requested if pinned is None else pinned.get(requested, requested)
    fallback = agents.get("fallback_provider", "none")
    candidates = [provider]
    if pinned is None and fallback in PROVIDERS and fallback != provider:
        candidates.append(fallback)
    for provider in candidates:
        binary = agents[f"{provider}_bin"] if backend == "native" else provider
        if found := shutil.which(binary):
            executable = Path(found).resolve()
            if executable.is_relative_to(root):
                raise ValueError(f"Configure the {provider} coding CLI outside the target checkout.")
            return provider, binary, str(executable)
    return provider, binary, None


def resolve_worker_clis(plan, roster, providers, config, root, *, pinned=None):
    """Resolve each dispatched CLI once before selecting models or creating the run."""
    backend = config["execution"]["backend"]
    agents = config["agents"]
    if backend != "native" and agents.get("fallback_provider", "none") == "none":
        return providers, {}, {}

    selected = providers.copy()
    routes = {}
    executables = {}
    for task in plan["tasks"]:
        if task["mode"] != "worktree" or is_qa(task, roster):
            continue
        task_id = task["id"]
        requested = providers[task_id]
        if requested not in routes:
            chosen, binary, executable = resolve_worker_cli(requested, agents, backend, root, pinned=pinned)
            if executable is None:
                raise ValueError(f"{task_id}: unavailable coding CLI (requested {requested}, checked {binary}). "
                                 "Install the CLI or choose an available --worker-provider or --fallback-provider.")
            routes[requested] = chosen
            if backend == "native":
                executables[chosen] = executable
        selected[task_id] = routes[requested]
    fallbacks = {requested: chosen for requested, chosen in routes.items() if requested != chosen}
    return selected, executables, fallbacks


def validate_providers(plan, roster, default, *, lead_provider=None, allow_mixed_providers=False,
                       worker_provider="lead"):
    """Resolve every task's provider and authorize the set that can launch agents."""
    if lead_provider is not None and lead_provider not in PROVIDERS:
        raise ValueError("Lead provider must be codex or claude.")
    if default not in PROVIDERS:
        raise ValueError("Default provider must be codex or claude.")
    if type(allow_mixed_providers) is not bool:
        raise ValueError("Provider authorization must be an explicit boolean.")

    if worker_provider not in WORKER_PROVIDERS:
        raise ValueError("Invalid worker provider preference.")
    preferred = default_worker(worker_provider, lead_provider, default)
    mixed = allow_mixed_providers or worker_provider == "plan"
    selection = {}
    dispatched = set()
    for task in plan["tasks"]:
        provider = task.get("provider", preferred)
        if provider not in PROVIDERS:
            raise ValueError(f"{task['id']}: select Codex or Claude Code.")
        if task["mode"] == "worktree" and not is_qa(task, roster):
            if worker_provider in PROVIDERS and not mixed:
                provider = preferred
            dispatched.add(provider)
        selection[task["id"]] = provider

    if not mixed and (len(dispatched) > 1 or lead_provider and dispatched - {preferred}):
        raise ValueError("The plan uses providers outside the lead's single-provider run. "
                         "Use --allow-mixed-providers only for an explicitly authorized run.")
    return selection
