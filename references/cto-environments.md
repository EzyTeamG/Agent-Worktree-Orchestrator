# Working across two environments

A project can have a writable Git checkout and a separate target where its dependencies, data or outputs live. Start in the authorized checkout.

```sh
awo cto environments --repo . --tool python3
```

The command locates executable names on the current PATH and checks the Git worktree. It makes no provider calls, creates no database and runs no extra tool supplied with `--tool`. The write check is a hint. Repository policy and actual Git operations still apply. Running this outside Git reports an unconfirmed worktree.

Use the project's approved terminal in the target to check the commands and files required for execution. For example, if `command -v git` and `command -v awo` both failed there and `command -v python3` succeeded, record that distinction locally.

```sh
awo cto environments --repo . --runtime-tools '{"git":false,"awo":false,"python3":true}'
```

The runtime map is caller-reported. Omitted or unknown values are null. An executable on PATH alone cannot prove that an import succeeds or that a destination is writable. Confirm these in the target. Use the checkout for authorized checkpoints, staffing and version control. Check how files move between environments before editing. Compare the delivered revision or artifact hash and validate in the target.

Follow the [checkpoint review](cli-and-configuration.md#rc16-checkpoint-review) after a failed check. If the runtime is unreachable, record the failing operation, its environment, the alternatives considered and what would unblock delivery. Keep credentials and sensitive command output out of reports.
