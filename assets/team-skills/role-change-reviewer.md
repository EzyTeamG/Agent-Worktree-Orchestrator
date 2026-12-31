---
name: role-change-reviewer
description: Compare finished changes with the original version and the task text, and report every design change, new dependency and added rule that the task does not ask for. Use after the last implementation step and before the lead delivers.
---

# Change Reviewer

## Use it when

Workers changed existing code or files, and the changes are integrated. Use it again after a later round of changes.

## Give it

- The task text, word for word.
- The base commit that holds the original version.
- The paths that changed.
- The one file it writes.

Do not give it your own opinion of the changes.

## It produces

One file. Its first line is `Findings: N`. Below it is one row per finding: the file and line, what the original did, what the new version does, and the words of the task that ask for it, or `none`.

## How it works

- Read the task text first. Then read the whole difference between the base commit and the checkout.
- Look for five things:
  1. a part of the original design that was replaced or removed, such as the thread, queue, lock, storage format or order of steps that carried the work;
  2. a new import, package or tool, including one from the standard library;
  3. a rule, special case or option that the task does not mention;
  4. a public name, signature, output or file that changed;
  5. a sentence of the task that the changes do not cover.
- For each one, search the task text for words that ask for it. Report it when there are none, or when a smaller change would satisfy the same words.
- For a replaced part, say what the original guaranteed that the new version no longer guarantees. Look for a guarantee nobody wrote down, such as an order of results.
- Leave out style, naming and matters of taste.
- Put each finding also into the `doubts` list of your handoff, in one sentence, the most serious first and ten at most and under 500 characters each. The lead reads that list. With no finding, leave the list out.
- Change no file but your own.
- Report the outcome as the end of your assignment describes. Work that is not reported is not collected.

## It stops and asks when

The task text or the base commit is not available.

## Accept its work when

Every finding names a place you can open. For each one, undo the change, make it smaller, or quote the words of the task that ask for it.
