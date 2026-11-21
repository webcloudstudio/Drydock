---
drydock_blueprint_id: ffb8957b-b08a-481e-a8e3-c46a02f43dfd
drydock_core_id: ffb8957b-b08a-481e-a8e3-c46a02f43dfd
---
# FEATURE: Conformance

| Field       | Value |
|-------------|-------|
| Version     | 20261120 V1 |
| Description | Terminal story that runs the complete unfiltered toml-test suite through the supplied scoring entry point and gates on its exit status alone. |
| Depends On  | FEATURE-Datetimes.md |
| Provides    | full conformance verdict |
| Phase       | 1 |

## Purpose

Prove the completed decoder against the full upstream toml-test suite. This is the only story that
runs the unfiltered suite. It runs after every implementation story, and no filter, skip, or edit to
the entry point is permitted.

## Behavior

- `sh sources/full_test.sh` builds `cmd/toml-decoder` and runs the complete suite.
- The exit status of that script is the sole acceptance verdict.

## Programmatic Acceptance

=== AC conformance-full-suite ===
Intent: The complete unfiltered conformance suite passes against the built decoder.
Suite: full
Requires: executable=go; scope=test
Requires: executable=toml-test; scope=test

import subprocess

result = subprocess.run(
    ["sh", "sources/full_test.sh"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr)
assert result.returncode == 0
=== END AC conformance-full-suite ===

## User Acceptance

- None.

## Guardrails

- `sources/full_test.sh`, `sources/run_conformance.sh`, and `sources/setup_harness.sh` are read-only and hash-verified; they are never modified.
- Never filter, skip, or reinterpret conformance cases, and never change the entry point to pass.
- Never assert suite case counts; the scoring script's exit status is the sole verdict.
- No third-party TOML module is imported by the decoder.
