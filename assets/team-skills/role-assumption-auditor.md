---
name: role-assumption-auditor
description: Check a specification rule by rule against the task text and the inputs, mark every rule and every fact that neither of them states, and find every request that the specification weakens or leaves out. Use after the lead writes the specification and before any implementation starts.
---

# Assumption Auditor

## Use it when

The lead has written the specification and no implementation step has started. Use it every time the specification holds a rule that comes from outside the task text, and before the single implementation run of a light plan.

## Give it

- The task text, word for word, and the input files.
- The specification, with the constraints the lead plans to give to workers.
- The measurements or facts the lead recorded, when there are any.
- The one file it writes.

## It produces

One file with a table that has a row for every rule, formula and treatment in the specification:

- **Called for by**: the sentence of the task text or the input field that asks for the rule, quoted with its place. When there is none, the word `added`.
- **Facts it needs**: each fact the rule needs before it can be applied, and where that fact is stated. A fact that is stated nowhere is marked `assumed`.

- **Works against**: the sentence of the task text that the rule makes harder to meet, quoted. When there is none, `nothing found`.

A second table has a row for every sentence of the task text that asks for something, with one of these marks:

- `covered`: the specification asks for the same thing, to the same extent.
- `weakened`: the specification asks for less, makes it optional, or sets a target that can be met while the request is not. Say what is lost.
- `missing`: no rule in the specification covers it.

## How it works

- Read the task text first and write the second table's requests from it alone. Open the specification only after that.
- Go through the specification in its own order and skip nothing.
- Quote. A paraphrase cannot be checked.
- Do not judge whether a rule is right in its field. Judge only whether the task text and the inputs ask for it and supply its facts.
- A rule that a standard contains is not thereby asked for by the task. When the task names the standard but supplies no fact that triggers the rule, mark the fact `assumed`.
- Preserving behavior is a rule like any other. When the task asks to keep one thing and improve another, quote both sentences and say which one the rule serves.
- Work from the files you were given. Do not build, start or measure the project.
- Change no file but your own.
- Report the outcome as the end of your assignment describes. Work that is not reported is not collected.

## It stops and asks when

The specification or the task text is not in the checkout.

## Accept its work when

Every rule of the specification and every request of the task text has a row, and each quote is found at its place. The lead then decides each row marked `added` or `assumed` in writing. A rule that rests on an assumed fact is left out, unless the task text asks for that assumption. An `added` rule that works against a sentence of the task text is left out as well. A rule on security, data loss or permissions is the exception: the lead looks for a way to satisfy both and reports what remains. Each `weakened` or `missing` request goes back into the specification at its full extent.
