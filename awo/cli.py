"""Command line interface for the Agent Worktree Orchestrator."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from .worktree_slots import git_output

from . import __version__
from .config import BACKENDS, FALLBACK_PROVIDERS, PROVIDERS, WORK_METHODS, WORKER_PROVIDERS, load_config
from .provider_policy import default_worker, detect_lead_provider, resolve_worker_cli


def _add_repo(parser):
    parser.add_argument("--repo", type=Path, default=Path("."), help="Path inside the Git worktree")


def _add_backend(parser):
    parser.add_argument("--backend", choices=BACKENDS, help="Override the configured execution backend")


def _add_worker_preferences(parser):
    parser.add_argument("--worker-provider", choices=WORKER_PROVIDERS,
                        help="Use the lead, a specific worker CLI, or the plan's provider assignments")
    parser.add_argument("--fallback-provider", choices=FALLBACK_PROVIDERS,
                        help="Use this alternative only if the requested worker CLI is missing")


def _run_config(repo, args):
    config = load_config(repo, backend=getattr(args, "backend", None))
    for key in ("worker_provider", "fallback_provider"):
        if (value := getattr(args, key)) is not None:
            config["agents"][key] = value
    if getattr(args, "work_method", None) is not None:
        config["execution"]["work_method"] = args.work_method
    return config


def _add_provider_policy(parser):
    _add_worker_preferences(parser)
    parser.add_argument("--work-method", choices=WORK_METHODS, help="Select the worker's approach to the task")
    parser.add_argument("--lead-provider", choices=PROVIDERS, help="Identify the CTO's provider explicitly")
    parser.add_argument("--allow-mixed-providers", action="store_true",
                        help="Authorize worker providers beyond the single-provider default")
    parser.add_argument("--inherit-full-access", action="store_true",
                        help="Authorize Native workers to inherit a verified fully privileged lead's permissions")


def _provider_policy(args):
    return {
        "lead_provider": detect_lead_provider(args.lead_provider),
        "allow_mixed_providers": args.allow_mixed_providers,
        "inherit_full_access": args.inherit_full_access,
    }


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="awo", description="Coordinate coding agents across Git worktrees.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    cto = commands.add_parser("cto", help="Record a lead decision or evidence checkpoint without provider calls")
    operations = cto.add_subparsers(dest="event", required=True)
    delegation = operations.add_parser("delegation-options", help="Show options to route lead delegation through AWO")
    _add_repo(delegation)
    delegation.add_argument("--provider", choices=PROVIDERS, required=True)
    init = operations.add_parser("init", help="Create missing project docs and index the checkout")
    _add_repo(init)
    init.add_argument("--goal", default="", help="Known project goal for a new README")
    environments = operations.add_parser("environments", help="Locate the Git checkout and compare runtime tools")
    _add_repo(environments)
    environments.add_argument("--tool", action="append", default=[], help="Additional command name to locate")
    environments.add_argument("--runtime-tools", type=json.loads, metavar="JSON",
                              help="Reported tool availability from a separate runtime, as a JSON object")
    for event in ("start", "show", "take", "decide", "reassess", "finish", "stop"):
        action = operations.add_parser(event)
        _add_repo(action)
        action.add_argument("--case", required=True)
        if event != "show":
            action.add_argument("--file", required=True, help="Checkpoint JSON, or - to read stdin")
        if event not in ("show", "start", "take", "decide"):
            action.add_argument("--expect-revision", type=int, required=True)

    doctor = commands.add_parser("doctor", help="Check local runtime requirements")
    _add_repo(doctor)
    _add_backend(doctor)
    _add_worker_preferences(doctor)
    doctor.add_argument("--lead-provider", choices=PROVIDERS, help="Identify the current CTO session")

    config = commands.add_parser("config", help="Inspect configuration")
    config_commands = config.add_subparsers(required=True)
    _add_repo(config_commands.add_parser("show", help="Show the effective configuration"))

    plan = commands.add_parser("plan", help="Work with orchestration plans")
    plan_commands = plan.add_subparsers(dest="plan_command", required=True)
    validate = plan_commands.add_parser("validate", help="Validate a JSON plan without running it")
    _add_repo(validate)
    _add_provider_policy(validate)
    validate.add_argument("--file", type=Path, required=True, help="JSON plan file")
    validate.add_argument("--workers", type=int, metavar="N", help="Override the plan's concurrent worker limit")

    export = plan_commands.add_parser("export", help="Read a run's goal, saved plan and revision")
    _add_repo(export)
    export.add_argument("--run", required=True, metavar="ID")

    repair = plan_commands.add_parser("repair", help="Preview or apply a revised goal and plan to an existing run")
    _add_repo(repair)
    repair.add_argument("--run", required=True, metavar="ID")
    repair.add_argument("--file", type=Path, required=True, help="Revised JSON plan file")
    repair.add_argument("--expect-revision", type=int, required=True, metavar="N", help="Revision from plan export")
    repair.add_argument("--apply", action="store_true", help="Apply at a supervisor checkpoint instead of previewing")

    report = commands.add_parser("outcome", help="Record the assigned Native worker outcome once")
    _add_repo(report)
    report.add_argument("result", choices=("completed", "waiting-input", "blocked", "failed"))
    report.add_argument("--question")
    report.add_argument("--reason")
    report.add_argument("--handoff", type=json.loads, help="Optional JSON object with four handoff fields and an optional doubts list")

    audit = commands.add_parser("claims", help="Check positive assertions against recorded run evidence")
    _add_repo(audit)
    audit.add_argument("--run", required=True)
    audit.add_argument("--claims", type=json.loads, required=True)

    memory = commands.add_parser("memory", help="Read project memory or record a CTO decision")
    memory_commands = memory.add_subparsers(dest="memory_command", required=True)
    paths = memory_commands.add_parser("paths", help="Refresh and query checkout-relative paths")
    _add_repo(paths)
    paths.add_argument("--prefix", default="")
    paths.add_argument("--after", default="", help="Opaque next_after cursor from the prior page")
    paths.add_argument("--limit", type=int, default=100)
    show = memory_commands.add_parser("show", help="Show current decisions or one task's assignments and handoffs")
    _add_repo(show)
    show.add_argument("--run", metavar="ID")
    show.add_argument("--task", metavar="ID")
    preview = memory_commands.add_parser("preview", help="Preview one task's context at the plan base")
    _add_repo(preview)
    _add_provider_policy(preview)
    preview.add_argument("--workers", type=int, metavar="N", help="Override the plan's concurrent worker limit")
    preview.add_argument("--file", type=Path, required=True)
    preview.add_argument("--task", required=True)
    decide = memory_commands.add_parser("decide", help="Record a sourced project decision from JSON")
    _add_repo(decide)
    decide.add_argument("--file", type=Path, required=True)

    staff = commands.add_parser("staff", help="Inspect approved project specialist seats")
    staff_commands = staff.add_subparsers(dest="staff_command", required=True)
    listing = staff_commands.add_parser("list", help="Show bundled and approved project seats at a revision")
    _add_repo(listing)
    listing.add_argument("--ref", default="HEAD", metavar="REVISION",
                         help="Read .awo/staffing.json and .awo/skills at this revision")

    run = commands.add_parser("run", help="Start and supervise an orchestration run")
    _add_repo(run)
    _add_backend(run)
    _add_provider_policy(run)
    run.add_argument("--plan", type=Path, required=True, help="JSON plan file")
    run.add_argument("--workers", type=int, metavar="N", help="Override the plan's concurrent worker limit")
    run.add_argument("--herdr-source-workspace", metavar="ID", help="Use this verified primary Herdr workspace")
    run.add_argument("--dry-run", action="store_true", help="Preview the run without executing it")

    for command, help_text in (
        ("status", "Show a run or list recent runs"),
        ("report", "Show recorded run results and evidence"),
        ("resume", "Continue an existing run"),
        ("stop", "Request that an existing run stop"),
    ):
        operation = commands.add_parser(command, help=help_text)
        _add_repo(operation)
        operation.add_argument("--run", required=command in {"resume", "stop"}, metavar="ID", help="Run ID")

    cleanup = commands.add_parser("cleanup", help="Retry safe cleanup for an accepted run")
    _add_repo(cleanup)
    cleanup.add_argument("--run", required=True, metavar="ID", help="Run ID")
    cleanup.add_argument("--dry-run", action="store_true", help="Preview cleanup without removing checkouts")

    answer = commands.add_parser("answer", help="Record a reply to a worker's input request")
    _add_repo(answer)
    answer.add_argument("--run", required=True, metavar="ID")
    answer.add_argument("--task", required=True, metavar="ID")
    answer.add_argument("--request-id", required=True, metavar="ID", help="Match the request ID shown in the report")
    response = answer.add_mutually_exclusive_group(required=True)
    response.add_argument("--text", help="Reply to a text request")
    response.add_argument("--choice", type=int, metavar="N", help="Select a listed option by its 1-based number")
    return parser


def _repo_root(path: Path) -> Path:
    path = path.expanduser().resolve()
    try:
        return Path(git_output(path, "rev-parse", "--show-toplevel").rstrip("\n")).resolve()
    except subprocess.CalledProcessError as error:
        raise ValueError(f"Not a readable Git worktree: {path}") from error


def _read_plan(path: Path, *, workers: int | None = None) -> dict:
    path = path.expanduser()
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSON plan {path} at line {error.lineno}, column {error.colno}") from error
    except UnicodeError as error:
        raise ValueError(f"Plan must use UTF-8: {path}") from error
    if not isinstance(plan, dict):
        raise ValueError(f"Plan must be a JSON object: {path}")
    if workers is not None:
        plan["worker_limit"] = workers
    return plan


def _herdr_capability(config: dict) -> dict:
    if os.environ.get("HERDR_ENV") != "1":
        return {"available": False, "reason": "Herdr requires a Herdr-managed pane (HERDR_ENV=1)"}
    from .execution import herdr

    return herdr.doctor(config["herdr"]["binary"])


def _selected_backend(config: dict, *, native_for_full_access=False) -> tuple[str, dict | None]:
    requested = config["execution"]["backend"]
    if requested == "native" or (requested == "auto" and native_for_full_access):
        return "native", None
    capability = _herdr_capability(config)
    if requested == "herdr" or capability["available"]:
        return "herdr", capability
    return "native", capability


def _doctor(repo: Path, config: dict, lead_provider=None) -> dict:
    from . import git
    from .execution import native

    backend, herdr = _selected_backend(config)
    try:
        head = git_output(repo, "rev-parse", "--verify", "HEAD^{commit}").strip()
    except subprocess.CalledProcessError:
        head = None
    free = shutil.disk_usage(repo).free / 1024**3
    required_free = config["capacity"]["min_free_disk_gib"]
    agents = config["agents"]
    locked = config.get("worker_session_policy") == "luna-medium"
    provider = "codex" if locked else default_worker(agents["worker_provider"], lead_provider, agents["default"])
    if locked:
        agents = {**agents, "fallback_provider": "none"}
    disk_ok = free >= required_free
    git_version = git.version(repo)
    git_ok = bool(head and git_version >= (2, 38))
    checks = {
        "git": {"available": True, "version": ".".join(map(str, git_version)), "head": head, "ok": git_ok},
        "disk": {"free_gib": round(free, 2), "required_gib": required_free, "ok": disk_ok},
    }
    capabilities = native.supervision_checks()
    platform_supported = all(capabilities.values())
    checks["supervision"] = {"available": platform_supported, "capabilities": capabilities}
    if not platform_supported:
        checks["supervision"]["reason"] = "The run supervisor requires Linux with /proc, pidfd and memfd support"
    requested = provider
    if backend == "native" or agents["fallback_provider"] != "none":
        provider, binary, provider_path = resolve_worker_cli(requested, agents, backend, repo)
        checks["provider"] = {
            "requested": requested, "name": provider, "binary": binary, "path": provider_path, "ok": bool(provider_path),
        }
    if backend == "native":
        checks["native"] = {"available": platform_supported}
        if not platform_supported:
            checks["native"]["reason"] = "Native execution requires Linux with /proc, pidfd and memfd support"
        backend_ok = platform_supported and checks["provider"]["ok"]
    else:
        checks.setdefault("provider", {"name": provider})["managed_by"] = "herdr"
        backend_ok = herdr["available"] and platform_supported and checks["provider"].get("ok", True)
    if herdr is not None:
        checks["herdr"] = herdr
    return {
        "ok": bool(git_ok and disk_ok and backend_ok),
        "repo": str(repo),
        "requested_backend": config["execution"]["backend"],
        "backend": backend,
        "checks": checks,
    }


def _validated_plan(repo, args):
    from . import engine

    policy = _provider_policy(args)
    config = _run_config(repo, args)
    if config["execution"]["backend"] == "auto" and policy["inherit_full_access"]:
        config["execution"]["backend"] = "native"
    plan = _read_plan(args.file, workers=args.workers)
    return plan, engine.validate_plan(repo, plan, config, **policy)


def _dispatch(args) -> tuple[dict, int]:
    if args.command == "cto" and args.event == "environments":
        from .environments import inspect

        return inspect(args.repo, args.tool, args.runtime_tools), 0
    repo = _repo_root(args.repo)
    command = args.command
    if command == "outcome":
        from .outcome import publish

        return publish(repo, args.result, question=args.question, reason=args.reason, handoff=args.handoff), 0
    if command == "doctor":
        result = _doctor(repo, _run_config(repo, args), detect_lead_provider(args.lead_provider))
        return result, int(not result["ok"])
    if command == "config":
        return load_config(repo), 0
    if command == "staff":
        from . import staffing

        return staffing.listing(repo, args.ref), 0

    from . import engine

    if command == "claims":
        from .claims import audit

        result = audit(repo, args.run, args.claims)
        return result, int(not result["ok"])
    if command == "cto":
        if args.event == "delegation-options":
            from .agents import lead_delegation_options

            return {"lead_options": lead_delegation_options(args.provider)}, 0
        if args.event == "init":
            from . import project_index

            return project_index.init(repo, args.goal), 0
        from . import leadership

        data = None
        if args.event != "show":
            data = json.load(sys.stdin) if args.file == "-" else _read_plan(Path(args.file))
        if args.event == "decide":
            from . import decisions

            return decisions.record(repo, engine.name(args.case), data), 0
        if args.event == "take":
            from . import delivery

            return delivery.take(repo, engine.name(args.case), data), 0
        return leadership.checkpoint(repo, engine.name(args.case), args.event,
                                     getattr(args, "expect_revision", None), data), 0
    if command == "memory":
        if args.memory_command == "paths":
            from . import project_index

            return project_index.list_paths(repo, args.prefix, args.after, args.limit), 0
        from .project_memory import ProjectMemory

        memory = ProjectMemory(repo)
        memory.verify()
        if args.memory_command == "preview":
            from . import task_context

            plan, preview = _validated_plan(repo, args)
            base = preview["base_sha"]
            for spec in plan["tasks"]:
                if spec["id"] == args.task:
                    from . import interfaces
                    state = {"run": plan["run"], "tasks": {}, "plan": plan}
                    packet = task_context.packet(memory, state, spec, {}, base)
                    if bindings := interfaces.assigned(plan, args.task):
                        packet["interfaces"] = bindings
                    return packet, 0
            raise ValueError(f"Unknown task: {args.task}")
        if args.memory_command == "decide":
            with args.file.open(encoding="utf-8") as stream:
                return memory.decide(json.load(stream)), 0
        if (args.run is None) != (args.task is None):
            raise ValueError("Pass --run and --task together.")
        if args.run is None:
            return memory.show(), 0
        return memory.show(engine.name(args.run), engine.name(args.task)), 0
    if command == "plan":
        if args.plan_command == "validate":
            return _validated_plan(repo, args)[1], 0
        from . import plan_repair

        if args.plan_command == "export":
            return plan_repair.export_plan(repo, args.run), 0
        return plan_repair.repair(repo, args.run, _read_plan(args.file), args.expect_revision, apply=args.apply), 0
    if command == "run":
        plan = _read_plan(args.plan, workers=args.workers)
        policy = _provider_policy(args)
        config = _run_config(repo, args)
        backend, herdr = _selected_backend(config, native_for_full_access=policy["inherit_full_access"])
        if backend == "herdr" and not herdr["available"]:
            raise ValueError(f"Herdr backend unavailable: {herdr['reason']}")
        if args.herdr_source_workspace is not None and backend != "herdr":
            raise ValueError("--herdr-source-workspace requires a verified Herdr backend. Select --backend herdr in its session.")
        placement = {}
        if backend == "herdr":
            if policy["inherit_full_access"]:
                raise ValueError("Full worker access requires the Native backend.")
            from .execution import herdr as adapter

            context = adapter.require_session(None)
            try:
                placement = adapter.preview_placement(repo, herdr["binary"], source_workspace=args.herdr_source_workspace)
            except adapter.HerdrError as error:
                if (config["execution"]["backend"] != "auto" or args.herdr_source_workspace is not None
                        or error.code != "unsupported_source"):
                    raise
                backend = "native"
                herdr = {"available": False, "reason": str(error)}
            else:
                adapter.require_session(context)
                config["herdr"].update(source_workspace=placement["source_workspace_id"], placement=placement,
                                       source_context=context)
        if backend == "native" and herdr is not None and os.environ.get("HERDR_ENV") == "1":
            config["execution"]["herdr_unavailable_reason"] = herdr["reason"]
        config["execution"]["backend"] = backend
        if args.dry_run:
            result = engine.validate_plan(repo, plan, config, runnable=True, report_policy_conflicts=True, **policy)
            result.update(dry_run=True, backend=backend)
            if placement:
                result["herdr_placement"] = placement
            elif reason := config["execution"].get("herdr_unavailable_reason"):
                result["herdr_unavailable_reason"] = reason
            return result, int(bool(result["commit_policy"]["conflicts"]))
        result = engine.run(repo, plan, config, **policy)
    elif command in {"status", "report"}:
        return engine.status(repo, args.run), 0
    elif command == "resume":
        result = engine.resume(repo, args.run)
    elif command == "answer":
        return engine.answer(repo, args.run, args.task, text=args.text, choice=args.choice,
                             request_id=args.request_id), 0
    elif command == "cleanup":
        result = engine.cleanup(repo, args.run, dry_run=args.dry_run)
    else:
        return engine.stop(repo, args.run), 0
    return result, int(result.get("status") in {"failed", "blocked", "waiting_input"})


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    try:
        result, code = _dispatch(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except KeyboardInterrupt:
        print(json.dumps({"error": "Interrupted"}), file=sys.stderr)
        return 130
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1
    return code
