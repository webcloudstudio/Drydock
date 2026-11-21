---
drydock_blueprint_id: 35f31ebd-6bd7-42fe-a996-6f51aa21cfde
drydock_core_id: 35f31ebd-6bd7-42fe-a996-6f51aa21cfde
---
# FEATURE: Datetimes

| Field       | Value |
|-------------|-------|
| Version     | 20261120 V1 |
| Description | Decodes offset date-time, local date-time, local date, and local time, encoding each with its specified type name and truncating fractional seconds beyond millisecond precision. |
| Depends On  | FEATURE-ArraysInline.md |
| Provides    | datetime, datetime-local, date-local, time-local decoding |
| Phase       | 1 |

## Purpose

Decode the four TOML datetime forms as defined in the Offset Date-Time, Local Date-Time, Local Date,
and Local Time sections of `sources/toml-v1.0.0.md`. Each value encodes with a type name of
`datetime`, `datetime-local`, `date-local`, or `time-local`. Fractional seconds beyond millisecond
precision are truncated, not rounded.

## Behavior

- Offset date-times encode as RFC 3339 with the offset preserved.
- Local date-times, local dates, and local times encode without an offset.
- Fractional seconds are cut to three digits; the remaining digits are dropped.

## Programmatic Acceptance

=== AC datetimes-conformance-slice ===
Intent: The decoder passes the toml-test datetime cases this story owns, run through the scoped runner.
Suite: scoped
Requires: executable=go; scope=test
Requires: executable=toml-test; scope=test
Probe: -v
Probe Count: lines

import os
import subprocess

DATETIME_SELECTION = "valid/datetime/**,invalid/datetime/**,invalid/local-date/**,invalid/local-datetime/**,invalid/local-time/**"

build = subprocess.run(["go", "build", "-o", "toml-decoder", "./cmd/toml-decoder"], capture_output=True, text=True)
print(build.stdout)
print(build.stderr)
assert build.returncode == 0

result = subprocess.run(
    ["sh", "sources/run_conformance.sh", "-run", DATETIME_SELECTION],
    capture_output=True, text=True,
    env={**os.environ, "DECODER": os.path.abspath("toml-decoder"), "TOML_TEST": os.path.abspath("toml-test")},
)
print(result.stdout)
print(result.stderr)
assert result.returncode == 0
=== END AC datetimes-conformance-slice ===

=== AC datetimes-fraction-truncation ===
Intent: An offset date-time with sub-millisecond fractional seconds is encoded with its fraction cut to milliseconds and its offset preserved.
Requires: executable=go; scope=test

import json
import os
import subprocess

build = subprocess.run(["go", "build", "-o", "toml-decoder", "./cmd/toml-decoder"], capture_output=True, text=True)
print(build.stdout)
print(build.stderr)
assert build.returncode == 0

raw = "1979-05-27T00:32:00.999999-07:00"
source = "odt = " + raw + "\n"
result = subprocess.run([os.path.abspath("toml-decoder")], input=source, capture_output=True, text=True)
print(result.stdout)
print(result.stderr)
assert result.returncode == 0
decoded = json.loads(result.stdout)
assert decoded["odt"]["type"] == "datetime"
value = decoded["odt"]["value"]
expected_millis = raw[:23]
expected_offset = raw[26:]
assert value.startswith(expected_millis)
assert value.endswith(expected_offset)
assert len(value) == len(expected_millis) + len(expected_offset)
=== END AC datetimes-fraction-truncation ===

## User Acceptance

- None.

## Guardrails

- Datetime encodings are derived from `sources/toml-v1.0.0.md` and the tagged JSON contract in `sources/INSTRUCTIONS.md`; no third-party TOML module is imported.
- Fractional seconds are truncated, never rounded.
- Scoring entry point and staged harness assets under `sources/` are never modified.
