# Herdr Worktree Orchestrator

[![skills.sh](https://skills.sh/b/EzyTeamG/herdr-worktree-orchestrator)](https://skills.sh/EzyTeamG/herdr-worktree-orchestrator)

A reusable agent skill for coordinating parallel coding work across Git worktrees with Herdr TUI, Codex CLI, Claude Code, or a mix of both. It helps a lead agent plan independent tasks, keep implementation and QA moving, connect existing worktrees, and integrate results safely.

[English](README.md) · [简体中文](README.zh-CN.md) · [हिन्दी](README.hi.md) · [Español](README.es.md) · [العربية](README.ar.md) · [Français](README.fr.md) · [বাংলা](README.bn.md)

## What it includes

- A portable skill in `SKILL.md` with a practical workflow for planning, dispatching, supervising, and integrating parallel agent work.
- Guides in `references/` for Herdr CLI operations, worktree capacity, QA and group supervision, Codex and Claude setup, Git safety, and project installation.
- `scripts/install_project.py` to copy the skill into a Git project for Codex, Claude, or both.
- `scripts/update_skill.py` to download the latest stable GitHub release and update an installed copy, with a 24-hour check log.
- `scripts/repo_probe.py` for a read-only inspection of a repository and its local agent tooling.
- `scripts/state_board.py` for an optional local task status board.

The workflow supports up to 50 concurrently assigned worktrees per repository, subject to project and machine limits. A worktree is not a security boundary.

## Requirements

- Git and Python 3 for the helper scripts. The scripts use the Python standard library.
- Herdr TUI to control Herdr workspaces and agents.
- Codex CLI, Claude Code CLI, or both, depending on the agents you plan to run.

Herdr control commands must be run inside a Herdr TUI pane with `HERDR_ENV=1`. The skill does not install Herdr or start agent sessions for you.

## Install into a project

Clone this repository, then run the installer with the path to the project where you want to use the skill:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/install_project.py \
  --repo /path/to/your/project
```

By default, the installer copies the skill into both `.agents/skills/` (Codex) and `.claude/skills/` (Claude Code). Choose one CLI with `--agents codex` or `--agents claude`. Add `--link-instructions` to append the optional short directive to `AGENTS.md` and import it from `CLAUDE.md`, while preserving existing content. Use `--dry-run` to preview changes.

After installation, start a new Codex or Claude session if needed, then ask the agent to use `herdr-worktree-orchestrator` for the task. To use Herdr controls, run that agent from a Herdr TUI pane.

## Update from the latest stable release

Run the updater with internet access and point `--repo` to the Git project where the skill is installed:

```bash
python3 /path/to/herdr-worktree-orchestrator/scripts/update_skill.py \
  --repo /path/to/your/project
```

The updater fetches GitHub's latest published, non-prerelease release and installs it for both agent CLIs. Existing skill folders are kept as timestamped backups. It stores the last successful check and release tag in Git metadata, then skips GitHub checks for 24 hours while the installed release matches. Use `--force-check` to bypass that interval. Use `--agents codex` or `--agents claude` to update one CLI, `--link-instructions` to add the optional instruction links, or `--dry-run` to preview the installer changes. If no stable release has been published, the updater exits without changing the project or recording a successful check.

## Repository layout

```text
SKILL.md                  Main workflow and safety rules
references/               Detailed setup and operating guides
scripts/                  Installer, release updater, repository probe, and state board
assets/                   Reusable instruction snippet and icon
agents/openai.yaml        Skill metadata
```

## License

This project is licensed under the Apache License 2.0. See [LICENSE](LICENSE).
