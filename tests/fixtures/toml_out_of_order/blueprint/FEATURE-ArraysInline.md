---
drydock_blueprint_id: 7e271691-2cdc-45dd-aca8-e3ee8d18e612
drydock_core_id: 7e271691-2cdc-45dd-aca8-e3ee8d18e612
---
# FEATURE: ArraysInline

| Field       | Value |
|-------------|-------|
| Version     | 20261120 V1 |
| Description | Decodes mixed, nested, and multi-line arrays with trailing commas, encodes empty arrays as [], and enforces inline-table single-line closure. |
| Depends On  | FEATURE-Tables.md |
| Provides    | array and inline-table decoding |
| Phase       | 1 |

## Purpose

Decode arrays and inline tables as defined in the Array and Inline Table sections of
`sources/toml-v1.0.0.md`. Arrays may span lines and may end with a trailing comma. Inline tables
are fully self-contained on a single line and may not be extended outside their braces.

## Behavior

- Empty arrays encode as `[]`.
- Inline tables with a trailing comma are rejected.
- Inline tables cannot be extended by a later dotted key or table header outside the braces.
- Multi-line inline tables are rejected.

## Programmatic Acceptance

=== AC arrays-conformance-slice ===
Intent: The decoder passes the toml-test array, inline-table, and comment cases this story owns, run through the scoped runner.
Suite: scoped
Requires: executable=go; scope=test
Requires: executable=toml-test; scope=test
Probe: -v
Probe Count: lines

import os
import subprocess

ARRAY_SELECTION = "valid/array/**,valid/inline-table/**,valid/comment/everywhere,valid/comment/tricky,valid/key/start,invalid/array/**,invalid/inline-table/**"

build = subprocess.run(["go", "build", "-o", "toml-decoder", "./cmd/toml-decoder"], capture_output=True, text=True)
print(build.stdout)
print(build.stderr)
assert build.returncode == 0

result = subprocess.run(
    ["sh", "sources/run_conformance.sh", "-run", ARRAY_SELECTION],
    capture_output=True, text=True,
    env={**os.environ, "DECODER": os.path.abspath("toml-decoder"), "TOML_TEST": os.path.abspath("toml-test")},
)
print(result.stdout)
print(result.stderr)
assert result.returncode == 0
=== END AC arrays-conformance-slice ===

=== AC inline-table-closure-rejection ===
Intent: Inline tables with a trailing comma, a multi-line body, or an extension outside their braces are rejected with no output on stdout.
Requires: executable=go; scope=test

import os
import subprocess

build = subprocess.run(["go", "build", "-o", "toml-decoder", "./cmd/toml-decoder"], capture_output=True, text=True)
print(build.stdout)
print(build.stderr)
assert build.returncode == 0

decoder = os.path.abspath("toml-decoder")
rejected_inputs = [
    'a = { x = 1, }\n',
    'a = {\n  x = 1 }\n',
    't = { x = 1 }\nt.y = 2\n',
]
for source in rejected_inputs:
    result = subprocess.run([decoder], input=source, capture_output=True, text=True)
    print(result.stdout)
    print(result.stderr)
    assert result.returncode != 0, source
    assert result.stdout == "", source
=== END AC inline-table-closure-rejection ===

=== AC arrays-empty-encodes-list ===
Intent: An empty array value decodes to an empty JSON array under its key.
Requires: executable=go; scope=test

import json
import os
import subprocess

build = subprocess.run(["go", "build", "-o", "toml-decoder", "./cmd/toml-decoder"], capture_output=True, text=True)
print(build.stdout)
print(build.stderr)
assert build.returncode == 0

name = "empty"
source = name + " = []\n"
result = subprocess.run([os.path.abspath("toml-decoder")], input=source, capture_output=True, text=True)
print(result.stdout)
print(result.stderr)
assert result.returncode == 0
decoded = json.loads(result.stdout)
assert decoded[name] == []
=== END AC arrays-empty-encodes-list ===

## User Acceptance

- None.

## Guardrails

- Array and inline-table rules are derived from `sources/toml-v1.0.0.md`; no third-party TOML module is imported.
- Datetime values inside arrays are owned by FEATURE-Datetimes.md.
- Scoring entry point and staged harness assets under `sources/` are never modified.
