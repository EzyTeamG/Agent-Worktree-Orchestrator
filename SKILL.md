---
name: herdr-worktree-orchestrator
description: Orchestrate a 50-role Product Studio and up to 50 concurrent Git worktrees in Herdr TUI using Codex CLI, Claude Code, or both. Use for CEO-led cross-team plans, parallel implementation and risk-based QA, bundled department skills, enabling Herdr, connecting worktrees, repairing AGENTS.md/CLAUDE.md and related rules, or troubleshooting agent sessions. Preserve project requirements and existing work.
---

# Herdr Worktree Orchestrator

Build a **project-independent** supervisory workflow: one lead agent in the main project workspace, task-scoped workers in independent Git worktrees, and at least one dedicated QA worktree for every parallel run. Use it for final acceptance and, where appropriate, integration. Support `claude`, `codex`, or a deliberate mixture; do not assume a single framework or folder structure. Follow the language of the user's request.

**Goal:** reduce elapsed time to deliver the requested work and pass acceptance. Keep available capacity filled with ready, independently verifiable tasks. Start QA alongside implementation, integrate ready changes while other agents work, and dispatch the next ready task as each slot becomes free. For multi-group runs, the lead starts worker groups and assigns a monitor agent to each group. Follow [Group supervision](references/group-supervision.md) and verify coverage for every assigned checkout.

## Start here: select the operation

For a CEO objective or cross-team run, act as CTO and use [Studio operations](references/studio-operations.md). Load the 50-seat roster and each department skill needed for the work. Use the plan checker for ownership, dependencies, and QA coverage, then use the shared reservation registry before assigning worktrees. Install the orchestrator and seven department skills for Codex and Claude Code with `scripts/install_team.py` when requested.

When planning or assigning QA, load the [bundled QA instructions](assets/team-skills/studio-quality-assurance.md) from this installation. Include the candidate SHA and shared evidence ledger path in QA assignments. Use the bundled instructions for test selection, reruns, and the final QA recommendation.

