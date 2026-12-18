# AWO PR #54 observer study

Run the external launcher from the existing AWOTest checkout. The launcher uses the fixed Terminal-Bench 4.1 dataset commit from AWOTest and official Harbor verifier. It installs the pinned AWO PR #54 commit and the pinned Codex 0.177.4 binary in each task container. The lead uses GPT-6 Luna Medium. AWO owns worker choices. The observer sends one initial prompt and records evidence after delivery. Only the intro's working-directory line differs for the two tasks whose official working directory is `/workspace`. Each original task text is unchanged.

## Commands

    cd ~/testing
    git switch benchmark/v5-mp-direct-rc16
    git pull --ff-only

    git clone --branch benchmark/pr54-observer15 --depth 1 https://github.com/EzyTeamG/Agent-Worktree-Orchestrator.git ~/awo-pr54-observer15
    AWO54_SUITE="$HOME/awo-pr54-observer15/benchmarks/pr54-observer15"
    awo54() {
      AWOTEST_V410=1 AWOTEST_V47=1 AWOTEST_MP_RELEASE=rc16 UV_LINK_MODE=copy PYTHONPATH="$PWD:$AWO54_SUITE" \
        uv run --no-project --isolated --python /usr/bin/python3 --with harbor==0.28.0 \
        python -B "$AWO54_SUITE/suite54.py" "$@"
    }

    awo54 preview
    awo54 check
    awo54 run --live
    awo54 report

The check starts each selected task environment and verifies tool setup with verification disabled. No model or oracle is run in this check. Use `--task TASK` one or more times to focus the check or run. `run --live` opens one device sign-in for the current invocation, runs only checked tasks that have no recorded trial directory, and writes a running report after every attempt. A failed setup is recorded separately. Harbor receives a maximum retry count of zero. A recorded attempt is preserved on resume. Use the same study name when resuming and a fresh `--study NAME` for new trials. The default study is `studies/awo-official/tb41-pr54-observer15-01`.

The task containers use the host Docker security policy. AWO may request a worker sandbox and encounter host restrictions. Run this study on a trusted dedicated machine. The temporary device credentials are available inside each task container and removed during cleanup. The launcher uses one task at a time, and preserves approved account token rotations for the remaining tasks in that invocation. It leaves the normal Codex profile alone.

## Interpreting the report

`comparison.csv` and `comparison.json` report every selected benchmark task. The 15-task panel includes eight tasks with at least one Official Max pass and seven with none. The pinned 4.1 regrade gives 20 passes over 75 reference trials. Official usage and whole-trial time come from the original job. The local agent's elapsed time is reported separately from the local whole-trial time. Local token totals sum observed Codex session receipts and can differ from billing accounting. The account-backed local run has no API-dollar charge estimate in this report. Compare the local scored subset with its matching Official Max subset if preliminary phases fail.

Each trial retains official score metadata in Harbor, plus an observer delivery summary under the agent logs when the session returns. The summary records document presence, SQLite path row count, CTO events and whether a matching memory query was seen in a Codex rollout. A false query flag leaves actual use unresolved. Review failures and keep the raw job directory private. The suite does not modify tracked AWOTest files.
