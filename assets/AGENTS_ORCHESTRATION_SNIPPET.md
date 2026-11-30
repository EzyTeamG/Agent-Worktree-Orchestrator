<!-- herdr-worktree-orchestrator:start -->
## Herdr worktree orchestration

For nontrivial parallel coding work, existing Git worktree linking, multi-agent recovery, or integrating Codex CLI / Claude Code CLI with Herdr, load the project skill `herdr-worktree-orchestrator` (from `.agents/skills/` or `.claude/skills/`). Preserve all project-specific architecture, security, acceptance and commit policies. Prefer reusing existing worktrees, do not create a worktree for simple tasks, and never run Herdr control commands unless `HERDR_ENV=1` inside a Herdr TUI pane. Use at most 50 concurrently assigned worktrees per repository, including a dedicated QA worktree and any separate integration worktree. Apply project and host limits and reserve capacity through the skill before dispatch. Never auto-delete or force-clean worktrees, data, or evidence.
<!-- herdr-worktree-orchestrator:end -->
