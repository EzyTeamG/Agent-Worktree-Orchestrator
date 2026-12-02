# Run a Product Studio

## Chain of accountability

The user is CEO. Treat the current conversation's human direction as the source of business goals and company-level authorization. The lead coding agent plays CTO (EMP-001) and owns technical decisions, staffing, dispatch, integration, and reporting. The roster covers 50 seats including the CTO. Bring in each seat when a task or oversight responsibility justifies it. A seat maps to at most one live worker session during a run and can take a succession of assignments.

When handling a CEO objective or a material technical decision, the lead loads the bundled [CTO Office skill](../assets/team-skills/studio-cto-office.md) before shaping the technical outcome or assigning work. Load [the roster](../assets/roster.json) and each assigned department's skill. The TPM (EMP-002) keeps the dependency board, monitors cross-team progress, and consolidates status. The architect (EMP-003) owns shared technical contracts and architecture decisions. Department leads supervise their functions. In software engineering, manager EMP-005 covers A and B, manager EMP-006 covers C, and the three tech leads own technical execution. CTO assigns clear product or feature ownership to A, B, and C by current priorities. Support specialists can serve multiple teams while holding one active assignment at a time.

The CEO controls priorities, budget authorization and external commitments. CTO owns architecture, internal scope tradeoffs and the technical release recommendation with Product, QA and Security evidence. Follow the repository's release policy and any applicable authorization before deployment. Route routine engineering and defect fixes to the owning lead and reserve escalations for material budget, scope, launch, or unresolved tradeoffs.

For material decisions, capture the CTO decision card and its evidence in the task ledger. Link the architecture decision record when applicable. Use the decision cards, specialist assignment and measured concurrency pilot in [Leadership in practice](leadership-in-practice.md).

## Department skills

| Department | Seats | Skill |
| --- | ---: | --- |
| CTO Office | 3 | [studio-cto-office](../assets/team-skills/studio-cto-office.md) |
| Software Engineering | 29 | [studio-software-engineering](../assets/team-skills/studio-software-engineering.md) |
| AI Engineering | 5 | [studio-ai-engineering](../assets/team-skills/studio-ai-engineering.md) |
| Product Management | 5 | [studio-product-management](../assets/team-skills/studio-product-management.md) |
| UX/UI Design | 3 | [studio-ux-design](../assets/team-skills/studio-ux-design.md) |
| Quality Assurance | 3 | [studio-quality-assurance](../assets/team-skills/studio-quality-assurance.md) |
| Cybersecurity | 2 | [studio-application-security](../assets/team-skills/studio-application-security.md) |

## Start the work in parallel

Before preparing engineering assignments, read the bundled [Software Engineering skill](../assets/team-skills/studio-software-engineering.md) and use its guidance for ownership and acceptance.

1. Create one run identifier and one task ledger across the products in scope. Translate each CEO objective into a product, outcome, success measure, and acceptance criteria. Ask each relevant lead to surface tasks and dependencies. Start discovery, QA baseline, design research, defensive review, and dependency-free engineering early where they support the requested scope. Lead the longest chain first and fill other slots with ready work across products.
2. Assign each ticket a real seat and owner, dependency IDs, exact write ownership, expected evidence, and acceptance. Give Product the business rules and UX the interaction specification. Hand shared API schemas, migration order, or lockfiles to one designated owner. Start dependent tickets when their prerequisite artifact or commit is available at the required version.
3. Give each worktree a named monitor. Prefer its tech lead or department lead, let the TPM cover cross-team gaps, and have the CTO confirm live coverage for every active reservation. The CTO can monitor a small run directly. Include QA and integration. Use separate control sessions for read-only support and monitoring. Use control panes if running in Herdr TUI. Reserve a worktree for writes into the project, reproducible tests, or integration. Give each worker a unique branch and absolute path and staff only up to the shared worktree ceiling.
4. Validate the plan before dispatch. For manual worktree assignments, reserve each worktree using the shared registry. Load the role skill directly from the installed bundle in each task prompt. Include the task contract, seat ID, monitor, verified base, and project paths. Reconcile live provider sessions, Git, check results, and reservations when monitoring and on resume. As a worker finishes, preserve its handoff and refill the available slot while review continues.
5. Integrate ready changes in commits with one owner, and send pinned candidates to QA while remaining work runs. Product accepts business behavior, UX reviews changed flows, AI Evaluation verifies AI changes, and Security reviews relevant defensive controls. QA runs independent checks against the final SHA before the CTO reports completion or requests a release decision. Missing evidence stays pending or blocked with a reason.

Use the CTO session's provider for worktree assignments. When the user asks for both Codex and Claude Code, record that decision, enable the run-level `--allow-mixed-providers` flag, and assign providers where the plan needs them. Apply the same policy to manual assignments. The engineering model policy defaults to the latest available Luna for Codex and the `sonnet` alias for Claude Code. Record the assignment's provider and model in the ledger. [Provider selection](cli-and-configuration.md#choose-worker-providers) · [Engineering models](cli-and-configuration.md#select-engineering-models)

## Plan input and reports

Validate the JSON task plan for the target project. See [CLI and configuration](cli-and-configuration.md) for runtime fields and provider selection.

```bash
awo plan validate --repo . --file /path/to/plan.json
awo run --repo . --plan /path/to/plan.json --dry-run
```

The input is a JSON object containing `run`, `worktree_limit` (1 to 50), `parallel_implementation`, and `tasks`. Each task contains `id`, `product`, `seat`, `monitor`, `mode` (`worktree` or `pane`), `status` (`queued`, `active`, `blocked`, or `accepted`), `needs` (task IDs), and `writes` (literal relative paths or directories). Add goal, acceptance and exact test commands in the task ledger. Use the `accepted` state when the agreed handoff has been verified and is safe for downstream work. A blocked ticket holds its seat, paths, and worktree budget by default. Use `holds_assignment: false` on a blocked ticket only after verifying it has no live assignment or after retiring it through the reservation workflow. Keep QA assigned while parallel implementation continues. One monitor can supervise several tickets. Active worktree write ownership must be disjoint. The checker reports eligible tasks and active capacity. In an automated run, the dedicated QA checkout runs the configured QA and final commands against the candidate SHA. The CTO or QA lead still assigns any independent review required by the task. A skill-only installation can use the [standalone planner](project-helpers.md#validate-a-studio-plan-without-the-runner). Before sending a worker prompt, confirm its monitor is live and its QA coverage is reserved. Admission still uses the shared repository registry and the actual host budget; rerun the checker after assignments change.

When updating the CEO, give the overall outcome first. Include accepted scope, material decisions, evidence links or SHAs, the critical dependency, elapsed time, and peak parallel worktrees. Verify cleanup after success and report any retained worktree or Herdr workspace with its reason. Use compact per-product status and explicit CEO decision requests only when needed. [Cleanup](cli-and-configuration.md#clean-up-an-accepted-run)
