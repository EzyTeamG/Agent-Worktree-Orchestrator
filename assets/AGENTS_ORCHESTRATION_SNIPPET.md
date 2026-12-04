<!-- agent-worktree-orchestrator:start -->
## Agent worktree orchestration

Use the workflow in your installed copy of the skill for plan and goal repair, independent QA, integration, and the worktree lifecycle. Each provider follows its own copy when the project installs different versions.

For nontrivial parallel coding work, existing Git worktree linking, multi-agent recovery, or coordinating Codex CLI and Claude Code CLI, load the project skill `agent-worktree-orchestrator` (from `.agents/skills/` or `.claude/skills/`). Preserve all project-specific architecture, security, acceptance and commit policies. Prefer reusing existing worktrees, do not create a worktree for simple tasks, and never run Herdr control commands unless `HERDR_ENV=1` inside a Herdr TUI pane. Use at most 50 concurrently assigned worktrees per repository, including a dedicated QA worktree and any separate integration worktree. Apply project and host limits and reserve capacity through the skill before dispatch. Never auto-delete or force-clean worktrees, data, or evidence.

Search existing coverage before adding tests. Reuse the lowest sufficient test and name the behavior or risk any new case protects. During edits, run the smallest relevant project-approved checks and record the reason for reruns. The implementation engineer owns focused evidence. QA covers residual risk and independently required checks. Preserve all project-required validation and release gates.
<!-- agent-worktree-orchestrator:end -->
