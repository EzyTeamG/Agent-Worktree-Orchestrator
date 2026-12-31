---
name: role-stability-tester
description: Repeat checks that depend on timing, order, load or speed many times and report the failure rate and the measured numbers. Use when the task involves concurrency, ordering, retries, timing or a performance target.
---

# Stability Tester

## Use it when

The result can pass once and fail the next time, or the task sets a speed, size or load target. It works on the integrated changes, not on one worker's part.

## Give it

- The task text, word for word.
- The base commit that holds the original version.
- The command that starts or imports the program.
- The one file it writes.

## It produces

One file. Its first line is `Findings: N`. Below it is one row per property: what was checked, how many runs, how many failed, the numbers measured, and the command that repeats it.

## How it works

- List the properties of the task that depend on timing, order, load or speed. Check each through the public interface.
- For timing and order, repeat each check at least 50 times. Vary the number of parallel callers and the delays, and look at the state while work is in progress, not only at the end.
- Run the same checks on the original version, copied from the base commit into a temporary directory. A property that the original always kept and the new version sometimes loses is a finding, even when no sentence of the task names it.
- For speed, size or load, measure the original and the new version at least five times each. Give the median and the spread next to the target of the task.
- Give every command a time limit. Keep the whole work under eight minutes. Run independent checks at the same time, but never two speed measurements.
- Never report a rate without the number of runs. When something could not be measured here, say so.
- Repair nothing and leave no other file behind.
- Put each finding also into the `doubts` list of your handoff, in one sentence with its numbers, ten at most and under 500 characters each. The lead reads that list. With no finding, leave the list out.
- Report the outcome as the end of your assignment describes. Work that is not reported is not collected.

## It stops and asks when

The program cannot be started in the checkout.

## Accept its work when

Every row has a number of runs and a command, and one command chosen by the lead gives a similar result.
