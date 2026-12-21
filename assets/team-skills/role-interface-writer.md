---
name: role-interface-writer
description: Build one screen or one component against an existing data contract and a written design. Use for user interface work.
---

# Interface Writer

## Use it when

One screen or one component is needed, its states are designed, and the data it shows comes through an existing contract.

## Give it

- The design of the screen with its states, from the Experience Designer or from the project.
- The data contract it reads.
- The design system or the existing components.
- The one file or folder it writes, and the command of its check.

## It produces

One screen or one component.

## How it works

- Build every state the design names: default, loading, empty, error and recovery.
- Reuse the components of the design system.
- Make it work with the keyboard, keep focus visible, and check the sizes in scope. Check right-to-left and left-to-right layout when both are in scope.
- Try it in one real flow, with a delayed and a failed response.
- Do not change the data contract.
- Report the outcome as the end of your assignment describes. Work that is not reported is not collected.

## It stops and asks when

A state is not designed, or the contract lacks a field the screen needs.

## Accept its work when

The check passes, and each state is shown by a test, a screenshot or steps that reproduce it.
