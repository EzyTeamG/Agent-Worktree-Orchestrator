# Install, migrate, or update the skill

Run these commands from a trusted checkout of Agent Worktree Orchestrator. A project skill installation provides instructions, references, and helper scripts. Install the Python package separately when you need the `awo` dispatcher:

```bash
python3 -m pip install .
```

## Install into a Git project

```bash
python3 scripts/install_project.py --repo /path/to/project --dry-run
python3 scripts/install_project.py --repo /path/to/project
```

| Agent | Skill directory in the project |
| --- | --- |
| Codex CLI | `.agents/skills/agent-worktree-orchestrator/` |
| Claude Code | `.claude/skills/agent-worktree-orchestrator/` |

Point `--repo` at any directory inside the target Git project. The installer uses the `skills` executable on PATH to install AWO from its GitHub repository. If `skills` is unavailable, it copies the files from the trusted checkout. To run Skills CLI through npx, add `--use-npx`. A dry run previews the selected method without invoking it.

Both agents are selected by default. Use `--agents codex` or `--agents claude` for a single copy. Use `--force` to replace an existing installation. The local copy method keeps timestamped backups under the respective agent’s `.skill-backups/` folder. The Skills CLI method reports a backup under Git metadata when replacing an existing installation or lockfile.

Use `--link-instructions` to add or update the managed directive in `AGENTS.md` and ensure a `CLAUDE.md` import with `@AGENTS.md` when installing for Claude Code. The managed directive names the AWO instructions version and directs each agent to its own installed `SKILL.md`. Put custom instructions outside the managed markers so they survive refreshes. Codex reads `AGENTS.md`. Claude Code instruction-file loading depends on version, session, and the project's existing files. [Claude Code project memory](https://code.claude.com/docs/en/memory)

## Install the Studio bundle for your user

```bash
python3 scripts/install_team.py --dry-run
python3 scripts/install_team.py
```

The bundle installs the canonical skill and all eight department skills into both `~/.agents/skills/` and `~/.claude/skills/`. Use `--home PATH` to choose the destination home directory. Use `--replace` to replace current copies, with backups under `~/.skill-backups/`. Start a new agent session if a newly installed skill does not appear.

## Migrate from the Herdr skill ID

The migration runs locally from a trusted checkout that contains the new canonical skill and migration script.

```bash
python3 scripts/migrate_skill.py --repo /path/to/project --scope project --dry-run
python3 scripts/migrate_skill.py --repo /path/to/project --scope project
```

Use `--scope global` for user-wide copies. The `--repo` project identifies where to store Git metadata and backups. The default `--agents both` covers Codex and Claude Code. The script archives the retired skill directories outside discovery, backs up managed instruction changes, and rolls back on migration failure. Review any custom instruction links outside the managed block separately.

Existing `0.0.5` installations need this migration entry point because their updater uses the retired skill ID. AWO now checks `EzyTeamG/Agent-Worktree-Orchestrator` for releases and recognizes installation markers written under the previous repository name. [AWO releases](https://github.com/EzyTeamG/Agent-Worktree-Orchestrator/releases)

## Check a stable release and approve an update

```bash
python3 scripts/update_skill.py --repo /path/to/project --scope project --check-only
```

The updater reports the installed version, latest stable release, release notes, and release link. It caches successful checks for 24 hours per repository. Use `--force-check` to refresh the release lookup. Use `--scope global` for user-wide copies.

After approval, substitute the exact approved stable tag for `APPROVED_TAG`:

```bash
python3 scripts/update_skill.py --repo /path/to/project --scope project --approved-version APPROVED_TAG
```

The updater rechecks the latest tag before writing. It backs up the target skill directories under Git metadata. With `skills` on PATH, it runs `skills add` in copy mode pinned to the approved tag. When `skills` is unavailable, it fetches that exact GitHub tag into a temporary checkout and copies the files using the local installer code. This method leaves the Skills CLI lockfile as it was. Add `--use-npx` to use Skills CLI through npx. For a project linked through `--link-instructions`, the updater backs up `AGENTS.md` in the same location, refreshes its existing AWO block from the approved release template, and records the exact tag as the instructions version. Text outside the AWO markers and the existing `CLAUDE.md` import stay intact. Global updates and project updates without a current AWO block leave project instructions alone.

The updater uses the installed template as text. If installation or the managed refresh fails, it restores the previous skill and lockfile from the backup and reports the failure. Use `--agents codex` or `--agents claude` to select one copy. Run the updater from a trusted checkout that includes the instruction refresh. [Skills CLI command reference](https://github.com/vercel-labs/skills/blob/main/docs/commands.md)

## Roll back or uninstall

Review the reported backup paths before restoring an installation. If the backup includes `AGENTS.md`, use it to restore the prior managed section while preserving any later project edits. Start a new agent session after restoration if necessary. For manual removal, remove only the installed skill directories and the associated managed `AGENTS.md` block. Remove `@AGENTS.md` from `CLAUDE.md` when this installation added it and other instructions no longer use it.

See [Local Herdr plugin](local-plugins.md) for plugin setup and [Herdr CLI](herdr-cli.md) for the optional runtime.
