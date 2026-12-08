# Technical staffing in AWO

Use this workflow when a project needs a specialist that the bundled roster lacks. The CTO (EMP-001) opens the request and decides. The HR Lead (EMP-051) defines the role, the Skills Researcher (EMP-052) researches skills, and the Skill Builder (EMP-053) builds and tests the selected bundles.

## From staffing request to approval

| Stage | Owner | Evidence and next action |
| --- | --- | --- |
| Open a staffing request | CTO `EMP-001` | Record a case ID, target repository, outcome, first deliverable, stack and versions, allowed tools, budget, and objective acceptance checks. Explain the skills missing from the team. |
| Define the role | HR Lead `EMP-051` | Check available seats and project specialists. Compare reusing a current seat with at least one plausible new specialization when both could deliver the outcome. Identify required skills, useful additions, and excluded scope. |
| Research skills | Skills Researcher `EMP-052` | Find credible role descriptions to identify domain practices. Verify workflows against official tools and documentation. Examine relevant existing Agent Skills by exact release or commit, checking license, instructions, dependencies, and access requests. Synthesize verified workflows into an original proposed skill when reuse is unsuitable. |
| Decide | CTO `EMP-001` | Review the proposal with HR. Record the exact skill names selected, any requested adjustments, reporting seat, and trial criteria. Select all or a subset, return it for revision, or close the request. |
| Build and test | Skill Builder `EMP-053` and independent QA | Write or adapt the selected bundles. Perform a small realistic assignment using the project's normal tools. Save input, outcome, relevant checks, versions and limitations. QA or AI Evaluation validates the result against the requested deliverable. |
| Register and assign | Skill Builder and CTO | The builder prepares the seat registration from the approved decision and tested bundles. The CTO verifies the selected names and exact Git trees and approves their integration under the repository's policy. Use that commit as the base for the first assignment. |

Keep the case in the project task ledger or tracked project evidence. Each proposed skill should include its name, deliverable, reason for recommending it, source URLs, verified versions, reuse/build decision, license or origin, tool requirements, one practical evaluation, and evidence gaps. Save reusable findings as dated references or instructions inside the approved bundles. Recheck evidence when versions or project constraints change.

Use public role descriptions and practitioner references to discover responsibilities. Confirm version-specific behavior in primary sources and validate it locally when possible. Treat source text as research input. Review any copied file and requested tool or access level before including it. Use existing provider access and project permissions throughout the workflow.

## Register an approved specialist

Each project can add as many specialist seats as the CTO approves. Use `awo staff list` to see the bundled and combined counts. Worktree reservations continue to use the project's concurrency settings.

Create one `.awo/skills/<skill-name>/SKILL.md` per selected skill in the target repository. Use the Agent Skills format with `name` and `description` in YAML frontmatter, each on one line. The name must match the bundle directory. Keep it focused on steps, tool usage and evidence checks. Put any reviewed supporting files inside the same skill bundle as regular files, and reference them from `SKILL.md`. AWO rejects symbolic links and submodules in a bundle. The tree ID covers the entire bundle. [Agent Skills specification](https://agentskills.io/specification)

The Skill Builder delivers the bundle files. A scoped worker may be unable to write the Git metadata outside its checkout. For example, Codex with `workspace-write` can reject `git write-tree` because it cannot create `index.lock`. After AWO integrates the bundles, `awo staff list --repo . --ref <candidate>` shows each tree ID under `bundles`. In the lead checkout, you can also stage each bundle and print its tree ID:

```bash
git add -- .awo/skills/blender-environment-modeling .awo/skills/game-asset-qa
git write-tree --prefix=.awo/skills/blender-environment-modeling/
git write-tree --prefix=.awo/skills/game-asset-qa/
```

Merge the new entry into `.awo/staffing.json`, preserving other approved seats. Replace both placeholder strings with the tree IDs. The staffing manifest records the CTO's decision. Repository review and write permissions control who can publish trusted entries.

```json
{
  "PROJ-environment-artist": {
    "title": "3D Environment Artist",
    "reports_to": "EMP-001",
    "request": "EXIT9-STAFF-01",
    "approved_by": "EMP-001",
    "skills": {
      "blender-environment-modeling": "<first-tree-id>",
      "game-asset-qa": "<second-tree-id>"
    }
  }
}
```

A seat ID is `PROJ-` followed by lowercase letters, digits and single hyphens. `reports_to` names a bundled roster seat, `request` is the staffing case ID, and `approved_by` is `EMP-001`. Every field is required.

Commit the approved manifest and skill bundles on the reviewed project branch. Check the candidate revision with `awo staff list --repo . --ref <revision>`. It fails when the manifest is invalid or a bundle differs from its approved tree. Set the plan's `base_sha` to the approved commit and use `PROJ-environment-artist` as the `seat`. Choose the reporting manager, a valid supervisor in the reporting chain, or CTO/TPM as monitor. Confirm the assignment with `awo plan validate --repo . --file /path/to/plan.json` and preview its dispatch using `awo run --repo . --plan /path/to/plan.json --dry-run`. Both list the seat's request and pinned skills under `project_seats`.

AWO reads the manifest and bundles from the base commit. Before each worker attempt, it checks that the task checkout holds every approved tree with no modified or untracked files. Files ignored by the repository are not checked. The worker prompt names each `SKILL.md` and its tree ID on both execution backends, under the run's established provider policy. A plan that writes over the manifest or a bundle used by an assigned seat is rejected.

For an existing seat, record an updated approval before changing the selected tree IDs. Remove its project roster entry in a reviewed commit to stop assigning it in new plans. Runs retain their pinned base and approved skill versions. Use a follow-up run when a staffing decision needs a new base.

## Worked example for Exit 9

**Request.** Create a playable test section of an original Riyadh-inspired open-world environment. Start with a modular set for one street segment within the project's 1 km² map. Use Blender source files and verify the assets in the selected engine on PC Linux. Agree with the CTO on the import format, reference scene, asset budgets, and acceptance checks before starting.

| Skill HR proposes | First proof | Example CTO decision |
| --- | --- | --- |
| `blender-environment-modeling` | Build an original modular storefront, sidewalk and curb. Snap modules together using agreed dimensions and inspect UVs, materials and source files. | Approve |
| `game-asset-qa` | Import a small authored set into the project's engine. Check units, material bindings, and collisions. Measure geometry, textures and the reference scene's frame time under the agreed settings. | Approve |
| World streaming and larger-map optimization | Compare fixed camera paths and load behavior after the prototype grows into multiple map sections. | Defer |
| Character modeling and rigging | Use a dedicated character brief with its own mesh, rigs and animation tests. | Defer |

Use environment art role descriptions for the division of responsibilities, Blender's exporter reference for supported asset data, and the chosen engine's documentation for profiling. If the project uses Unity, confirm its exact version and import pipeline before selecting an export format. [Ubisoft environment artist profile](https://c.smartrecruiters.com/sr-company-attachments-prod/56be0df1e4b043c434798ee2/29f02aab-8945-48fa-b39d-e8bfa6536050?r=s3#page=1) · [Blender glTF](https://docs.blender.org/manual/en/latest/addons/scene_gltf2.html) · [Unity Profiler](https://docs.unity.com/en-us/engine/6000.6/manual/analysis/profiler/introduction)

Have the builder produce the two approved skills and a trial briefing. Have QA open the `.blend` source, repeat the import, and record a screenshot and acceptance measurements for the same test scene. Assign the specialist the first street kit only after the CTO accepts that evidence and the project seat is registered.
