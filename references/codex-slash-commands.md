# Codex CLI slash commands

**Official source:** [Slash commands in Codex CLI](https://learn.chatgpt.com/docs/cli/slash-commands)

**Reviewed:** 2026-11-30

This guide summarizes slash-command workflows useful to the Agent Worktree Orchestrator. The official page is the complete, changing command catalog. Check the slash popup in the installed Codex version for the commands available in that session.

## Open and queue commands

- Type `/` in the composer to open and search the command picker.
- While Codex is working, type a slash command and press `Tab` to queue it for the next turn. Codex processes the queued command after the current turn finishes.
- Use `/status` to inspect session settings and resource state; use `/debug-config` when configuration precedence or policy requirements are unclear.

## Common workflows

| Goal | Commands | Notes |
| --- | --- | --- |
| Plan before coding | `/plan [prompt]` | Starts plan mode; unavailable while a task is running. Codex may offer to clear context and implement the completed plan. |
| Review repository instructions | `/init` | Creates an `AGENTS.md` scaffold. Review and adapt it to existing project rules before keeping it. |
| Review work | `/review`, then `/diff` | `/review` summarizes issues in the working tree; `/diff` shows staged, unstaged, and untracked changes. This does not replace required tests or acceptance checks. |
| Change access | `/permissions` | Select an available permission preset/profile. Follow the active user and repository policy; do not widen access silently. |
| Retry a denied action | `/approve` | Retries one recent auto-review denial after confirmation. Use only when that retry is intended and allowed by the active policy. |
| Use a managed Codex worktree | `/worktree` | Starts or continues a chat in a local Git worktree. It requires local worktree support and an idle task. Use Herdr worktree commands for Herdr-owned workspaces and explicit checkout paths. |
| Choose and verify a model | `/model`, `/status` | Select from the account's current model picker and verify the session. Availability changes; do not assume a model is present. |
| Continue or branch a session | `/resume`, `/fork`, `/new` | Resume a saved chat, fork the current chat, or start a fresh chat. Worktree choices can appear for new/forked chats. |
| Manage parallel Codex chats | `/agents`, `/subagents`, `/ps`, `/stop` | Inspect chats/agent threads and background terminals. `/stop` stops background terminals for the current session. This is separate from Herdr agent and pane state. |
| Reduce context or catch up | `/compact`, `/recap` | `/compact` summarizes earlier turns to free context; `/recap` summarizes without compacting. |
| Find a relevant tool or skill | `/skills`, `/mcp`, `/plugins`, `/apps` | Browse available skills, MCP tools, plugins, or connected apps. Availability depends on local configuration. |

Other built-ins cover preferences, keymaps, themes, statusline/title, hooks, memories, session export/archive/delete, voice, feedback, and sign-in/out. Consult the official catalog for exact behavior and command availability.

## Session safety and scope

- `/clear` starts a fresh chat and clears the visible transcript; `Ctrl+L` clears only the terminal view and keeps the current chat.
- `/archive` keeps the transcript and removes a session from active lists. `/delete` permanently removes the transcript and related side/descendant sessions; confirm the target before deleting.
- `/cd` changes the working directory only when the primary session is idle and has no queued input or background terminals.
- Slash commands and their behavior can vary by Codex version, operating mode, and account features. Use the installed CLI's command picker and help as the runtime authority.
