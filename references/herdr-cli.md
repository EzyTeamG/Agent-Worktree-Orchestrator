# Optional Herdr TUI backend and manual operations

> Sources: [CLI reference](https://herdr.dev/tui/docs/cli-reference/) and [Agent automation](https://herdr.dev/tui/docs/agent-automation/) (reviewed 2026-12-02). **Installed `herdr --help` and `herdr --skill` take precedence**. Do not apply these commands to separate Herdr App/herdr-core sessions.

## Use the backend

Automatic backend selection uses Herdr in a verified compatible Herdr TUI session and Native from a regular terminal. Use `--backend herdr` when Herdr is required for the run.

```bash
awo doctor --repo . --backend herdr
awo run --repo . --plan /path/to/plan.json --backend herdr --dry-run
```

The adapter checks for an inherited `HERDR_ENV=1`, a responsive inherited local socket, and a compatible Herdr TUI client and server at version 0.9.5 or newer. Start the lead from an actual Herdr pane. Never set `HERDR_ENV` yourself. Use `herdr --version`, `herdr --skill`, and the installed command help for your version. Herdr App/herdr-core has its own runtime.

The runner creates and reserves the Git checkout. The adapter verifies the primary checkout and its source workspace before opening a dedicated worker space. Use `--herdr-source-workspace ID` to select a verified primary workspace in the current Herdr session. AWO opens the worker in the background and checks the live workspace, tab, pane, terminal, and checkout before dispatch. Review trust or permission requests in the pane under the project's rules. The runner verifies Git and QA evidence after the agent settles. [Inspect Herdr worktree placement](herdr-worktrees.md#confirm-project-grouping)

If Codex shows a first-use review for the Herdr integration hook, complete the review in a Codex pane before launching an AWO run. Check the hook's source before approving it.

When retiring an eligible checkout, AWO closes the workspace it created only after the original Herdr session confirms the checkout, agent identity, and completed turn. It retains workspaces with another pane, new activity, or ambiguous evidence. AWO rechecks the Git checkout after closing its Herdr view. Retirement normally follows final acceptance. The CTO can opt individual implementation worktrees in to [early cleanup](cli-and-configuration.md#retire-an-integrated-tasks-worktree). [Herdr workspace and worktree commands](https://herdr.dev/tui/docs/cli-reference/#worktrees)

Herdr TUI 0.9.5 does not provide a verified worker stop through this adapter. If `awo stop` cannot confirm cancellation, inspect the agent, pane, and checkout in Herdr before deciding how to continue. Preserve the checkout and any unmerged changes. See [Local Herdr plugin](local-plugins.md) for optional Herdr workspace diagnostics and run status.

## Follow worker status in Herdr

AWO updates the workspace label as the task progresses. A label such as `RUNNING — api · Invoice validation` shows the current status, task ID, and optional plan `title`. Renaming leaves focus, the Herdr workspace and agent identifiers, and the Git branch and checkout path unchanged. When AWO observes a manual rename, it leaves the workspace available for review. Herdr checks and changes labels in separate calls, so a manual rename at the same instant as an automated update can still race. [Herdr workspace commands](https://herdr.dev/tui/docs/cli-reference/#workspaces)

Read `WAITING INPUT` when a worker needs a reply and `DONE` once its turn has finished and AWO is collecting or checking the result. `MERGED` means the task is in the local integration candidate. `ACCEPTED` means final QA passed for the run's candidate. Workspaces can also show `STARTING`, `FAILED`, `BLOCKED`, `STOPPED`, or `UNKNOWN` according to the available run evidence.

Use `awo report` for the full state, including worktrees that have closed. The latest task attempt's `workspace_display` records the requested label and the outcome. AWO either applied it, preserved a manual label, or could not verify the update. Resuming a run retries an unavailable update for the current phase. Earlier attempts without recorded repository and branch provenance keep their original labels.

## Respond to a worker dialog

When AWO reports a live Herdr dialog as `waiting_input`, compare the task's recorded worker with the live agent and read its current screen. Use the confirmed pane to answer a question or let the authorized user handle a permission request. If the supervisor returned while waiting, use `awo resume` from the original Herdr session to observe the existing turn.

```bash
herdr agent get WORKER
herdr agent read WORKER --source visible
```

For a structured text or choice request in the AWO report, use `awo answer` instead of typing a new turn into the pane. AWO verifies the original agent before delivering the reply. [Worker input](cli-and-configuration.md#handle-worker-input)

## Inside a Herdr pane

```bash
[ "${HERDR_ENV:-}" = 1 ] || { echo 'Start the lead agent inside Herdr TUI first.' >&2; exit 1; }
ROOT=$(git rev-parse --show-toplevel)
herdr status
herdr --help
herdr workspace list
herdr worktree list --cwd "$ROOT"
herdr agent list
git worktree list --porcelain
```

From a shell outside Herdr, Git inspection is fine; **do not try to control the user's Herdr session**.

## Create or open a worktree workspace

Use the [worktree placement procedure](herdr-worktrees.md#create-or-open-a-checkout) to verify the source workspace, the Git checkout, and the live destination before passing the pane ID to an agent. An existing workspace can be inspected without creating a duplicate. An agent already running outside Herdr keeps running in its original terminal.

## Start/identify agents

```bash
# ONLY if pane is an available interactive shell, and no live equivalent agent exists:
herdr agent start worker_1 --kind codex --pane "$pane"
# or
herdr agent start worker_1 --kind claude --pane "$pane"

herdr agent get worker_1
herdr agent read worker_1 --source visible
```

Agent name pattern: `[a-z][a-z0-9_-]{0,31}`, unique among live agents. Manual agents launched inside Herdr are auto-detected and can be referenced by their **pane ID**, then optionally named with `herdr agent rename "$pane" worker_1`. Never rename another user's active agent without authorization.

## Prompt / observe / timeout

```bash
herdr agent prompt worker_1 'Implement only your agreed scope; report changed files, tests, evidence, SHA, blocker.' \
  --wait --until idle --until done --until blocked --timeout 600000
herdr agent get worker_1
herdr agent read worker_1 --source visible
# When idle, history may be available:
herdr agent read worker_1 --source recent-unwrapped --lines 120
```

`agent prompt --wait` observes activity before accepting a settled state; standalone `agent wait` can return immediately on preexisting idle. A timeout or `agent_prompt_stalled` does **not** prove the prompt was not submitted. Inspect before retry. Do not use scroll-history reads with large `--lines` when agent is active; use `--source visible` until idle. `blocked` needs human-sensitive attention. Avoid blind `send-keys enter` or auto-approval.

## Hook and skill integration

```bash
herdr integration install codex   # when Codex is in use and installed
herdr integration install claude  # when Claude is in use and installed
# Optional upstream generic Herdr agent-control skill (separate from this skill):
npx skills add herdrdev/herdr --skill herdr -g
```

Confirm impact before modifying user-level hook config. `herdr integration install` affects local Codex/Claude settings; do not overwrite other hooks. `herdr --skill` prints the release-matched official guide.

## Recovery of broken UI/session linkage

- `git worktree list --porcelain` sees checkout but `herdr worktree list` doesn't: `worktree open`, not `create`, if Herdr TUI and parent repo confirmed.
- Checkout and Herdr workspace both exist, but agent not listed: inspect pane; launch/resume agent in that pane, or use detected pane ID for manually started agent.
- Another Codex/Claude process still editing checkout outside Herdr: do not run concurrent agent on same files. Coordinate pause/handoff first.
- Herdr App instead of Herdr TUI: stop mutating and use the appropriate runtime's own interface; workspaces are separate.
- Lost socket or remote SSH: inspect status and current state; never assume failed mutation didn't take effect.
- `--trust-repository`: only for independently verified safe paths; avoid globally marking arbitrary repos safe.
