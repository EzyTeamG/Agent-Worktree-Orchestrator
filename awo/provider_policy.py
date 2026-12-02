"""Select worker providers using lead context and explicit run authorization."""

import os

from scripts.studio_plan import is_qa

from .config import PROVIDERS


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


def validate_providers(plan, roster, default, *, lead_provider=None, allow_mixed_providers=False):
    """Resolve every task's provider and authorize the set that can launch agents."""
    if lead_provider is not None and lead_provider not in PROVIDERS:
        raise ValueError("Lead provider must be codex or claude.")
    if default not in PROVIDERS:
        raise ValueError("Default provider must be codex or claude.")
    if type(allow_mixed_providers) is not bool:
        raise ValueError("Provider authorization must be an explicit boolean.")

    selection = {}
    dispatched = set()
    for task in plan["tasks"]:
        provider = task.get("provider", lead_provider or default)
        if provider not in PROVIDERS:
            raise ValueError(f"{task['id']}: select Codex or Claude Code.")
        selection[task["id"]] = provider
        if task["mode"] == "worktree" and not is_qa(task, roster):
            dispatched.add(provider)

    if not allow_mixed_providers and (len(dispatched) > 1 or lead_provider and dispatched - {lead_provider}):
        raise ValueError("The plan uses providers outside the lead's single-provider run. "
                         "Use --allow-mixed-providers only for an explicitly authorized run.")
    return selection
