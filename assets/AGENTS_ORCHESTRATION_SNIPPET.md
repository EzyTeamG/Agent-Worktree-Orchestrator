<!-- agent-worktree-orchestrator:start -->
## Agent worktree orchestration

Use the workflow in your installed copy of the skill for plan and goal repair, independent QA, integration, and the worktree lifecycle. Each provider follows its own copy when the project installs different versions.

For nontrivial parallel coding work, existing Git worktree linking, multi-agent recovery, or coordinating Codex CLI and Claude Code CLI, load the project skill `agent-worktree-orchestrator` (from `.agents/skills/` or `.claude/skills/`). Preserve all project-specific architecture, security, acceptance and commit policies. Prefer reusing existing worktrees, do not create a worktree for simple tasks, and never run Herdr control commands unless `HERDR_ENV=1` inside a Herdr TUI pane. Use at most 50 concurrently assigned worktrees per repository, including a dedicated QA worktree and any separate integration worktree. Apply project and host limits and reserve capacity through the skill before dispatch. Never auto-delete or force-clean worktrees, data, or evidence.
<!-- agent-worktree-orchestrator:end -->
