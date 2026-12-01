# CLI and configuration

Use `python3 -m awo` or its installed `awo` entry point. Native execution requires Python 3.11 or newer on Linux with `/proc`, pidfd, and memfd support. Install Git 2.38 or newer for candidate integration and install the provider CLI you plan to use. Authenticate and configure the provider under the same user that launches the runner. [Git merge-tree reference](https://git-scm.com/docs/git-merge-tree/2.38.0)

## Inspect and validate

```bash
awo doctor --repo .
awo config show --repo .
awo plan validate --repo . --file /path/to/plan.json
awo run --repo . --plan /path/to/plan.json --dry-run
```

Set `--repo` to the project or an existing checkout of it. The validator checks the plan and resolves its base. The dry run also checks inputs required for dispatch. Review the Git base, repository instructions, plan, provider settings, and intended tests before using `awo run` without `--dry-run`.

## Configure execution

The runner layers built-in defaults, `${XDG_CONFIG_HOME:-~/.config}/awo/config.toml`, and the Git project's root `awo.toml`. Command-line `--backend` on `doctor` and `run` overrides the configured backend. Use `awo config show` to see the effective configuration.

```toml
schema_version = 1

[execution]
backend = "native"

[agents]
default = "codex"
codex_bin = "codex"
claude_bin = "claude"

[capacity]
max_worktrees = 50
initial_parallelism = 2
min_free_disk_gib = 5

[supervision]
poll_seconds = 1
timeout_seconds = 900
max_transient_retries = 0
retry_backoff_seconds = 10

[herdr]
binary = "herdr"
```

- `native` is the default and works outside Herdr. Explicit `herdr` requires a compatible, reachable Herdr TUI session. Opt-in `auto` selects Herdr only when its capability check passes and uses native otherwise. The selected backend is fixed for an existing run. [Herdr CLI](herdr-cli.md)
- Use `default = "claude"` for Claude Code by default, or set each implementation task's `provider` for a mixed run. Bare executable names resolve through `PATH`. Relative paths containing directories resolve from the configuration file that declares them.
- `initial_parallelism` limits simultaneous worker launches. The effective worktree budget is the lower of the plan and configuration caps and includes QA and integration. Set capacity within actual disk, host, and service limits. [Worktree capacity](worktree-capacity.md)
- Provider retries are off by default. If enabled with `max_transient_retries`, native runs retry recognized rate limits only when the task checkout is clean and unchanged. Polling, timeouts, and retry backoff use seconds.

## Write a run plan

Use the bundled [example plan](../examples/plan.json) as a template. A JSON plan assigns each task a seat from the 50-seat roster, a monitor by seat ID, exact write paths, and dependencies. Add explicit check commands and a short prompt for each implementation worker. Check commands are arrays of arguments for direct execution. For example, `["python3", "-m", "unittest", "discover"]`. Use trusted task prompts and commands, and adapt them to the project's actual test suite and effective repository instructions.

| Field | Use |
| --- | --- |
| `run` | Unique run ID. Use it with `status`, `report`, `resume`, and `stop`. |
| `worktree_limit` | Plan capacity between 1 and 50, further limited by the runner configuration and open reservations. |
| `parallel_implementation` | Enables parallel implementation and requires a dedicated QA assignment. |
| `base_sha` | Optional starting commit. Review the selected Git base before launch. |
| `baseline_checks` | Optional check commands for the starting state. |
| `final_checks` | Required check commands for the integration candidate on a real run. |
| `tasks` | Task array containing the work and QA assignments. |

A task specifies `id`, `product`, `seat`, `monitor`, `mode`, `status`, `needs`, and `writes`. Use literal repository-relative paths or directories for `writes`, and task IDs for `needs`. Start a new run with queued worktree tasks. Add a `prompt`, focused `checks`, and optional `provider` (`codex` or `claude`) to implementation tasks. The runner checks ownership before collecting worker changes on the assigned branch. Coordination tasks using `pane` mode require a human handoff. [Product Studio operations](studio-operations.md)

A QA assignment uses a QA seat, an empty `writes` list, and explicit `checks`. The runner executes those commands and `final_checks` on the final candidate in the dedicated QA checkout. Reserve time for independent human or agent review when project policy or the task calls for it.

## Inspect and recover a run

```bash
awo status --repo . --run my-run
awo report --repo . --run my-run
awo resume --repo . --run my-run
awo stop --repo . --run my-run
```

Without `--run`, `status` and `report` list recorded runs. A run report records worker result SHAs, the candidate branch and SHA, and check exit status and duration. Run records live under `agent-worktree-orchestrator/runs/` in Git's common metadata directory. Plans are part of the private run state. Keep credentials out of prompts and check arguments. When diagnosing a check failure, use the recorded command index and SHA to reproduce it in the appropriate checkout.

Use `stop` to request cancellation and check the resulting status. Native cancellation verifies the running process identity before signaling its process group. `resume` reconciles the existing run's worker and checkout state. Preserve checkouts with unfinished work, conflicts, or uncertain process state. For Herdr, verify the pane state before any manual retry. [Herdr recovery](herdr-cli.md#use-the-backend)

Integration updates a separate local candidate branch. Verification uses the dedicated QA checkout at the candidate SHA. Review the final evidence before approving any external action. Pushes, protected-branch merges, and deployment follow project policy and require separate authorization.
