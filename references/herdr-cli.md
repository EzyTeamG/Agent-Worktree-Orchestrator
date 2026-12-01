# Optional Herdr TUI backend and manual operations

> Sources: [CLI reference](https://herdr.dev/tui/docs/cli-reference/) and [Agent automation](https://herdr.dev/tui/docs/agent-automation/) (reviewed 2026-12-02). **Installed `herdr --help` and `herdr --skill` take precedence**. Do not apply these commands to separate Herdr App/herdr-core sessions.

## Use the backend

The native backend is the default. Choose Herdr explicitly for interactive agents in an existing Herdr TUI session:

```bash
awo doctor --repo . --backend herdr
awo run --repo . --plan /path/to/plan.json --backend herdr --dry-run
```

The adapter checks for an inherited `HERDR_ENV=1`, a responsive inherited local socket, and a compatible Herdr TUI client and server at version 0.9.5 or newer. Start the lead from an actual Herdr pane. Never set `HERDR_ENV` yourself. Use `herdr --version`, `herdr --skill`, and the installed command help for your version. Herdr App/herdr-core has its own runtime.

The runner creates and reserves the Git checkout. The adapter opens the checkout in Herdr without focusing it and starts a named interactive agent. Review trust or permission requests in the pane under the project's rules. The runner verifies Git and QA evidence after the agent settles.

After final acceptance, AWO closes a workspace it created only when the current Herdr session confirms checkout and agent identity and the same completed turn. A workspace with another pane, new activity, or ambiguous evidence is retained with its checkout. Closing an eligible workspace releases the Herdr view before AWO checks the Git checkout again for safe removal. [Herdr workspace and worktree commands](https://herdr.dev/tui/docs/cli-reference/#worktrees) · [Cleanup commands](cli-and-configuration.md#clean-up-an-accepted-run)

Herdr TUI 0.9.5 does not provide a verified worker stop through this adapter. If `awo stop` cannot confirm cancellation, inspect the agent, pane, and checkout in Herdr before deciding how to continue. Preserve the checkout and any unmerged changes. See [Local Herdr plugin](local-plugins.md) for optional Herdr workspace diagnostics and run status.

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

## Link existing Git checkouts to Herdr

1. List exact Git worktree paths via `git worktree list --porcelain`.
2. Check current Herdr workspaces and linked worktrees (do not open duplicates).
3. For a confirmed unlinked checkout:

```bash
opened=$(herdr worktree open --cwd "$ROOT" --path "$WT_PATH" --no-focus) || exit 1
pane=$(printf '%s\n' "$opened" | jq -er '.result.root_pane.pane_id | strings | select(length > 0)') || exit 1
herdr pane get "$pane" >/dev/null
```

Create/open commands return JSON; inspect live listings and path/branch association after parsing. A Git worktree might already be open under a different workspace: reuse it. Opening a checkout **does not import a Codex/Claude process running outside Herdr**. Never kill that external process just to see it in Herdr.

## Create a checkout only when needed

For assignment in a parallel run, reserve the path first using [Worktree capacity](worktree-capacity.md). Supply the reserved path explicitly.

```bash
created=$(herdr worktree create \
  --cwd "$ROOT" --branch "$BRANCH" --base "$BASE_SHA" --path "$WT_PATH" --no-focus) || exit 1
pane=$(printf '%s\n' "$created" | jq -er '.result.root_pane.pane_id | strings | select(length > 0)') || exit 1
herdr pane get "$pane" >/dev/null
```

The working directory for new Herdr worktrees defaults to configured `worktrees.directory` (often `~/.herdr/worktrees`). A *pre-existing branch* changes `create` semantics. Never assume `--base` overrides the existing branch tip. Confirm branch, cwd, and HEAD; do not create nested worktrees.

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
