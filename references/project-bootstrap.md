# Portable installation into any Git repository

## Scope

This is a single portable skill, **not** a hard-coded `AGENTS.md` for any particular project. Distribute the same folder to each agent's project-scoped skill discovery directory. Keep project-specific rules in the original repo.

Default target locations:

- Codex CLI: `<repo>/.agents/skills/herdr-worktree-orchestrator/SKILL.md`
- Claude Code CLI: `<repo>/.claude/skills/herdr-worktree-orchestrator/SKILL.md`

## Install the skill from a trusted local checkout

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/install_project.py \
  --repo /absolute/path/to/your/repo --link-instructions
```

`--link-instructions` is optional. It adds a small idempotent section to root `AGENTS.md` and ensures `CLAUDE.md` imports it via `@AGENTS.md`, preserving existing content. On upgrade it also replaces the previous stock five-worktree limit inside the marked block. Without the flag, the installer **only copies the skill** into both discovery folders, and creates neither instruction file.

Use this script only from a trusted local checkout. Do not download a release archive and run its `install_project.py` directly.

For planning only, append `--dry-run`. If skill destination already exists, installer refuses replacing it; to deliberately replace it from a trusted local checkout, use `--force` after reviewing the changes. Note that installing both copies into Git increases repository size slightly; it does **not** create any Git worktrees or Herdr sessions.

## Check and approve updates

Run `scripts/update_skill.py --repo /path/to/project --scope project --check-only` to see the installed version, latest stable release, published changes, and release link. Checks are cached for 24 hours. The check does not change files. After the user approves a displayed tag, pass it as `--approved-version TAG`. The updater backs up existing project skill folders under Git metadata and uses the Skills CLI pinned to that tag. If the skill was loaded from a user-wide installation, use `--scope global`; the `--repo` path still identifies the Git project where the update log and backup are stored. The updater does not run an `install_project.py` downloaded from GitHub.

Skills CLI reference: https://github.com/vercel-labs/skills/blob/main/docs/commands.md

If user wants only one agent CLI, use `--agents codex` or `--agents claude`. These tools do not necessarily install each other's skills automatically; install both for mixed orchestration. New agent sessions may be needed to discover a newly installed skill.

For user-wide discovery, copy the entire skill folder to `~/.agents/skills/herdr-worktree-orchestrator/` for Codex CLI and `~/.claude/skills/herdr-worktree-orchestrator/` for Claude Code CLI. Use the folder containing `SKILL.md` as the source. Review any existing destination before replacing it.

## Install the Product Studio bundle globally

From this trusted local checkout, preview or install the orchestrator and all seven bundled department skills for Codex and Claude Code:

```bash
python3 scripts/install_team.py --dry-run
python3 scripts/install_team.py
```

Pass `--replace` only after reviewing existing copies; it keeps timestamped backups under `~/.skill-backups/`. Pass `--home PATH` to use a different target home directory. The script installs eight skills under both `~/.agents/skills/` and `~/.claude/skills/` and makes no network requests.

## Herdr runtime setup

1. Install and launch Herdr TUI separately (per official docs). Run the lead agent from a pane in Herdr; this sets `HERDR_ENV=1`.
2. Inspect `herdr --skill` for version-matched official Herdr control details. Optionally install Herdr's native skill via `npx skills add herdrdev/herdr --skill herdr -g` and relevant hooks via `herdr integration install codex|claude`. Hooks modify user-level CLI config; verify consent and existing settings.
3. Inside the Herdr pane, use this skill to link existing Git worktrees (`worktree open`) or create only those needed for independent tasks.

## AGENTS.md and CLAUDE.md coexistence

Codex reads `AGENTS.md`. Claude Code current builds can read `AGENTS.md` directly when project `CLAUDE.md`/`CLAUDE.local.md` does not take precedence, and some modes/versions require an explicit import. A `CLAUDE.md` with `@AGENTS.md` avoids divergence. The installer opts to add this import when `--link-instructions` is used, but **does not overwrite** pre-existing Claude rules or hook settings.

## Removal / rollback

To uninstall manually, remove only the two skill directories you intentionally installed and the exact marked block in `AGENTS.md` if added. Remove `@AGENTS.md` from `CLAUDE.md` only if introduced by this installation and no longer needed by other instructions. Never bulk-delete `.agents/` or `.claude/`.

References:
- https://herdr.dev/tui/docs/agent-skill/
- https://herdr.dev/tui/docs/cli-reference/
- https://code.claude.com/docs/en/memory
