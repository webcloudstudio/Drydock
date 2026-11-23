# MEMORY: UAT ReadingList

| Field | Value |
|---|---|
| Version | 2026-11-22 V1 |
| Description | Reading-list service built against one full-suite acceptance command |
| Target | ReadingList |
| Evidence root | /home/barlo/projects/drydock/uat/ReadingList |

## Intent

Prove a small service Target end to end against the kit's `sources/full_test.sh`.

## Guardrails

- None.

## Details

### Current contract

The kit seeds `ACCEPTANCE.json` with one `full` command (`sh sources/full_test.sh`) and no per-story
governed commands. [UAT](../../../commands/uat.md) owns the kit checkpoint.

### Run 20261122.231053

- Build passed 9/9 stories. Every story closed `closed/implemented` with `ADVISORY: implemented, not
  verified — no governed acceptance command covers this story` (`build_run.py:178`).
- `status --complete` (command 12) returned INCOMPLETE. Diagnose (command 13) found no defect and
  no frontier, so the run stopped `diagnosis did not restore progress`. Score never ran.
- The kit checkpoint then hit a stale empty `.git/index.lock` from 2026-10-30, so the run was not
  committed. Fixed in `uat_git` (lock cleared and retried); run committed as kit `7e81b92`.

## Decisions

- None.

## Questions

- `2026-11-22` · A kit with only a `full` acceptance command can never satisfy `status --complete`,
  because no story has a governed command. Run 20261122.231053 commands 12–13. Closes when Ed
  chooses: completion runs the `full` command for ungoverned stories, or the kit adds per-story
  stage commands.

## Actions

- `2026-11-22` · Kit lock fix unverified live. Closes on the next ReadingList run committing
  without a WARNING.

## Working Notes

- None.
