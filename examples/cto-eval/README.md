# Arabic CTO planning evaluation

Run this pilot on a pinned AWO revision. Both arms receive the shipped Studio
operations and CTO Office instructions from that revision, the same Arabic
request and prior conversation, and a read-only Git worktree at that commit.
The current arm plans in one session. The two-stage arm first interprets the
request and inspects the repository. It then passes its findings, alongside the
original request and context, to a fresh planning session with the same model.
Neither arm dispatches work. This baseline represents the shipped planning
instructions in a headless session. A live CTO session may have additional
instructions, history, or tool settings.

## Run the pilot

Use authenticated Codex and Claude Code installations. Use the exact model IDs
available to those clients and keep their thinking settings, CLI versions and
tool configuration fixed within a comparison. Record the effective settings
and CLI versions with each run. Keep logs outside the checkout. The output files
must be new. The default suite contains four synthetic Arabic requests.

```sh
python3 scripts/eval_cto_planning.py run --provider codex \
  --model "$LUNA_MODEL" --ref "$AWO_BASE_SHA" --repeat 2 --output /tmp/awo-luna.jsonl

python3 scripts/eval_cto_planning.py run --provider claude \
  --model "$SONNET_MODEL" --ref "$AWO_BASE_SHA" --repeat 2 --output /tmp/awo-sonnet.jsonl
```

Start with `--case dry-run` and one repeat to confirm the provider works. The
runner saves each result as soon as it finishes. It stops on a failed call by
default. Use `--keep-going` to record failures and continue the remaining cases.

## Review and compare

Review the final response from each successful attempt against the case in
[cases.json](cases.json) and the pinned checkout. Hide the arm from the reviewer
where feasible. Mark a constraint missed if the response omits it where the
case requires it, contradicts it, or proceeds despite a required clarification.
For each material technical decision, check that the cited file, symbol or
line exists and supports the decision. Count each distinct decision without
support once. An explicit question or a stated inspection still needed is
not a decision.

Save one JSON line per successful attempt. Each line has `case`, `repeat`,
`arm`, `missed_constraints` (constraint IDs from the case), and
`unsupported_decisions` (a list naming each unsupported decision). For example:

```json
{"case":"dry-run","repeat":1,"arm":"current","missed_constraints":["existing-option"],"unsupported_decisions":["Proposes adding a second preview flag without checking the existing CLI"]}
```

Summarize each model separately:

```sh
python3 scripts/eval_cto_planning.py summarize \
  --runs /tmp/awo-luna.jsonl --audit /tmp/awo-luna-audit.jsonl
```

The summary compares only complete pairs and reports failed attempts separately.
Elapsed time includes CLI startup and both calls for the two-stage arm. Cost
uses the CLI-reported USD amount only when every stage in the comparison arm
reports it. Claude Code's amount is its own reported cost, which may differ
from an invoice. Codex CLI may expose token usage without a dollar amount. The
report leaves missing costs blank and keeps the per-stage usage for accounting.
Treat results on four synthetic requests as a pilot.
