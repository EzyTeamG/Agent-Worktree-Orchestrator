# Lead a run in which workers deliver

Follow these steps for any work with more than one deliverable or more than one step that can be checked. You read the task, choose the roles, split the work, decide the open questions and put the checked parts in place. The workers produce the parts.

Keep your own turns few. Combine related commands, let `awo run` return on its own instead of asking for its state, and read a worker's handoff and doubts before you open its files.

## 1. Prepare what workers can see

A worker sees its prompt and the files Git tracks. Save the task text word for word in a tracked file, such as `TASK.md`, together with the input files. Never commit credentials. When the project does not allow a commit, put the complete rules in each prompt. A check fails when its command leaves new untracked files, so list byproducts such as caches in `.git/info/exclude`. Never exclude a file that the task asks you to deliver.

## 2. Open the case

```sh
awo cto start --repo . --case retry --file - <<'JSON'
{"goal":"Support retries","requirements":["retry limits","backoff schedule"],"risks":["duplicate delivery"],
 "expertise":["backend"],"route":"parallel","reason":"Two parts with separate checks",
 "delivery":"workers","reviews":["plan","stability"],
 "assessment":{"complexity":"high","precision":"strict","split":"independent","verification":"independent"}}
JSON
```

Write one short requirement per result the task asks for. With the routes `parallel` and `specialist`, `delivery` is `workers` and `reviews` is `["plan"]` unless you say otherwise. Add `change` when existing code or files change. Add `stability` when a result depends on timing, order, load or speed, or has to hold for inputs you cannot see.

Choose `solo` only for one small coupled edit, and say why in `reason`.

## 3. Ask before you plan

Decide which questions you cannot answer from evidence and choose the [role](role-roster.md) that answers each. When the task can be read in more than one way, start two Request Readers first, in a small run of their own.

## 4. Split the work

A good task has:

- one goal: a result that a check can show, in one sentence, such as "rates.json holds the rate of every account in accounts.csv"
- one to five acceptance criteria and one to three files to write
- no open decision, and nothing the task text does not ask for
- a size that fits one short session

Split work over many items into groups. Split reading, calculating and writing into separate tasks. Use `needs` only when one task uses the result of another, and let the rest run at the same time.

## 5. Write the build plan

Write the plan to a tracked file, for example `awo-review/build.json`:

```json
{"run": "retry-build", "case": "retry", "worktree_limit": 4, "parallel_implementation": true, "worker_limit": 3,
 "tasks": [
  {"id": "limits", "product": "retry", "seat": "EMP-121", "monitor": "EMP-001",
   "mode": "worktree", "status": "queued", "needs": [],
   "goal": "limits.py returns the retry limit of every client in clients.json",
   "requirements": ["retry limits"],
   "acceptance": ["Every client in clients.json has a limit", "An unknown client raises KeyError"],
   "writes": ["retry/limits.py"],
   "prompt": "Read TASK.md and clients.json. The task says: a client without a limit gets three retries.",
   "checks": [["python3", "-B", "-m", "unittest", "tests.test_limits"]]},
  {"id": "backoff", "product": "retry", "seat": "EMP-122", "monitor": "EMP-001",
   "mode": "worktree", "status": "queued", "needs": [],
   "goal": "backoff.py returns the wait before each retry",
   "requirements": ["backoff schedule"],
   "acceptance": ["The waits match the table in TASK.md"],
   "writes": ["retry/backoff.py"],
   "prompt": "Read TASK.md. The task says: the wait doubles after each retry and starts at one second.",
   "checks": [["python3", "-B", "-m", "unittest", "tests.test_backoff"]]},
  {"id": "stability", "product": "retry", "seat": "EMP-155", "monitor": "EMP-001",
   "mode": "worktree", "status": "queued", "needs": ["limits", "backoff"],
   "goal": "Every property that depends on timing, load or speed has a measured failure rate",
   "acceptance": ["Each row names the number of runs, the failures and the command"],
   "writes": ["awo-review/stability.md"],
   "prompt": "Read TASK.md. Start the program with python3 -m retry. Compare with the base commit.",
   "checks": [["grep", "-qE", "^Findings: [0-9]+$", "awo-review/stability.md"]]},
  {"id": "qa", "product": "retry", "seat": "EMP-047", "monitor": "EMP-046",
   "mode": "worktree", "status": "queued", "needs": ["limits", "backoff", "stability"], "writes": []}],
 "final_checks": [["python3", "-B", "-m", "unittest", "discover", "-s", "tests"]]}
```

- Every field shown is required, except that a role that reads, questions or verifies needs no `requirements`.
- A plan without `case` does not count for the case. `awo plan validate` names open cases under `plan_names_no_case`.
- Each check is a list of command words. It has to fail when the result is wrong, so test the content and not only that the file exists.
- Tasks that run at the same time need different seats and different files.
- Include one task for each entry of `reviews` other than `plan`: EMP-154 for `change` and EMP-155 for `stability`.

## 6. Audit the plan

Before anyone builds, run a small plan with only an Assumption Auditor (EMP-111, `"parallel_implementation": false`, no QA task). It compares the build plan with the task text and writes `awo-review/plan.md`, with the same kind of check. Remove from the build plan what it marks as added, unless the task text requires it. AWO refuses builders until this audit has finished.

## 7. Run

Check the plan with `awo plan validate --repo . --file <plan>` and start it with `awo run --repo . --plan <plan>`. It returns when the run settles, which can take many minutes. Then read `awo report --repo . --run <run>` once and handle every item in its `cto_inbox`.

## 8. Handle what came back

- **A task failed.** Read why, correct its goal or split it further, and assign it again in a new run with `"replaces": "<run>/<task>"`. Take it over yourself only when that attempt fails too.
- **A result breaks the task text.** Assign one more run with `"correction": {"source": "TASK.md", "quote": "<its words>"}` and include the reviews again.
- **The task leaves the case open.** Keep the simplest behaviour, say so in your report, and assign no work.

Record the decisions that could change the result with [`awo cto decide`](cli-and-configuration.md#contested-decisions) and settle every doubt a worker reported. Never leave a deliverable empty or incomplete because of a doubt.

## 9. Put the parts in place

Integrate the accepted candidate under the project's rules and remove `awo-review`. Record what you do yourself with [`awo cto take`](cli-and-configuration.md#small-goal-based-tasks). Take a step that cannot be undone only when `awo cto show` lists no other open task, requirement, review or decision.

## 10. Verify and close

Verify the deliverables once at their real paths and close with `awo cto finish`. Report what each role contributed, what you did yourself, and the values you gave with a doubt.
