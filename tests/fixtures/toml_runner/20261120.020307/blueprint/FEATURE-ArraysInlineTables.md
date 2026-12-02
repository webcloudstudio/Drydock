---
drydock_blueprint_id: 9c94ba9d-10d6-495e-aeea-42fe76d21f13
drydock_core_id: 9c94ba9d-10d6-495e-aeea-42fe76d21f13
---
# FEATURE: Arrays and Inline Tables

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | Arrays with nesting, mixed types, and multi-line layout, and inline tables with closure rules. |

## Purpose

Parse TOML arrays and single-line inline tables into the tagged-JSON tree, and reject inline-table
forms that extend a closed table.

## Behavior

- Arrays are `[ ... ]` with comma-separated values. Whitespace is ignored. Nested and mixed-type arrays are valid. A trailing comma after the last value is valid.
- Multi-line arrays may contain newlines and comments between values, commas, and the closing bracket.
- Each array element encodes as its own tagged value. An empty array encodes as `[]`.
- An inline table is `{ key = value, ... }` on one line. Zero pairs are valid. A trailing comma is an error. A newline between the braces is an error unless it falls inside a value such as an array.
- Inline tables are closed. Keys or sub-tables cannot be added to them through dotted keys or a table header, and an inline table cannot be used to add keys to an already-defined table.
- Inline tables may contain other inline tables, dotted keys, and arrays.

## Programmatic Acceptance

=== AC arrays-nested-mixed ===
Intent: Nested arrays and arrays of mixed types decode with each element encoded as its own tagged value.

import json
from drydock_go import cli_runner

word = "two"
source = 'nested = [ [ 1, 2 ], [ "a", "b" ] ]\nmixed = [ 1, "' + word + '" ]\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert decoded["nested"][0] == [{"type": "integer", "value": "1"}, {"type": "integer", "value": "2"}]
assert decoded["nested"][1][1] == {"type": "string", "value": "b"}
assert decoded["mixed"][1] == {"type": "string", "value": word}
=== END AC arrays-nested-mixed ===

=== AC arrays-empty ===
Intent: An empty array encodes as an empty JSON array.

import json
from drydock_go import cli_runner

code, out, err = cli_runner(input="empty = []\n")
print(out)
print(err)
assert code == 0, (code, out, err)
assert json.loads(out)["empty"] == []
=== END AC arrays-empty ===

=== AC arrays-multiline-trailing-comma-comment ===
Intent: A multi-line array with a comment before a closing bracket and a trailing comma decodes its values in order.

import json
from drydock_go import cli_runner

source = 'integers3 = [\n  1,\n  2, # this is ok\n]\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert decoded["integers3"] == [
    {"type": "integer", "value": "1"},
    {"type": "integer", "value": "2"},
]
=== END AC arrays-multiline-trailing-comma-comment ===

=== AC inline-table-valid-forms ===
Intent: An inline table with zero pairs decodes as an empty object, and nested inline tables decode as nested objects.

import json
from drydock_go import cli_runner

source = 'e = {}\npoint = { x = 1, y = 2 }\ninner = { a = { b = 1 } }\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert decoded["e"] == {}
assert decoded["point"]["y"] == {"type": "integer", "value": "2"}
assert decoded["inner"]["a"]["b"] == {"type": "integer", "value": "1"}
=== END AC inline-table-valid-forms ===

=== AC inline-table-rejections ===
Intent: An inline table with a trailing comma, a newline inside its braces, or later extension by dotted key or table header is rejected.

from drydock_go import cli_runner

cases = [
    'point = { x = 1, y = 2, }\n',
    'point = {\n  x = 1\n}\n',
    '[product]\ntype = { name = "Nail" }\ntype.edible = false\n',
    '[product]\ntype.name = "Nail"\ntype = { edible = false }\n',
    'a = { x = 1 }\n[a]\ny = 2\n',
    'a = { x = 1 }\na.y = 2\n',
]
for source in cases:
    code, out, err = cli_runner(input=source)
    print(out)
    print(err)
    assert code == 1, (source, code, err)
=== END AC inline-table-rejections ===

=== AC arrays-inline-stage-slice ===
Intent: The parser passes the conformance cases for arrays and inline tables, including their invalid forms.
Suite: scoped

import subprocess

result = subprocess.run(
    ["sh", "sources/stage_test.sh",
     "valid/array/**|valid/inline-table/**|invalid/array/**|invalid/inline-table/**"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr)
assert result.returncode == 0, result.returncode
=== END AC arrays-inline-stage-slice ===

## User Acceptance

- None.

## Guardrails

- Never import a third-party TOML module.
- Never filter, skip, or reinterpret a conformance case.
- Inline tables stay closed; no accepted input may extend one.
