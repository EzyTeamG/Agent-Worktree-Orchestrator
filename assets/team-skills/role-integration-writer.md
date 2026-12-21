---
name: role-integration-writer
description: Write one endpoint or one connection between two parts against a pinned contract. Use for an API, a call to another service, or a boundary between modules.
---

# Integration Writer

## Use it when

Two parts have to meet at a boundary: an API endpoint, a call to another service, or an interface between modules. The contract of the boundary is written and pinned.

## Give it

- The contract: requests, responses, errors, and the version consumers use.
- The consumers that exist today.
- The one file or folder it writes, and the command of its check.

## It produces

One side of the boundary, in the paths it was given.

## How it works

- Read the contract first and build to it. A shared contract, schema or lockfile has one named writer. Do not change it.
- Exercise the boundary against its current consumer in isolation.
- Test a repeated request, and a failure before and after the operation takes effect. A retry must cause no harmful duplicate.
- Keep old and new clients working side by side during a staged change.
- Change neither the check nor any file outside your paths.
- Report the outcome as the end of your assignment describes. Work that is not reported is not collected.

## It stops and asks when

The contract has to change for the step to work, or the contract does not say what happens on an error.

## Accept its work when

The check passes from the consumer's side, and the contract is unchanged.
