# CLI and configuration

Use `python3 -m awo` or its installed `awo` entry point. The runner requires Python 3.11 or newer on Linux with `/proc`, pidfd, and memfd support for native workers and supervised checks. Install Git 2.38 or newer for candidate integration and install the provider CLI you plan to use. Authenticate and configure the provider under the same user that launches the runner. [Git merge-tree reference](https://git-scm.com/docs/git-merge-tree/2.38.0)

## Inspect and validate

```bash
awo doctor --repo .
awo config show --repo .
awo plan validate --repo . --file /path/to/plan.json
awo run --repo . --plan /path/to/plan.json --dry-run
```

Set `--repo` to the project or an existing checkout of it. The validator checks the plan and resolves its base. The dry run also checks inputs required for dispatch. Review the Git base, repository instructions, plan, provider settings, and intended tests before using `awo run` without `--dry-run`.

The `dispatch_preview` estimates the first worker assignments in `first_wave`, shows per-task delays in `waiting`, and indicates when the QA worktree is needed in `qa_worktree`. Review `warnings` for serial plans with independent work. Compare the requested worker and worktree limits with the effective limits before dispatch. The preview creates no worktrees or reservations. Actual scheduling rechecks capacity and dependency evidence.

Validation and dry runs report `test_command_warnings` for exact argument arrays repeated inside the same baseline, final, task or dependency check list. Each warning identifies the scope, the task when applicable and the one-based positions to review. Required checks stay in the plan and execute as configured. Distinct phases can require separate observations. [Testing policy](testing-policy.md)

## Configure execution

The runner layers built-in defaults, `${XDG_CONFIG_HOME:-~/.config}/awo/config.toml`, and the Git project's root `awo.toml`. The allowed `AWO_BACKEND` environment variable overrides the project setting. An explicit `--backend` on `doctor` or `run` takes precedence. Use `awo config show` to see the effective configuration.

```toml
schema_version = 1

[execution]
backend = "auto"

[agents]
default = "codex"
codex_bin = "codex"
claude_bin = "claude"
codex_engineering_model = "latest-luna"
claude_engineering_model = "sonnet"

[capacity]
max_worktrees = 50
initial_parallelism = 2
min_free_disk_gib = 5
min_free_memory_mib = 0
max_checkout_disk_gib = 0

[supervision]
poll_seconds = 1
timeout_seconds = 900
max_transient_retries = 0
outcome_retries = 0
retry_backoff_seconds = 10

[herdr]
binary = "herdr"
startup_timeout_seconds = 30
request_timeout_seconds = 5
```

- The default `auto` selects Herdr in a compatible, verified managed session and uses Native outside it. Explicit `native` starts workers directly from the terminal. Explicit `herdr` requires a compatible, reachable Herdr TUI session. The selected backend is fixed for an existing run. [Herdr CLI](herdr-cli.md)
- `agents.default` selects the default worker provider from a standalone shell. Active CTO sessions follow the [worker provider policy](#choose-worker-providers). Bare executable names resolve through `PATH`. Configure binary overrides in the user file. Relative paths resolve from that file's directory.
- `initial_parallelism` supplies the worker limit for legacy parallel plans that omit a CTO limit. The effective worktree budget is the lower of the plan and configuration caps and includes QA and integration. Set the budget within actual disk, host, and service limits. [Worktree capacity](worktree-capacity.md)
- `min_free_memory_mib` and `max_checkout_disk_gib` enable optional admission thresholds. Zero disables the corresponding threshold. Memory uses Linux `MemAvailable`. The checkout cap counts allocated files under this run's checkout directory. Shared Git objects and provider caches are outside that measurement.
- Provider retries are off by default. If enabled with `max_transient_retries`, native runs retry recognized rate limits only when the task checkout is clean and unchanged. Retries use bounded backoff with jitter and respect numeric delay hints exposed by the provider. A delay beyond the configured timeout requires review.
- The optional `[herdr]` settings bound agent startup and prompt acknowledgement in seconds. An ambiguous acknowledgement holds the original assignment for reconciliation. The adapter opens background workspaces and uses inherited Herdr context. Configure Herdr itself separately. [Herdr configuration](https://herdr.dev/tui/docs/configuration/)

### Declare the project's commit policy

Set `[commit_policy]` in the primary checkout's `awo.toml` when the project restricts where commits can be created. Configure worker and candidate prefixes independently to match project branch conventions.

```toml
[commit_policy]
worker_prefix = "automation/workers"
candidate_prefix = "automation/candidates"
worker_branches = ["automation/workers/*"]
candidate_branches = ["automation/candidates/*"]
```

AWO appends `/<run>/<task>` to the worker prefix and `/<run>/integration` to the candidate prefix. Both prefixes default to `awo`. Branch lists match full branch names using case-sensitive shell patterns. An omitted list leaves that stage on the AWO default policy. An empty list disallows the stage. AWO uses dedicated branches and a separate candidate by default.

`awo run --dry-run` reports the exact branches and returns a nonzero exit status when the plan conflicts with a declared rule. The real run checks the same rules before starting workers or reserving worktrees. For example, a project that permits commits only on `dev` can declare `["dev"]` for both stages and will see which planned branches prevent the run. Use a project-approved branch policy before starting such a run.

AWO reports detected commit hooks as unverified during preview. Git runs the active commit hooks on the destination branch when AWO creates a commit. A fast-forward uses an existing commit and still has its destination checked against the declared branch policy. A rejected commit is reported with its branch, and AWO preserves the checkout for inspection. When the project-approved cause has been corrected, use `awo resume` to retry. Resume keeps the original branches assigned to the run and checks them against the current project policy.

### Locate the run's worktrees

For a repository with a primary checkout, new runs use `<project>/.awo/worktrees/<run>/` even when launched from a linked checkout. Preview the path in `checkout_directory`. Worker and QA paths use the same repository-wide capacity registry in both Native and Herdr.

AWO uses the project's existing ignore rules when they cover `/.awo/worktrees/`. Otherwise the real run adds that one rule to Git's local `info/exclude`. The dry run leaves the file untouched. The rule only covers generated worktrees. Keep tracking project files such as `.awo/staffing.json` and `.awo/skills/` under the existing project rules. Resolve any tracked file or symlink that collides with the worktree storage before dispatch.

Existing runs keep their recorded paths on resume, plan repair, and cleanup. AWO also uses the external layout for bare repositories, which have no primary checkout to hold `.awo/worktrees/`.

### Choose the Herdr source workspace

Run from a managed Herdr pane. With Herdr selected, AWO resolves the project to its canonical Git checkout and verifies an existing source workspace or uses that checkout to open the worktree group. To select a particular primary workspace, pass its ID to `awo run` and preview the same command before launch.

```bash
awo run --repo . --plan /path/to/plan.json --herdr-source-workspace "$SOURCE_WS" --dry-run
```

`herdr_placement` identifies the source checkout path, source workspace ID when available, selector, and placement warnings. The verified source must belong to the requested repository. Herdr groups its sidebar by Git repository. See [Herdr worktree placement](herdr-worktrees.md#confirm-project-grouping) for duplicate primary rows, collapsed groups, and Git-only checkouts.

Resume a Herdr run in its original session. A report with `herdr_context` identifies a session mismatch before any further dispatch. If `auto` selects Native in a Herdr-marked session because the integration or its project topology is unsupported, the preview and run report show `herdr_unavailable_reason`. Explicit Herdr or source selection requires successful verification.

### Choose worker providers

AWO keeps the CTO in the customer's Codex or Claude Code session at the customer's chosen model and effort. New AWO runs dispatch subagents through Codex with `gpt-6-luna` and `medium` effort. This includes repair sessions and LLM reviews. Plan assignments, project preferences, CLI worker flags and provider fallback leave this default in force. Existing runs retain their original policy on resume.

When launching a new CTO session, read `awo cto delegation-options --repo . --provider codex` or use `--provider claude`. Add the returned `lead_options` to the client invocation alongside the customer's existing model and effort options. This disables the client's built-in delegation tools for that session so the CTO routes subagents through AWO. An already-running external client keeps its startup options.

Only when the customer independently asks for different subagent settings, the customer can explicitly opt into configured routing in their personal AWO configuration (normally `~/.config/awo/config.toml`).

```toml
[agents]
delegation_policy = "configured"
```

With that opt-in, configure the worker provider/model in AWO and the worker effort in the chosen provider's configuration. AWO passes the selected engineering model using the provider's CLI. The CTO and HR may select work and skills within this policy without requesting a model upgrade from the customer.

For configured routing, AWO uses the customer's choices for this launch, then the project's `awo.toml`, then the user configuration. With no worker preference, a Codex CTO assigns Codex workers and a Claude Code CTO assigns Claude Code workers. A terminal without a recognized lead uses `agents.default`. Identify an ambiguous or external CTO with `--lead-provider`. To change workers while retaining the real lead identity, use `--worker-provider`.

| Customer preference | Setting |
| --- | --- |
| Inherit the CTO for this run | `--worker-provider lead` |
| Send all implementation work to one CLI, including tasks with a provider in the plan | `--worker-provider codex` or `--worker-provider claude` |
| Honor per-task assignments and use the CTO for unspecified workers | `--worker-provider plan` |
| Honor per-task assignments and give unspecified workers a different default | `--worker-provider claude --allow-mixed-providers` (or use `codex`) |

A provider in the plan alone cannot authorize dispatch outside an inherited single-provider run. The customer can approve a distribution for this run with `--allow-mixed-providers` or save `worker_provider = "plan"` in project configuration. Automated QA checks and manual coordination tasks do not launch a provider. Permissions remain a separate run choice.

For example, this project normally follows its CTO, permits Claude as a fallback when the selected CLI is missing, and uses its documented development workflow.

```toml
[agents]
worker_provider = "lead"
fallback_provider = "claude"

[execution]
work_method = "project"
```

To override those settings for one round, use the same options for its dry run and launch.

```bash
awo run --repo . --plan plan.json --worker-provider codex --fallback-provider none --work-method direct --dry-run
```

`plan validate` shows the requested assignments. `run --dry-run` resolves them before dispatch and lists any substitutions in `provider_fallbacks`. Use `doctor` with the same provider options to check the default worker. Native checks the configured executables. When a fallback is enabled for Herdr, AWO checks the canonical `codex` and `claude` commands on the managed pane's PATH. Herdr remains responsible for starting the chosen kind. The default fallback is `none`. If a required CLI is missing, install it or choose an alternative. Authentication errors, timeouts and failures after launch stay with the original assignment. Resuming keeps the run's chosen providers and method.

### Choose a work method

Select the method independently with `--work-method` on validation or launch, or set `execution.work_method` in TOML. The runner includes it in the implementation prompt for both Native and Herdr.

| Method | Worker instruction |
| --- | --- |
| `auto` (default) | Follow the assignment's workflow. For a clear task, implement directly. When correctness hinges on an uncertain assumption, check it before editing and record the observation. |
| `direct` | Implement and run the relevant checks. |
| `plan` | Outline the changes, review against acceptance criteria, state the goal and implement in one session. |
| `verify` | Plan and review, check a consequential assumption before editing, record its impact on the goal, then implement in the same session. |
| `project` | Follow the customer's workflow in the repository instructions and assignment. |

### Inherit verified lead permissions

Native workers use scoped permissions by default. Herdr workers use provider-managed permissions: Codex starts with a `workspace-write` sandbox and on-request approvals, while Claude Code starts in `manual` permission mode. These explicit launch settings override a provider's permissive default mode for that session. Codex applies its sandbox; Claude's manual prompts are not an OS sandbox. Runs created before AWO recorded this Herdr permission policy are marked `legacy-unverified`. AWO can monitor already-dispatched work but will not send those workers follow-up prompts or submit a pending startup prompt. Herdr does not expose a verified stop operation through this adapter, so inspect and stop each legacy worker that is still active. For a user-authorized run, `--inherit-full-access` checks the real CTO process and its full-access session before dispatch and again before resuming. With `auto`, this option uses Native. Verification supports noninteractive Codex and Claude Code leads on Linux when the installed binary matches the running process and the lead explicitly started in bypass mode. AWO also checks the active session permissions. If it cannot verify the lead or the run uses Herdr, this option is rejected. A verified run passes YOLO mode to Codex workers and bypass-permissions mode to Claude Code workers as applicable. The option preserves project scope and ownership checks. [Codex CLI permissions](https://learn.chatgpt.com/docs/agent-approvals-security) · [Claude Code permission modes](https://code.claude.com/docs/en/permissions)

Full-access verification currently requires a local Linux CTO process. For Claude Code, AWO requires a headless lead whose launch options and session record agree on bypass permissions. Use scoped workers from an interactive Claude Code session.

### Select engineering models

The engineering model settings apply to `worktree` assignments for the Backend Engineer, Frontend Engineer, and Full Stack Engineer seats. Each assignment uses the policy for its own provider, including mixed runs. The other seats use their normal provider settings.

| Setting | Default behavior |
| --- | --- |
| `agents.codex_engineering_model` | `latest-luna` selects the newest supported Luna ID visible in the installed Codex CLI's model catalog. AWO looks up the model once for a new run that needs it and records the concrete ID on the task for dispatch and resume. A lookup without an available Luna returns an error before dispatch. [Codex models](https://learn.chatgpt.com/docs/models) · [Codex App Server](https://learn.chatgpt.com/docs/app-server) |
| `agents.claude_engineering_model` | `sonnet` requests the current Sonnet selection from Claude Code. The client resolves the alias under its account and administrator settings. AWO retains the requested alias in the run. [Claude Code model configuration](https://code.claude.com/docs/en/model-config) |

Set a concrete model ID in `${XDG_CONFIG_HOME:-~/.config}/awo/config.toml` to pin it or use `""` to defer to that provider's settings. Repository configuration can restate the defaults. Model overrides belong in the trusted user configuration. The native and optional Herdr backends pass the selected model to the provider. [Agent adapters](agent-adapters.md)

Plan validation and dry runs show the configured `engineering_models` selectors. Starting a run resolves `latest-luna` and saves the selected ID in its task records. A native attempt includes `reported_model` in its receipt when the provider identifies the model in its startup event.

## Write a run plan

Use the bundled [example plan](../examples/plan.json) as a template. A JSON plan assigns each task a seat from the 53-seat roster or an [approved project seat](#assign-an-approved-project-specialist), a monitor by seat ID, exact write paths, and dependencies. Add explicit check commands and a short prompt for each implementation worker. Check commands are arrays of arguments for direct execution. For example, `["python3", "-m", "unittest", "discover"]`. Use trusted task prompts and commands, and adapt them to the project's actual test suite and effective repository instructions.

| Field | Use |
| --- | --- |
| `run` | Unique run ID. Use it with `status`, `report`, `answer`, `resume`, `stop`, and `cleanup`. |
| `worktree_limit` | Plan capacity between 1 and 50, further limited by the runner configuration and open reservations. |
| `worker_limit` | Optional CTO limit for simultaneous implementation workers, between 1 and 50. Use parallel implementation for a limit above one. |
| `parallel_implementation` | Enables parallel implementation and requires a dedicated QA assignment. |
| `base_sha` | Optional starting commit. Review the selected Git base before launch. |
| `goal` | Optional text describing the CEO's intended outcome for the project. Keep secrets out of the goal. |
| `case` | Optional CTO case that this run delivers. It turns on the rules for [small goal-based tasks](#small-goal-based-tasks). |
| `baseline_checks` | Optional check commands for the starting state. |
| `final_checks` | Required check commands for the integration candidate on a real run. |
| `tasks` | Task array containing the work and QA assignments. |

A task specifies `id`, `product`, `seat`, `monitor`, `mode`, `status`, `needs`, and `writes`. Use literal repository-relative paths or directories for `writes`, and task IDs for `needs`. Start a new run with queued worktree tasks. Add a `prompt`, focused `checks`, and optional `provider` (`codex` or `claude`) to implementation tasks. The runner checks ownership before collecting worker changes on the assigned branch. Coordination tasks using `pane` mode require a human handoff. [Product Studio operations](studio-operations.md)

Set an optional `title` of 1–48 printable characters without leading or trailing whitespace. Herdr displays it alongside the task ID for easy scanning. Set `retire_after_integration` to `true` on an implementation worktree task to opt in to early cleanup. [Herdr worker labels](herdr-cli.md#follow-worker-status-in-herdr) · [Early cleanup](#retire-an-integrated-tasks-worktree)

Set `repair_attempts` to `1` or `2` on an implementation worktree task with focused `checks` to budget guided repair under scoped Native execution. The default is `0`. Provider rate-limit retries use the separate supervision policy. [Agent recovery](agent-recovery.md)

A QA assignment uses a QA seat and an empty `writes` list. Its explicit `checks`, if supplied, run in the dedicated QA checkout on the final candidate. A QA assignment without commands or with the exact `final_checks` command list shares the final check observation on that candidate. Required intermediate and final checks retain separate receipts. Reserve time for independent human or agent review when project policy or the task calls for it.

### Choose simultaneous workers

The CTO sets `worker_limit` in the plan. Pass `--workers N` to override the count for the launch or to preview the override. Choose a count that fits the independent ready work and verified resources. Five workers need at least six available worktree slots in a parallel plan with one reservation for QA. [Worktree capacity](worktree-capacity.md)

```bash
awo plan validate --repo . --file /path/to/plan.json --workers 5
awo run --repo . --plan /path/to/plan.json --workers 5 --dry-run
```

Compare `requested_worker_limit`, `worker_limit`, `worker_limit_source`, `requested_worktree_limit`, `worktree_limit`, `implementation_worktree_limit`, and `qa_reserved_slots` in the preview or report. The worker limit can come from the plan, legacy configuration, or the single-worker rule for serial plans. Actual admissions also depend on active reservations, task dependencies, disjoint ownership, and host capacity.

### Dispatch using evidence

Add `estimated_minutes` and optional `priority` (0–100) to implementation tasks. The runner chooses ready tasks on the longest estimated downstream path first. Priority breaks ties, followed by plan order. Estimates default to one minute and can be recalibrated from run reports. Add a list of observable `acceptance` criteria and an independent `reviewer` seat to pass that context to the implementation worker. The reviewer field is an assignment for the CTO or lead to follow up on. Use repository-required approval and validation procedures.

Use `dependency_gates` to name the condition for a specific ID already listed in `needs`. For example, a client with `"needs": ["api"]` can set `"dependency_gates": {"api": "handoff_verified"}`. Add the matching check fields to `api`, the producer. Existing untyped dependencies release after integration in AWO. The standalone planner still requires accepted upstream tasks from its plan input.

| Gate | Evidence required from the producer |
| --- | --- |
| `contract_verified` | `contract_paths` names regular tracked files on the run's base SHA. `contract_checks` verify the published contract in the QA checkout before implementation starts. Publish a new base for an incompatible revision. Planned writes over any of these paths are rejected. |
| `handoff_verified` | `handoff_checks` verify the producer's collected commit. The consumer starts from a checkout that contains that pin. Producers with a positive `repair_attempts` budget finish their task checks before publishing the handoff. For other producers the task checks can continue after the handoff. The consumer can integrate after all its producers integrate. |
| `integrated` | The producer's changes exist in the local integration candidate. The runner records the producer's integration SHA as evidence. |
| `accepted` | `acceptance_checks` run in the independent QA checkout on the producer's integrated candidate. This is scoped acceptance for that dependency. The completed run still requires its final checks. |

Record the expected contract, handoff and rollout limits when planning. Keep provider choices and scope within the current authorization. [Leadership in practice](leadership-in-practice.md)

## Assign an approved project specialist

A project can add specialist seats approved by the CTO (EMP-001). The target repository records each seat in `.awo/staffing.json`. Each of the seat's skills is an Agent Skills bundle in `.awo/skills/<skill-name>/`. The [technical staffing workflow](../assets/team-skills/references/technical-staffing.md) covers the request, research, decision and trial that precede registration. [Agent Skills specification](https://agentskills.io/specification)

1. Write `SKILL.md` with `name` and `description` on single lines of its YAML frontmatter. The name must match the bundle directory. Keep reviewed supporting files inside the bundle as regular files. AWO rejects symbolic links and submodules in a bundle.
2. After reviewing the bundle, stage it in the lead checkout and record its Git tree ID. The tree ID covers the whole bundle. For a bundle that a worker delivered, `awo staff list --ref <candidate>` also shows the ID under `bundles`.

   ```bash
   git add -- .awo/skills/game-asset-qa
   git write-tree --prefix=.awo/skills/game-asset-qa/
   ```

3. Merge the seat into `.awo/staffing.json`, keep the other approved seats, and commit the manifest with its bundles on the reviewed branch.

   ```json
   {
     "PROJ-environment-artist": {
       "title": "3D Environment Artist",
       "reports_to": "EMP-001",
       "request": "EXIT9-STAFF-01",
       "approved_by": "EMP-001",
       "skills": {"game-asset-qa": "<tree-id>"}
     }
   }
   ```

   A seat ID is `PROJ-` followed by lowercase letters, digits and single hyphens. `reports_to` names a bundled roster seat, `request` is the staffing case ID, and `approved_by` is `EMP-001`. Every field is required, and AWO rejects unknown fields and duplicate keys.

4. Check the commit before assigning work.

   ```bash
   awo staff list --repo . --ref <revision>
   ```

The listing reports `bundled_seats`, `project_seats`, `combined_seats`, and the approved seats. Under `bundles`, it shows each directory in `.awo/skills/` with its tree ID, the seats that pin it, and any problem that would prevent an assignment. Without `--ref` it reads `HEAD`. It fails when the manifest is invalid or a bundle differs from its approved tree. Record an updated approval before changing a bundle that a seat uses.

Assign the seat ID to a task and set the plan's `base_sha` to a commit that contains the approval. Choose the seat's reporting manager, a supervisor above it, the CTO or the TPM as monitor. AWO reads the manifest and bundles from the base commit's Git objects, not from the working tree, and only for plans that name a project seat. `awo plan validate` and `awo run --dry-run` list each assignment's title, request and pinned skills under `project_seats`. A planned write over `.awo/staffing.json` or a bundle used by an assigned seat is rejected. Publish a new base first. Other planned writes in these locations appear under `staffing_writes` for review.

Before every worker attempt, AWO checks that the task checkout's `HEAD` contains each approved tree and that the bundle has no modified or untracked files. A mismatch fails the task before a prompt is sent and preserves the checkout. Ignored files, such as generated caches, are not checked. Native and Herdr workers receive the same prompt, which names each `SKILL.md` in the checkout with its tree ID. The run records the request and tree IDs on the task. `resume` and `report` use that record when the manifest changes later, and plan repair uses the seats approved at the run's base. Resume a run with the AWO version that created it or a newer one.

To stop assigning a seat in new plans, remove its entry in a reviewed commit. Existing runs keep their pinned base and skills. Use a follow-up run when a staffing decision needs a new base.

## Inspect and recover a run

```bash
awo status --repo . --run my-run
awo report --repo . --run my-run
awo resume --repo . --run my-run
awo stop --repo . --run my-run
```

Without `--run`, `status` and `report` list recorded runs. A report shows the candidate SHA, dependency pins, gate receipts, check exit status and duration, and whether QA accepted the run. A configured engineering assignment reports the model ID or provider alias passed to the CLI. Use recorded worker overlap, estimated critical path, observed wait from worker settlement to integration, and gate counts to compare pilots with equivalent work and checks. The report totals the token fields supplied by providers and reports cost only when every worker attempt supplies it. Provider estimates may differ from billing. Run records live under `agent-worktree-orchestrator/runs/` in Git's common metadata directory. Plans are part of the private run state. Keep credentials out of prompts and check arguments. When diagnosing a check failure, use the recorded command index and SHA to reproduce it in the appropriate checkout.

When the scheduler has evaluated a waiting assignment, `tasks[ID].dispatch_wait` records the latest reason, such as an unmet dependency gate, shared ownership, or unavailable capacity. Use it with the task's execution state and check evidence.

For a stalled repair, use the task's recovery evidence with its check receipts and worker attempts. A repeated failure, unsuitable verification result, or exhausted budget goes to the CTO for a decision while independent ready work continues. [Escalate with evidence](agent-recovery.md#escalate-with-evidence)

Use `stop` to request cancellation and check the resulting status. Native cancellation verifies the running process identity before signaling its process group. `resume` reconciles the existing run's worker and checkout state. Preserve checkouts with unfinished work, conflicts, or uncertain process state. For Herdr, verify the pane state before any manual retry. [Herdr recovery](herdr-cli.md#use-the-backend)

Integration updates a separate local candidate branch. Verification uses the dedicated QA checkout at the candidate SHA. Review the final evidence before approving any external action. Pushes, protected-branch merges, and deployment follow project policy and require separate authorization.

## Initialize and index a project

At the start of a CTO session, read the task and available instructions, then run:

```bash
awo cto init --repo . --goal "Deliver the task's agreed output"
awo memory paths --repo . --prefix framework --limit 100
```

`cto init` creates a README and AGENTS.md when missing. Existing README variants and AGENTS.md are preserved. The README uses the supplied goal and identifies conventional paths that exist. Review the generated files and add confirmed build and verification commands. The command leaves them as normal working-tree changes for review.

The project memory SQLite database stores full checkout-relative paths and entry types. The index includes empty directories, tracked files and non-ignored files generated in the primary checkout. Git metadata, AWO state, caches, dependency directories and common secret names are excluded. Symlinks are recorded without traversal. The index stores path names, not file contents or inferred project policies.

`memory paths` refreshes the current index as part of the query. File additions, removals and type changes are reflected in one transaction, even when Git HEAD is unchanged. Use `--prefix` to select a worker's scope and pass the returned `next_after` to `--after` to page through large results. The inventory is refreshed on command invocation. Send the worker only relevant paths and acceptance evidence.

## Share project memory between workers

A new run records each implementation assignment as `task.json` and each structured worker handoff as a separate `update.json`. The supervisor keeps the originals under `<git-common-dir>/agent-worktree-orchestrator/runs/<run>/memory/<task>/<attempt>/`. It imports them into `.awo/memory/project.sqlite3` in the primary checkout. All linked worktrees use the same database. A linked checkout of a bare repository uses `<git-common-dir>/agent-worktree-orchestrator/memory/`. The supervisor adds the project directory to Git's local excludes when creating the database. It preserves tracked files at that path by rejecting the collision.

The worker gets the assignment path and selected context in its prompt. It writes its handoff inside the usual outcome JSON in its own checkout. For example:

```json
{
  "status": "completed",
  "handoff": {
    "completed": "Added the empty-value case to the parser.",
    "checks": "Ran the focused parser test successfully.",
    "remaining": "Run the integration check on the candidate.",
    "reference": "tests/test_parser.py"
  }
}
```

Each handoff field accepts up to 500 characters. An optional `doubts` list holds up to ten strings of the same length, one for each delivered value the worker could not settle. The CTO must [address each doubt](#contested-decisions) before finishing the case. A worker may include the same object when asking for input. The existing minimal completed outcome is still valid. Run status and QA receipts remain authoritative for execution and verification. Worker reports are attributed observations. Keep secrets and raw conversations out of assignments, decisions and handoffs.

Read the resulting documents as JSON from any linked checkout:

```bash
awo memory show --run parser-fix --task parser
awo memory show
```

The second command lists current project decisions. To approve a decision, the CTO checks the current project policy, then passes a JSON file to `awo memory decide --file decision.json`:

```json
{"key":"git/branch-policy","value":"Worker commits require an approved branch.","source":"AGENTS.md, Git policy section at f24c1ad","expected_revision":0}
```

Use revision zero for a new key and the current revision to supersede it. A stale conflicting edit reports the current revision. The decision command is an operator action. It is refused while any AWO supervisor is active in the project, so a running worker cannot promote its own report through the CLI. Worker outcome files can report findings but cannot promote them to decisions. This activity lock coordinates AWO commands; it is not an operating-system isolation boundary against a same-user process that directly edits local files.

### Preview and bound task context (0.0.14 RC2)

To tie a decision to a file, add `"source_path": "AGENTS.md"` to the decision above. AWO records the tracked file's Git blob and mode at the invoking checkout's HEAD. Uncommitted edits are ignored. If the file changes or disappears at dispatch, the decision is skipped until the CTO reviews it and records a new revision with the relevant source path. Decisions without a path remain manual policy statements.

For a new run, add any of these optional fields to a task. Replace the examples with files present at the plan base and IDs from your project.

```json
{
  "context_paths": ["src/parser.py", "tests/test_parser.py"],
  "memory_keys": ["git/branch-policy"],
  "memory_from": [{"run": "parser-fix", "task": "parser"}],
  "memory_dependencies": true,
  "context_budget_bytes": 4096
}
```

```bash
awo memory preview --repo . --file plan.json --task reader
awo memory show --repo . --run parser-review --task reader
```

The preview validates the plan and reads the plan base without starting workers or creating memory. Same-run dependencies are pending in this estimate. Dispatch recalculates against the actual worker revision. After dispatch, inspect the assignment's `context` and `context_audit` with the second command. The audit lists the base SHA, input pins, encoded size and skipped items as pairs of identifier and reason. Public run reports omit these observations.

- Use up to 12 unique literal tracked files as reading hints and freshness inputs for future handoffs. Only paths, modes and blob IDs are shared. Choose stable inputs relevant to the report. Directories, links, patterns and AWO storage are excluded.
- Select up to five decision keys and three explicit run/task references. Earlier tasks must be integrated or verified. Only their latest attempt qualifies. Without input pins, cross-run reports require an identical assignment base. With pins, all inputs must still match. This checks input identity only. Verify the actual changes and checks separately.
- Enable `memory_dependencies` to include reports from direct dependencies in `needs`. Same-run reports require integrated or accepted evidence in the consumer's Git ancestry, including when selected explicitly. An early contract gate alone cannot release a report. Ordinary scheduling gates are unchanged.
- Selection considers a prior recovery summary, file references, decisions, the worker's own previous handoff, dependencies, then explicit references. A retry may reuse its own observation even when the prior attempt asked a question. The UTF-8 JSON budget defaults to 8192 bytes and accepts 512 through 16384. Items that do not fit are skipped whole. Assignment instructions, checks, the local audit and provider overhead are outside this limit.

AWO journals each assignment once and reuses it on interrupted import. Runs created under RC1 retain their original selection rules. Older runs without project memory retain their original outcome protocol. The SQLite pin table is created locally on the first pinned decision. No background service is required.

## Verify shared interfaces (0.0.14 RC3)

When one implementation task supplies data to another, agree on a concrete example before dispatch. Record the producer, consumers, field names, units, return value and errors in the plan. Choose an existing project-approved integration test that exercises the real boundary. For example, add these fields alongside the plan's tasks and required final checks.

```json
{
  "adaptive_parallelism": true,
  "interfaces": [{
    "id": "measurement",
    "producer": "sensor",
    "consumers": ["display"],
    "inputs": "read_temperature(device_id) takes a nonempty string.",
    "outputs": "Return an object with integer celsius_tenths, e.g. 213 for 21.3 C. Raise KeyError for unknown devices.",
    "checks": [["python3", "-B", "-m", "unittest", "tests.test_display.SensorIntegration"]]
  }]
}
```

Each interface has a unique ID, one producer, at least one distinct consumer and nonempty command arrays. Use at most 32 interfaces and 1000 characters per input or output description. Assign implementation worktrees only. Keep scheduling dependencies in `needs`. Independent implementations may proceed concurrently when the contract is sufficient. Use an integrated dependency when the consumer needs the actual producer code. Existing published-file gates continue to work separately.

Only participants receive the shared declaration, outside the optional memory budget. Preview it with `awo memory preview`. The supervisor journals it with each assignment and imports it into local SQLite. The plan owns the check commands. Never accept executable commands from a worker handoff. The runner verifies the integrated candidate in the QA checkout before independent QA and final checks. The first failing interface stops acceptance. Inspect `qa/interface/<id>/<sha>` in the report. A passing syntax check alone cannot demonstrate functional compatibility.

A failed check records its candidate SHA and contract digest for each participant. A follow-up task can select the failed run and task via `memory_from` when the declaration and commands match and the checkout is the original base or failed candidate. The summary contains no raw logs. Changing the interface requires a new plan. Repair the responsible task and rerun verification. AWO does not silently rewrite a failed candidate.

Opt into `adaptive_parallelism` to cap the worker limit by the widest planned dependency wave and available implementation slots. Early published contracts can release tasks in the first wave. The scheduler still checks capacity, ownership, seat and actual dependency evidence at dispatch. It never increases the configured limit. Keep tightly coupled changes with one owner when there is no independently testable boundary.

For scoped Native runs, `supervision.max_transient_retries` also covers recognized temporary provider failures such as HTTP status 503. The default is zero. The retry requires a clean unchanged checkout, no outcome files, and a bounded backoff. Generic provider errors still require review. A malformed optional handoff cannot replace an explicit question, denial or failure with a completion. Outcome-only corrections may omit the handoff. Use `awo doctor` to check each Linux supervision capability under the installed interpreter before starting.

## Revise an existing plan

```bash
awo plan export --repo . --run my-run
awo plan repair --repo . --run my-run --file revised.json --expect-revision 1
```

Copy the exported `plan` object into the input file and use the exported `revision` in the command. The repair previews by default. Add `--apply` when the CEO authorizes the change and the supervisor lock is available. Change `worker_limit` to adjust concurrency or raise `worktree_limit` up to the run's configured cap. A lower worker limit takes effect as existing workers finish. The revision preserves the run base, permissions, assigned worktrees, started assignments, and required checks. Resume separately to execute the revised work. [CEO plan repair procedure](orchestration.md#repair-the-current-project-plan-and-goal)

## Report a worker outcome

For new runs, an authorized Native worker can report from its assigned checkout without copying a random filename. Choose **one** command per attempt. These commands require the active worker environment. AWO verifies the checkout, job, current attempt and assigned destination, and refuses to overwrite a report.

```bash
awo outcome completed --handoff '{"completed":"Added migration","checks":"Unit tests passed","remaining":"Final QA","reference":"migration.py"}'
awo outcome waiting-input --question "Which schema version should I support?"
awo outcome blocked --reason "The target schema is unavailable."
awo outcome failed --reason "The migration could not be applied."
```

A minimal `awo outcome completed` also works. Completion starts normal collection and checks. A blocked report preserves the checkout for input. A failed report ends the task without integration. Handoffs are optional worker observations in [project memory](#share-project-memory-between-workers).

If the shell, worker environment or CLI is unavailable, use the exact JSON filename printed in the assignment. Herdr workers use this file. Keep it untracked. Write one JSON object such as `{"status":"completed"}`. Use the file for choices, permission requests and guided repair evidence. Never request more access just to report. Never copy a result from an earlier turn.

### Diagnose and correct a missing report

Look at the latest attempt in `awo report --repo . --run my-run`. The provider receipt describes process completion. The separate `outcome_diagnostic` describes the report.

| Diagnostic | Action |
| --- | --- |
| `outcome_missing`, `outcome_invalid` | Check the worker checkout and the exact JSON contract. |
| `outcome_mismatch` | Inspect unexpected filenames. AWO never accepts another file by similarity. |
| `outcome_stale`, `outcome_ambiguous` | Review old or conflicting reports manually. |
| `correction_changed_worktree` | Inspect the preserved changes before replying. |
| `worker_question`, `worker_blocked`, `permission_required` | Review the request and use the authorized reply channel. |
| `worker_failed` | Inspect the failure and retained checkout. |
| `completed` | Review the integration and final QA evidence separately. |

On a worker failure or unusable report, look for `review_worker_failure` in `cto_inbox` and the attempt's `worker_failure` evidence. This records the assignment, reason, worktree, branch, starting SHA and observed HEAD. It lists committed, staged, unstaged and untracked paths separately. Each list includes up to 100 paths and the total count. For an older run, the report labels an inspection of the current checkout as `snapshot_timing: current`. The original run state stays intact. A missing or replaced checkout is reported without inspecting another checkout. Use `git -C <worktree> diff <start-sha> --` to review tracked changes in the retained checkout. Inspect any untracked files separately and confirm the live state before using it.

The evidence lists configured check counts and recorded check IDs with their statuses and SHAs. Use `awo plan export` for the exact commands. A recorded check pertains to its recorded revision. Run the applicable checks on recovered work in a separate review checkout before integration. Consider the worker's reported reason and its process receipt separately. A recognized bubblewrap startup failure appears as `sandbox_startup_failed` even if the provider recorded a successful turn.

The CTO decides whether to recover and verify selected work, reply to a recoverable worker request, reassign in a follow-up run, investigate a skill gap or stop. Keep the failed run and checkout as evidence and preserve write ownership and verification gates. For reassignment, use `awo staff list` to check existing seats. If a verified skill gap requires a new specialist, use `awo cto reassess` to record `skill_gap` and the authorized `staffing_decision`. Describe the missing expertise, environment compatibility, scope and the check that will establish suitability. A shell startup failure warrants environment investigation before treating it as a skill gap. [CTO checkpoint review](#rc16-checkpoint-review)

By default, a missing or invalid worker report goes to the CTO. If the run owner has authorized a reporting correction, set `[supervision]` → `outcome_retries = 1` before starting a run. AWO can then request one additional metadata-only turn per task. It skips this turn when it captures a worker shell startup failure. This budget is separate from transient provider retries and task repairs. The report counts these turns in `metrics.outcome_corrections` and successful completion reports in `metrics.outcome_corrections_completed`.

Correction requires a recorded scoped Native session or a verified continuation of the same Herdr worker. It covers missing or malformed JSON and a single newly created untracked report with two adjacent characters swapped. The worker must confirm its prior result under the fresh attempt name and resolve its own typo. The supervisor never promotes or removes a near match itself. AWO asks for metadata only and checks HEAD, the index, tracked changes and nonignored untracked files before collection. This check detects changes at the boundaries and does not sandbox filesystem access. Ignored files are outside its scope.

Explicit requests, apparent final questions, ambiguous reports and full-access Native turns require review. A second failed report does not start a correction loop. Runs created before 0.0.14 keep their existing protocol. Do not rename old artifacts to resume them.

## Handle worker input

Run `awo status` or `awo report` with the run ID and find the task in `waiting_input`. Its `input_request` identifies the kind of input, the question, and any available options. The runner keeps the assignment and checkout available for the reply. Independent work can continue when capacity is available.

Use the reply form that matches the request. Choice numbers start at 1 and follow the order shown in the report.

```bash
awo answer --repo . --run my-run --task api --request-id 1 --text 'Use the existing response schema.'
awo answer --repo . --run my-run --task frontend --request-id 1 --choice 2
```

Use the ID shown in the report to bind the reply to that request. Record one reply per request. A Native permission failure can receive alternative instructions with `--text` under the existing permission profile.

If the supervisor has returned while waiting, run `awo resume --repo . --run my-run` to continue. Native reuses the recorded provider session when available. If there is no recorded session, or the provider confirms at startup that the saved session is missing, AWO starts a fresh attempt in the same checkout with the same reply and permissions. Herdr sends a structured reply as a new turn after verifying the original agent in its checkout. For a live interactive Herdr dialog, respond in the verified worker pane and resume monitoring there. A dialog during an active turn holds its execution slot because the worker can resume from the pane. [Herdr worker dialogs](herdr-cli.md#respond-to-a-worker-dialog)

The CLI records task replies. Tool and permission decisions remain in the provider's interface and require the person authorized to approve them. Keep credentials out of worker questions and replies. The worker prompt specifies an outcome file for each attempt, which AWO checks before integration. A plain question in a provider's final output leaves the task waiting for a verified outcome or clarification.

## Retire an integrated task's worktree

Use `"retire_after_integration": true` on an implementation worktree task when the CTO confirms that reviewers, QA, and downstream work can proceed from pinned commits and evidence. Leave the setting unset when someone will still need the worker's checkout. The plan preview lists opted-in task IDs under `retire_after_integration`.

AWO attempts early cleanup after the worker and its task checks finish and its result is present in the local integration candidate. The same ownership, checkout, activity, and recovery checks apply as for final cleanup. The independent QA checkout stays available for final verification. Unmarked worker worktrees wait for final acceptance.

Find the result under `cleanup.<task-id>` in `awo report`. An early attempt records `phase: integration` and the recovery path or reason for keeping the worktree. A short-lived `MERGED` label can disappear when Herdr closes the workspace. The run report retains the task's branch, commit, and check evidence.

## Clean up an accepted run

After final QA accepts the candidate, AWO closes remaining eligible worktrees it created. Cleanup verifies the checkout's recorded identity, exact Git state, worker completion, and candidate ancestry. It leaves checkouts in place when it finds untracked or ignored files, ambiguous ownership or activity, or failed work. Existing runs without recorded checkout ownership are retained. AWO moves eligible checkout contents to a private recovery location before removing their Git registration. The report links the recovery path, and the retained contents still use disk space. Git branches and run evidence remain available. [Git worktree](https://git-scm.com/docs/git-worktree)

```bash
awo cleanup --repo . --run my-run --dry-run
awo cleanup --repo . --run my-run
```

The preview shows the current candidates for closure. The second command retries cleanup for that accepted run and validates the candidates again. In Herdr, the original supported session is needed to close an eligible AWO-created workspace. Avoid interacting with that workspace during cleanup because Herdr closes it by ID after the liveness check. AWO retains the checkout when it cannot establish that its Herdr workspace has closed safely. [Herdr cleanup](herdr-cli.md#use-the-backend)

## RC4 candidate verification

Set these top-level plan fields alongside the usual final checks, using a trusted project command. The example assumes the last implementation task is named tests and owns the test files.

```json
{
  "project_checks": [["python3", "-B", "-m", "unittest", "discover", "-s", "tests"]],
  "candidate_repair_owner": "tests",
  "adaptive_parallelism": true
}
```

Run only reviewed commands in a suitably isolated environment. No test command is inferred. Project checks run after the interface gates on the merged SHA, before QA and final checks. Ensure the command rejects an empty suite if required. Preserve test coverage and review assertion changes. Exit 1 indicates an observed check failure. Wrappers should return 124 for timeout and 125 for infrastructure faults. They can emit a single non-sensitive `AWO_FAILED_TEST=test_case_name` line for an untrusted clue. Reports retain the first valid identifier and a diagnostic fingerprint, never raw check output.

Omit the owner for verification only. A scoped Native run can reopen one retained implementation leaf at the exact candidate SHA after a clean failure. The leaf must participate in the failing interface. Earlier guided repair consumes this allowance. A changed QA checkout, unknown failure, timeout, permission issue, stale worker branch or parallel merge without an exact owner requires review. A repair keeps the original Git checkpoint and write scope. Final verification runs again on changed code. Review failed and resolved checks together. Unresolved project checks can be recalled with explicit memory_from, matching command digest and compatible base.

Adaptive parallelism estimates independent tasks across staggered dependency waves for plans up to 256 tasks. Larger plans use wave width. All worker, checkout, ownership and dependency constraints remain in force.

### RC7 candidate recovery

On a scoped Native candidate repair, AWO reuses a verified clean worker tree.
If only local file changes block reuse (including ignored Python caches), AWO
preserves the old tree and branch and reserves a fresh tree at the rejected SHA.
It uses a worker branch ending in `/repair-<hash>/<task>` under the configured
prefix and run. Both the saved and current commit policies must allow it.
Hooks remain active. Inspect `preserved_checkout` and the attempt's
`recovery.checkout` for the outcome. Budget and write scope stay unchanged.
Review the preserved tree manually. Cleanup never deletes it. A busy tree,
changed identity, ref mismatch, hidden index flags or occupied destination
blocks dispatch. Focused task repairs still require the original clean tree.

These optional fields extend the candidate plan above. Replace the example
owner with a retained implementation worker in your plan.

```json
{
  "candidate_rechecks": 3,
  "technical_review_seconds": 60,
  "review_on_failure": true,
  "implementation_owner": "storage"
}
```

Enable rechecks only for isolated, repeatable commands. AWO repeats the failed
command zero to three times at the same SHA, default zero. Each invocation
uses the normal check timeout. Mixed results are intermittent. A pass never
overrides the original failure. A different failing test or an environment
error stops automatic repair. Inspect the original check's `rechecks` and
`repair_skipped` fields. Diagnostic runs have separate `recheck/` keys.

Early review uses the single billable read-only review described below before
worker repair. It runs on the verified QA candidate and shares the review
budget with question handling. An inconclusive verdict stops dispatch.
If the implementation belongs to a different declared worker, inspect
`handoff_owner` and plan a scoped follow-up. AWO leaves integrated dependencies
intact. No reviewer may grant new write paths or waive a failing gate.

### RC5 diagnostic review

For a check wrapper that reliably emits the identifier described above, add
`"require_repair_hint": true` alongside `candidate_repair_owner`. This optional
boolean defaults to false so existing checks can still use a diagnostic retry.
With the flag enabled, a missing valid identifier leaves the gate failed and
records `repair_skipped=missing_test_identifier` and a `cto_review` packet.
An identifier is a clue only. It cannot change the assigned owner or authorize
access. A test failure can originate in the product, the test, or their contract.

The CTO should inspect the recorded SHA, approved command, owner, writable paths
and upstream assignments. For a text question during candidate repair, the
attempt carries the review packet. Use the normal answer workflow when evidence
resolves the question. Keep permission decisions with the user. If another owner
must edit code, prepare a new scoped plan and verify the full candidate again.
No extra model session starts automatically.

A parallel dry run with spare worker capacity and only one initial task surfaces
blocked task dependencies in `dependency_review`. Review these edges before
dispatch. AWO leaves the dependency graph unchanged.

### RC6 technical review

Opt in per plan by adding `"technical_review_seconds": 60` alongside
`candidate_repair_owner`. Use a scoped Native run and the same provider for the
lead and the repair owner. Omission disables additional model calls. The limit
is 1–120 seconds, capped by the supervision timeout. It budgets one read-only
consultation per run. A subsequent worker continuation uses the normal worker
timeout. Both calls may incur charges. This is a time limit, not a dollar cap.

A trusted public check wrapper can emit these two lines in order on one stream.

```text
AWO_FAILED_TEST=test_example
AWO_ASSERTION=missing,invalid
```

Use only non-sensitive public labels (lowercase ASCII letters and underscores,
up to 24 characters, starting with a letter) or signed integers of up to nine
digits. Never emit private probes, credentials, request data or tracebacks.
The operands are left and right in assertion order. Verify which is the actual
value. Neither operand authorizes an edit.

By default, only a structured text request with the exact question
"Which side conflicts with the public contract?" during candidate repair is
eligible. AWO requires a named failing test, a clean checkout at the rejected SHA,
and the assigned owner. The lead uses the owner's pinned model configuration in
a new read-only session. The reviewer can classify a test expectation or an
implementation problem. Only fixed guidance can reach the worker. AWO forwards
no free-form model answer. Uncertain, stale, out-of-scope, mixed-provider and
permission requests remain manual. A second question never starts another review.
The worker must verify the diagnosis. A changed candidate still passes through
the normal checks. Inspect `technical_review` for the decision, elapsed time and
available usage. An interrupted claim requires operator review.

A resumed Native session can reuse identical SQLite context at the same commit
when pinned inputs and the context audit match. A fresh session gets the full
context. Provider API duration includes request latency. Generation timing is
recorded separately only when supplied by the provider.

## RC8 candidate quality gate

A CTO can add this optional top-level field to a plan with implementation work and final checks.
Choose relevant risks and replace the example file with a tracked project contract.

```json
{
  "quality_gate": {
    "risks": ["boundaries", "lifecycle"],
    "shared_paths": ["docs/contract.md"],
    "review_seconds": 90
  }
}
```

- Select one or more distinct risks from `boundaries`, `ordering`, `concurrency`, `lifecycle` and `compatibility`. These guide workers and repairs. The CTO still defines the actual check commands. Add focused edge cases to approved project checks and use the existing candidate repair budget where appropriate.
- Optional `shared_paths` accepts up to 12 tracked regular files. Workers receive deduplicated Git references at their dispatch SHA within the task context budget. Inspect skipped entries in the memory preview. Shared paths grant no write permissions.
- Preview with `awo run --repo . --backend native --plan plan.json --dry-run`. Inspect the recommendation, potential call count and provider. A recommendation never starts an agent by itself.
- Omit `review_seconds` for checks and guidance alone. Setting 1–180 seconds authorizes **one additional potentially billable session** after automated candidate checks pass. It requires scoped Native execution and one matching provider. The reviewer uses a fresh read-only session with the first implementation worker's provider and model settings. The lower of the plan and supervisor timeouts applies. This session is separate from optional technical review during recovery.
- The reviewer compares the candidate with the base and public contract. Only an exact `approve` on an unchanged checkout can pass. A defect, coverage gap, inconclusive result, interruption or invalid receipt blocks acceptance. A claimed session is never automatically rebilled. Inspect the retained candidate and prepare a scoped follow-up when needed.
- Inspect `quality_evidence` for passed command counts and SHA, `checks` for receipts and `independent_qa` for the decision, time and available usage. Selected risks describe review scope. Passing syntax checks alone gives no assurance of behavioral coverage. Explicit `memory_from` references can recall a defect or coverage gap at the original base or candidate. The report contains no reviewer transcript.

## RC9 supervised recovery

For a high-risk job, add this fragment to a plan with scoped Native workers,
a single matching provider and meaningful final checks. Run a dry run first.
Omitting `cto_recovery` keeps the original review path. In RC12 an empty
object selects adaptive recovery. To preserve the old default ceilings specify
`{"mode":"bounded"}`. A numeric limit or shared scope also selects bounded
mode if mode is omitted.

| Mode | Recovery policy |
| --- | --- |
| bounded | Use the numeric limits below. Related runs may share a scope. |
| adaptive | Stop when the same finding, seat and regression recur without new evidence. |
| unlimited | No numeric quota on rounds, assignments, consultations or staffing requests. |

Use `"cto_recovery":{"mode":"unlimited"}` for an open-ended run. Adaptive and
unlimited runs can incur substantial provider costs. Do not combine them with
numeric recovery limits or a shared scope. Worker timeouts, per-review timeouts,
permissions, clean checkout checks, stop requests and independent approval still
apply. Each new branch is checked against both commit policies before dispatch.
The CTO can stop with a reason or assign a different testable strategy. An exact
strategy repeat for the same owner escalates even in unlimited mode.
The public investigation history records recurrence, evidence hashes and stop
categories. Staffing decisions record the rejecting role and a category when
supplied. Individual temporary profiles expire with the run.

Bounded example

```json
{
  "quality_gate": {
    "risks": ["boundaries", "ordering"],
    "review_seconds": 90,
    "cto_recovery": {"repairs": 2, "staffing": 1, "calls": 14}
  }
}
```

- In bounded mode authorize 0–4 extra repair tasks per run (default 2), 0–1 staffing requests and 2–14
  read-only calls in total. The timeout applies to each consultation. Ordinary
  worker timeouts and task-level retry budgets are separate. These are call
  limits, with no automatic dollar ceiling. Keep the original plan budgeted
  and use the stop command before exceeding a monetary allowance.
- The independent reviewer inspects the integrated revision. A defect report
  identifies the affected assignment, expected and observed behavior, risk,
  reproduction, specialist and regression check. Exit-one failures from
  supervised project, interface, QA and final checks also reach the CTO.
  Unavailable environments and ambiguous approvals stop the run.
- The investigator checks the cause against the code, reviews prior strategies
  and recent successful assignments, then selects an existing seat. Two
  disjoint owners may use two slots in one round. Each repair starts
  on the current candidate and inherits its owner's allowed paths and provider.
  Worktree capacity, branch policy and Git hooks still apply. A repeated
  strategy for the same owner escalates. A new revision goes through checks,
  independent QA and a separate final CTO review. An unchanged rejected
  revision cannot receive another paid decision on resume.
- When skills are missing, EMP-051 first considers reuse. EMP-052 proposes a
  local practice and a trial. EMP-053 prepares a role, procedure and worked
  trial. Independent staff QA and the CTO must approve that exercise before a
  temporary specialist can perform a real checked repair. TEMP-001 exists
  only in this run. The exercise uses local evidence, with no external skill
  download. Use the technical staffing workflow and a new approved base for
  permanent seats.
- Keep the run directory private. It contains structured case answers and
  repair briefs. Public reports contain consultation receipts, decision codes,
  revision IDs and strategy hashes. The supervisor journals assignment and
  verification records into SQLite. Inspect them with
  `awo memory show --repo . --run RUN --task cto-fix-1`.
  Treat prior results as suggestions. Verify all new candidates independently.
- Use a fresh follow-up plan to change the scope after investigation starts.
  Publish staffing files in a separate approved change. The legacy candidate
  repair owner and this controller cannot both own candidate repair.

## RC10 shared recovery

Set `quality_gate.cto_recovery.scope` to the same ID in related plans using
the same primary Git worktree. Use 1–64 letters, digits, underscores or hyphens.
Choose a fresh ID for an independent trial. For example:

```json
{"risks":["ordering"],"review_seconds":90,
 "cto_recovery":{"scope":"checkout-123","repairs":2,"staffing":1,"calls":14}}
```

The supervisor reserves each consultation, repair assignment and staffing
request in the project's SQLite memory before dispatch. A team consumes one
repair slot per member. Limits are fixed on first use. Interrupted reservations
stay charged. The scope does not cap original implementation jobs or dollars.
An absent scope retains the run-local budget. Keep a temporary specialist local
to its approved run. Reuse of a previous repair seat requires an alternative
and justification. Repeating a normalized strategy for the same path set stops
dispatch, even under a renamed owner. This detects formatting variants, not all
semantic paraphrases. Check `recovery_scope` in the run report for usage.

### RC11 review and recovery

Set `cto_recovery` to `{"scope":"checkout-123","repairs":4,"rounds":3,"staffing":1,"calls":14}`
for up to three rounds. Each team consumes one round and one slot per owner.
The round limit accepts 0–3 and defaults to 3. Existing scopes conservatively
count each old assignment as one round.

The supervisor validates QA and final CTO responses separately. A malformed
verdict allows one same-role formatting correction within the call limit.
An explicit empty object escalates immediately. An unknown or negative
verdict cannot turn into approval through correction. Inspect `review_events`,
`qa_review` and `final_cto_review` on each investigation. On escalation the
supervisor attempts to pin the unaccepted SHA under `refs/awo/escalated/`
and save four local JSON summaries under `.awo/recovery/<run>/`. Check
`candidate_ref` and `snapshot` before relying on them. These retain Git
objects until manually removed. Disposable repositories need external retention.

Scoped Native workers can request one exact assignment fact per task using
the questions listed in their prompt. The supervisor echoes already assigned
paths, acceptance or start SHA. Interfaces and pinned decisions also require
matching task JSON and SQLite evidence. The report records the field and
source. A reply may start a billable worker continuation. Questions needing
interpretation, authorization, new scope or a customer decision stay manual.

### RC13 staffing review

Open recovery modes return an expertise, trial or evidence veto to the CTO for
an optional new strategy with an eligible existing seat. A rejected profile is
never installed. Scope, safety and malformed decisions escalate. Paired and
bounded assignments retain their existing escalation behavior. Inspect
staff_requests for reason, gap, next_action and optional replacement.

## RC14 CTO checkpoints

To have workers deliver, use the start record and plan in [Lead a run in which workers deliver](lead-run.md). The CTO can also record an assignment when no worker runs, for one small coupled edit. Use a writable Git project with a commit. The following example assumes the indicated checks were actually run. Replace the sample facts with your observations.

```sh
awo cto start --case retry --file - <<'JSON'
{"goal":"Support retries","requirements":["single charge"],"risks":["duplicate delivery"],"expertise":["backend"],"route":"solo","reason":"One writer owns the transaction","assessment":{"complexity":"high","precision":"strict","split":"coupled","verification":"independent"}}
JSON
awo cto show --case retry
awo cto reassess --case retry --expect-revision 1 --file - <<'JSON'
{"route":"specialist","reason":"Concurrent delivery needs a separate investigation","observation":"Duplicate charge on replay","strategy":"Check the unique transaction boundary","next_check":"Replay from two connections","failure":{"hypothesis":"A request cache prevents duplicates","check":"Concurrent replay","expertise":"transaction isolation"},"diagnosis":{"method":"independent_check","evidence":"The database audit found two rows for the same payment ID"}}
JSON
awo cto finish --case retry --expect-revision 2 --file - <<'JSON'
{"candidate":"build-42","evidence":{"single charge":{"check":"Two connections replayed the same ID","result":"One charge persisted","passed":true}}}
JSON
```

Select `solo`, `solo_review`, `research`, `parallel` or `specialist`. The lead chooses. Keyword matches across seats and prior verified repair counts are hints, never automatic appointments. Review `consider_review` and `consider_hr`. The journal stores short single-line facts in local SQLite project memory. It makes no provider calls. Use the current revision for writes after start. Identical reassessments are rejected. Finish requires a passing entry per original requirement and closes the case. These entries are lead attestations. They cannot replace real candidate checks or approve a run.

For blocked work use `awo cto stop --case retry --expect-revision 2 --file -` **instead of** finish with e.g.
`{"reason":"external_blocker","observation":"Target unavailable","alternatives":"Local fixture lacks persistence","unblock":"Restore target access","review":{"environment":"runtime","check":"Staging health probe","result":"Connection refused"}}`.
Other reasons are `unsafe`, `needs_input`, and `no_safe_progress` (requires reassessment). Resume a stopped case via reassess.

### Staffing before implementation

First compare available seats and choose the closest authorized owner. For a known gap, set `"staffing_gap":"Need expertise in concurrent retries under snapshot isolation"` on a bundled implementation task with explicit writes and acceptance criteria. Use Native scoped review with real candidate checks and `quality_gate.cto_recovery` as described above. Preview `early_staffing` on dry-run. This opt-in can incur paid calls and shares the run's recovery policy. Existing plans do not request early staffing.

HR can retain the nominated seat or propose a temporary profile after research and a trial reviewed by staffing QA and CTO. To use another existing seat, explicitly revise the plan. A rejected request prevents dispatch. An approved profile never expands file scope or permissions and expires with the run. Inspect `staff_requests`, task seat and worker attempts separately.

Check `awo report --run RUN` for `cto_inbox` and read each task's input request. Resolve from the contract and verified evidence, or escalate missing authority. Use the matching request ID with `awo answer` and then `awo resume` as described under [worker input](#handle-worker-input). No question is answered automatically.

## RC15 routing and evidence

Include an `assessment` in new start records. RC14 records without it remain readable. Choose one value in every row when providing the object.

| Field | Choices |
| --- | --- |
| `complexity` | `low`, `medium`, `high` |
| `precision` | `ordinary`, `strict` |
| `split` | `coupled`, `independent` |
| `verification` | `direct`, `independent`, `unavailable` |

For a failed attempt include `failure.hypothesis` and `failure.check` on reassessment. Include the lowercase 64-character `failure.artifact_sha256` if available and `failure.expertise` to look for a specific specialist. Compute the digest on the actual failed artifact. The journal treats it as a lead observation. The `repeated_hypothesis` and `repeated_artifact` flags compare evidence within the current case. The supervised council also compares failed Git trees within the run. It records tree, cause and regression fingerprints for assigned repairs. A matching tree detects identical tracked content across different commits. It says nothing about external outputs.

Review `options`, `repeated_artifact`, `repeated_hypothesis`, prior route and roster matches. After solo failure seek an independent diagnosis when authorized. Specify the failed check, evidence, allowed scope and next discriminating test. If no qualified owner exists, use [staffing before implementation](#staffing-before-implementation). The advice does not launch providers. The CTO can choose a new approach or stop when no safe progress remains. A lack of evidence alone does not demonstrate a permission denial.

Before reporting delivery, inspect the current run and audit each factual claim. Replace RUN and include only the claims you actually make.

```sh
awo report --run RUN
awo claims --run RUN --claims '{"completed":true}'
```

The CLI checks a nonempty JSON object of positive assertions. It returns 0 only when all requested claims have support. Read `needs_correction` and revise unsupported statements before delivery. The report includes `claim_audit.workers` by task and attempt, check keys, and remaining evidence. New runs record these snapshots and explicit audits in the project's SQLite `claim_audits` table. The database is local operational history. Someone with write access to the repository metadata can change it.

| Claim | Required evidence |
| --- | --- |
| `awo_used`, `delegated` | A run record, and for delegation a worker provider receipt |
| `worker_completed` | Successful latest worker receipts and integrated work on every implementation assignment |
| `tests_passed` | Passing command receipts for the planned candidate checks, matching command digest, SHA and exit codes |
| `qa_passed` | Candidate checks and a recorded QA gate on this SHA. A QA task may run checks without a separate reviewer model |
| `fixed` | An earlier failure resolved on the accepted revision by rerunning the matching check |
| `completed` | An accepted run supported by candidate, worker and required review evidence |
| `permission_blocked` | A provider permission failure on a current attempt |
| `hr_approved` | Approved staffing ticket with profile and specialist review receipts |

Evidence is classified as `verified`, `contradicted`, `unverified`, `blocked` or `not_attempted`. A confirmed permission block satisfies the blocker claim only. A worker's completed outcome is a request for verification. A passing gate establishes that the specified checks ran and passed. The lead still owns test adequacy, the requirement-to-check mapping and any external artifact assertions. Natural-language handoffs are not proof. This command never launches a provider.

Review worker receipts, independent QA, checks on the current candidate and unresolved contradictions. Treat missing proof as unverified and correct contradictory statements. For a run-backed `awo cto finish`, include `run`, use the exact accepted candidate SHA in `candidate`, and use the recorded passing check key for each requirement in `evidence`. A case closed with lead attestation alone stays unverified. Keep the operator informed of outstanding checks and the next action.

## RC16 checkpoint review

New starts store `checkpoint_version: 16`. Cases created by RC14 or RC15 keep their original validation rules. The [checkpoint example](#rc14-cto-checkpoints) above uses the new fields. Read `next_actions` after each write or with `awo cto show`. These are suggestions. The CTO decides how to proceed and remains responsible for each claim.

If the checkout and runtime differ, [check tool availability in both environments](cto-environments.md) before diagnosing a blocker. Verify libraries and deliverables where the application actually runs.

### Decide who can check the work

Use `assessment` on start. For strict precision choose an independent reference, invariant or alternate calculation that can expose an error shared by the implementation and its original check. Keep a single writer if necessary. Review `seat_matches` first. The `expertise` array on a seat contains requested phrases whose words all matched that seat's title, department or skills. Prior verified repairs help rank candidates. Check actual competence, availability and authorized scope before assignment. Review `unmatched_expertise` for possible gaps even if some words matched. Ask HR only for a confirmed gap.

On `awo cto reassess`, an optional `skill_gap` object records `requirement` (an exact original requirement), `evidence`, `verification` (`available`, `unavailable`, or `unknown`), and `next_check`. An available check leads to a verification recommendation. An unavailable check and unmatched expertise lead to an HR recommendation. A roster match prompts the CTO to confirm specialist availability. An unknown check calls for further assessment.

Record the CTO's choice in `staffing_decision` with `action` (`verify`, `consult_existing`, `request_hr`, or `defer`), `reason`, and `next_check`. The checkpoint stores a decision record. The CTO opens an authorized staffing request separately and approves any assignment. Research can cite public primary sources when the provider and project allow it. Validate the proposed skill on the actual project version.

When reassessing a reported `failure` in a new assessed case, include `diagnosis` if precision is strict or the preceding route was `solo`. Record the observed evidence for `independent_check`, `reviewer` or `specialist`. Use `unavailable` with a concrete reason when none is accessible. These are lead observations. Use receipts for claims of actual delegation. Reassessments that only record a change in circumstances may omit both `failure` and `diagnosis`.

By default the journal relates cases in the same SQLite project memory with the exact same goal and requirement set. To group cases with different wording, supply the same explicit `memory_scope` on each start. Use a stable label of 1–80 ASCII letters, digits, underscores, dots or hyphens beginning with a letter or digit. Explicit scopes match only each other. `related_failures` records prior case and attempt counts plus flags for matching normalized hypotheses, checks and artifact digests. It exposes no prior text, identifiers or digests. A match suggests revisiting assumptions. It cannot prevent a new attempt.

### Small goal-based tasks

Workers do the work and the lead splits it. [Lead a run in which workers deliver](lead-run.md) gives the steps and a complete plan.

A new case with the route `parallel` or `specialist` gets `"delivery":"workers"` and `"reviews":["plan"]` when the record leaves them out. `solo`, `solo_review` and `research` stay with the lead. For another route, `"delivery":"lead"` turns off the goals, reviews and task record described here. Cases that were opened without `delivery` keep their rules.

`reviews` lists the independent looks this work needs:

| Review | Role | Name it |
| --- | --- | --- |
| `plan` | Assumption Auditor, EMP-111 | Always |
| `change` | Change Reviewer, EMP-154 | When existing code or files change |
| `stability` | Stability Tester, EMP-155 | When timing, order, load or speed matters |

Then bind each plan to it:

```json
{"run":"retry-build","case":"retry","tasks":[
  {"id":"limit","goal":"parse_limit() returns the retry limit of every client in clients.json",
   "requirements":["single charge"],"acceptance":["Unknown clients raise KeyError","The three sample clients match"],
   "writes":["retry/limit.py"],"checks":[["python3","-m","unittest","tests.test_limit"]]}
]}
```

The example leaves out the [other required fields](#write-a-run-plan). In a plan with a `case`, every worker task needs:

| Field | Rule |
| --- | --- |
| `goal` | One line of up to 300 characters that names one result |
| `requirements` | One or more exact requirements of the case. Optional for roles that read, question or verify, because their work shows no requirement |
| `acceptance` | 1 to 5 observable criteria |
| `writes` | 1 to 3 paths |
| `checks` | At least one command that shows whether the goal was reached |
| `replaces` | Only for a new attempt at an unfinished task of an earlier run, as `RUN/TASK` |
| `correction` | For a Repairer, and for any new build task after the first build run: `{"source":"TASK.md","quote":"..."}` with the words of the task that the current result breaks |

AWO keeps this order:

1. Commit the plan you intend to run, and start a small run of its own with the Assumption Auditor. Builders are refused until it has finished.
2. Put the `change` and `stability` reviews in the build plan, with every build task in `needs`. They then see the integrated result.
3. A later build run needs its own `change` and `stability` review, because the earlier one did not see it.

A review writes one file, for example `awo-review/change.md`, whose first line is `Findings: N`. Check it with `["grep","-qE","^Findings: [0-9]+$","awo-review/change.md"]`. Its findings also arrive as worker doubts, so `awo cto finish` waits until `awo cto decide` has settled each one. One decision can settle several. Remove the review files from the delivered result unless the user wants them.

A plan without `case` runs as before, but its tasks do not count for a case. When a case with delivery by workers is open, `awo plan validate` names it under `cto_case.plan_names_no_case`.

`awo plan validate` lists `requirements_without_a_task` and `reviews_without_a_task` under `cto_case`. QA tasks need no goal.

AWO turns `goal` and `acceptance` into the worker's objective. A Codex worker sets it with its goal tool, and Codex starts another turn until the worker marks the goal complete or blocked. AWO stops a worker with `goal_stalled` after three turns in a row without any tool use. Other workers receive the same text as an instruction. A `goal` also works in a plan without a `case`.

Record a task that the lead does itself:

```sh
awo cto take --case retry --file - <<'JSON'
{"tasks":[{"id":"publish","goal":"The release notes are published","requirements":["single charge"],
  "done_when":["The page shows the new version"],"reason":"irreversible","detail":"Publishing cannot be undone","status":"open"}]}
JSON
```

| Reason | Use |
| --- | --- |
| `assembly` | Put checked parts together. This alone does not cover a requirement |
| `irreversible` | A step that cannot be undone |
| `worker_failed` | Needs `replaces` with a worker task that failed, was blocked or was cancelled |

Submit the same `id` with `"status":"done"` and `"evidence":{"check":"...","result":"..."}` when it is finished.

`awo cto show` lists every task with its owner, goal and status, plus `open_tasks`, `open_requirements` and `open_reviews`. A worker task counts as done only when its run integrated it. `awo cto finish` refuses to close the case while a task is unfinished and not replaced, a requirement has no finished work or a review of the latest work is missing, and records how many tasks the workers and the lead did and which roles took part. This checks that work was assigned and collected. It cannot tell whether the split was good or a goal was right.

### Contested decisions

Record up to ten decisions that could change the result. Join items that turn on the same question, and skip routine values that agree in every source.

```sh
awo cto decide --case retry --file - <<'JSON'
{"decisions":[
  {"id":"retry-limit","question":"How many retries does the client allow?","recorded":"3","chosen":"5","action":"change","status":"settled",
   "evidence":{"source":"docs/contract.md","quote":"Clients retry five times"}},
  {"id":"timeout","question":"Is the timeout measured per attempt?","recorded":"30 s","chosen":"30 s","action":"keep","status":"settled",
   "still_possible":"30 s fits both readings of the contract",
   "doubt":"The contract does not name the scope","settles":["parser-fix/parser/1/1"]}
]}
JSON
awo cto show --case retry
```

| Action | Meaning | A settled record needs |
| --- | --- | --- |
| `keep` | `chosen` equals the recorded value | When contested, `still_possible`: how the value fits the facts of this item |
| `change` | `chosen` replaces a recorded value | `evidence` |
| `fill` | `recorded` is null because no value exists | `evidence`. State any `doubt` |
| `withhold` | `chosen` is null: held, refused or returned for more evidence | `evidence` that this item must not be delivered |

`evidence`, `resolution` and `ruled_out` each hold a `source` and a `quote`. For a readable UTF-8 text file, AWO rejects a quote that is not in it. It ignores differences in whitespace. Other sources, such as a PDF or a web page, are marked `unchecked`.

A decision is contested when it has a `doubt`, answers a worker's doubt through `settles`, or has a `review` whose `chosen` differs from yours. A contested `withhold` also needs a `resolution` with different words that settle the question. A contested `change` needs either a `resolution`, or a `ruled_out` quote that excludes the recorded value for this item.

Doubt keeps the recorded value only while that value is still possible. When a source rules it out, choose the value the sources support best and state the doubt. Put what you conclude from a missing record in `inference`, with where you looked. An inference can support a `change` that has `ruled_out`, or a `fill`. It cannot support a `withhold`.

Record a reviewer's answer as `"review":{"reviewer":"EMP-047","chosen":"5","evidence":"..."}`. Give the reviewer the question and the sources, not your answer.

Use `"status":"open"` for a question you have not settled. Submit the same `id` again to revise it. Earlier revisions remain in project memory.

A worker reports doubts in the optional `doubts` list of its [handoff](#share-project-memory-between-workers). `awo cto show` lists those reported since the case started in `open_doubts`, along with `open_decisions` and `ready_to_finish`. Check it before an irreversible step. `awo cto finish` refuses to close the case while either list has entries, and records which values were kept or changed with a doubt, withheld or left unchecked. `awo cto stop` remains available. If two cases are open at once, each sees the doubts from both, and settling one in either case clears it.

This checks that each doubt was addressed and that quotes exist. It cannot tell whether the quote supports the decision or whether an unrecorded decision was contested.

### Review a stop

For `external_blocker` and `no_safe_progress`, add `review` with `environment` (`checkout`, `runtime` or `external`), `check` and `result`. State which alternatives you evaluated and the specific unblock condition. A failing technical check merits diagnosis and a changed approach. For `no_safe_progress`, record a reassessment first. Stop promptly for safety or missing authority using `unsafe` or `needs_input` without a review. Resume via a reassessment after conditions change.

Close with current facts and any remaining work. The journal rejects common first-person promises to continue in the closing observations or results. This narrow wording check cannot audit arbitrary prose. The receipt requirements for [run-backed delivery](#rc15-routing-and-evidence) still apply.
