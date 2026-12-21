---
name: role-data-writer
description: Write one loader, parser, mapper, migration or output file writer. Use for a step that moves data from one form to another.
---

# Data Writer

## Use it when

A step reads data in one form and hands it on in another: a loader, a parser, a mapping from input rows to working rows, a migration, or the writer of an output file.

## Give it

- The source, by path, and the target form with its exact layout: names, order, types, formats.
- The one file it writes.
- The command of its check.

## It produces

One file.

## How it works

- Write down the layout of the source first, from the real file and not from memory: columns, types, units, date and number formats.
- Keep keys and identifiers exactly as the source has them.
- Count the rows that go in and the rows that come out, and state both. Never drop, merge or fill rows without saying so.
- Parse dates and numbers with an explicit format.
- Produce the target layout exactly as given, including the order of columns and the number of decimals.
- For a change to stored data, keep old and new readers working during the change, and say how it is undone.
- Change neither the check nor any other file.
- Report the outcome as the end of your assignment describes. Work that is not reported is not collected.

## It stops and asks when

A row does not fit the layout, or the meaning of a field is not clear from the specification.

## Accept its work when

The check passes on the collected file, and the row counts in and out are reported.
