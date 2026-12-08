---
name: agent-worktree-orchestrator
description: Coordinate a 50-seat Product Studio and up to 50 concurrent Git worktrees using Codex CLI, Claude Code, or both. Use for CEO-led planning or plan and goal repair, independent parallel implementation and QA, candidate integration, project instruction repair, or agent troubleshooting. Runs natively from a regular terminal and optionally uses Herdr TUI. Preserve project requirements and existing work.
---

# Agent Worktree Orchestrator

Use the repository's workflow and the user's authorization to plan a run, assign independent work, verify QA evidence, and report a reviewable candidate. Automatic backend selection uses a verified compatible Herdr session when available in the calling pane. AWO uses Native execution from a regular terminal and honors explicitly selected backends.

## Select the operation

- **Plan or run independent tasks.** Read [CLI and configuration](references/cli-and-configuration.md), [planning and execution](references/orchestration.md), and the applicable repository instructions. Validate the plan, then preview it with `awo run --dry-run`. Inspect the target repository and planned commands before dispatch. Avoid extra checkouts for simple or tightly coupled work.
- **Lead a Product Studio run.** Use [Studio operations](references/studio-operations.md), the [50-seat roster](assets/roster.json), and the relevant department skills. Start independent QA alongside implementation. Use the [testing policy](references/testing-policy.md) to coordinate focused tests, independent evidence and required final checks, and the [bundled QA skill](assets/team-skills/studio-quality-assurance.md) for execution and evidence.
- **Assign an approved project specialist.** Check the CTO-approved `PROJ-` seat with `awo staff list --ref <base>`, then assign it in a plan whose `base_sha` contains the approval. AWO verifies the pinned skills in each task checkout before every attempt. [Project specialists](references/cli-and-configuration.md#assign-an-approved-project-specialist)
- **Investigate a technical problem or compare tools.** Route the decision to the CTO Office and assign EMP-003 to lead the investigation. Use the [technical research protocol](assets/team-skills/references/technical-research.md) for version-specific evidence, a reproducible check when feasible, and a recommendation the CTO can act on.
- **Repair a project's current plan or goal.** Follow the CEO's request and [plan repair procedure](references/orchestration.md#repair-the-current-project-plan-and-goal). Inspect the saved plan and live work, preview the smallest revision, and apply it to the identified project when the CEO asks.
- **Inspect, answer, or resume work.** Use `awo doctor`, `awo status`, and `awo report` from the target repository. For a task in `waiting_input`, read the pending request and answer within your delegated scope. Ask the authorized decision maker when needed. Reconcile live processes, Git, and check evidence before repeating an assignment. [Worker input](references/cli-and-configuration.md#handle-worker-input) · [Standalone repository probe](references/project-helpers.md#inspect-a-repository)
- **Recover a failing implementation.** Choose a bounded `repair_attempts` budget when the task has a reliable focused check. Review the rejected SHA and check receipts before choosing a different hypothesis, an independent reviewer, or a CTO decision. [Agent recovery](references/agent-recovery.md)
- **Install, migrate, or check updates.** Read [Project installation](references/project-bootstrap.md) for local installers, the old-ID migration, and approved release updates. Keep the old installation until the migration can archive it safely. Only apply an update after the user approves the exact stable tag.
- **Control Herdr TUI.** Read [Herdr CLI](references/herdr-cli.md) and the release-matched `herdr --skill`. Confirm the lead is inside a Herdr-managed pane with inherited `HERDR_ENV=1` and an available socket. Never supply that variable yourself. Prefer the verified repository source workspace for `herdr worktree create` or `open`. Verify the new workspace and the pane's live checkout before dispatch. Use [Herdr agent automation](references/herdr-agent-automation.md) for prompts and [Herdr worktree operations](references/herdr-worktrees.md) for create and remove behavior.
- **Repair AGENTS.md and related rules or protocol files.** Inspect the effective instruction chain, including applicable parent and nested files, `CLAUDE.md`, `.claude/rules/`, linked policies, and the current diff. Correct verified conflicts, stale commands, or missing links at their source. Use the smallest complete change consistent with existing conventions. Keep project architecture, security rules, review gates, and ownership rules intact. Run relevant checks and review the resulting diff.

## Plan and dispatch

1. Read the real repository instructions, architecture, test scripts, security restrictions, current goal, and Git status. Check the base commit, assigned paths, branch ownership, available resources, and provider CLI permissions. See [agent adapters](references/agent-adapters.md) and [Git and security](references/git-safety.md).
2. Give each task one owner, a bounded goal, disjoint write paths, dependencies, acceptance checks, and an evidence handoff. Use the CTO session's provider for workers. Use a mixed run only when the user authorizes both Codex and Claude Code. Use `--inherit-full-access` for a user-authorized Native run when AWO can verify full access in the current lead session. Give shared interfaces, migrations, lockfiles, and other mutable artifacts a single owner. Isolate ports, databases, namespaces, fixtures, and generated build output. [Provider and permission policy](references/cli-and-configuration.md#choose-worker-providers)
3. Set the worker limit in the CTO's plan as `worker_limit` or pass `awo run --workers N`. Choose it from independent ready work and measured capacity. Count implementation, QA, and integration worktrees toward the repository ceiling of 50 assigned checkouts. Reserve QA before dispatch in parallel runs. When assigning work outside the runner, reserve each path with the shared registry. See [capacity and reservations](references/worktree-capacity.md). For larger runs, assign monitors and verify coverage. [Group supervision](references/group-supervision.md)
4. Keep ready tasks moving as prerequisites land and assignments free up. A process exit or reported completion still needs Git and test verification. Investigate timeouts, permission prompts, and ambiguous agent state before retrying. Preserve existing dirty checkouts and unmerged evidence.
5. Integrate reviewed changes on a separate candidate branch. Run the relevant acceptance checks on the final candidate SHA in the QA checkout and record outcomes and evidence. AWO cleans eligible worktrees after acceptance. Set `retire_after_integration` on a task only if the CTO has confirmed that no one will need that checkout after integration. Report retained checkouts and recovery paths with the candidate SHA and test evidence. [Worktree cleanup](references/cli-and-configuration.md#retire-an-integrated-tasks-worktree)

Git worktree isolation separates checked-out files and still shares the host and Git metadata. Use scoped agent permissions by default. Preserve repository policy for review, commits, and release. Keep pushes and deployment under separate user authorization.

## References

- [CLI and configuration](references/cli-and-configuration.md)
- [Product Studio operations](references/studio-operations.md)
- [Leadership and measured engineering delegation](references/leadership-in-practice.md)
- [Planning and execution](references/orchestration.md) and [group supervision](references/group-supervision.md)
- [Git and security](references/git-safety.md) and [worktree capacity](references/worktree-capacity.md)
- [Agent adapters](references/agent-adapters.md), [Codex CLI](references/codex-cli-reference.md), and [Codex TUI slash commands](references/codex-slash-commands.md)
- [Herdr CLI](references/herdr-cli.md), [agent automation](references/herdr-agent-automation.md), and [worktree operations](references/herdr-worktrees.md)
- [Project installation](references/project-bootstrap.md), [local Herdr plugin](references/local-plugins.md), and [standalone helpers](references/project-helpers.md)

Load the references that apply to the active task. Check installed command help and linked official documentation when using version-sensitive behavior.
