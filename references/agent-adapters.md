# Codex CLI and Claude Code adapters

These are **alternative agent kinds** inside the same Herdr TUI workflow. Choose available executables; `--kind` tells Herdr which interactive agent to launch. Verify installed CLI flags before passing options after `--`.

## Codex

- Check `codex --version`, `codex --help`, and configuration relevant to the repository.
- Codex discovers reusable project skills under `.agents/skills/<name>/SKILL.md` and project rules from `AGENTS.md`.
- Install Herdr hooks when desired: `herdr integration install codex` (modifies Codex's home hook configuration; inspect first).
- Start via `herdr agent start worker_codex --kind codex --pane "$PANE"`. For safer noninteractive command approvals, use installed CLI-supported sandbox flags; **never default to sandbox bypass**. Some sandbox modes restrict `.git` write operations; use a separate authorized Git-capable integration operator if required.
- Codex-specific session resume commands may vary; check `codex --help` and saved session identity, and never guess or trample an already live process.

## Claude Code

- Check `claude --version`, `claude --help` and existing hooks/settings before installing `herdr integration install claude`.
- Install the skill under `.claude/skills/<name>/SKILL.md` for Claude Code. For shared project rules, use `AGENTS.md` with a compatible Claude version, or let `CLAUDE.md` import `@AGENTS.md` when present.
- Official documentation (2026-11-22): Claude Code directly reads `AGENTS.md` from v2.1.277 onward **in supported sessions**, generally when no project-path `CLAUDE.md` / `CLAUDE.local.md` takes precedence. Existing `CLAUDE.md` is not discarded; adding `@AGENTS.md` explicitly imports it. Verify via `/memory` or the installed documentation. Do not create duplicate contradictory rules.
- Start via `herdr agent start worker_claude --kind claude --pane "$PANE"`. Default to scoped, approved permissions. Avoid `--dangerously-skip-permissions` on the host.
- Claude's own subagent/worktree features are not the same as Herdr workspaces. Prefer **Herdr-managed Git worktrees** when the user requires each worker to appear in Herdr. Do not create nested or extra checkouts accidentally.

## Mixed-worker principles

- Use the same task contract for both kinds: ID, base SHA, file ownership, acceptance checks, tests, evidence location, and next step.
- A worker must follow repository rules regardless of CLI; no worker may weaken an architecture or security gate to simplify implementation.
- Verify whether approval and config settings inherited from the parent environment match the worker's expected needs. Integration hooks aid session identity; they are not extra OS security controls.

Sources:
- https://herdr.dev/tui/docs/integrations/
- https://herdr.dev/tui/docs/agent-automation/
- https://code.claude.com/docs/en/memory
