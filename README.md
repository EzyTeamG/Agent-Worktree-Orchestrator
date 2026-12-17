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

[RC16 environment checks](references/cto-environments.md) help a CTO coordinate in a Git checkout while testing in a separate runtime. Run `awo cto environments --repo .` to locate control tools. [Checkpoint review](references/cli-and-configuration.md#rc16-checkpoint-review) surfaces related failures and available specialists before a retry. The CTO retains the staffing decision.

[RC15 evidence checks](references/cli-and-configuration.md#rc15-routing-and-evidence) distinguish CTO attestations, worker returns, independent review and passing checks on a specific candidate. Run `awo claims --run RUN --claims '{"completed":true}'` to audit delivery before announcing it. An unsupported assertion exits nonzero.

[RC14 CTO checkpoints](references/cli-and-configuration.md#rc14-cto-checkpoints) record routing, reassessments and delivery evidence for solo or delegated work. A CTO can request specialist staffing before dispatch and use the report inbox to resolve worker questions.

Use `awo memory show --run <run> --task <task>` to read a task's assignment and handoffs across Codex and Claude Code sessions. CTO-approved decisions and worker reports are stored locally in SQLite. [Project memory and examples](references/cli-and-configuration.md#share-project-memory-between-workers)

Preview selected context and skipped sources before dispatch with `awo memory preview --file plan.json --task <task>`.

[RC11 review and recovery](references/cli-and-configuration.md#rc11-review-and-recovery) separates QA and CTO decisions and retains escalated candidate evidence.

[RC10 shared recovery](references/cli-and-configuration.md#rc10-shared-recovery) lets related batches share a SQLite budget, specialist history and repair strategy fingerprints. Use a unique scope per independent task.

For supervised recovery, see the [RC9 plan and budget](references/cli-and-configuration.md#rc9-supervised-recovery). The CTO can investigate QA failures, assign scoped repairs and request a temporary specialist. Final acceptance requires fresh checks, independent QA and CTO verification.

The [RC8 quality gate](references/cli-and-configuration.md#rc8-candidate-quality-gate) shares pinned project references, guides edge-case verification and records candidate evidence. A separately budgeted read-only reviewer can check the final diff before acceptance.

[Verify shared interfaces](references/cli-and-configuration.md#verify-shared-interfaces-0014-rc3) on the integrated candidate before acceptance.

Native workers can use `awo outcome completed` in their assigned checkout. AWO can request one reporting correction without repeating implementation. [Worker outcomes and recovery](references/cli-and-configuration.md#report-a-worker-outcome)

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

## Preview a run on Herdr

### Check the installed CLI

From the target Git checkout in a Herdr TUI pane, run:

```bash
command -v awo
awo --version
awo doctor --repo . --backend herdr
```

Check that `doctor` reports `ok: true` and `backend: herdr`. If `awo` works but `python3 -m awo` reports `No module named awo`, use the installed `awo` command. For a Python console script, `head -n 1 "$(command -v awo)"` shows its interpreter, which may belong to a virtual environment or a tool manager such as uv. If the CLI is missing, [install it in a Python environment](#run-from-a-terminal). Updating the agent skill with Skills CLI is a separate step from installing the Python CLI.

### Find and verify the plan

Use the CTO's JSON plan for the current task. If you know the run ID, search from the target checkout. Replace `my-run` with your run ID. If you do not know the run ID, use the pattern `"worktree_limit"\s*:` to list candidate plans. The search includes ignored plan directories and skips Git metadata, generated AWO worktrees, and common build directories.

```bash
rg -l --hidden --no-ignore -g '*.json' \
  -g '!.git/**' -g '!.awo/worktrees/**' -g '!**/build/**' -g '!**/node_modules/**' \
  '"run"\s*:\s*"my-run"' .
```

Review the plan's task IDs, prompts, and checks. A diagnostic report can mention the run ID, so confirm that the file contains the plan's top-level `run`, `worktree_limit`, and `tasks` fields. The path below is an example.

```bash
plan=./review/my-run.json
jq '{run, goal, worktree_limit, tasks: [.tasks[] | {id, title}]}' "$plan"
awo plan validate --repo . --file "$plan"
```

If the run may already exist, use `awo status --repo .` or `awo status --repo . --run my-run`. `awo plan export --repo . --run my-run` displays the saved plan for a recorded run. `Unknown run` means AWO has no saved record for that ID in the current repository. A plan file can exist before a run has been started. Use the [recovery workflow](references/cli-and-configuration.md#inspect-and-recover-a-run) for an existing run.

### Review the dry-run output

```bash
awo run --repo . --plan "$plan" --backend herdr --dry-run
```

Run it as your normal user inside Herdr. The dry run creates no worktrees and dispatches no workers. Use `--herdr-source-workspace ID` when you need to select a verified primary workspace explicitly.

| Preview field | What to verify |
| --- | --- |
| `dry_run` and `backend` | Expect `true` and `herdr`. |
| `herdr_placement.source_workspace_id` and `herdr_placement.source_checkout_path` | Confirm the CTO's source workspace and project checkout. Review any placement warnings. |
| `checkout_directory` and `checkout_layout` | Compare the proposed worker checkout root with the project's instructions. New runs with a primary checkout normally use `.awo/worktrees/<run>/`. Use `git worktree list --porcelain` to inspect existing Git worktrees. |
| `commit_policy` | Check the active policy source, the planned worker and candidate branches, and any conflicts. Active Git hooks are exercised by actual Git commits. |
| `worker_access` and `providers` | Check the planned provider and permission mode. `provider-managed` describes the Herdr adapter's policy. To verify a running worker's effective permissions, inspect its actual session. |
| `dispatch_preview` | Review the first wave, waiting tasks and their gates, warnings, and existing reservations. |

Keep `--dry-run` if the proposed checkout root, branches, or permission policy conflicts with project instructions. If the task requires an existing approved Herdr-linked worktree, verify that worktree and follow the project's approved workflow. Inspect [Herdr setup and recovery](references/herdr-cli.md), [checkout placement](references/cli-and-configuration.md#locate-the-runs-worktrees), and [permission modes](references/cli-and-configuration.md#inherit-verified-lead-permissions).

## References and support

- [Planning and execution](references/orchestration.md), [worktree capacity](references/worktree-capacity.md), and [group supervision](references/group-supervision.md) cover independent ownership, admissions, and QA.
- [Git and security](references/git-safety.md) covers checkout footprint, safe integration, and test isolation.
- [Agent adapters](references/agent-adapters.md) links to the Codex and Claude Code CLI, configuration, and instruction guides.
- [Project helpers](references/project-helpers.md) covers the standalone repository probe, reservation table, and optional notes board.
- [Contributing](CONTRIBUTING.md), [security policy](SECURITY.md), and [report an issue](https://github.com/EzyTeamG/Agent-Worktree-Orchestrator/issues/new/choose).

## License

Apache License 2.0. See [LICENSE](LICENSE).

### RC4 prerelease

Use [candidate verification](references/cli-and-configuration.md#rc4-candidate-verification) to run the project's own tests on the integrated revision and opt into one scoped repair before QA. Existing plans keep their existing commands.
