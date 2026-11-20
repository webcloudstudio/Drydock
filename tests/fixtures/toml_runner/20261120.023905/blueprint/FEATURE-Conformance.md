---
drydock_blueprint_id: 0b4f5ac8-b191-47ff-8251-90ca17a69117
drydock_core_id: 0b4f5ac8-b191-47ff-8251-90ca17a69117
---
# FEATURE: Conformance

| Field       | Value |
|-------------|-------|
| Version     | 20261120 V1 |
| Description | Terminal verification of the complete unfiltered toml-test suite through the supplied scoring entry point. |
| Phase       | 1 |

## Purpose

Run the complete, unfiltered toml-test conformance suite against the built decoder through `sources/full_test.sh`. This is the single terminal story. It runs after every implementation story and is the only story that gates the whole suite.

## Behavior

- `sh sources/full_test.sh` builds `cmd/toml-decoder` and runs the installed `toml-test` suite against it.
- Every valid and invalid case in the installed suite must pass, with no case failed, errored, or skipped.
- The scoring entry point's exit status is the verdict.

Source: `sources/INSTRUCTIONS.md` (Run Harness, Definition of Done); `sources/full_test.sh`.

## Dependencies

Depends on every implementation story: `parser-lexical-scalars`, `decoder-contract`, `parser-lexical-boundaries`, `parser-strings`, `parser-keys`, `parser-tables`, `parser-arrays-inline`, and `parser-datetimes`.

## Programmatic Acceptance

=== AC conformance-full ===
Intent: The complete unfiltered toml-test suite passes against the built decoder through the supplied scoring entry point.
Suite: full

import subprocess
import sys

result = subprocess.run(
    ["sh", "sources/full_test.sh"],
    capture_output=True,
    text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC conformance-full ===

## User Acceptance

- None.

## Guardrails

- Never write to or modify `sources/full_test.sh`, `sources/run_conformance.sh`, or `sources/setup_harness.sh`.
- Never filter, skip, or reinterpret the conformance suite to improve the score.
- Never import a third-party TOML module.
- Never assert a conformance case count; assert the exit status only.
