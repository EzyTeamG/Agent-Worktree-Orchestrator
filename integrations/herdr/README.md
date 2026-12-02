# AWO Herdr plugin

The local plugin exposes two read-only Herdr actions. `awo.doctor` checks the
current repository's configured AWO backend. `awo.status` lists its AWO runs.
Both use the primary Git checkout for the active Herdr context and call
the installed `awo` command.

Use a trusted local checkout, Herdr TUI 0.9.5 or later, Python 3.9 or later, and
`git` and `awo` on your Herdr server's PATH. The plugin expects `awo` to resolve
outside the active Git checkouts.

```sh
herdr plugin link /absolute/path/to/herdr-worktree-orchestrator/integrations/herdr
herdr plugin action invoke awo.doctor
herdr plugin action invoke awo.status
herdr plugin log list --plugin awo
```

Linking registers the plugin for your local Herdr user. To unregister it,
run `herdr plugin unlink awo`. See the [Herdr plugin documentation](https://herdr.dev/tui/docs/plugins/).
