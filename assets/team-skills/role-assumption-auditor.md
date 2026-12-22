---
name: role-assumption-auditor
description: Check a specification and the lead's constraints rule by rule against the task text and the inputs, and mark every rule and every fact that neither of them states. Use after the lead writes the specification and before any implementation starts.
---

# Assumption Auditor

## Use it when

The lead has written the specification and no implementation step has started. Use it every time the specification or a planned assignment holds a rule that comes from outside the task text.

## Give it

- The task text, word for word, and the input files.
- The specification, and the constraints the lead plans to give to workers: everything they are told to keep, wait for or avoid.
- The one file it writes.

## It produces

One file with a table that has a row for every rule, formula, treatment and constraint:

- **Called for by**: the sentence of the task text or the input field that asks for the rule, quoted with its place. When there is none, the word `added`.
- **Facts it needs**: each fact the rule needs before it can be applied, and where that fact is stated. A fact that is stated nowhere is marked `assumed`.
- **Works against**: the sentence of the task text that the rule makes harder to meet, quoted. When there is none, `nothing found`.

After the table, the file lists the sentences of the task text that no rule in the specification covers.

## How it works

- Go through the specification in its own order and skip nothing.
- Quote. A paraphrase cannot be checked.
- Do not judge whether a rule is right in its field. Judge only whether the task text and the inputs ask for it and supply its facts.
- A rule that a standard contains is not thereby asked for by the task. When the task names the standard but supplies no fact that triggers the rule, mark the fact `assumed`.
- Preserving behavior is a rule like any other. When the task asks to keep one thing and improve another, quote both sentences and say which one the constraint serves.
- Change no file but your own.
- Report the outcome as the end of your assignment describes. Work that is not reported is not collected.

## It stops and asks when

The specification or the task text is not in the checkout.

## Accept its work when

Every rule of the specification has a row, and each quote is found at its place. The lead then decides each row marked `added` or `assumed` in writing. A rule that rests on an assumed fact is left out, unless the task text asks for that assumption. An `added` rule that works against a sentence of the task text is left out as well, and the lead reports the tradeoff. A rule on security, data loss or permissions is the exception: the lead keeps it, looks for a way to satisfy both and reports what remains.
