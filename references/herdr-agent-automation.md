# Herdr TUI agent automation

> Source: [Herdr agent automation](https://herdr.dev/tui/docs/agent-automation/) (reviewed 2026-11-30). The installed `herdr --skill` and `herdr agent --help` are authoritative for the active version.

Read this reference only when a task needs Herdr to start or control a recognized coding agent, when agent state is unclear, or when prompt submission, waits, or output reads behave unexpectedly.

## Choose the control surface

- A workspace and tab define layout; a pane is a terminal; an agent is a recognized coding process in a pane.
- Use pane commands for shells, tests, servers, and ordinary terminal processes. Use agent commands when you need Herdr to identify an agent or interpret its lifecycle.
- `agent start` starts inside an existing interactive shell pane. It does not create or move panes. Wait until the foreground process has returned to the shell prompt before starting an agent.
- Capture workspace, tab, and pane IDs from successful JSON responses. Agent names are unique live aliases matching `[a-z][a-z0-9_-]{0,31}`; commands can address an agent by name or by its current pane ID.

## Prompt and lifecycle behavior

- `agent prompt` submits the prompt and Enter together. It can prompt a working agent; if the agent is already `blocked`, Herdr returns `agent_blocked` without sending input. Use `agent send-keys` only for deliberate interaction with the agent's visible UI.
- With `--wait`, prompts wait for observed activity and then a settled state. The default settled states are `idle`, `done`, and `blocked`; use repeated `--until` values when another exact state is required.
- `idle` and `done` both mean ready for input. `blocked` means Herdr detected an approval or question UI. `unknown` means lifecycle could not be classified; it is not proof of completion.
- A timeout or `agent_prompt_stalled` does not prove that no prompt was sent. Read the agent's state before retrying so the same prompt is not submitted twice.
- `pane wait-output` searches terminal text and does not interpret agent lifecycle. It can match text that was already present. Use `agent wait` or `agent get` when the question is about the agent's state.

## Reading output

- `visible` is useful for the current screen and blocked dialogs. `recent` and `recent-unwrapped` read recent terminal output; pass `--lines` when a specific history window is needed.
- Full-screen agents may keep transcript history in an alternate screen. Herdr can retrieve older history from a recognized idle agent; if the agent is working, blocked, or unknown, wait for idle or read the visible screen instead.
- Read commands do not mark a completion as seen. A visible `done` badge and CLI lifecycle state can differ across clients.

For a working recipe and the complete option list, consult the linked [official agent automation page](https://herdr.dev/tui/docs/agent-automation/).
