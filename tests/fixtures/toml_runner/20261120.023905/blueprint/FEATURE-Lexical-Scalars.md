---
drydock_blueprint_id: adc4e413-46cf-4e76-b187-6213a1d9e527
drydock_core_id: adc4e413-46cf-4e76-b187-6213a1d9e527
---
# FEATURE: Lexical Scalars

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | Parse TOML booleans, integers, and floats into tagged scalar values and emit minimal top-level objects for scalar key/value pairs. |
| Depends On  | ARCHITECTURE.md |
| Provides    | toml.Decode (scalar values) |
| Phase       | 1 |

## Purpose

Implement scalar value parsing in `internal/toml` per the TOML 1.0.0 specification sections Boolean, Integer, and Float (`sources/toml-v1.0.0.md`). Each scalar is emitted as `{"type": ..., "value": "<string>"}` with `value` always a JSON string. The minimal top-level object needed for scalar key/value pairs is emitted so the scalar slice can run through the decoder.

## Behavior

- Booleans: `true` and `false` decode as `bool`; every other spelling is rejected.
- Integers: optional `+`/`-` sign on decimal form; underscores only between digits; no leading zeros (except `-0`/`+0` which are valid zero); hexadecimal `0x`, octal `0o`, binary `0b` prefixes with underscores between digits and no sign; values outside the signed 64-bit range are rejected.
- Floats: fractional and/or exponent forms, underscores between digits, `+`/`-` signs, decimal point surrounded by digits on both sides; special values `inf`, `+inf`, `-inf`, `nan`, `+nan`, `-nan` (lowercase only).
- Scalar key/value pairs at top level produce a JSON object keyed by the bare or quoted key with the tagged scalar as its value. Table and array containers are out of scope and are completed in `decoder-contract`.

## Trigger

Invoked by `toml.Decode` for every scalar value encountered in a key/value pair.

## Sequence

1. `toml.Decode` receives the document text.
2. Key/value pairs whose right-hand side is a scalar are tokenized.
3. The scalar is classified by its leading token and validated against the spec rules.
4. A `{type, value}` leaf is produced, with `value` rendered as a string.
5. Leaves are placed into the top-level object.

## Routes

- None.

## Reads

- `sources/toml-v1.0.0.md` (Boolean, Integer, Float sections).

## Writes

- None (in-memory tagged value tree only).

## Programmatic Acceptance

=== AC scalars-bool-valid ===
Intent: Boolean literals true and false decode to the bool type with their spelling preserved as the string value.
Suite: scoped
Probe: --list
Probe Count: summary

import os
import subprocess
import sys

result = subprocess.run(
    [sys.executable, "tests/run_suite.py", "--sections", "bool"],
    capture_output=True, text=True,
    env={**os.environ, "RUNNER": os.path.abspath("toml-decoder")},
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC scalars-bool-valid ===

=== AC scalars-integer-valid ===
Intent: Decimal, hexadecimal, octal, and binary integers decode to the integer type with the value rendered as a JSON string.
Suite: scoped
Probe: --list
Probe Count: summary

import os
import subprocess
import sys

result = subprocess.run(
    [sys.executable, "tests/run_suite.py", "--sections", "integer"],
    capture_output=True, text=True,
    env={**os.environ, "RUNNER": os.path.abspath("toml-decoder")},
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC scalars-integer-valid ===

=== AC scalars-float-valid ===
Intent: Fractional, exponent, and special float values decode to the float type with the value rendered as a JSON string.
Suite: scoped
Probe: --list
Probe Count: summary

import os
import subprocess
import sys

result = subprocess.run(
    [sys.executable, "tests/run_suite.py", "--sections", "float"],
    capture_output=True, text=True,
    env={**os.environ, "RUNNER": os.path.abspath("toml-decoder")},
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC scalars-float-valid ===

## User Acceptance

- None.

## Guardrails

- Never assert a conformance case count in tests; assert the exit status only.
- Reject any spelling of booleans, integers, or floats outside the TOML 1.0.0 grammar; a permissive scalar parser fails.
- Integers outside the signed 64-bit range are rejected rather than rounded.
