# Role roster

A role seat is staffed by what a step produces and by how that work is done. Seats EMP-101 to EMP-153 each belong to one role, and every seat of a role reads the same card in `assets/team-skills/role-<name>.md`. The organization seats EMP-001 to EMP-053 are unchanged, and one plan can use both kinds.

## What a role card says

Every card has the same six sections:

1. **Use it when**: the situation the role is for.
2. **Give it**: what must be in front of the worker before it starts.
3. **It produces**: the one output.
4. **How it works**: the rules the worker follows.
5. **It stops and asks when**: the cases in which the worker asks instead of deciding.
6. **Accept its work when**: the evidence the lead accepts.

The card says how the role works. The assignment still says what this one step is: the file to write, the inputs to read and the check to pass.

## Roles and seats

| Group | Role | Seats | Card |
| --- | --- | --- | --- |
| Understanding | Request Reader | EMP-101, EMP-102 | [role-request-reader](../assets/team-skills/role-request-reader.md) |
| Understanding | Fact Surveyor | EMP-103, EMP-104 | [role-fact-surveyor](../assets/team-skills/role-fact-surveyor.md) |
| Understanding | Rules Analyst | EMP-105 | [role-rules-analyst](../assets/team-skills/role-rules-analyst.md) |
| Understanding | Experience Designer | EMP-106 | [role-experience-designer](../assets/team-skills/role-experience-designer.md) |
| Challenge | Assumption Auditor | EMP-111 | [role-assumption-auditor](../assets/team-skills/role-assumption-auditor.md) |
| Challenge | Plan Reviewer | EMP-112 | [role-plan-reviewer](../assets/team-skills/role-plan-reviewer.md) |
| Challenge | Check Writer | EMP-113, EMP-114 | [role-check-writer](../assets/team-skills/role-check-writer.md) |
| Build | Logic Writer | EMP-121 to EMP-126 | [role-logic-writer](../assets/team-skills/role-logic-writer.md) |
| Build | Data Writer | EMP-127 to EMP-129 | [role-data-writer](../assets/team-skills/role-data-writer.md) |
| Build | Integration Writer | EMP-131 to EMP-133 | [role-integration-writer](../assets/team-skills/role-integration-writer.md) |
| Build | Interface Writer | EMP-134 to EMP-136 | [role-interface-writer](../assets/team-skills/role-interface-writer.md) |
| Build | Document and Spreadsheet Builder | EMP-137, EMP-138 | [role-document-builder](../assets/team-skills/role-document-builder.md) |
| Build | AI Feature Writer | EMP-139, EMP-140 | [role-ai-feature-writer](../assets/team-skills/role-ai-feature-writer.md) |
| Build | Assembler | EMP-141 | [role-assembler](../assets/team-skills/role-assembler.md) |
| Build | Repairer | EMP-142 to EMP-144 | [role-repairer](../assets/team-skills/role-repairer.md) |
| Verification | Delivery Inspector | EMP-151 | [role-delivery-inspector](../assets/team-skills/role-delivery-inspector.md) |
| Verification | Security Reviewer | EMP-152 | [role-security-reviewer](../assets/team-skills/role-security-reviewer.md) |
| Verification | AI Evaluator | EMP-153 | [role-ai-evaluator](../assets/team-skills/role-ai-evaluator.md) |

- A seat holds one active task. The number of seats of a role is the number of its steps that can run at the same time.
- Role seats report to EMP-001. Use EMP-001 or EMP-002 as their monitor.
- A QA step keeps a QA seat, which runs the final checks.
- Knowledge of a field does not belong to a role. Staff it as a project specialist through the [technical staffing workflow](../assets/team-skills/references/technical-staffing.md).

## Order of work

When you delegate with role seats, use them in this order.

1. **Save the task.** Save the task text word for word and commit it with the input files. Commit nothing of your own reading yet.
2. **Understand.** When the task is about how something behaves, run it and measure each contributing part first, and give the measurements to a Fact Surveyor or order them yourself. Start two Request Readers at the same time when the task leaves room for more than one reading. Add a Fact Surveyor for each area of data or code that you will not read in full. Add a Rules Analyst when the task depends on outside sources, after you have saved the passages word for word. Add an Experience Designer when the work has a screen.
3. **Specify.** Write the rules that the task text and its inputs require, and no more. Name every rule you add as an assumption, including what you tell workers to keep, wait for or avoid. Give each improvement a target, and each wait two: the first useful result and the complete result. Write down, for each point where the readings differ from each other or from your own, which treatment you chose and why.
4. **Challenge.** Give the specification and the constraints for the workers to the Assumption Auditor. Decide every row it marks `added` or `assumed` in writing. Leave out a rule that rests on an assumed fact, unless the task text asks for that assumption. Leave out an added rule that works against the task text, with the exception the card names.
5. **Split.** Cut the implementation into steps of one file each that leave no decision to the worker. Small neighbouring edits with one outcome stay in one step. Choose the role by the kind of output: logic, data, integration, interface, document or AI feature.
6. **Check first.** Have a Check Writer write the check of each step before the step is built, on a seat other than the builder's. Run each check once and see it fail for the reason the step exists. A check looks at what the result does and not at how the source is worded.
7. **Review the plan.** Write the plan and give it to the Plan Reviewer. Fix each finding or write why it stands.
8. **Build.** Run the plan. When a step fails its check and you know what is wrong, send a Repairer with the correction. When it fails again, look at the check first. If the check rejects correct work, correct it and keep the work. Otherwise the step was too large or left a decision open: split it or specify it further. Keep to the limit on runs.
9. **Assemble and inspect.** Have the Assembler connect the checked parts. Give the deliverables and the raw output of the behavior checks to the Delivery Inspector without your targets, and fix every `fail`. Run the final checks through QA.
10. **Report.** Say which role did which part, what you wrote yourself, and how you decided each assumption.

The lead writes the specification, the decisions, the plans and the assignments itself.

## Size a step to the worker

With the default `gpt-6-luna` workers at medium effort, size a reading to one file of notes and an implementation step to one file of a few dozen lines. A whole script or a whole deliverable in one step is too large for such a worker.
