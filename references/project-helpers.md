# Standalone project helpers

Run the scripts from a trusted checkout or the installed skill. Set these example paths for your project:

```bash
ROOT=/absolute/path/to/project
SCRIPTS=/absolute/path/to/skill/scripts
```

## Inspect a repository

The read-only probe reports the Git root, branch, current SHA, linked worktrees, free disk, local CLI versions, and instruction-file presence. It emits JSON.

```bash
python3 "$SCRIPTS/repo_probe.py" --repo "$ROOT"
```

## Reserve and inspect capacity

The standalone reservation command is available when assigning work outside the new runner. Its registry is shared across linked checkouts under Git's common metadata directory. [Worktree capacity](worktree-capacity.md)

```bash
slots() { python3 "$SCRIPTS/worktree_slots.py" --repo "$ROOT" "$@"; }

slots list
slots reserve run-a/api --path /absolute/path/to/worktrees/api --role implementation --limit 8
slots release run-a/api --verified-inactive
slots coverage --run run-a --groups /path/to/groups.json
```

Include QA and integration roles in the shared budget. Release only after verifying the assignment is inactive. See [Group supervision](group-supervision.md) for the monitor map format.

## Keep optional task notes

Use a path outside tracked project files for the optional notes board. Verify status claims against Git, live processes, and test logs.

```bash
BOARD=/path/to/state.json
python3 "$SCRIPTS/state_board.py" --file "$BOARD" init --repo "$ROOT" --max-worktrees 8
python3 "$SCRIPTS/state_board.py" --file "$BOARD" task \
  --id run-a/api --status working --agent worker_api --kind codex \
  --worktree /absolute/path/to/worktrees/api --branch task/api \
  --next-action "Implement and run focused checks"
python3 "$SCRIPTS/state_board.py" --file "$BOARD" show
```

## Validate a Studio plan without the runner

```bash
python3 "$SCRIPTS/studio_plan.py" /path/to/plan.json
```

The planner checks roster assignments, active write paths, dependencies, and worktree capacity, then reports ready and blocked tasks. [Studio operations](studio-operations.md)
