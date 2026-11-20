---
drydock_blueprint_id: 2e5c1739-076f-44a2-8a14-f612e528bab2
drydock_core_id: 2e5c1739-076f-44a2-8a14-f612e528bab2
---
# FEATURE: Tables

| Field       | Value |
|-------------|-------|
| Version     | 20261120 V1 |
| Description | Standard table headers, implicit super-tables, arrays of tables, and table-versus-array conflict rules for the TOML 1.0.0 decoder. |
| Phase       | 1 |

## Purpose

Decode TOML table headers and arrays of tables into the tagged JSON contract defined by `ARCHITECTURE.md`, and reject table redefinitions and array/table conflicts that the TOML 1.0.0 specification forbids.

## Behavior

- A `[a.b.c]` header creates any missing parent tables. Super-tables may be defined by a later header.
- Empty tables are valid and encode as `{}`.
- A table cannot be defined twice, whether by a header or by dotted keys. A `[table]` header may still define sub-tables of a table created by dotted keys.
- `[[name]]` appends a new table element to an array of tables. Nested arrays of tables attach to the most recent element of their parent array.
- A static array, even an empty one, cannot be appended to with `[[name]]`.
- A normal table cannot share a name with an array of tables, and an array of tables cannot share a name with a normal table.
- A child header under an array element is invalid if that element has not been defined yet.
- Invalid input exits 1 with a diagnostic on stderr and no stdout.

Source: `sources/toml-v1.0.0.md` (Table, Array of Tables).

## Dependencies

Consumes `toml.Decode`. Depends on the key rules in `FEATURE-Keys.md`.

## Programmatic Acceptance

=== AC tables-slice ===
Intent: The standard table, implicit super-table, and array-of-tables cases owned by the tables story decode or reject as the authoritative suite requires.
Suite: scoped

import subprocess
import sys

result = subprocess.run(
    ["sh", "sources/stage_test.sh", "valid/table/**|invalid/table/**"],
    capture_output=True,
    text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC tables-slice ===

=== AC tables-redefinition-rejected ===
Intent: Defining the same table with a second header is rejected with a diagnostic and no output.

from drydock_go import cli_runner

source = '[fruit]\napple = "red"\n\n[fruit]\norange = "orange"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 1, (code, out, err)
assert out == ""
assert err != ""
=== END AC tables-redefinition-rejected ===

=== AC tables-subtable-of-dotted-table-accepted ===
Intent: A standard table header may define a sub-table inside a table that was created by dotted keys.

import json
from drydock_go import cli_runner

color = "red"
smooth_text = "true"
source = (
    "[fruit]\n"
    f'apple.color = "{color}"\n'
    "\n"
    "[fruit.apple.texture]\n"
    f"smooth = {smooth_text}\n"
)
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert decoded["fruit"]["apple"]["color"] == {"type": "string", "value": color}
assert decoded["fruit"]["apple"]["texture"]["smooth"] == {"type": "bool", "value": smooth_text}
=== END AC tables-subtable-of-dotted-table-accepted ===

=== AC tables-array-of-tables-appends ===
Intent: Each array-of-tables header appends one element in encounter order, and an empty element is kept.

import json
from drydock_go import cli_runner

hammer = "Hammer"
nail = "Nail"
headers = 3
source = (
    "[[products]]\n"
    f'name = "{hammer}"\n'
    "\n"
    "[[products]]\n"
    "\n"
    "[[products]]\n"
    f'name = "{nail}"\n'
)
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert len(decoded["products"]) == headers
assert decoded["products"][0]["name"] == {"type": "string", "value": hammer}
assert decoded["products"][2]["name"] == {"type": "string", "value": nail}
=== END AC tables-array-of-tables-appends ===

=== AC tables-static-array-append-rejected ===
Intent: Appending an array-of-tables element to a statically defined array is rejected with a diagnostic and no output.

from drydock_go import cli_runner

source = "fruits = []\n\n[[fruits]]\n"
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 1, (code, out, err)
assert out == ""
assert err != ""
=== END AC tables-static-array-append-rejected ===

=== AC tables-table-array-conflict-rejected ===
Intent: A normal table header that reuses the name of an existing array of tables is rejected with a diagnostic and no output.

from drydock_go import cli_runner

source = '[[fruits]]\nname = "apple"\n\n[fruits]\nname = "granny smith"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 1, (code, out, err)
assert out == ""
assert err != ""
=== END AC tables-table-array-conflict-rejected ===

=== AC tables-child-before-element-rejected ===
Intent: A child header under an array element that has not been defined yet is rejected with a diagnostic and no output.

from drydock_go import cli_runner

source = '[fruit.physical]\ncolor = "red"\n\n[[fruit]]\nname = "apple"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 1, (code, out, err)
assert out == ""
assert err != ""
=== END AC tables-child-before-element-rejected ===

## User Acceptance

- None.

## Guardrails

- Never import a third-party TOML module.
- Never filter, skip, or reinterpret conformance cases to make this slice pass.
- Reject invalid table structures with a non-zero exit status and a diagnostic on stderr. A permissive table model fails the suite.
- Never assert a conformance case count.
