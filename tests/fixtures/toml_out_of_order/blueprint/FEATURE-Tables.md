---
drydock_blueprint_id: 4b4df3b4-ab61-4a06-b80f-54968eac9225
drydock_core_id: 4b4df3b4-ab61-4a06-b80f-54968eac9225
---
# FEATURE: Tables

| Field       | Value |
|-------------|-------|
| Version     | 20261120 V1 |
| Description | Decodes standard tables, implicit super-table creation, arrays of tables, and rejects table redefinition and array/table conflicts. |
| Depends On  | FEATURE-Keys.md |
| Provides    | table headers, arrays of tables, table redefinition rejection |
| Phase       | 1 |

## Purpose

Decode `[table]`, `[a.b.c]` implicit creation, and `[[array]]` headers as defined in the Table and
Array of Tables sections of `sources/toml-v1.0.0.md`. Empty tables encode as `{}`.

## Behavior

- A `[table]` header defined twice is rejected.
- A `[[array]]` header that appends to a statically defined array, or a `[table]` header that
  reuses an array name, is rejected.
- A header that defines a super-table after its sub-tables is accepted.
- An empty table encodes as an empty JSON object.

## Programmatic Acceptance

=== AC tables-conformance-slice ===
Intent: The decoder passes the toml-test table, key, and array-of-tables cases this story owns, run through the scoped runner.
Suite: scoped
Requires: executable=go; scope=test
Requires: executable=toml-test; scope=test
Probe: -v
Probe Count: lines

import os
import subprocess

TABLE_SELECTION = "valid/table/**,valid/key/dotted-03,valid/key/space,valid/key/escapes,valid/key/dotted-empty,valid/key/dotted-04,valid/key/alphanum,valid/key/case-sensitive,valid/key/like-date,valid/key/quoted-dots,invalid/table/**"

build = subprocess.run(["go", "build", "-o", "toml-decoder", "./cmd/toml-decoder"], capture_output=True, text=True)
print(build.stdout)
print(build.stderr)
assert build.returncode == 0

result = subprocess.run(
    ["sh", "sources/run_conformance.sh", "-run", TABLE_SELECTION],
    capture_output=True, text=True,
    env={**os.environ, "DECODER": os.path.abspath("toml-decoder"), "TOML_TEST": os.path.abspath("toml-test")},
)
print(result.stdout)
print(result.stderr)
assert result.returncode == 0
=== END AC tables-conformance-slice ===

=== AC tables-redefinition-rejection ===
Intent: Input that redefines a table header, or mixes a table and an array of tables under one name, is rejected with no output on stdout.
Requires: executable=go; scope=test

import os
import subprocess

build = subprocess.run(["go", "build", "-o", "toml-decoder", "./cmd/toml-decoder"], capture_output=True, text=True)
print(build.stdout)
print(build.stderr)
assert build.returncode == 0

decoder = os.path.abspath("toml-decoder")
rejected_inputs = [
    '[fruit]\napple = "red"\n\n[fruit]\norange = "orange"\n',
    'fruits = []\n\n[[fruits]]\n',
    '[[fruits]]\nname = "apple"\n\n[fruits]\nname = "granny smith"\n',
]
for source in rejected_inputs:
    result = subprocess.run([decoder], input=source, capture_output=True, text=True)
    print(result.stdout)
    print(result.stderr)
    assert result.returncode != 0, source
    assert result.stdout == "", source
=== END AC tables-redefinition-rejection ===

=== AC tables-empty-encodes-object ===
Intent: An empty standard table decodes to an empty JSON object under its own name.
Requires: executable=go; scope=test

import json
import os
import subprocess

build = subprocess.run(["go", "build", "-o", "toml-decoder", "./cmd/toml-decoder"], capture_output=True, text=True)
print(build.stdout)
print(build.stderr)
assert build.returncode == 0

table_name = "table"
source = "[" + table_name + "]\n"
result = subprocess.run([os.path.abspath("toml-decoder")], input=source, capture_output=True, text=True)
print(result.stdout)
print(result.stderr)
assert result.returncode == 0
decoded = json.loads(result.stdout)
assert decoded[table_name] == {}
=== END AC tables-empty-encodes-object ===

## User Acceptance

- None.

## Guardrails

- Table semantics are derived from `sources/toml-v1.0.0.md`; no third-party TOML module is imported.
- Inline-table closure and array value rules belong to FEATURE-ArraysInline.md and are not asserted here.
- Scoring entry point and staged harness assets under `sources/` are never modified.
