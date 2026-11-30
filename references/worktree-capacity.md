# Worktree capacity and parallel dispatch

## Count assignments

Use one repository-wide reservation per assigned linked checkout, across all runs of this skill against the same Git common directory. Count the assigned QA and integration checkouts. Count launch attempts, blocked workers, and work under review until they are reconciled and the assignment is released. An inactive, preserved checkout may be reused after review. Keep one lead in the existing control checkout. Register existing worktree workers that participate in the run before dispatching more. Account for other active checkouts separately by reducing the capacity available to the skill. Coordinate with other operators on the same repository. All controllers should use the same lower effective limit when one applies. The registry enforces the absolute ceiling for all controllers and the effective limit supplied to each admission.

A run with capacity 50 can use 49 implementation worktrees and one QA worktree, or 48 implementation worktrees, one QA worktree, and one integration worktree. For smaller budgets, use the QA worktree for integration when possible. With capacity one, work sequentially, then schedule dedicated QA after the implementation reservation is released. A ceiling lower than current usage stops admissions until usage falls. Hold the QA reservation throughout a parallel run, even when QA waits for an integrated candidate.

## Reserve before assigning a path

Run from the lead Herdr pane. Set `SCRIPTS` to the skill's absolute `scripts` directory, `ROOT` to the Git project root, and `LIMIT` to the effective budget, between 1 and 50. Use unique task IDs for each run or attempt, such as `run-20261129-a/qa`.

```bash
slots() { python3 "$SCRIPTS/worktree_slots.py" --repo "$ROOT" "$@"; }
slots list
slots reserve "$TASK_ID" --role "$ROLE" --path "$WT_PATH" --limit "$LIMIT"
```

Continue only after a successful reservation. For a new checkout pass the exact reserved absolute path to `herdr worktree create --path "$WT_PATH"` with the checked branch and base. For a reusable checkout, find the live workspace or use `herdr worktree open --path "$WT_PATH"`. Follow [Herdr commands](herdr-cli.md) for invocation, verification, and launch. A reserved path belongs to one assignment regardless of whether its workspace has extra panes.

The registry serializes changes in the shared Git metadata directory. Use it for admission, and keep test evidence and progress in the task ledger. A duplicate reservation or capacity error means the dispatcher must reconcile or queue the task. If the registry is unavailable, recover access before dispatching. A checkout retains its reservation across a restart, lost socket, timed-out launch, or ambiguous prompt.

## Fill a rolling queue and release safely

1. Reserve QA capacity. Build a queue of tasks whose dependencies and interfaces are ready. Assign disjoint owned paths and independent test resources.
2. Use a known resource budget to fill available slots from the ready queue. When resource cost is uncertain, measure RAM, disk, and service pressure with a small initial cohort and expand while it runs. Confirm the pane is ready and submit each assignment once. For a single dispatcher use `herdr agent prompt NAME "$PROMPT"` without waiting for one worker to finish before launching the next. Reconcile status and evidence periodically. A returned submission receipt does not confirm a turn started.
3. As tasks settle, confirm the pane has no active or queued task, preserve the diff and evidence, and retire the assignment. Release only after those checks. For a failed or interrupted launch, reconcile Git and Herdr before deciding whether the next step is resume or release. Never expire a reservation merely because it is old.

```bash
slots release "$TASK_ID" --verified-inactive
```

4. Refill vacancies with ready work and use the same checkout when it can be safely handed off. A release frees capacity and leaves the worktree, branch, and workspace available.
5. Review and integrate each ready branch while other workers continue. Commit integration changes serially. Start baseline checks and fixture setup early, run focused checks on intermediate candidate SHAs, and have QA verify a clean checkout at the final candidate SHA. Record commands, exit codes, and evidence. When QA doubles as the integration checkout, preserve the current test SHA before changing it. Repeat affected gates on the new SHA after a fix.
