---
drydock_blueprint_id: 714b21fc-2253-46a8-becc-e13b5e88e1bf
drydock_core_id: 714b21fc-2253-46a8-becc-e13b5e88e1bf
---
# FEATURE: Arrays and Inline Tables

| Field       | Value |
|-------------|-------|
| Version     | 20261120 V1 |
| Description | Arrays with mixed types and nesting, single-line inline tables, and inline-table closure for the TOML 1.0.0 decoder. |
| Phase       | 1 |

## Purpose

Decode TOML arrays and inline tables into the tagged JSON contract defined by `ARCHITECTURE.md`, and reject inline-table forms and extensions that the TOML 1.0.0 specification forbids.

## Behavior

- Arrays may hold values of mixed types and nested arrays. Whitespace and newlines between values, commas, and brackets are ignored, and a trailing comma is allowed.
- Inline tables are written on one line between braces, with comma-separated key/value pairs and no trailing comma.
- No newline is allowed between the braces of an inline table unless it is valid within a value.
- Inline tables are closed. Keys and sub-tables cannot be added outside the braces, and an inline table cannot add keys to a table that is already defined.
- Invalid input exits 1 with a diagnostic on stderr and no stdout.

Source: `sources/toml-v1.0.0.md` (Array, Inline Table).

## Dependencies

Consumes `toml.Decode`. Depends on the table rules in `FEATURE-Tables.md`.

## Programmatic Acceptance

=== AC arrays-inline-slice ===
Intent: The array and inline-table cases owned by the arrays and inline-table story decode or reject as the authoritative suite requires.
Suite: scoped

import subprocess
import sys

result = subprocess.run(
    ["sh", "sources/stage_test.sh", "valid/array/**|valid/inline-table/**|invalid/array/**|invalid/inline-table/**"],
    capture_output=True,
    text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC arrays-inline-slice ===

=== AC arrays-mixed-trailing-comma-accepted ===
Intent: An array of mixed scalar types with a trailing comma decodes each element with its own type.

import json
from drydock_go import cli_runner

one = "1"
two = "two"
flag = "true"
source = f'mixed = [ {one}, "{two}", {flag}, ]\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert decoded["mixed"] == [
    {"type": "integer", "value": one},
    {"type": "string", "value": two},
    {"type": "bool", "value": flag},
]
=== END AC arrays-mixed-trailing-comma-accepted ===

=== AC arrays-inline-newline-rejected ===
Intent: An inline table with a newline between its braces is rejected with a diagnostic and no output.

from drydock_go import cli_runner

source = "point = {\n  x = 1, y = 2 }\n"
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 1, (code, out, err)
assert out == ""
assert err != ""
=== END AC arrays-inline-newline-rejected ===

=== AC arrays-inline-trailing-comma-rejected ===
Intent: An inline table with a trailing comma after its last key/value pair is rejected with a diagnostic and no output.

from drydock_go import cli_runner

source = "point = { x = 1, y = 2, }\n"
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 1, (code, out, err)
assert out == ""
assert err != ""
=== END AC arrays-inline-trailing-comma-rejected ===

=== AC arrays-inline-closure-rejected ===
Intent: A key added with dotted syntax outside the braces of an inline table is rejected with a diagnostic and no output.

from drydock_go import cli_runner

source = '[product]\ntype = { name = "Nail" }\ntype.edible = false\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 1, (code, out, err)
assert out == ""
assert err != ""
=== END AC arrays-inline-closure-rejected ===

=== AC arrays-inline-no-extension-rejected ===
Intent: An inline table cannot add keys to a table that was already defined with dotted keys.

from drydock_go import cli_runner

source = '[product]\ntype.name = "Nail"\ntype = { edible = false }\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 1, (code, out, err)
assert out == ""
assert err != ""
=== END AC arrays-inline-no-extension-rejected ===

## User Acceptance

- None.

## Guardrails

- Never import a third-party TOML module.
- Never filter, skip, or reinterpret conformance cases to make this slice pass.
- Reject inline-table closure violations with a non-zero exit status and a diagnostic on stderr. A permissive inline-table parser fails the suite.
- Never assert a conformance case count.
