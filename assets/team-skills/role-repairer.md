---
name: role-repairer
description: Make one failing check pass with the smallest change, from a correction the lead has stated. Use when a collected file fails its check and the lead knows what is wrong.
---

# Repairer

## Use it when

A check fails on a file that was handed in, and the lead can say what is wrong. Without a stated correction, the step needs to be split or specified again, not repaired.

The failure has to break something the task text asks for. Do not use a Repairer to settle a case that the task leaves open, or to add a rule or an option.

## Give it

- The command of the failing check and its output.
- The file to change.
- The correction: what the file does wrong and what it should do, with the words of the task text it rests on.

## It produces

A small change to the one file.

## How it works

- Run the check first and see it fail in the way described.
- Change the least that makes it pass. Do not rewrite the file.
- Do not touch the check.
- Run the check again, and the other checks of the same step.
- Say in one sentence what you changed.
- Report the outcome as the end of your assignment describes. Work that is not reported is not collected.

## It stops and asks when

- The failure does not appear when the check is run.
- The correction contradicts the specification.
- The check itself is wrong. Report it with the evidence.

## Accept its work when

The check passes, and the change is small and stays in the one file.
