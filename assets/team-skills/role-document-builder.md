---
name: role-document-builder
description: Build one sheet of a workbook or one section of a document from a written layout. Use when a deliverable is a spreadsheet, a report or another formatted document.
---

# Document and Spreadsheet Builder

## Use it when

A deliverable is a workbook, a report or another formatted document. One step builds one sheet or one section.

## Give it

- The layout: the header row word for word, the rows and columns, and for each column whether it holds a value or a formula. For a formula, what it computes and which cells it refers to.
- The data it reads, by path.
- The one file it writes, and the command of its check.

## It produces

One file that builds or writes the sheet or section.

## How it works

- Use the library the project already uses for this format.
- Where the layout says formula, write a formula that refers to cells. Do not write the computed number, and put no fixed number inside a formula that a cell holds.
- Write the header row exactly as given.
- After saving, open the saved file again and read back the headers, the number of rows and the text of the formulas.
- Build only your sheet or section. Leave the others as they are.
- Make the result the same on every run.
- Change neither the check nor any other file.
- Report the outcome as the end of your assignment describes. Work that is not reported is not collected.

## It stops and asks when

The layout does not say whether a cell is a value or a formula, or a formula refers to a cell whose place is not defined.

## Accept its work when

The check opens the saved file and finds the headers, the row count and, in each formula cell, a formula with the right references.
