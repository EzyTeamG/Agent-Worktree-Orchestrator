# Codex CLI and Claude Code adapters

The native backend launches the selected provider in its assigned Git worktree. Use the same outcome, scope, acceptance checks, and evidence requirements for both providers. Check provider availability and authenticate using that provider's CLI before running a plan. A Git worktree shares the host and Git metadata. Apply least-privilege settings to each provider and isolate mutable test resources.

## Codex CLI

The native adapter uses `codex exec` with JSON events and workspace-scoped writes. It uses non-interactive approval behavior and checks for a completed turn in provider output. Some sandbox modes restrict writes to Git metadata. The orchestrator manages integration separately. Check the installed command syntax using `codex --version`, `codex --help`, and `codex exec --help`. [Codex CLI reference](https://learn.chatgpt.com/docs/cli/reference), [non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode), [configuration](https://learn.chatgpt.com/docs/config-file/config-basic)

Codex uses project instructions from `AGENTS.md` and discovers reusable skills in `.agents/skills/`. See [Codex CLI reference notes](codex-cli-reference.md) and [TUI slash commands](codex-slash-commands.md) for interactive use.

## Claude Code

The native adapter uses Claude Code print mode with stream JSON, non-interactive permission prompts, and the `acceptEdits` permission mode. It checks the provider result for a successful session. Review existing managed, user, and project settings before dispatch. Check the installed syntax using `claude --version` and `claude --help`. [Claude Code CLI reference](https://code.claude.com/docs/en/cli-reference), [programmatic runs](https://code.claude.com/docs/en/headless), [settings precedence](https://code.claude.com/docs/en/settings)

Claude Code discovers project skills in `.claude/skills/`. Check the installed version and active session to see which instruction files load. A `CLAUDE.md` file can import shared guidance with `@AGENTS.md`. Use `/memory` to verify the active instructions in an interactive session. [Claude Code project memory](https://code.claude.com/docs/en/memory)

## Optional Herdr TUI sessions

The Herdr backend uses Herdr's interactive provider launch, so verify the provider and local settings that Herdr will use. For manual launch, use `herdr agent start NAME --kind codex|claude --pane PANE_ID` with the intended kind in a verified shell pane. Check existing settings before installing provider integration hooks. [Herdr CLI guide](herdr-cli.md), [Herdr agent automation](https://herdr.dev/tui/docs/agent-automation/)
