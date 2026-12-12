# Agent Worktree Orchestrator

Run Codex CLI, Claude Code, or both across isolated Git worktrees. AWO uses Herdr for interactive workers when automatic selection verifies a compatible managed session. It uses Native from a regular terminal. The project also includes a reusable agent skill, a 53-seat Product Studio roster that projects can extend with CTO-approved specialists, and eight department skills.

Workers inherit the CTO's CLI by default. Choose a different CLI, assign both by task, or set a fallback for a missing CLI in `awo.toml` or for a single run. Select the work method independently. [Worker preferences and examples](references/cli-and-configuration.md#choose-worker-providers)

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## Run from a terminal

Native execution requires Linux, Python 3.11 or newer, Git 2.38 or newer, and the agent CLIs you plan to use. Set up authentication and permissions in each agent CLI before running workers. From a trusted checkout of this repository, use an existing Python environment or create a virtual environment:

```bash
git clone https://github.com/EzyTeamG/Agent-Worktree-Orchestrator.git
cd Agent-Worktree-Orchestrator
python3 -m venv ~/.venvs/agent-worktree-orchestrator
. ~/.venvs/agent-worktree-orchestrator/bin/activate
python3 -m pip install .
```

The command examples use `python3 -m awo`. The installed `awo` executable accepts the same arguments.

```bash
python3 -m awo doctor --repo .
python3 -m awo config show --repo .
python3 -m awo plan validate --repo . --file examples/plan.json
python3 -m awo run --repo . --plan examples/plan.json --dry-run
```

