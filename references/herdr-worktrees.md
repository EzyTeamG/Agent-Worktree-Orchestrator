# Herdr TUI worktree operations

> Source: [Herdr CLI reference — Worktrees](https://herdr.dev/tui/docs/cli-reference/#worktrees) (reviewed 2026-11-30). Check `herdr worktree --help` and the installed `herdr --skill` before applying commands to a different version.

Read this reference only when creating, opening, listing, or removing Herdr worktrees, or when checkout grouping and worktree errors need clarification.

## Confirm project grouping

In a managed Herdr pane, preview the run with `awo run --dry-run` and inspect `herdr_placement`. AWO verifies the source against the canonical primary Git checkout before creating worker workspaces. To choose a primary workspace in the current Herdr session, pass `--herdr-source-workspace ID`. When Herdr has no source workspace for the project, AWO uses the verified primary checkout path and Herdr can establish the project group while opening the first worker. The report identifies the source and worker workspace when known. Resume in the same Herdr session so IDs resolve to the verified spaces.

Herdr 0.9.5 groups sidebar rows by Git repository key. With multiple primary rows for the same repository, Herdr displays those rows before the linked worktrees. A collapsed group can hide a background worker because AWO opens it with `--no-focus`. Expand the group or inspect the reported workspace ID and `herdr worktree list` to verify membership. Herdr controls sidebar ordering and collapse state. [Herdr worktree group rendering](https://github.com/herdrdev/herdr/blob/v0.9.5/src/client/shell/sidebar.rs#L458-L550)

A Native worker checkout and a QA checkout used only for local check commands can exist in Git without a Herdr workspace. Compare the run's backend with the Git and Herdr inventories when checking visibility. [Backend selection](cli-and-configuration.md#configure-execution)

## Create or open a checkout

Reserve the exact checkout path before assigning a parallel worker. Read `git worktree list --porcelain` and `herdr workspace list`. Choose the project source by its workspace ID, and confirm that Herdr resolves it to the expected Git repository. If the calling pane is a linked worktree, use the parent ID returned by the inventory. If no source workspace exists, pass the verified main checkout with `--cwd`.

```bash
common=$(git -C "$ROOT" rev-parse --path-format=absolute --git-common-dir) || exit 1
source=(--workspace "$SOURCE_WS")
# If the repository has no source workspace, use source=(--cwd "$ROOT").
herdr worktree list "${source[@]}" |
  jq -e --arg repo "$common" --arg parent "${SOURCE_WS:-}" '
    .result.source | .repo_key == $repo and (.source_workspace_id // "") == $parent
  ' || exit 1
```

Create when the reserved path has no checkout. Otherwise, inspect the inventory for `open_workspace_id` and open the existing checkout only if it is closed. Use `--no-focus` for background work.

```bash
result=$(herdr worktree create "${source[@]}" --branch "$BRANCH" \
  --base "$BASE_SHA" --path "$WT_PATH" --no-focus) || exit 1

# For an existing checkout that is closed in Herdr:
# result=$(herdr worktree open "${source[@]}" --path "$WT_PATH" --no-focus) || exit 1
```

Use the response IDs to read the workspace and pane back from Herdr. Compare their identities and paths before starting an agent. This example assumes canonical absolute paths and a checkout with an assigned branch and pinned starting commit.

```bash
workspace=$(jq -er '.result | select(.type == "worktree_created" or
  (.type == "worktree_opened" and .already_open == false)) | .workspace.workspace_id' <<<"$result") || exit 1
test "$workspace" != "${SOURCE_WS:-}" || exit 1
tab=$(jq -er '.result.tab.tab_id' <<<"$result") || exit 1
pane=$(jq -er '.result.root_pane.pane_id' <<<"$result") || exit 1
terminal=$(jq -er '.result.root_pane.terminal_id' <<<"$result") || exit 1

herdr worktree list "${source[@]}" |
  jq -e --arg repo "$common" --arg parent "${SOURCE_WS:-}" --arg path "$WT_PATH" --arg id "$workspace" --arg branch "$BRANCH" '
    .result | .source.repo_key == $repo
      and ($parent == "" or .source.source_workspace_id == $parent)
      and any(.worktrees[]; .path == $path and .open_workspace_id == $id and .branch == $branch)
  ' || exit 1
herdr workspace get "$workspace" |
  jq -e --arg id "$workspace" --arg tab "$tab" --arg repo "$common" --arg path "$WT_PATH" '
    .result.workspace | .workspace_id == $id and .active_tab_id == $tab
      and .worktree.is_linked_worktree and .worktree.repo_key == $repo and .worktree.checkout_path == $path
  ' || exit 1
herdr pane get "$pane" |
  jq -e --arg id "$workspace" --arg tab "$tab" --arg pane "$pane" --arg terminal "$terminal" --arg path "$WT_PATH" '
    .result.pane | .workspace_id == $id and .tab_id == $tab and .pane_id == $pane and .terminal_id == $terminal
      and .cwd == $path and (.foreground_cwd // .cwd) == $path
  ' || exit 1
test "$(git -C "$WT_PATH" symbolic-ref --short HEAD)" = "$BRANCH" || exit 1
test "$(git -C "$WT_PATH" rev-parse HEAD)" = "$BASE_SHA" || exit 1
```

For the `--cwd` case, use the same selector in the inventory checks until Herdr reports a source workspace ID. For an already-open checkout, inspect that workspace and its live pane directly and confirm the same Git and Herdr placement before considering reuse. Herdr uses the existing tip when the branch already exists, even when `--base` is supplied. On a mismatch or timeout, reconcile the checkout and workspace inventories before retrying.

## Close and remove safely

- `workspace close` closes Herdr state only. Closing a parent workspace while linked worktree workspaces remain open requires `--group`.
- `worktree remove --workspace ID` removes the Git checkout and its Herdr workspace; it does not delete the branch. Dirty checkouts require `--force` only when Git refuses removal.
- Git rejects a repository owned by another user by default. Use `--trust-repository` only after independently verifying the resolved path; the option applies to that command and does not change Git configuration.

For the complete syntax and current behavior, consult the linked [official worktree section](https://herdr.dev/tui/docs/cli-reference/#worktrees).
