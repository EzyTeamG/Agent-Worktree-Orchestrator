# Herdr Worktree Orchestrator

[![skills.sh](https://skills.sh/b/EzyTeamG/herdr-worktree-orchestrator)](https://skills.sh/EzyTeamG/herdr-worktree-orchestrator)
[![agentskill.sh](https://img.shields.io/badge/agentskill.sh-View%20skill-6C5CE7?style=flat)](https://agentskill.sh/@ezyteamg/herdr-worktree-orchestrator)
[![askill.sh](https://img.shields.io/badge/askill.sh-View%20skill-10B981?style=flat)](https://askill.sh/skills/gh/EzyTeamG/herdr-worktree-orchestrator/@herdr-worktree-orchestrator)

A reusable agent skill for coordinating coding agents across Git worktrees with Herdr TUI, Codex CLI, Claude Code, or a deliberate mix of them. It helps a lead agent inspect a repository, plan independent work, reserve capacity, dispatch and supervise workers, run QA, and integrate verified results.

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## Contents

- [What the skill does](#what-the-skill-does)
- [Requirements and safety](#requirements-and-safety)
- [Install into a project](#install-into-a-project)
- [Check and approve updates](#check-and-approve-updates)
- [Project helper commands](#project-helper-commands)
- [Herdr TUI commands](#herdr-tui-commands)
- [Codex and Claude commands](#codex-and-claude-commands)
- [References](#references)
- [Repository layout](#repository-layout)
- [Contributing and support](#contributing-and-support)
- [License](#license)

## What the skill does

- Plans parallel work around independent tasks, clear file ownership, dependencies, and acceptance checks.
- Connects existing Git worktrees to Herdr or creates a new checkout when a task needs one.
- Reserves a shared capacity limit of up to 50 assigned worktrees per Git repository, counting implementation, QA, and integration checkouts.
- Starts and monitors Codex CLI or Claude Code workers in Herdr panes, with a dedicated QA assignment for parallel runs.
- Preserves project-specific `AGENTS.md`, `CLAUDE.md`, security rules, review gates, and existing work.
- Provides scripts for project installation, release updates, repository inspection, task notes, shared worktree reservations, and Product Studio plan validation.
- Bundles a 50-seat roster and seven department skills for CEO-led cross-team work.

The skill targets **Herdr TUI**. Herdr App/herdr-core sessions are separate. A Git worktree is not a security boundary, and parallel work is not recommended for simple or tightly coupled changes.

## Requirements and safety

- Git and Python 3 for the helper scripts; the scripts use Python's standard library.
- Herdr TUI for controlling Herdr workspaces, worktrees, panes, and agents.
- Codex CLI, Claude Code CLI, or both for the worker sessions you plan to run.
- `jq` for the optional examples that parse Herdr command responses.
- Node.js/npm or the `skills` executable on `PATH` only when applying a skill update through Skills CLI.

Run Herdr control commands **inside a Herdr-managed pane** and verify `HERDR_ENV=1` first. The standalone Python installer and its `--dry-run` preview work from a regular terminal. When inspecting existing worktrees outside Herdr, use read-only Git commands. Check the installed version with `herdr --skill` and command help (`herdr --help`, `herdr worktree --help`, and `herdr agent --help`). Follow the installed help for your version.

Do not create duplicate worktrees, guess pane/workspace IDs, overwrite another agent, force-push, or discard unmerged changes. Inspect repository instructions, Git state, and live Herdr state before dispatching work.

## Install into a project

Clone this repository or use another trusted local checkout. Do not download a release archive and execute its `install_project.py`.

```bash
git clone https://github.com/EzyTeamG/herdr-worktree-orchestrator.git
cd herdr-worktree-orchestrator
```

Preview the destination paths in an existing Git project.

```bash
python3 scripts/install_project.py --repo /path/to/your/project --dry-run
```

Once you have reviewed the preview, run the installer.

```bash
python3 scripts/install_project.py \
  --repo /path/to/your/project
```

The installer finds the Git root containing `--repo`, then copies the skill to:

| Agent | Project installation directory |
| --- | --- |
| Codex CLI | `.agents/skills/herdr-worktree-orchestrator/` |
| Claude Code CLI | `.claude/skills/herdr-worktree-orchestrator/` |

By default it installs both copies. Use `--agents codex` or `--agents claude` to choose one. Use `--dry-run` to preview, `--force` to replace existing skill directories while keeping timestamped backups, and `--link-instructions` to add a small managed block to `AGENTS.md` and an `@AGENTS.md` import to `CLAUDE.md`. The installer preserves existing instruction content and does not create Herdr sessions or Git worktrees.

### Installer options

| Option | Meaning |
| --- | --- |
| `--repo PATH` | Required. Any directory inside the target Git repository. |
| `--agents` | Choose `both`, `codex`, or `claude`; default is `both`. |
| `--dry-run` | Print the planned install or replacement without changing files. |
| `--force` | Replace existing skill directories after making timestamped backups. |
| `--link-instructions` | Add or update the skill's marked `AGENTS.md` block and, for Claude, the `@AGENTS.md` import. |
| `-h`, `--help` | Show the installed script's help. |

To inspect the full installed syntax:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/install_project.py --help
```

For a user-wide installation, Skills CLI can install the skill into Codex and Claude Code discovery locations:

```bash
npx skills add EzyTeamG/herdr-worktree-orchestrator \
  --skill herdr-worktree-orchestrator \
  --agent codex --agent claude-code --copy --yes --global
```

Review existing destinations first; the CLI may replace a skill with the same name. See the [Skills CLI command reference](https://github.com/vercel-labs/skills/blob/main/docs/commands.md) for its current options.

### Install the Product Studio skill bundle

The bundle contains the orchestrator plus seven department skills. From a trusted local checkout, preview or install all eight for Codex and Claude Code globally:

```bash
python3 scripts/install_team.py --dry-run
python3 scripts/install_team.py
```

`install_team.py` options: `--dry-run` prints all destinations without changing files; `--replace` backs up and replaces existing skills; `--home PATH` sets the target home directory instead of the current user's home; `-h/--help` shows help. The default targets are `~/.agents/skills/` and `~/.claude/skills/`. Replacement backups are stored under `~/.skill-backups/`. See [Studio operations](references/studio-operations.md) and the [department skill bundle](assets/team-skills/) for team roles and responsibilities.

## Check and approve updates

When this skill is used, its updater checks for a stable GitHub release at most once every 24 hours per Git repository. It shows the installed version (or `unrecorded`), the latest stable version, release notes, and the release link. A check does not change files. The skill asks before updating; in a non-interactive session, ask the user and only then pass the exact approved tag.

Check a project installation:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --check-only
```

After reviewing the changes and receiving approval, apply that exact release:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project --scope project --approved-version 0.0.4
```

For a user-wide installation, change `--scope project` to `--scope global`. The `--repo` path is still required because it identifies where the 24-hour check log and backups are stored. The updater backs up the selected skill directories and Skills CLI lock file under the repository's Git metadata. If Skills CLI fails, it restores the previous installation and keeps the backup. It rechecks GitHub after approval and stops if the release tag has changed. It never runs an `install_project.py` downloaded from a release.

### Updater options

| Option | Meaning |
| --- | --- |
| `--repo PATH` | Required Git project used for the check log and backup location. |
| `--agents` | Choose `both`, `codex`, or `claude`; default is `both`. |
| `--scope` | Choose `project` (default) or `global` user-wide copies. |
| `--check-only` | Display release information without prompting or installing. |
| `--approved-version TAG` | Install the exact tag after the user approves it. Cannot be combined with `--check-only`. |
| `--force-check` | Ignore the 24-hour cache and query GitHub now. |
| `--github-repository OWNER/REPO` | Select a GitHub source; defaults to `EzyTeamG/herdr-worktree-orchestrator`. |
| `-h`, `--help` | Show the installed script's help. |

Use `--force-check --check-only` for a fresh read-only check, and `--agents codex` or `--agents claude` to update one agent copy. The updater uses the [Skills CLI](https://github.com/vercel-labs/skills/blob/main/docs/commands.md) pinned to the approved tag with copy mode enabled.

## Project helper commands

Set these paths for the examples below. `ROOT` must be the Git repository to inspect or update; `SCRIPTS` is the `scripts/` directory from a trusted checkout of this repository.

```bash
ROOT=/absolute/path/to/your/project
SCRIPTS=/absolute/path/to/herdr-worktree-orchestrator/scripts
```

### Inspect a repository: `repo_probe.py`

This read-only probe reports Git root, branch, current SHA, linked worktrees, free disk, installed Herdr/Codex/Claude versions, `HERDR_ENV`, and instruction-file presence. It does not recursively scan files or inspect secrets. Its output is JSON by default; `--json` is available explicitly.

```bash
python3 "$SCRIPTS/repo_probe.py" --repo "$ROOT"
python3 "$SCRIPTS/repo_probe.py" --repo "$ROOT" --json
```

Options: `--repo PATH` is required; `--json` selects JSON output (also the default); `-h/--help` prints help.

### Reserve shared worktree capacity: `worktree_slots.py`

Use one repository-wide reservation before assigning any implementation, QA, or integration checkout. The registry is shared across linked worktrees. The effective limit must be from 1 to 50 and includes all three roles. A reservation does not create or remove a Git worktree.

```bash
slots() { python3 "$SCRIPTS/worktree_slots.py" --repo "$ROOT" "$@"; }

slots list
slots reserve run-2026-11-30/api \
  --path /absolute/path/to/worktrees/api \
  --role implementation --limit 8
slots reserve run-2026-11-30/qa \
  --path /absolute/path/to/worktrees/qa \
  --role qa --limit 8
slots release run-2026-11-30/api --verified-inactive
```

To check that monitors cover every reservation in a run, create a JSON map from monitor names to task IDs:

```json
{
  "monitor_api": ["run-2026-11-30/api", "run-2026-11-30/qa"],
  "monitor_web": ["run-2026-11-30/web"]
}
```

```bash
slots coverage --run run-2026-11-30 --groups /path/to/groups.json
```

Subcommands and options:

| Command | Required arguments | Purpose |
| --- | --- | --- |
| `list` | None | List current reservations. |
| `reserve TASK` | `--path PATH`, role `implementation`, `qa`, or `integration`, and `--limit 1..50` | Reserve a unique task ID and absolute checkout path before assignment. |
| `release TASK` | `--verified-inactive` | Release a reservation after verifying no worker or command is still active. The checkout and branch remain. |
| `coverage` | `--run ID`, `--groups JSON` | Check for missing, duplicate, or unexpected monitor assignments. |

Use global `--repo PATH` before the subcommand; it defaults to the current directory. For example: `python3 "$SCRIPTS/worktree_slots.py" --repo "$ROOT" list`.

### Keep optional task notes: `state_board.py`

This local JSON board is a note-taking aid for one lead, not proof that a worker is alive or a test passed. Keep `--file` in a Git-ignored location; add the chosen path to `.gitignore` if it is inside the repository.

```bash
BOARD=/path/to/gitignored/state.json
python3 "$SCRIPTS/state_board.py" --file "$BOARD" init \
  --repo "$ROOT" --max-worktrees 8
python3 "$SCRIPTS/state_board.py" --file "$BOARD" task \
  --id run-2026-11-30/api --status working \
  --agent worker_api --kind codex \
  --worktree /absolute/path/to/worktrees/api \
  --branch task/api --sha 0123456789abcdef \
  --next-action "Implement and run focused checks"
python3 "$SCRIPTS/state_board.py" --file "$BOARD" show
```

Subcommands: `init --repo PATH [--max-worktrees 1..50]`, `task --id ID --status queued|working|blocked|review|integrated|done` with optional `--agent`, `--kind codex|claude|none`, `--worktree`, `--branch`, `--sha`, and `--next-action`, and `show`. `--file PATH` is required before every subcommand. Use `worktree_slots.py` for shared capacity reservations.

### Validate a Product Studio plan: `studio_plan.py`

The plan checker reads a JSON task plan and the bundled 50-seat roster. It reports active worktree use, accepted and blocked tasks, and which queued tasks are ready to dispatch. It does not create worktrees or start agents.

```bash
python3 "$SCRIPTS/studio_plan.py" /path/to/plan.json
```

The plan JSON has these top-level fields: `run` (a unique identifier), `worktree_limit` (1–50), `parallel_implementation` (boolean), and `tasks` (array). Each task supplies `id`, `product`, `seat`, `monitor`, `mode` (`worktree` or `pane`), `status` (`queued`, `active`, `blocked`, or `accepted`), `needs` (dependency IDs), and `writes` (literal repository-relative paths). A blocked task may set `holds_assignment: false` after its assignment is verified inactive. Parallel plans need a dedicated QA task. The checker verifies seat reporting lines, active path ownership, dependencies, and worktree capacity.

Example input:

```json
{
  "run": "release-004",
  "worktree_limit": 1,
  "parallel_implementation": false,
  "tasks": [
    {
      "id": "api",
      "product": "orchestrator",
      "seat": "EMP-008",
      "monitor": "EMP-007",
      "mode": "worktree",
      "status": "queued",
      "needs": [],
      "writes": ["src/api"]
    }
  ]
}
```

## Herdr TUI commands

### Check the active environment

Run these inside a Herdr-managed pane. Do not run Herdr control commands from an ordinary shell or assume that an installed CLI means the session is controlled by Herdr.

```bash
[ "${HERDR_ENV:-}" = 1 ] || { echo 'Start the lead agent inside Herdr TUI first.' >&2; exit 1; }
ROOT=$(git rev-parse --show-toplevel)

herdr --help
herdr --version
herdr --skill
herdr worktree --help
herdr agent --help
herdr status
herdr workspace list
herdr worktree list --cwd "$ROOT"
herdr agent list
git worktree list --porcelain
git status --short
git log -1 --oneline
```

### Open or create a worktree

Inspect Git and Herdr's lists first. Use `open` for an existing checkout; use `create` only for a new independent task after reserving its exact path. These commands return JSON; extract the pane ID from the successful response and verify it before starting an agent.

```bash
# Link an existing checkout; this does not clone or recreate it.
opened=$(herdr worktree open --cwd "$ROOT" --path "$WT_PATH" --no-focus) || exit 1
pane=$(printf '%s\n' "$opened" | jq -er '.result.root_pane.pane_id | strings | select(length > 0)') || exit 1
herdr pane get "$pane" >/dev/null

# Create a new checkout only after reserving WT_PATH.
created=$(herdr worktree create \
  --cwd "$ROOT" --branch "$BRANCH" --base "$BASE_SHA" \
  --path "$WT_PATH" --no-focus) || exit 1
pane=$(printf '%s\n' "$created" | jq -er '.result.root_pane.pane_id | strings | select(length > 0)') || exit 1
herdr pane get "$pane" >/dev/null
```

You may pass `--workspace "$PARENT_ID"` instead of `--cwd "$ROOT"`; do not pass both. A new checkout usually uses Herdr's configured worktree directory if `--path` is omitted. If the branch already exists, inspect its tip: `--base` does not reset an existing branch.

### Start and supervise an agent

Start an agent only in a live, available interactive shell pane, and check that an equivalent agent is not already running.

```bash
herdr agent start worker_api --kind codex --pane "$pane"
# or:
herdr agent start worker_api --kind claude --pane "$pane"

herdr agent list
herdr agent get worker_api
herdr agent read worker_api --source visible
herdr agent prompt worker_api \
  'Implement only the agreed scope; report changed files, checks, evidence, SHA, and blockers.' \
  --wait --until idle --until done --until blocked --timeout 600000
herdr agent get worker_api
herdr agent read worker_api --source visible
herdr agent wait worker_api --until idle --timeout 600000
# When the agent is idle, recent output can be read with:
herdr agent read worker_api --source recent-unwrapped --lines 120
```

If an agent was launched manually inside Herdr, use its verified pane ID and optionally name it with `herdr agent rename "$PANE" worker_api`. Do not rename another user's active agent. A timeout does not prove that a prompt failed; inspect the agent and Git state before retrying.

### Hooks, closing, and removal

Install Herdr's user-level integration only when the corresponding CLI is in use and after checking what settings it changes:

```bash
herdr integration install codex
herdr integration install claude
```

Optionally install Herdr's separate upstream agent-control skill with Skills CLI:

```bash
npx skills add herdrdev/herdr --skill herdr -g
```

`herdr workspace close "$WORKSPACE_ID"` closes Herdr workspace state; use `herdr workspace close "$WORKSPACE_ID" --group` when closing a parent with linked worktree workspaces. `herdr worktree remove --workspace "$WORKSPACE_ID"` removes the Git checkout and its Herdr workspace but leaves the branch. Herdr accepts `--force` only when Git refuses to remove a dirty checkout. Removing a checkout is destructive; use it only when requested and after confirming its exact path and clean/unmerged state. See [Herdr worktree operations](references/herdr-worktrees.md) for recovery details.

## Codex and Claude commands

### Codex CLI

The exact commands and flags depend on the installed version. Use `codex --help` and the official [Codex CLI reference](https://learn.chatgpt.com/docs/cli/reference) before using unfamiliar options.

| Command | Use |
| --- | --- |
| `codex` | Start the interactive terminal UI. |
| `codex exec` | Run a non-interactive task; `--json` emits JSON events. |
| `codex review` | Review an uncommitted diff, base branch, commit, or supplied prompt. |
| `codex resume` / `codex fork` | Continue or branch a saved interactive session. |
| `codex agents` / `codex queue` | Browse shared-server chats or queue text for an existing session. |
| `codex doctor` | Generate a local setup/runtime diagnostic report. |
| `codex mcp` | Manage configured MCP servers. |

Common invocations:

```bash
codex --version
codex --help
codex -C "$ROOT" --sandbox workspace-write --ask-for-approval on-request
codex exec --worktree "implement the assigned task"
codex exec --json "implement the assigned task"
```

Frequently used flags include `-C/--cd PATH`, `-m/--model NAME`, `-p/--profile NAME`, `-s/--sandbox POLICY`, `-a/--ask-for-approval POLICY`, repeatable `--add-dir PATH`, `--worktree`, `--search`, and `-c/--config key=value`. Flags vary by subcommand; check command-specific help. Codex-managed worktrees have a different lifecycle from Herdr worktrees.

### Codex TUI slash commands

Type `/` to open the command picker. The installed picker is authoritative and may vary by version, account, and mode. These commands are documented in [Codex slash commands](https://learn.chatgpt.com/docs/cli/slash-commands):

| Goal | Commands |
| --- | --- |
| Plan, inspect, and review | `/plan`, `/init`, `/review`, `/diff`, `/status`, `/usage`, `/debug-config` |
| Worktrees and permissions | `/worktree`, `/permissions`, `/approve` |
| Sessions | `/resume`, `/fork`, `/new`, `/clear`, `/archive`, `/delete`, `/cd` |
| Agents and background terminals | `/agents`, `/subagents`, `/ps`, `/stop` |
| Context | `/compact`, `/recap` |
| Tools and extensions | `/skills`, `/mcp`, `/plugins`, `/apps` |
| Model | `/model` |

`/delete` permanently deletes a transcript and related sessions; confirm the exact target. `/stop` stops background terminals for the current session. `/worktree` uses Codex-managed worktrees, not Herdr workspaces.

### Claude Code

Check `claude --version` and `claude --help` for the installed CLI syntax. Start it in a Herdr pane with `herdr agent start NAME --kind claude --pane "$PANE"`. Claude Code skills are discovered from `.claude/skills/`; project instruction behavior and `/memory` are described in the official [Claude Code memory guide](https://code.claude.com/docs/en/memory). Herdr integration hooks can be installed with `herdr integration install claude` after reviewing their effect on user settings.

## References

Load specialist guidance only for the operation in progress:

- [Herdr CLI commands](references/herdr-cli.md) and [Herdr agent automation](references/herdr-agent-automation.md): status, worktrees, panes, prompts, output reads, and recovery.
- [Herdr worktree operations](references/herdr-worktrees.md): create, open, close, remove, and worktree errors.
- [Worktree capacity](references/worktree-capacity.md) and [group supervision](references/group-supervision.md): reservations, monitor coverage, QA, and a rolling queue.
- [Planning and execution](references/orchestration.md): dependencies, ownership, task contracts, integration, and recovery.
- [Git and security](references/git-safety.md): repository state, branches, integration, secrets, and safeguards.
- [Codex slash commands](references/codex-slash-commands.md) and [Codex CLI reference](references/codex-cli-reference.md): version-sensitive Codex workflows.
- [Agent adapters](references/agent-adapters.md): Codex/Claude instruction files, hooks, and CLI-specific behavior.
- [Project installation and updates](references/project-bootstrap.md): destinations, AGENTS/CLAUDE integration, update approval, and rollback.
- Official sources: [Herdr agent automation](https://herdr.dev/tui/docs/agent-automation/), [Herdr CLI worktrees](https://herdr.dev/tui/docs/cli-reference/#worktrees), and [Skills CLI](https://github.com/vercel-labs/skills/blob/main/docs/commands.md).

The README documents commands used by this skill, not every command in the evolving Herdr, Codex, Claude Code, or Skills CLIs. Check the installed help and linked official references for their complete current command catalogs.

## Repository layout

```text
SKILL.md                  Main workflow, safety rules, and operation routing
references/               Herdr, Codex, Git, Studio operations, planning, and setup guides
scripts/                  Installers, updater, repository probe, task board, capacity registry, plan checker
assets/                   Instruction snippet, icon, 50-seat roster, and seven department skills
agents/openai.yaml        Skill metadata
```

## Contributing and support

Read the [contributing guide](CONTRIBUTING.md) for local checks and review expectations. Use the [issue chooser](https://github.com/EzyTeamG/herdr-worktree-orchestrator/issues/new/choose) for bug reports and feature requests. For other concerns, see the [code of conduct](CODE_OF_CONDUCT.md), [security policy](SECURITY.md), and [accessibility page](ACCESSIBILITY.md).

## License

This project is licensed under the Apache License 2.0. See [LICENSE](LICENSE).
