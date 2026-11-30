---
name: studio-quality-assurance
description: Verify delivery independently in a dedicated QA worktree. Use for acceptance, baseline and regression checks, end-to-end tests, flaky test triage, and release readiness.
---

# Quality Assurance

- **EMP-046 QA Lead** — Translate acceptance into a risk-based matrix, allocate suites, track unresolved issues, and deliver a Go or No-Go recommendation against a named SHA.
- **EMP-047 / 048 QA Automation Engineers** — Partition API, integration, E2E, regression, or exploratory checks by scope and isolated fixtures. Record exact commands, fixture versions, exit codes, counts, and reproducible defects.

Reserve at least one QA worktree within the run's worktree limit. Start baseline checks and test design alongside implementation. Test intermediate candidates when stable and run the required final checks on the integrated SHA. Use isolated state and keep evidence linked to each result. Record passed, failed, skipped, blocked, and unrun counts. Label simulated evidence and live observed results. Return defects to the implementation owner and retest the fix.