1. **Install into a project:** use `scripts/install_project.py`; see [Project installation](references/project-bootstrap.md). Respect pre-existing `AGENTS.md` and `CLAUDE.md`.
2. **Audit or troubleshoot:** run `scripts/repo_probe.py --repo PATH` (read-only). Inspect the actual repository and installed CLI. Do not confuse Git worktree checkout with a Herdr workspace or an agent session.
3. **Connect existing worktrees:** follow [Herdr commands](references/herdr-cli.md). Prefer `herdr worktree open` over `create`.
4. **Parallelize a goal:** apply [Planning and execution](references/orchestration.md) and [Git / security](references/git-safety.md). Create no worktrees for simple or tightly coupled work.
5. **Repair AGENTS.md and related rules/protocol files:** follow [Instruction repair](#repair-agentsmd-and-related-rules-and-protocol-files). Preserve repository-specific requirements and make the smallest complete correction.
6. **Choose Codex/Claude:** follow [Agent specifics](references/agent-adapters.md), including instruction-file loading and integration hooks.

## Non-negotiable operating rules

- Read the repository's **real** `AGENTS.md`, `CLAUDE.md`, `.claude/rules`, architecture, test scripts, security restrictions, active goal, and Git status first. Project rules win over this reusable skill. Keep local style, safety gates, privacy, deployment, and commit policies.
- Before any Herdr control/mutation command, verify **`HERDR_ENV=1`** *inside a Herdr-managed pane*. When absent, do not infer control rights from the CLI being installed; provide setup instructions or perform safe local checks only.
- Identify **Herdr TUI vs Herdr App/herdr-core**. This skill's documented commands target **Herdr TUI CLI**; their workspaces/sessions are not interchangeable.
- Read the *installed, version-matched* Herdr instructions first (`herdr --skill`, or installed Herdr Skill). Verify exact command help (`herdr --help`, `herdr worktree --help`, `herdr agent --help`). Do **not** invoke bare `herdr` while scripting; it opens the TUI.
- Never guess or cache live workspace/pane/agent IDs. Inspect `git worktree list --porcelain` and Herdr's lists, parse **successful** JSON creation responses, verify live paths and branch ownership before agent start.
- **Do not erase/recreate existing worktrees**, overwrite other agents, abandon unmerged diffs, re-prompt on timeout without checking, `git reset --hard`, use force push, or delete caches/data/evidence merely to save disk. A worktree is **not** a security boundary.
- Never require `--yolo`, `--dangerously-bypass-approvals-and-sandbox`, or `--dangerously-skip-permissions`. Use the user's approved sandbox/permission mode; do not widen permissions silently. Avoid automatic purchases, production changes, customer contact, deployment, and real-money operations without precise authorization.
- **No workspace-only evidence:** `done`/`idle` means ready for input, not tests passed. Verify diffs, test exit codes, integration and acceptance evidence before closing work.

## Check for skill updates

At the start of a task using this skill, run its installed `scripts/update_skill.py` in check-only mode for the current Git project. The script caches successful checks for 24 hours. Use `--scope global` when this skill was loaded from a user-wide skills directory (`~/.agents/skills/` or `~/.claude/skills/`); otherwise use `--scope project`. The read-only check displays the installed version (or `unrecorded`), the latest stable release, its changes, and the release link. If a newer release is available, show those details and ask the user before updating. Continue the requested task on the current version unless the user approves; do not ask again about that same update during the current session after a decline.

After explicit approval, run the updater again with `--approved-version <exact-tag>`. It rechecks GitHub and stops without changes if the latest stable tag differs from the approved tag. Before invoking Skills CLI, it backs up the selected installed skill folders under the current repository's Git metadata. It restores the previous folders if Skills CLI fails. Never execute an installer downloaded from the release archive; the updater must use Skills CLI for the installation. If the check cannot reach GitHub, report that and continue the requested task without updating.

## Repair AGENTS.md and related rules and protocol files

Treat **“Repair AGENTS.md and related rules/protocol files”** as a named operation. Inspect the effective instruction chain before editing: `AGENTS.md`, `CLAUDE.md`, `.claude/rules/`, agent-specific instruction files, and any policy or protocol documents they reference. Check the applicable parent and nested instruction files, existing repository conventions, and the current Git diff. Preserve project-specific architecture, security requirements, review gates, and ownership rules. Correct only verified conflicts, stale instructions, missing links, or other root causes; do not replace whole files or introduce unrelated policies.

Apply these change rules:

### Keep changes focused and simple

- Fix the root cause with the simplest complete change that follows the repository's existing conventions.
- Reuse the existing code path, types, and utilities when they fit the task. Keep one-off logic near its caller when that makes it easier to understand.
- Add a file, helper, class, interface, or configuration option only when a current requirement or a repository convention calls for it.
- Introduce a shared abstraction when existing callers need the same behavior or when a real boundary requires it. Design for the requirements in scope.
- Keep unrelated refactors, renames, formatting, and documentation changes outside the diff.
- Run the relevant existing checks. Add a test when the repository requires one or when existing tests would miss a specific regression.
- Before finishing, review the diff. Remove changes that do not contribute to the requested outcome. Briefly explain why each new file or abstraction that remains was needed.

## Preflight: discover reality, then plan

Run the read-only probe (no external dependencies):

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/repo_probe.py --repo /path/to/repo
```

Then inspect the actual project, branch protections, dirty files, worktrees, available disk, running agents, and relevant services. For **large repos**, estimate incremental worktree checkout cost and per-worker dependency/build artifacts rather than multiplying the whole visible directory size. Start with **one pilot worktree** when storage is uncertain. Never make cleanup a prerequisite by deleting valuable data; obtain explicit approval on concrete deletion targets.

Use a hard ceiling of **50 concurrently assigned worktrees per Git repository**, with one worker per assigned worktree. Count implementation, QA, and separate integration worktrees in that ceiling. The lead's existing control checkout is outside the pool. Set a lower effective limit when project rules or measured CPU, RAM, disk, service capacity, or model quotas require it. Use measured capacity to dispatch ready work immediately. Run a small pilot when capacity is uncertain, then raise concurrency as soon as measurements support it.

Use [Worktree capacity](references/worktree-capacity.md) to reserve each assigned path atomically before creating, opening for assignment, or dispatching a worker. Reserve a QA slot before implementation for parallel runs. Workers keep to their assigned checkout. The lead owns group creation, dispatch, recovery decisions, and integration. Group monitors send evidence and bottlenecks back to the lead.

## Herdr attach / run sequence

1. Inside the **lead Herdr pane**, check `HERDR_ENV`, `herdr status`, `herdr workspace list`, `herdr worktree list --cwd "$ROOT"`, `herdr agent list`, and `git worktree list --porcelain`. Check the repository's reservation registry before assigning work.
2. For each **existing Git worktree not yet open in Herdr**, run `herdr worktree open --cwd "$ROOT" --path "$WT_PATH" --no-focus` (or `--workspace "$PARENT_ID"` instead of `--cwd`, not both); verify the returned workspace and root pane. **Opening does not clone or recreate the checkout**.
3. Create a new checkout only with an authorized independent task and a measured resource budget: `herdr worktree create --cwd "$ROOT" --branch "$TASK_BRANCH" --base "$BASE_SHA" --path "$WT_PATH" --no-focus`. A matching existing branch can be checked out; inspect that branch before calling create. Use the returned `.result.root_pane.pane_id` after checking the command succeeded.
4. Reuse running Herdr agents; `herdr agent start NAME --kind codex|claude --pane "$PANE"` only when the target pane has an **available interactive shell**. `agent start` never creates a pane. Agents already launched manually inside Herdr are detectable by pane ID and may be renamed. An agent running outside Herdr cannot be retroactively moved into Herdr by simply opening its checkout; start/resume a new session safely after checking existing work.
5. Give each worker one bounded task with path ownership, base SHA, dependencies, acceptance checks, test commands, and report format. Dispatch independent work as a rolling queue. With parallel prompt waiters, use one per assigned agent and cap them with the same reservations. With a single controller, submit each prompt once without `--wait`, then poll live status and verify task evidence. Submission alone does not confirm execution. Inspect state and evidence before retrying an ambiguous prompt.
6. Reconcile agent reports with Git state and the local status ledger. Review, integrate one branch at a time in the authorized integration worktree, run focused checks after each integration, and run the full relevant gate on one final candidate SHA. Keep unmerged worktrees until verified.

Examples and parser details are in [Herdr commands](references/herdr-cli.md).

## Keep implementation, review, and QA moving

- Parallelize on **independent file ownership + stable interfaces + measurable outcomes**. Split by vertical slice or truly independent contract; do not blindly split by directories or spawn five agents for one task.
- Assign shared contracts/migrations/lockfiles/status matrices to **one owner**. Start dependency-unblocking work early. Review and integrate ready branches continuously while independent workers run. Keep a single writer to the integration checkout.
- Isolate mutable side effects (ports, env files, databases, Redis namespaces, queues, test fixtures, generated files). Share package-manager caches only when supported and safe; **do not symlink mutable node_modules/build/output between worktrees**.
- Keep `AGENTS.md` short and project-specific. Let this skill carry reusable orchestration detail; do not paste its entire contents into every repository. For automatic discoverability, add the small directive using the installer’s opt-in flag or the template in `assets/AGENTS_ORCHESTRATION_SNIPPET.md`.
- A persisted ledger is a recovery hint, **not** proof an agent is still running. Reconcile after each restart with Herdr, Git and test artifacts. Use optional `scripts/state_board.py` for a local atomic JSON board, outside Git if it contains machine-specific paths.

## Close with verifiable output

Report repository/branch, Herdr runtime and supported CLI versions, existing vs newly created worktrees, agent-to-path mapping and state, resource observations, acceptance/test evidence with candidate SHA, commits/merges actually performed, blockers, and next action. Explicitly distinguish **configured**, **linked**, **agent running**, and **integration verified**. Do not claim a working Herdr connection from instructions alone.

## Reference quick map

- [Studio operations](references/studio-operations.md) for the 50-role reporting chain, department skills, plans, and CEO updates.
- [Herdr commands](references/herdr-cli.md): tested documented CLI syntax, open/create/start/prompt, JSON, troubleshooting.
- [Agent automation](references/herdr-agent-automation.md): use only for agent lifecycle, prompts, output reads, or blocked/stalled behavior.
- [Worktree operations](references/herdr-worktrees.md): use only for create/open/remove behavior, checkout grouping, or worktree errors.
- [Codex slash commands](references/codex-slash-commands.md): load only for Codex TUI slash-command workflows, such as `/plan`, `/worktree`, `/init`, or `/review`.
- [Codex CLI reference](references/codex-cli-reference.md): load only for Codex terminal commands, flags, config overrides, `exec`, or CLI troubleshooting.
- [Worktree capacity](references/worktree-capacity.md) for reservations, QA, and a rolling queue.
- [Group supervision](references/group-supervision.md) for delegating monitoring and checking every worktree is covered.
- [Planning and execution](references/orchestration.md): splitting decisions, ownership, concurrency, retries, completion.
- [Agent specifics](references/agent-adapters.md): Codex/Claude commands, hooks and instruction files.
- [Git / security](references/git-safety.md): checkout footprint, cleanup, baseline, branch integration, secrets, CI.
- [Project installation](references/project-bootstrap.md): two skill directories, optional AGENTS/CLAUDE link, update/rollback.

Load only the reference needed by the current task. If an operation fails or local guidance is unclear, check the installed CLI version and its command help first, then consult the official source linked from the relevant reference. Do not preload specialist references for unrelated work.
