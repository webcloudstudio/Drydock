---
drydock_blueprint_id: 1285d3d2-f38b-41d9-9678-be9575e457df
drydock_core_id: 1285d3d2-f38b-41d9-9678-be9575e457df
---
# FEATURE: Tables

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | Standard table headers, implicit super-tables, arrays of tables, and table ordering and conflict rules. |

## Purpose

Parse `[table]` and `[[array of tables]]` headers into the tagged-JSON tree, creating intermediate
tables implicitly and rejecting the definitions the specification forbids.

## Behavior

- A header `[a.b.c]` creates the intermediate tables `a` and `b` implicitly. Whitespace around header key parts is ignored.
- Key/value pairs before the first header belong to the root table.
- Defining the same table twice is an error. A later `[x]` that defines a super-table after its sub-tables is valid, and out-of-order definitions are valid.
- A table header cannot redefine a table created by dotted keys in a way that defines it again, and cannot redefine an explicit table. A `[table]` header may add sub-tables to a table created by dotted keys.
- `[[name]]` appends a new table element each time. Sub-tables and sub-arrays attach to the most recently defined element.
- Appending to a statically defined array, including an empty one, is an error.
- `[[name]]` where `name` is a table is an error. `[name]` where `name` is an array of tables is an error.
- A child table or array whose parent array element has not yet been defined is an error at parse time.

## Programmatic Acceptance

=== AC tables-implicit-super-tables ===
Intent: A header with several dotted parts creates each intermediate table implicitly, and whitespace around the header parts is ignored.

import json
from drydock_go import cli_runner

value = "v"
source = f'[ g .  h  . i ]\nk = "{value}"\n[a.b.c]\nm = "{value}"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert decoded["g"]["h"]["i"]["k"] == {"type": "string", "value": value}
assert decoded["a"]["b"]["c"]["m"] == {"type": "string", "value": value}
=== END AC tables-implicit-super-tables ===

=== AC tables-root-and-out-of-order ===
Intent: Pairs before the first header belong to the root table, and tables defined out of order are all present with their pairs.

import json
from drydock_go import cli_runner

top_value = "t"
source = f'top = "{top_value}"\n[fruit.apple]\n[animal]\n[fruit.orange]\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert decoded["top"] == {"type": "string", "value": top_value}
assert sorted(decoded["fruit"].keys()) == ["apple", "orange"]
assert decoded["animal"] == {}
=== END AC tables-root-and-out-of-order ===

=== AC tables-array-of-tables ===
Intent: Each array-of-tables header appends one element in encounter order, and an element with no pairs is an empty table.

import json
from drydock_go import cli_runner

hammer = "Hammer"
nail = "Nail"
source = f'[[products]]\nname = "{hammer}"\n\n[[products]]\n\n[[products]]\nname = "{nail}"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
products = decoded["products"]
assert len(products) == 3
assert products[0]["name"] == {"type": "string", "value": hammer}
assert products[1] == {}
assert products[2]["name"] == {"type": "string", "value": nail}
=== END AC tables-array-of-tables ===

=== AC tables-subtable-attaches-latest ===
Intent: A sub-table header attaches to the most recently defined element of an array of tables, not to an earlier element.

import json
from drydock_go import cli_runner

source = '[[fruits]]\nname = "apple"\n\n[fruits.physical]\ncolor = "red"\n\n[[fruits]]\nname = "banana"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
fruits = decoded["fruits"]
assert len(fruits) == 2
assert "physical" in fruits[0]
assert "physical" not in fruits[1]
=== END AC tables-subtable-attaches-latest ===

=== AC tables-dotted-then-subtable-valid ===
Intent: A table header may add a sub-table beneath a table that was created by dotted keys.

import json
from drydock_go import cli_runner

source = '[fruit]\napple.color = "red"\n\n[fruit.apple.texture]\nsmooth = true\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert decoded["fruit"]["apple"]["color"] == {"type": "string", "value": "red"}
assert decoded["fruit"]["apple"]["texture"]["smooth"] == {"type": "bool", "value": "true"}
=== END AC tables-dotted-then-subtable-valid ===

=== AC tables-conflicts-rejected ===
Intent: Redefined tables, arrays appended to static arrays, table/array name conflicts, and children declared before their array parent are each rejected.

from drydock_go import cli_runner

cases = [
    '[fruit]\napple = "red"\n\n[fruit]\norange = "orange"\n',
    '[fruit]\napple = "red"\n\n[fruit.apple]\ntexture = "smooth"\n',
    '[fruit]\napple.color = "red"\n[fruit.apple]\n',
    '[fruit.physical]\ncolor = "red"\n[[fruit]]\nname = "apple"\n',
    '[[fruits]]\nname = "apple"\n[fruits]\ncolor = "red"\n',
    '[fruit]\nx = "y"\n[[fruit]]\nname = "a"\n',
    'fruits = []\n\n[[fruits]]\n',
]
for source in cases:
    code, out, err = cli_runner(input=source)
    print(out)
    print(err)
    assert code == 1, (source, code, err)
=== END AC tables-conflicts-rejected ===

=== AC tables-stage-slice ===
Intent: The parser passes the conformance cases for standard tables, arrays of tables, and table ordering and conflicts.
Suite: scoped

import subprocess

result = subprocess.run(
    ["sh", "sources/stage_test.sh", "valid/table/**|invalid/table/**"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr)
assert result.returncode == 0, result.returncode
=== END AC tables-stage-slice ===

## User Acceptance

- None.

## Guardrails

- Never import a third-party TOML module.
- Never filter, skip, or reinterpret a conformance case.
- Invalid table definitions are rejected with the same weight as valid ones are accepted.
