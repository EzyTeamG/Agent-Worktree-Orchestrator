---
name: role-check-writer
description: Write the check for one implementation step from the task and the specification, before the step is built and without seeing its code. Use for every step whose result matters, on a seat other than the implementer's.
---

# Check Writer

## Use it when

An implementation step is defined and not yet built, and its result matters. The Check Writer is never the worker that builds the step.

## Give it

- The task text and the specification.
- The contract of the step: the file it writes, the names and signatures or the sections, and the inputs it reads.
- The path of the check script it writes.

## It produces

One check script that runs with a single command from the top of the repository and ends with an exit code. A comment at its top lists what the check does not cover.

## How it works

- Work out each expected value yourself from the task text and the specification, by hand or with a few lines of your own in the check. Never obtain an expected value from the code under test.
- Test through the contract of the step: the function, the file or the section it produces. Run it and look at what it does. Do not search the source for a certain wording, name or construct unless the task text asks for it.
- Name at least one other correct way to build the step, and make sure the check would accept it.
- Cover each rule of the specification that the step implements, and at least one special case.
- Make the check read only. It leaves no new file and changes no tracked file.
- Make the script find the project's modules itself, so that it runs in a fresh checkout.
- On failure, print the rule, the expected value and the value found.
- Do not write or open the implementation.
- Report the outcome as the end of your assignment describes. Work that is not reported is not collected.

## It stops and asks when

The contract of the step is not fixed, or a rule in the specification can be read in two ways. Ask. Do not choose.

## Accept its work when

The lead runs the check before the step is built and it fails for the reason the step exists, and the run leaves the checkout clean. When the check later rejects work that meets the specification, the lead corrects the check and keeps the work.