Use the [example plan](examples/plan.json) as a template. For a real run, set `--repo` to the target Git project, set `--plan` to a plan for that project, and omit `--dry-run` when ready to dispatch workers. Review the task prompts and the check commands first. The plan validator and dry run are for preview. A real run creates worker checkouts and runs the configured checks. New runs in a project with a primary checkout place them under `.awo/worktrees/<run>/`. [Worktree layout](references/cli-and-configuration.md#locate-the-runs-worktrees)

Set simultaneous workers per run with `worker_limit` in the plan or `--workers N` at launch. Allow capacity for the independent QA checkout and any separate integration checkout. [Worktree capacity](references/worktree-capacity.md)

```bash
python3 -m awo run --repo /path/to/project --plan /path/to/plan.json
python3 -m awo status --repo /path/to/project --run my-run
python3 -m awo report --repo /path/to/project --run my-run
python3 -m awo resume --repo /path/to/project --run my-run
python3 -m awo stop --repo /path/to/project --run my-run
```

Use the plan's `run` value in commands that take a run ID. The report records worker results and check evidence with their commit SHAs. The runner integrates into a separate candidate branch and verifies the candidate in a dedicated QA checkout. Review the candidate SHA and evidence before requesting separate approval to push, merge into a protected branch, or deploy. Git worktrees share the host and repository metadata, so use the agent CLIs' permission controls and isolate test resources.

For the plan format, configuration, capacity, and recovery, see [CLI and configuration](references/cli-and-configuration.md). For team assignments, see [Product Studio operations](references/studio-operations.md).

Use `awo memory show --run <run> --task <task>` to read a task's assignment and handoffs across Codex and Claude Code sessions. CTO-approved decisions and worker reports are stored locally in SQLite. [Project memory and examples](references/cli-and-configuration.md#share-project-memory-between-workers)

## Install the agent skill

Find AWO in both skill directories. AgentSkill.sh keeps the original listing URL. [Skills.sh](https://www.skills.sh/ezyteamg/agent-worktree-orchestrator/agent-worktree-orchestrator) · [AgentSkill.sh](https://agentskill.sh/@ezyteamg/herdr-worktree-orchestrator)

From your project directory, install the main skill with the installed Skills CLI.

```bash
skills add EzyTeamG/Agent-Worktree-Orchestrator --skill agent-worktree-orchestrator
```

Skills.sh uses anonymous telemetry from Skills CLI to count installs. [How Skills.sh counts installs](https://www.skills.sh/docs/faq)

The skill installers copy the agent instructions and bundled references. To use the `awo` executable as well, install the Python package as shown above.

The project installer from a trusted checkout also selects the installation method and can link project instructions.

```bash
python3 scripts/install_project.py --repo /path/to/project --dry-run
python3 scripts/install_project.py --repo /path/to/project
```

The installer uses `skills` on PATH when available. Otherwise, it copies the skill from the trusted checkout without requiring Node.js. Add `--use-npx` to explicitly run Skills CLI through npx.

The default destinations are `.agents/skills/agent-worktree-orchestrator/` for Codex and `.claude/skills/agent-worktree-orchestrator/` for Claude Code. Use `--agents codex` or `--agents claude` to select one. Add `--link-instructions` to add a managed block to `AGENTS.md` and an `@AGENTS.md` import to `CLAUDE.md` where applicable. Start a new agent session if needed and ask for `agent-worktree-orchestrator`.

To install the orchestrator and the eight department skills in both user-wide skill directories:

```bash
python3 scripts/install_team.py --dry-run
python3 scripts/install_team.py
```

## Check and approve a skill update

From a trusted checkout, check the latest stable release.

```bash
python3 scripts/update_skill.py --repo /path/to/project --scope project --check-only
```

After reviewing the release notes, replace `APPROVED_TAG` with the exact tag you approve.

```bash
python3 scripts/update_skill.py --repo /path/to/project --scope project --approved-version APPROVED_TAG
```

The updater backs up the installed skill and uses `skills` when available. Otherwise, it fetches the exact approved tag from GitHub and copies the skill files. Add `--use-npx` to run Skills CLI through npx. With `--scope project`, the updater refreshes the existing AWO-managed section of `AGENTS.md` and records the tag. Use `--scope global` for a user-wide installation. [Installation, updates, and rollback](references/project-bootstrap.md) · [Local Herdr plugin](references/local-plugins.md)

## Move an existing Herdr Worktree Orchestrator installation

The canonical skill ID changed from `herdr-worktree-orchestrator` to `agent-worktree-orchestrator`. From a trusted checkout of the renamed version, preview the migration and then apply it:

```bash
python3 scripts/migrate_skill.py --repo /path/to/project --scope project --dry-run
python3 scripts/migrate_skill.py --repo /path/to/project --scope project
```

Use `--scope global` for user-wide copies. The migration runs locally, archives the retired skill folders outside discovery, and backs up managed instruction changes. The updater shipped in release `0.0.5` selects the old skill ID, so use the migration command for that installation.

## Optional Herdr TUI backend

From an existing Herdr TUI pane, check the source workspace in a dry run. Select `--backend herdr` when the run must use Herdr, or pass `--herdr-source-workspace ID` to choose a verified primary workspace.

```bash
python3 -m awo doctor --repo . --backend herdr
python3 -m awo run --repo . --plan /path/to/plan.json --backend herdr --dry-run
```

The adapter uses the environment and socket inherited from Herdr TUI. Start the lead inside Herdr to use this backend. Check the [Herdr CLI guide](references/herdr-cli.md) for prerequisites and recovery or [worktree placement](references/herdr-worktrees.md#confirm-project-grouping) for sidebar grouping.

## References and support

- [Planning and execution](references/orchestration.md), [worktree capacity](references/worktree-capacity.md), and [group supervision](references/group-supervision.md) cover independent ownership, admissions, and QA.
- [Git and security](references/git-safety.md) covers checkout footprint, safe integration, and test isolation.
- [Agent adapters](references/agent-adapters.md) links to the Codex and Claude Code CLI, configuration, and instruction guides.
- [Project helpers](references/project-helpers.md) covers the standalone repository probe, reservation table, and optional notes board.
- [Contributing](CONTRIBUTING.md), [security policy](SECURITY.md), and [report an issue](https://github.com/EzyTeamG/Agent-Worktree-Orchestrator/issues/new/choose).

## License

Apache License 2.0. See [LICENSE](LICENSE).
