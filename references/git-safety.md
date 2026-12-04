# Git, storage, and security controls

## Storage reality

Git worktrees share the repository object store but **each checkout materializes its own tracked working files**. Ignored/untracked dependencies, build folders, logs, caches and research datasets are generally not copied by Git worktree itself, but may grow independently when commands run. Do not multiply total current directory size as if it were all tracked, and do not promise a zero-cost checkout. For huge repositories do a read-only footprint audit, inspect `git ls-files`, `git count-objects -vH`, disk free and representative checkout before scaling. Avoid expensive recursive scans by default on multi-hundred-thousand-file projects.

For manual cleanup of existing data, identify ownership, retention requirements, backup, and exact user authorization before deleting evidence, training outputs, artifact folders, caches, local Docker volumes, or Git worktrees. Avoid `git clean -fdx`, worktree `remove --force`, aggressive Git pruning, and shared cache wiping as routine recovery.

## Worktree identity / branch rules

- Use one owned branch and Git worktree for each task that needs a separate checkout. Branch names and base SHA must be captured accurately. Use `git worktree list --porcelain` for paths; `git status --short`, `git log -1` for candidate inspections when performance permits.
- A checkout can have dirty files or a detached HEAD; do not silently modify it. Match worktree path, HEAD, branch, pending changes and live processes before assigning new work.
- `herdr worktree open` groups an **existing** checkout in the Herdr UI. `herdr worktree create` may check out an existing branch or create it; pre-inspect naming collisions.
- Do not mutate primary/main baseline just because the lead agent is in that workspace. Integrate into a designated integration branch/worktree and move to main only when project policy and user authorization allow it.
- Git worktrees share the host and Git metadata. Use scoped provider permissions and credential access. A worker with full host permissions can still access other directories and shared Docker.

## Merge gate

For each reviewed branch, record the base SHA, changed files, diff summary, dependency changes, test evidence, and any required approval. Integrate one branch at a time into the candidate. Confirm contracts and run focused checks after each integration. Run the complete relevant acceptance set on a fixed final candidate SHA. Separate verified facts from claimed success.

## Worktree retention

AWO checks the saved identity, exact Git state, and completion evidence of each eligible checkout it created. It can retire an integrated implementation checkout early when the plan opts in. Other worktrees wait for final acceptance. AWO moves checkout contents into a private recovery location before removing the Git registration. Git branches and run evidence remain available. Worktrees with ignored or untracked files, local edits, changed identity, active work, or incomplete integration remain in place for review. Use the run report to inspect cleanup outcomes and locate preserved contents. [Cleanup commands](cli-and-configuration.md#retire-an-integrated-tasks-worktree) · [Git worktree](https://git-scm.com/docs/git-worktree)

## Side-effect isolation

Avoid concurrent mutations to a single test database, Prisma migration schema, generated client, package lockfile, queue namespace, Redis keyspace, cloud bucket, artifact directory, or project-wide progress file. Use unique per-worker temporary directories, test schemas, ports, local env files, and namespaced fixtures. Protect real accounts, secrets, production resources and research evidence. Do not confuse mock/simulation evidence with live acceptance.

See the [Git worktree reference](https://git-scm.com/docs/git-worktree) and [Git cherry-pick reference](https://git-scm.com/docs/git-cherry-pick) for exact command syntax and conflict recovery.
