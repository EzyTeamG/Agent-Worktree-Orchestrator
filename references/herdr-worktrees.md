# Herdr TUI worktree operations

> Source: [Herdr CLI reference — Worktrees](https://herdr.dev/tui/docs/cli-reference/#worktrees) (reviewed 2026-11-30). Check `herdr worktree --help` and the installed `herdr --skill` before applying commands to a different version.

Read this reference only when creating, opening, listing, or removing Herdr worktrees, or when checkout grouping and worktree errors need clarification.

## Create or open a checkout

The CLI accepts a parent `--workspace ID` or repository `--cwd PATH`; do not pass both. `worktree create` supports `--branch`, `--base`, `--path`, a label, and focus options. When using the reserved path from the capacity registry, pass it explicitly with `--path`.

```bash
created=$(herdr worktree create \
  --cwd "$ROOT" --branch "$BRANCH" --base "$BASE_SHA" \
  --path "$WT_PATH" --no-focus) || exit 1
pane=$(printf '%s\n' "$created" | jq -er '.result.root_pane.pane_id | strings | select(length > 0)') || exit 1
herdr pane get "$pane" >/dev/null
```

Creation makes a Git worktree, opens it as a Herdr workspace, and groups it with the parent repository workspace. If the branch already exists locally, Herdr checks it out; otherwise it creates the branch from `--base` or `HEAD`. Without `--path`, the checkout location comes from configured `worktrees.directory`.

Use `worktree open` to link an existing checkout; it does not create or recreate it:

```bash
herdr worktree open --cwd "$ROOT" --path "$WT_PATH" --no-focus
```

Inspect `git worktree list --porcelain` and Herdr's workspace/worktree lists before opening or creating. Parse IDs from a successful command response rather than guessing them.

## Close and remove safely

- `workspace close` closes Herdr state only. Closing a parent workspace while linked worktree workspaces remain open requires `--group`.
- `worktree remove --workspace ID` removes the Git checkout and its Herdr workspace; it does not delete the branch. Dirty checkouts require `--force` only when Git refuses removal.
- Git rejects a repository owned by another user by default. Use `--trust-repository` only after independently verifying the resolved path; the option applies to that command and does not change Git configuration.

For the complete syntax and current behavior, consult the linked [official worktree section](https://herdr.dev/tui/docs/cli-reference/#worktrees).
