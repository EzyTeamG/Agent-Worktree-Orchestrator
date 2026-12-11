# Run a Product Studio

## Chain of accountability

The user is CEO. Treat the current conversation's human direction as the source of business goals and company-level authorization. The lead coding agent plays CTO (EMP-001) and owns technical decisions, staffing, dispatch, integration, and reporting. The bundled roster covers 53 seats including the CTO, and each project can add specialist seats that the CTO approves. `awo staff list` reports the combined count. Bring in each seat when a task or oversight responsibility justifies it. A seat maps to at most one live worker session during a run and can take a succession of assignments.

When handling a CEO objective or a material technical decision, the lead loads the bundled [CTO Office skill](../assets/team-skills/studio-cto-office.md) before shaping the technical outcome or assigning work. Load [the roster](../assets/roster.json) and each assigned department's skill. The TPM (EMP-002) keeps the dependency board, monitors cross-team progress, and consolidates status. The architect (EMP-003) owns shared technical contracts and architecture decisions. Department leads supervise their functions. In software engineering, manager EMP-005 covers A and B, manager EMP-006 covers C, and the three tech leads own technical execution. CTO assigns clear product or feature ownership to A, B, and C by current priorities. Support specialists can serve multiple teams while holding one active assignment at a time.

The CEO controls priorities, budget authorization and external commitments. CTO owns architecture, internal scope tradeoffs and the technical release recommendation with Product, QA and Security evidence. Follow the repository's release policy and any applicable authorization before deployment. Route routine engineering and defect fixes to the owning lead and reserve escalations for material budget, scope, launch, or unresolved tradeoffs.

For material decisions, capture the CTO decision card and its evidence in the task ledger. Link the architecture decision record when applicable. Use the decision cards, specialist assignment and measured concurrency pilot in [Leadership in practice](leadership-in-practice.md).

Give EMP-003 ownership of a technical investigation when tool behavior, an incident, or a choice of architecture requires evidence for a CTO decision. Record the decision question and case ID in the existing task ledger. Research and routine engineering can proceed together when the decision does not block an assignment. Attach the investigation's conclusion and evidence to the affected decision or ticket before releasing work that depends on it. [Technical research protocol](../assets/team-skills/references/technical-research.md)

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
| Technical Staffing | 3 | [studio-technical-staffing](../assets/team-skills/studio-technical-staffing.md) |

When the team lacks a skill an outcome needs, the CTO opens a staffing request for EMP-051. EMP-052 researches the skill and EMP-053 builds and tests the bundle. The CTO approves the project seat before it receives work. [Technical staffing workflow](../assets/team-skills/references/technical-staffing.md) · [Assign an approved project specialist](cli-and-configuration.md#assign-an-approved-project-specialist)

## Start the work in parallel

Before preparing engineering assignments, read the bundled [Software Engineering skill](../assets/team-skills/studio-software-engineering.md) and use its guidance for ownership and acceptance.

1. Create one run identifier and one task ledger across the products in scope. For a feature request, the CTO gives the outcome and constraints to EMP-038. The assigned product manager writes the first useful stories and observable acceptance scenarios. Ask the technical lead for the first safely executable tickets. Start QA baseline, discovery, design research, defensive review, and independent engineering where they support the requested outcome. Lead the longest chain first and fill other slots with ready work across products.
2. The technical lead assigns each ticket a seat and owner, exact write paths, and the acceptance evidence expected from the engineer. Delegate reversible choices inside that scope and give each shared API schema, migration order, or lockfile one owner. Ask the TPM to track the earliest prerequisite evidence for each waiting task, its owner, and the next action. Start dependent work when that evidence is available at the required version.
3. Give each worktree a named monitor. Prefer its tech lead or department lead, let the TPM cover cross-team gaps, and have the CTO confirm live coverage for every active reservation. The CTO can monitor a small run directly. Include QA and integration. Use separate control sessions for read-only support and monitoring. Use control panes if running in Herdr TUI. Reserve a worktree for writes into the project, reproducible tests, or integration. Give each worker a unique branch and absolute path and staff only up to the shared worktree ceiling.
4. Validate the plan before dispatch. For manual worktree assignments, reserve each worktree using the shared registry. Load the role skill directly from the installed bundle in each task prompt. Include the task contract, seat ID, monitor, verified base, and project paths. Reconcile live provider sessions, Git, check results, and reservations when monitoring and on resume. As a worker finishes, preserve its handoff and refill the available slot while review continues.
5. Integrate ready changes in commits with one owner, and send pinned candidates to QA while remaining work runs. Product accepts business behavior, UX reviews changed flows, AI Evaluation verifies AI changes, and Security reviews relevant defensive controls. QA runs independent checks against the final SHA before the CTO reports completion or requests a release decision. Missing evidence stays pending or blocked with a reason.

Apply round preferences before saved project preferences, then inherit the CTO's provider. For an approved distribution use `--worker-provider plan` and assign providers to the relevant tasks. Keep the chosen work method independent of the CLI. Apply the same policy to manual assignments. The engineering model policy defaults to the latest available Luna for Codex and the `sonnet` alias for Claude Code. Record the assignment's provider and model in the ledger. [Provider selection](cli-and-configuration.md#choose-worker-providers) · [Engineering models](cli-and-configuration.md#select-engineering-models)

## Plan input and reports

Validate the JSON task plan for the target project. See [CLI and configuration](cli-and-configuration.md) for runtime fields and provider selection.

```bash
awo plan validate --repo . --file /path/to/plan.json
awo run --repo . --plan /path/to/plan.json --dry-run
```

The input is a JSON object containing `run`, `worktree_limit` (1 to 50), `parallel_implementation`, and `tasks`. Each task contains `id`, `product`, `seat` (a roster seat or an [approved project seat](cli-and-configuration.md#assign-an-approved-project-specialist)), `monitor`, `mode` (`worktree` or `pane`), `status` (`queued`, `active`, `blocked`, or `accepted`), `needs` (task IDs), and `writes` (literal relative paths or directories). Add goal, acceptance and exact test commands in the task ledger. Use the `accepted` state when the agreed handoff has been verified and is safe for downstream work. A blocked ticket holds its seat, paths, and worktree budget by default. Use `holds_assignment: false` on a blocked ticket only after verifying it has no live assignment or after retiring it through the reservation workflow. Keep QA assigned while parallel implementation continues. One monitor can supervise several tickets. Active worktree write ownership must be disjoint. The checker reports eligible tasks and active capacity. In an automated run, the dedicated QA checkout runs the configured QA and final commands against the candidate SHA. The CTO or QA lead still assigns any independent review required by the task. A skill-only installation can use the [standalone planner](project-helpers.md#validate-a-studio-plan-without-the-runner). Before sending a worker prompt, confirm its monitor is live and its QA coverage is reserved. Admission still uses the shared repository registry and the actual host budget; rerun the checker after assignments change.

When updating the CEO, give the overall outcome first. Include accepted scope, material decisions, evidence links or SHAs, the critical dependency, elapsed time, and peak parallel worktrees. Verify cleanup after success and report any retained worktree or Herdr workspace with its reason. Use compact per-product status and explicit CEO decision requests only when needed. [Cleanup](cli-and-configuration.md#clean-up-an-accepted-run)

When the CEO requests a correction to a project's goal or current plan, use the existing run and its evidence to find the smallest safe revision. Follow the [plan repair procedure](orchestration.md#repair-the-current-project-plan-and-goal) to preview, apply when authorized, and resume project delivery if requested.
