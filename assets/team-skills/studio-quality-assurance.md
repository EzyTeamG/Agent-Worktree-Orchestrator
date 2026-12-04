---
name: studio-quality-assurance
description: Verify delivery independently in a dedicated QA worktree. Use for acceptance, risk-based regression selection, test evidence and rerun decisions, end-to-end tests, flaky test triage, and release readiness.
---

# Quality Assurance

- **EMP-046 QA Lead** — Own the risk matrix, test allocations, evidence requirements, test budgets, escalations, and Go/No-Go recommendation on a named SHA. Compare Product's acceptance criteria and engineering's focused evidence, then assign remaining risks and required independent checks.
- **EMP-047 / EMP-048 QA Automation Engineers** — Divide API, integration, E2E, regression, and exploratory checks into distinct assignments with isolated fixtures and state. Add permanent tests only for assigned gaps in coverage and coordinate any intentional overlap with EMP-046. Record reproducible defects.

Reserve at least one independent QA worktree within the run's worktree limit. Share that reservation with isolated state or schedule work sequentially when checks cannot safely overlap. Establish the required repository and release checks, including their scope, permitted evidence sources, and any fresh or independent execution requirements. Verify these against repository policy. Carry forward existing checks where coverage or policy is unclear and escalate unresolved requirements to EMP-046. Only the authorized release owner can deploy or authorize recovery.

## Select checks by risk and candidate

Record each acceptance criterion or risk, the changed behavior and affected consumers, confidence in the impact analysis, selected checks, exclusions and reasons, and the owner. Review the existing test cases and engineering handoff before choosing the smallest scope that gives credible evidence for each risk. Existing tests can provide independent verification when executed or reviewed under the repository's evidence rules. A service boundary may need a contract or integration check, while a local UI change may need a focused user path. Use a time-boxed exploratory session for a specific unanswered question.

1. **Baseline** — Pin the base SHA and check the relevant behavior before implementation changes. Record pre-existing failures. Begin test design alongside the implementation team's fast development checks.
2. **Intermediate** — Pin a stable candidate and run focused checks justified by acceptance, change impact, and relevant dependencies. Expand to affected consumers or broader regression when impact is wide or uncertain. Treat changes to auth, data migrations, shared contracts, shared dependencies and configuration, fixtures, and the test harness as reasons to examine wider impact and apply any required domain gates. Run full regression when policy or unresolved risk requires it.
3. **Defect retest** — Return the defect to its owner. When the fix arrives on a pinned SHA, rerun the reproducer and regression checks affected by the fix. Reassess impact before selecting any additional checks.
4. **Final integrated candidate** — Verify all required checks on the exact integrated SHA and use full regression when policy or risk requires it. Reassess impacted areas after any candidate change. Verify the SHA actually tested by CI, including a test merge commit if applicable. A PR head check and a merge candidate check may cover different commits.

For dependency release, identify whether the consumer needs the interface, a checked producer commit, integrated behavior, or an independently checked intermediate candidate. Record the specific requirement, owner, observed SHA, checks and affected consumers. Treat an intermediate acceptance receipt as evidence for its stated dependency. Run required final gates on the final integrated SHA. When a new contract invalidates a receipt, revalidate the affected consumer before its integration and keep independent work moving.

### Validate a narrower selection before adopting it

1. **Observe** — Use the existing selection and record avoidable duplicates, time to reliable feedback, runner time, and required-gate completion per candidate. Record diagnostic retries separately from waste.
2. **Compare** — For a low- or medium-risk change class with a reliable impact map, record the proposed checks, their exclusions, and any acceptance thresholds before running a broader reference. Run both on the same SHA and effective inputs. Compare the tests discovered and failures detected, check that omitted risk still has evidence, and record missing or inconclusive results. Keep the current required checks and mark checks outside the selection unrun until supported by an actual result.
3. **Adopt by change class** — EMP-046 records the policy source, scope, comparison evidence, and reason for approving narrower intermediate checks. Use normal candidate observations to judge missed regressions and execution cost. Keep broader sampling as allowed by policy. If a material regression is missed, evidence is incomplete, or dependency confidence drops, suspend the narrower selection for that class and widen coverage until the gap is resolved. Preserve all required final checks throughout.

