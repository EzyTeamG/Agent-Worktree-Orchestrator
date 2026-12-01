# Group supervision

## Lead, monitors, and workers

- **Lead coding agent:** partition the plan into groups by shared context or dependencies. Reserve QA and worker slots, start each monitor and worker, and assign their mission. Keep the authoritative task ledger and make dispatch, recovery, and integration decisions. Use Codex, Claude Code, or both according to the run.
- **Group monitor agent:** monitor assigned workers and worktrees from its own control session. Read runner status and check results, validate progress against Git and recorded checks, and report completed work, blockers, and any missing agent to the lead. Keep the rest of the group moving when one worker stalls. The monitor has read-only ownership and leaves edits, launches, Git mutations, and merges to their assigned owners.
- **Worker and QA agents:** work only in their assigned checkouts. Report changed paths, check results, evidence, and candidate SHA. Include QA and any separate integration assignment in the supervision map.

For a large run, start multiple monitors so the lead can focus on dispatch and integration. For a small run, one monitor can cover the whole pool. Use separate control sessions for monitors. In Herdr TUI these can be separate panes. If a monitor needs a dedicated linked checkout, reserve and count it within the same limit. Include monitor processes when estimating host and model capacity.

## Check coverage each dispatch cycle

1. Give every reservation a task ID of the form `RUN-ID/task-id`. Keep a local JSON map from each monitor's recorded name to the reserved task IDs it owns. Use a separate task ledger for the associated paths, branches, and worker identities.
2. After allocating a group and after each reassignment or release, reconcile the map against the reservation registry. Confirm each monitor is live and each assigned checkout has the expected Git branch and worker. When using Herdr, cross-check workspace, pane, and agent IDs with `herdr agent list` and the workspace listings. Check the worker's actual state before sending or repeating a prompt.
3. Restore missing coverage by assigning a live monitor or replacing a failed monitor and updating the map. Check Git, transcripts, and test evidence before retrying interrupted assignments. Continue independently covered work when another group is blocked.
4. Have monitors report actionable changes immediately and batch routine updates. Keep checks frequent enough to refill a free slot without making each monitor or lead wait for a worker's entire task. Continue monitoring until every requested worktree is verified, released, or reported blocked with evidence.

Example `groups.json`:

```json
{
  "monitor_api": ["run-a/api", "run-a/shared-contract"],
  "monitor_web": ["run-a/web", "run-a/qa"]
}
```

```bash
python3 "$SCRIPTS/worktree_slots.py" --repo "$ROOT" coverage \
  --run run-a --groups /path/to/groups.json
```

The command exits nonzero for missing, duplicate, or unexpected task IDs. A successful audit confirms the coverage map. Verify live monitor and worker states in the selected backend.
