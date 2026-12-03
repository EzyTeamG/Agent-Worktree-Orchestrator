# Parallel planning, execution, and recovery

## Planning decision tree

1. Translate user's goal into verified acceptance criteria, constraints and relevant scripts.
2. Build a dependency graph. Classify tasks as: independent, interface-contract prerequisite, integration/QA, or single-threaded mutation.
3. Choose one worker per independent bounded task (not one per arbitrary folder or documentation section). A task is parallel-ready only if scope is disjoint, required contracts are stable, and test side effects can be isolated.
4. Start with one pilot checkout on unfamiliar large repos. Measure checkout size, dependency install cost, RAM and disk while tests run; increase concurrency only with evidence.
5. Use the capacity registry before every assignment. Include the dedicated QA worktree and any separate integration worktree in the limit of 50. Start only task tickets with ready dependencies and confirmed capacity. Refill available slots after reviewing completed work.
6. Within the run, reuse idle workers and their owned worktrees when task scope allows. Queue additional tasks. Do not create a fresh checkout solely because a worker finished a subtask.
7. Assign workers to the CTO session's provider. Enable a mixed run only after the user requests both Codex and Claude Code. Use the authorized run options from the provider and permission policy. [Provider and permission policy](cli-and-configuration.md#choose-worker-providers)

## Schedule for elapsed time

- Identify the longest chain of work required for acceptance. Dispatch its first ready task and any other ready tasks in the same cycle. Prioritize work that unlocks that chain or the most downstream work. Recompute priorities as tasks complete or become blocked.
- Split by independently verifiable outcomes with stable interfaces. Batch small edits with shared context or file ownership into one ticket when the handoff and setup would cost more than the time saved. When a shared edit blocks multiple tickets, assign it one owner and land that prerequisite first. Continue unrelated tickets in parallel.
- Start the QA agent alongside the first implementation tasks. Have it run a baseline, prepare isolated fixtures, and identify acceptance cases. Feed it stable candidate SHAs as work lands, run focused checks early, and run the full relevant suite on the final SHA.
- Keep dispatch, review, and integration moving independently where their inputs are stable. Feed the lead concise updates from group monitors rather than having each worker interrupt the lead for routine status. Preserve and verify each completed branch or diff, then release its assignment and refill the slot while the lead reviews or integrates the previous result. For a blocked task, continue unrelated work. Reassign its slot only after safely preserving the handoff and confirming the old assignment is inactive.
- Increase concurrency while checkout setup, tests, and model calls continue to make progress. Reduce or stagger the expensive steps when memory, disk I/O, shared services, or rate limits slow completed work. Use the oldest ready-task wait and the count of verified outcomes to identify whether dispatch, implementation, review, or QA is holding up delivery.

For example, if a shared API contract unlocks frontend and backend work, start the contract owner, independent bug fixes, and QA baseline together. Launch frontend and backend when the contract lands. Review completed fixes as the other agents continue, and send each testable candidate to QA.

## Task ticket, required before agent start

```yaml
task_id: TASK-007
worker_kind: codex  # inherit the CTO session's provider
objective: concise desired behavior
base_sha: <verified-commit>
owned_paths: [src/module/**, tests/module/**]
shared_contract_owner: TASK-002
dependencies: [TASK-002]
prohibited_effects: [production_write, external_purchase, force_push]
acceptance: [exact observable condition]
checks: [command with expected exit / result]
evidence: [relative path or output artifact]
report: [files changed, checks and counts, SHA, blockers, next action]
```

Ownership restrictions should cover shared manifest/lockfile, schema/migrations, generated API clients, progress matrices and CI config. If two workers require a shared contract, appoint one owner, commit/adopt contract first, then parallelize downstream work.

## Agent lifecycle

- Before prompting, inspect state and recent output to avoid duplicate assignments. `working`: observe; `idle/done`: verify prior output; `blocked`: inspect prompt/question and request human intervention when appropriate; `unknown`: probe once and avoid destructive input.
- Use `awo status` and `awo report` to inspect a run. For `waiting_input`, present the task, its exact question or permission request, the options, and the work waiting on the decision. Answer within your delegation or ask the decision maker. Keep independent work moving while the waiting task retains its assignment. [Worker input](cli-and-configuration.md#handle-worker-input)
- When supervising Herdr manually, use bounded `herdr agent prompt --wait` for a single assignment or independent parallel waiters. Submit ready prompts once and reconcile activity afterward. On timeout inspect state and diff before any retry.
- When a worker reports completion, review diff, changed paths, tests and evidence; compare acceptance criteria. If incomplete, send **one narrow follow-up** with exact remaining criteria.
- Reuse the same checkout on context exhaustion or process crash after confirming the old process has exited and no active equivalent agent exists. Provide a compact handoff, not an exhaustive transcript.
- On repeated identical failures: at most two targeted repair attempts; after a third failing verification, change the hypothesis with evidence, reduce scope or record a blocker. Keep a retry ledger.
- On merge conflicts, pause integration and inspect base/ours/theirs. Never discard unrelated edits to clear conflicts. If a conflict requires contract decisions, return to responsible owner or user.
- After final acceptance, verify the cleanup report. The runner closes eligible worktrees it created and preserves their contents at the reported recovery paths. Review remaining checkouts and their reasons, including dirty files, active sessions, and unverifiable ownership. [Cleanup commands](cli-and-configuration.md#clean-up-an-accepted-run)

## State and status board

Keep one local JSON ledger with task IDs, owner, provider and session identity, worktree path, branch, base SHA, status, acceptance matrix, tests, evidence, retries, blocked reason and last update. Prefer a location excluded from Git for machine-specific state; the optional `scripts/state_board.py` writes atomically.

On restart, reconcile `git worktree list --porcelain`, live process state, Git diffs and heads, and check logs. Compare those observations with the run record. If using Herdr TUI, also check `herdr workspace list` and `herdr agent list` from a Herdr pane.

## Completion report

- Summarize accepted tasks against the requested scope, peak concurrent assignments, elapsed time, and any bottleneck that materially slowed delivery. Record elapsed time from dispatch through final acceptance. Use measured evidence when comparing speed with a previous run.

- One line per task: worker + kind; checkout/branch; state; reviewed diff/commit SHA; exact test command/result and denominator; evidence; blocker/next action.
- One line for integration candidate SHA and acceptance set; explicitly distinguish unit, integration, mocked, live/staging, production readiness.
- Preserve project-specific commit, deployment, release, privacy, financial and approval policies. Never automatically publish or push.