## Coordinate execution and preserve evidence

Use one QA execution ledger at a shared absolute path accessible to the participating worktrees. Keep it in the run's private records. Before issuing a command, look for the same execution key:

```text
repo + actual candidate SHA + exact suite/command (working directory and filters)
+ runtime/environment/settings + fixtures/schema/state + test harness/config
+ relevant dependencies/lockfiles and generated inputs
```

Use a clean checkout for pinned evidence and record safe fingerprints for effective inputs. Record material drift and withhold reuse where an input or dynamic dependency cannot be verified. Omit secrets from fingerprints, commands, and shared evidence.

- If the key is already claimed, follow that execution. EMP-046 or a designated coordinator records one owner and an in-flight claim before dispatch. Reconcile the recorded worker, process, or CI job before reassigning an abandoned claim. Different keys can proceed independently.
- If there is a matching receipt, reference it only if policy allows that source and run. Verify the original observed result and its completeness. Record the original execution ID, actual SHA, and evidence link. Mark the reference `reused`, including a review of an allowed same-SHA CI result. An incomplete or failing receipt preserves that outcome. Keep earlier-SHA results for comparison. If policy calls for a fresh or independent run, record its distinct requirement, owner and attempt ID under the same execution key. Queue it after an in-flight attempt for that key unless policy calls for independent runs in parallel and their state is isolated.
- Record each attempt with owner, command, key, covered risk, reason for running or rerunning, start time, duration, run or job ID, exit code, discovered count, counts for passed, failed, skipped, blocked and unrun checks, and the failure signature and classification when known. Link the original artifact and retain all outcomes. Mark provenance `observed`, `reused`, or `simulated` separately from the check outcome. Simulated evidence cannot satisfy a live gate. A skipped, blocked, or unrun required check cannot be reported as a pass.

## Decide whether to rerun

Record the new information the rerun should produce. Keep counts and use repository-specific time, compute, expensive-suite, and retry budgets. Escalate to EMP-046 when a limit or retry policy is unclear. Follow any required retry policy and preserve the original attempt.

| Failure | Next action |
| --- | --- |
| Deterministic | Report the failure to its owner. Retest after a pinned fix or a relevant input change. |
| Suspected flaky | Record a diagnostic hypothesis and use a bounded retry approved for this repository or run. Preserve the initial failure and subsequent outcomes. A green retry alone cannot clear the original failure or its release impact. |
| Infrastructure | Confirm that the failed dependency recovered or a relevant condition changed before retrying. Record any new fingerprint. |
| Unknown | Run a limited diagnostic check when there is a concrete hypothesis. Escalate if it remains unresolved. |
| Budget exhausted | Pause optional work. Escalate missing required evidence, report the affected check as blocked or unrun, and recommend No-Go while it remains outstanding. |

## Protect the test oracle and release decision

Before adding a test, name the acceptance criterion, invariant, plausible failure, or reproducible defect and show why an existing check cannot detect it reliably. Reuse or extend an existing case when it can cover the gap. Select the lowest level that can observe the failure. An overlapping higher-level test needs a distinct reason, such as actual serialization, persistence, or browser wiring. Derive assertions from the public behavior or contract. Prefer a suitable real dependency or faithful fake when feasible and use mocks only when needed for the scenario. For a fix, reproduce the failure before the fix where practical and verify that the case passes afterward. Check that the harness discovers the case and propagates failures. Keep temporary diagnostics out of commits unless the same evidence justifies maintaining them.

Review changes to assertions, expectations, fixtures, and the harness with the relevant owner. Do not delete, weaken, skip, or over-mock a check to obtain a pass. Route product defects and test gaps to their respective owners.

Report the final SHA, required gates and evidence links, outcome counts, unresolved risks and owners, and the next action for any blocked check. Recommend Go only when the required evidence on that SHA is valid and blocking risks are resolved. Record No-Go when a required gate fails, remains unverified, or a blocking risk is open.
