# Codex CLI and Claude Code adapters

The native backend launches the selected provider in its assigned Git worktree. Worker assignments follow the CTO session's provider unless the user authorizes both. Use the same outcome, scope, acceptance checks, and evidence requirements for both providers. Check provider availability and authenticate using that provider's CLI before running a plan. A Git worktree shares the host and Git metadata. Use scoped permissions and isolate mutable test resources. [Worker provider policy](cli-and-configuration.md#choose-worker-providers)

## Codex CLI

The native adapter uses `codex exec` with JSON events and workspace-scoped writes. It uses non-interactive approval behavior and checks for a completed turn in provider output. Some sandbox modes restrict writes to Git metadata. The orchestrator manages integration separately. Check the installed command syntax using `codex --version`, `codex --help`, and `codex exec --help`. [Codex CLI reference](https://learn.chatgpt.com/docs/cli/reference), [non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode), [configuration](https://learn.chatgpt.com/docs/config-file/config-basic)

Codex uses project instructions from `AGENTS.md` and discovers reusable skills in `.agents/skills/`. See [Codex CLI reference notes](codex-cli-reference.md) and [TUI slash commands](codex-slash-commands.md) for interactive use.

For engineering workers, AWO resolves `latest-luna` from Codex App Server's `model/list` and supplies the selected ID with `--model` on launch and native resume. When launching manually, check `/model` in Codex for the newest Luna available to the account. For example, use `codex --model gpt-6-luna` when the catalog shows GPT-6 Luna as the latest available Luna. [Codex models](https://learn.chatgpt.com/docs/models) · [Codex App Server](https://learn.chatgpt.com/docs/app-server)

## Claude Code

The native adapter uses Claude Code print mode with stream JSON, non-interactive permission prompts, and the `acceptEdits` permission mode. It checks the provider result for a successful session. Review existing managed, user, and project settings before dispatch. Check the installed syntax using `claude --version` and `claude --help`. [Claude Code CLI reference](https://code.claude.com/docs/en/cli-reference), [programmatic runs](https://code.claude.com/docs/en/headless), [settings precedence](https://code.claude.com/docs/en/settings)

Claude Code discovers project skills in `.claude/skills/`. Check the installed version and active session to see which instruction files load. A `CLAUDE.md` file can import shared guidance with `@AGENTS.md`. Use `/memory` to verify the active instructions in an interactive session. [Claude Code project memory](https://code.claude.com/docs/en/memory)

For engineering workers, AWO defaults to `--model sonnet` on launch and native resume. Use `claude --model sonnet` for manual launch under the same policy. Claude Code resolves the alias and honors model settings applied by the provider or administrator. [Claude Code model configuration](https://code.claude.com/docs/en/model-config)

### Full access in a verified Native run

When the user authorizes `--inherit-full-access` and the runner verifies full permissions in the current CTO session, it uses Codex YOLO mode or Claude Code's full-access mode for the worker. A restricted or unverified session continues with scoped permissions unless full access was requested, in which case validation fails. This launch policy does not change the user's CLI configuration. [Run validation](cli-and-configuration.md#inherit-verified-lead-permissions) · [Codex approval and sandbox modes](https://learn.chatgpt.com/docs/agent-approvals-security) · [Claude Code permissions](https://code.claude.com/docs/en/permissions)

## Optional Herdr TUI sessions

The Herdr backend uses Herdr's interactive provider launch, so verify the provider and local settings that Herdr will use. AWO appends `-- --model MODEL` to `herdr agent start` for a configured engineering assignment. For manual launch, select one provider kind and use a verified shell pane. For example, `herdr agent start NAME --kind claude --pane PANE_ID -- --model sonnet`. Check existing settings before installing provider integration hooks. [Herdr CLI guide](herdr-cli.md) · [Herdr agent automation](https://herdr.dev/tui/docs/agent-automation/)
