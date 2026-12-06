# Agent recovery

Use the existing inspect, change, and verify loop for normal work. Enable guided repair for a task when its focused checks can distinguish a correct change from a reproducible failure. Keep provider and tool permissions within the authorized run scope. [ReAct](https://arxiv.org/abs/2210.03629) · [Agentless](https://arxiv.org/abs/2407.01489)

## Configure a task

Add `repair_attempts` to the implementation worktree task. Choose an integer from 0 to 2. A missing value means zero. A positive value requires nonempty task `checks`. Budget one turn first, and use the second when a different failure could justify another targeted change. Pick existing, trusted tests, build checks, or static checks with a meaningful exit status. Configure check outputs and caches outside the assigned checkout so the runner can verify a clean checkpoint. Keep required integration and final QA checks in their existing phases. [Testing policy](testing-policy.md) · [Testing and static-analysis feedback](https://arxiv.org/abs/2412.14841)

Example fields within an implementation task for cache behavior.

```json
{
  "repair_attempts": 1,
  "checks": [["python3", "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_cache.py"]]
}
```

```bash
awo plan validate --repo . --file plan.json
awo run --repo . --plan plan.json --backend native --dry-run
awo run --repo . --plan plan.json --backend native
awo report --repo . --run RUN
```

Guided turns require the scoped Native backend and use the existing worker capacity, checkout ownership, and provider settings. Herdr and runs with inherited full access use manual recovery. Opt in with a verifier that returns exit code 1 for a behavioral failure and distinct codes for setup or usage errors. AWO recognizes common missing-module, permission, and argument errors and escalates them. The verifier remains responsible for distinguishing other environment errors from behavioral failures. Permission requests follow the [worker input procedure](cli-and-configuration.md#handle-worker-input).

## Follow the recovery decision

| Observed state | Recovery decision |
| --- | --- |
| Worker finishes and its focused checks pass | Continue through the configured handoff, integration, and final QA gates. |
| A focused check fails on a clean, collected commit and the budget allows a new attempt | Keep the rejected commit and check receipt. Reuse the original assigned checkout and start a fresh, scoped turn with the failed check and candidate evidence. |
| The fingerprint recurs, the new candidate repeats a rejected tree, or the repair budget is exhausted | Stop automatic repair and use the recorded evidence for a CTO handoff. |
| The worker, check, or checkout cannot be verified safely | Preserve the checkout. Reconcile liveness, ownership, inputs, and results before dispatching any follow-up. |
| An integration conflict or final QA failure remains | Keep the affected commits and evidence for the integration owner and CTO. Review the failed gate before selecting a new candidate. |

A failure fingerprint combines the check command digest, command index, exit status, failure kind, and a digest of bounded, normalized diagnostics when available. It can match across candidate SHAs. Treat a match as a stop signal for the current strategy. Variable output can produce a different fingerprint for the same underlying problem, so inspect the receipt and rejected SHA before editing. The task budget still caps guided turns, and the supervisor bounds each turn with its existing timeout.

Independent tasks can proceed while the repair waits for capacity. For an opted-in task, successful task checks precede publication of `handoff_verified`. Final acceptance remains tied to the integrated candidate and its QA receipts.

Before editing during a repair turn, state a falsifiable hypothesis and the smallest check that could distinguish it from a plausible alternative. Record the hypothesis, observation, and rejected approach in the optional `recovery_evidence` attached to the completed worker outcome. AWO labels these notes as worker-reported. Gate receipts provide verification evidence. Reuse a recorded check until a meaningful input changes, a diagnostic run could yield new information, or a required gate calls for a fresh observation. Preserve useful test assertions and keep raw model traces, credentials, and sensitive output out of the handoff. [Reflexion](https://arxiv.org/abs/2303.11366)

## Escalate with evidence

Open `recovery.escalations` in `awo report` to find the stage, reason, and SHA. Read the task's `recovery` record and worker `attempts` alongside the matching check receipt. A guided attempt lists its rejected SHA in `repair_from` and its retained Git reference in `repair_ref`. The check key and zero-based command index identify the relevant result. Use the run and task IDs, affected worktree and branch, and base and candidate SHAs to make the handoff reproducible. Review available project diagnostics locally and pass sanitized excerpts when the recipient needs them. Record which hypotheses the evidence ruled out, which alternatives remain, the consumed budget, the impact, and the decision needed.

1. **Diagnose independently.** Ask a reviewer or specialist to inspect the pinned commit and observed failure before sharing the initial diagnosis. Use an isolated fixture or a read-only review where practical. Ask for a discriminating observation and a candidate verification plan. EMP-003 can lead a deeper investigation for the CTO. EMP-046 owns independent QA evidence. [Technical research protocol](../assets/team-skills/references/technical-research.md)
2. **Recover from a clean checkpoint.** Pick an approved known-good SHA. Preserve the original branch and checkout while testing a new hypothesis in a fresh AWO run with a distinct ID, pinned `base_sha`, a single owner for each write scope, and the smallest reliable checks. Compare candidates against the same base and fixtures where practical. Use the normal capacity and QA rules. [Git worktrees](https://git-scm.com/docs/git-worktree)
3. **Replan or stop.** Preview a revision for unstarted work with `awo plan export` and `awo plan repair`. Use a follow-up run for a completed or dispatched assignment that needs a different scope. Consider keeping the current implementation when evidence is inconclusive or the remaining risk and cost outweigh the value. Escalate missing requirements, risk-bearing decisions, and authorization questions to the appropriate owner. [Plan revision](cli-and-configuration.md#revise-an-existing-plan)

## Implementation and evaluation plan

| Phase | Deliverable and acceptance evidence |
| --- | --- |
| Guided recovery | Validate the task budget, persist failed checks keyed by SHA and recurring evidence, and verify one scoped repair can pass the same checks on a new candidate. Exercise repeated failures, unchanged candidates, and budget exhaustion without a new automated turn. Exercise handoff ordering, final QA, and restart reconciliation. |
| Operator pilot | Run representative, isolated tasks against a fixed-retry baseline and guided repair with the same provider, model, repository state, fixtures, and checks. Count accepted recoveries, repair turns, repeated checks, regressions, escalations, elapsed time, and provider usage when available. Track cases where a worker finished and a gate still failed. Repeat variable cases and report sample sizes and medians. |
| Bounded search trial | Use pilot evidence to decide whether to test two or three alternative patches from a shared checkpoint. Define the verifier, spend limit, and pruning rules before running a trial. Consider more expensive search only after ordinary recovery is exhausted and a reproducible verifier can distinguish the candidates. [Tree of Thoughts](https://arxiv.org/abs/2305.10601) · [Language Agent Tree Search](https://arxiv.org/abs/2310.04406) |

In the first phase AWO automates the guided repair decision. The CTO coordinates independent review, checkpoint selection, replanning, and any search trial. Research results motivate those choices. Runtime cost and recovery success in AWO require the operator pilot.

For the pilot, define recovery success as final acceptance among tasks whose initial focused check failed. Use `recovery.guided_attempts` and `recovery.tasks_integrated_after_repair` to count repair activity. Pair the latter with the final acceptance result before counting a recovery as a success. Use the check and attempt records to measure repeat signatures and turns per recovery. Record missed defects and the share of escalations that needed a separate decision. If the guided policy helps, isolate the effect of the hypothesis prompt, independent review, and checkpoint restart in separate comparisons before expanding automation.
