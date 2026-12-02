# Local Herdr plugin

The optional Herdr TUI plugin registers `awo.doctor` and `awo.status` for the active Git project. These actions run the installed `awo` command to show diagnostics and recorded run status. They work with either execution backend. Install `awo` on the Herdr server's `PATH` outside the active repositories. Use Herdr TUI 0.9.5 or newer.

After reviewing the plugin in the trusted source checkout, run the following from a Herdr pane:

```bash
herdr plugin link /absolute/path/to/checkout/integrations/herdr
herdr plugin action list --plugin awo
herdr plugin action invoke awo.doctor
herdr plugin action invoke awo.status
herdr plugin log list --plugin awo
```

Linking adds a user-wide registration for the local path. To unregister it, run `herdr plugin unlink awo`. Check the installed syntax with `herdr plugin --help` and `herdr plugin action --help`. [Herdr plugins](https://herdr.dev/tui/docs/plugins/), [Herdr configuration](https://herdr.dev/tui/docs/configuration/), [Herdr marketplace terminology](https://herdr.dev/tui/docs/marketplace/)

For Codex and Claude Code skill discovery, use the standalone [skill installers](project-bootstrap.md). Each provider also documents its own plugin and marketplace format. [OpenAI plugin packaging](https://developers.openai.com/plugins/build/plugins), [Claude Code marketplace format](https://code.claude.com/docs/en/plugins/create-marketplace)
