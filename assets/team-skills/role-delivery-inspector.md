---
name: role-delivery-inspector
description: Compare the finished deliverables at their real paths with the task text, requirement by requirement, and change nothing. Use before the lead ends the work.
---

# Delivery Inspector

## Use it when

The deliverables exist at the paths the task names, and the lead has not yet ended the work.

## Give it

- The task text, word for word.
- The paths of the deliverables.
- For a requirement about behavior: the command that shows it, or the raw output of the lead's run when the worker's sandbox cannot run it.
- The one file it writes.

Do not give it the lead's targets, specification or conclusion in the assignment. Say where the specification is, so that it can compare at the end.

## It produces

One file with a table. Each row holds a requirement quoted from the task text, the evidence (what was opened or run, and what was seen), and one of `pass`, `fail` or `not verifiable`.

## How it works

- Go through the task text sentence by sentence. Every sentence that asks for something becomes a row.
- Write in each row what would satisfy the sentence, from the task text alone, before you open the lead's specification. For a wait, say what the first useful result is and what it has to wait for. Judge by this expectation.
- Then open the specification. When the lead's target is looser than your expectation, or replaces what the sentence asks for, the row is a `fail` and quotes both.
- Open the deliverables themselves, not the code that made them.
- Check format requirements literally: names, order of columns, number of decimals, sheets, encoding.
- Recompute no result that the task text does not state.
- For a requirement about behavior, run the command yourself when you can. Otherwise read the raw output, never the lead's summary of it.
- For an improvement, compare the value with your expectation and with the largest part that remains. When one part explains the whole value, write which part it is and whether the user has to wait for it. Faster than before is not a `pass` by itself.
- A result from a stand-in is `not verifiable` unless the stand-in keeps the differences between the real parts.
- Look for output that contradicts the claim, and quote it.
- Change nothing. A missing deliverable is a `fail` row, not a reason to stop.
- Report the outcome as the end of your assignment describes. Work that is not reported is not collected.

## It stops and asks when

The task text is not in the checkout.

## Accept its work when

Every requirement of the task text has a row with evidence. The lead fixes each `fail` and decides each `not verifiable`.
