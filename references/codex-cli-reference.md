# Codex CLI command and flag reference

**Official source:** [Codex CLI reference](https://learn.chatgpt.com/docs/cli/reference)

**Reviewed:** 2026-11-30

This is a practical summary for orchestrating Codex CLI sessions. The official reference is the full command/flag catalog and is updated independently of this skill. Confirm exact syntax against the installed CLI with `codex --help` and `<command> --help` before running unfamiliar or version-sensitive options.

## Choose the command surface

| Command | Use |
| --- | --- |
| `codex` | Start the interactive terminal UI (TUI). |
| `codex exec` | Run a non-interactive task in scripts or CI; `--json` emits newline-delimited JSON events. |
| `codex review` | Review a selected uncommitted diff, base branch, commit, or custom prompt. Select one target mode at a time. |
| `codex resume` / `codex fork` | Continue or branch a saved interactive session. |
| `codex agents` / `codex queue` | Browse chats on a shared server or queue text for an existing session. |
| `codex doctor` | Produce a local diagnostic report for installation, config, auth, runtime, Git, terminal, and session issues. |
| `codex mcp` | Manage configured MCP servers. |

The official reference also documents app-server, remote-control, cloud, plugin, sandbox, login, completion, and other commands, with maturity labels for stable, beta, experimental, or deprecated features.

## Common flags

| Flag | Purpose |
| --- | --- |
| `-C`, `--cd <path>` | Set the working directory before Codex starts. |
| `-m`, `--model <name>` | Override the configured model, if it is available to the account. |
| `-p`, `--profile <name>` | Layer a named `$CODEX_HOME/<name>.config.toml` profile over the base configuration. |
| `-s`, `--sandbox <policy>` | Select `read-only`, `workspace-write`, or `danger-full-access` for supported commands. |
| `-a`, `--ask-for-approval <policy>` | Set approval behavior such as `on-request` or `never`, where supported. |
| `--add-dir <path>` | Grant an additional directory write access alongside the main workspace. Repeat for more paths. |
| `--worktree` | Start a new or forked local session in a Codex-managed Git worktree where supported. |
| `--search` | Enable live web search for the interactive CLI. |
| `-c`, `--config key=value` | Override a config value for that invocation; command-line overrides take precedence over the config file. |

Not every flag applies to every subcommand. Follow that command's help and the official reference for compatibility and conflicts. For example, `codex exec --worktree` supports new or forked local runs, but not `resume`, `review`, `--ephemeral`, or `--ignore-user-config`.

## Typical invocation patterns

Start an interactive session in a repository with workspace-scoped writes and approval requests:

```bash
codex -C "$ROOT" --sandbox workspace-write --ask-for-approval on-request
```

Run a non-interactive task in a managed local Codex worktree:

```bash
codex exec --worktree "implement the assigned task"
```

For automation, use `codex exec --json` for structured progress. The official reference documents `--output-last-message` for saving the final natural-language response separately. Check exact flags on the installed version.

Agent Worktree Orchestrator gives Codex the assigned checkout and manages the Git worktree lifecycle. Reserve the Codex-managed worktree command for separate interactive workflows. Use Herdr commands when managing a Herdr workspace. [Agent adapters](agent-adapters.md)

## Configuration and safety

- The default user configuration is `$CODEX_HOME/config.toml` (normally `~/.codex/config.toml`). Command-line `-c key=value` overrides apply to one invocation.
- Prefer workspace-scoped write access and explicit approval behavior that matches project policy. Use `--add-dir` for a specific extra path when needed rather than broadening the sandbox.
- Do not use `--dangerously-bypass-approvals-and-sandbox` (`--yolo`) as a routine shortcut. This skill does not require bypassing approvals or sandboxing.
- For flags, defaults, deprecated options, or risky combinations that are unclear, inspect installed help and then consult the official reference linked above.
