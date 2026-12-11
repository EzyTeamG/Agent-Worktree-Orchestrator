# Contributing to Herdr Worktree Orchestrator

Contributions to the skill instructions, CLI references, helper scripts, tests, and README translations are welcome. The project targets Herdr TUI with Codex CLI, Claude Code CLI, or both. [Project requirements and safety](README.md#requirements-and-safety)

## Choose a change

- Browse [good first issues](https://github.com/EzyTeamG/herdr-worktree-orchestrator/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22) or propose a small documentation or test improvement.
- Use the [issue chooser](https://github.com/EzyTeamG/herdr-worktree-orchestrator/issues/new/choose) for bugs and feature ideas. For larger workflow or compatibility changes, describe the problem and intended behavior before starting work.
- Share security concerns through the [security policy](SECURITY.md). Follow the [code of conduct](CODE_OF_CONDUCT.md) in project spaces.

## Make and verify the change

Fork the repository and work on a branch based on `main`. Keep related changes together. Preserve behavior that existing users depend on, including local project instructions and installation paths.

Keep local research and working notes in `docs/`. Place guidance needed by the installed skill in `SKILL.md`, `references/`, or the relevant file under `assets/team-skills/`.

Use Git and a maintained Python 3 version. The helper scripts and their tests use the Python standard library. Run the test suite from the repository root.

During edits, run the affected module with `python3 -B -m unittest discover -s tests -p 'test_awo_engine.py'` or substitute the relevant existing test file. Explain which uncovered behavior an added test proves, and extend existing cases when appropriate. Run the full suite for final verification before submitting a code change. [Testing policy](references/testing-policy.md)

```bash
python3 -B -m unittest discover -s tests -v
```

For installation changes, preview the affected paths. Use a disposable Git repository or temporary home for a real install test.

```bash
python3 -B scripts/install_project.py --repo . --agents codex --dry-run
python3 -B scripts/install_team.py --dry-run
```

For Python packaging changes, verify regular and editable installs in separate virtual environments. From an unrelated Git checkout with `PYTHONPATH` unset, run the installed `awo --version`, `awo plan validate --file /path/to/awo/examples/plan.json`, and `awo staff list`. The tests workflow runs these checks on both Python versions in its matrix.

Verify Herdr command changes against the installed `herdr --skill` and the relevant `--help` in a managed Herdr TUI pane. Keep live tests in a disposable project and report the Herdr and worker CLI versions used. For changes to user-facing commands, update their canonical documentation and flag any translations that need follow-up.

## Open a pull request

Describe what users gain or what failure the change fixes. Link the related issue when there is one. Include the exact validation commands, results, and any remaining compatibility limits. Share reduced examples and remove tokens, personal information, private repository details, and local paths from evidence.
