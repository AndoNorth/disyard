---
name: Lane issue
about: One unit of work from an approved epic breakdown spec
title: "[#N][lane X] <verb phrase>"
---

<!--
Labels: epic:N, lane:<x>, tier:T0|T1|T2, and phase:N when the lane has a phase.
Spec: docs/delivery/epics/NN-<slug>.md#<anchor>
-->

## Parent and phase

<!-- Parent: #N. Optional second line: Phase: N, tracked in the parent epic's Status and gates. -->

## Scope

<!-- What, in 2 to 5 lines. -->

## Owns (exclusive)

<!-- Path globs. Touching a path outside this list means stop and comment. -->

## Consumes / produces

<!-- Contract versions consumed, stubs used, contract or artifact produced with its path. -->

## Acceptance criteria (each is observable)

<!--
Each criterion names its command or test and an observable result. "Works" and "is documented" are not criteria.
A criterion that cannot run yet says which tier it waits for, and the issue is blocked or split, never weakened.
-->

- [ ] <criterion, with the command or test that shows it>

## Needs / blocks

<!-- Issue links, merge order within the lane. -->

## Done means

- [ ] `just pre-pr` green on the branch, or `just ci` when it asks for the full run
- [ ] the CI `check` job green on the pull request
- [ ] the named tests or commands ran, and their real output (not a description of it) is pasted in the PR or linked as a CI run url
- [ ] nothing outside "Owns" changed
