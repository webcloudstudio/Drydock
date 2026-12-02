---
drydock_blueprint_id: e185dea8-9cf5-4bc1-b1ed-3ecdbdbde4b9
drydock_core_id: e185dea8-9cf5-4bc1-b1ed-3ecdbdbde4b9
---
# FEATURE: Conformance Verification

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | Terminal verification that the complete unfiltered conformance suite passes against the built decoder. |

## Purpose

Assemble the parser and run the complete `toml-test` suite as the single terminal acceptance of the
project. This story carries no implementation work.

## Behavior

- Runs after every implementation story.
- Runs `sh sources/full_test.sh` unfiltered. The harness is installed once by `sources/setup_harness.sh` as a precondition outside this story.

## Programmatic Acceptance

=== AC conformance-full-suite ===
Intent: The complete unfiltered conformance suite passes against the built decoder.
Suite: full

import subprocess

result = subprocess.run(
    ["sh", "sources/full_test.sh"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr)
assert result.returncode == 0, result.returncode
=== END AC conformance-full-suite ===

## User Acceptance

- None.

## Guardrails

- Do not filter, skip, or reinterpret any conformance case.
- Never modify the scoring assets under `sources/`.
- Never change the entry point `sources/full_test.sh` to make a build pass.
