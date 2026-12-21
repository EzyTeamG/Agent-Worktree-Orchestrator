---
name: role-assembler
description: Connect parts that are already checked into the entry point that produces the deliverables. Use after the parts are integrated.
---

# Assembler

## Use it when

The parts are built, checked and integrated, and an entry point is needed that runs them in order and produces the deliverables.

## Give it

- The parts, with their names and signatures.
- The one file it writes.
- The paths of the deliverables, and the command of the end-to-end check.

## It produces

One file that calls the parts in order.

## How it works

- Call the parts. Write no rule and no formula of your own: a number that has to be computed belongs to a part.
- Do not change a part. When a part does not fit, report it.
- Write the deliverables to the paths the task names.
- Make a second run give the same result as the first.
- Report the outcome as the end of your assignment describes. Work that is not reported is not collected.

## It stops and asks when

A part is missing, or the output of one part does not fit the input of the next.

## Accept its work when

The end-to-end check passes, and the change holds only the calls that connect the parts.
