---
drydock_blueprint_id: 0623e49a-35e3-4b7b-b7a7-de21570089fc
drydock_core_id: 0623e49a-35e3-4b7b-b7a7-de21570089fc
---
# FEATURE: Keys

| Field       | Value |
|-------------|-------|
| Version     | 20261120 V1 |
| Description | Bare, quoted, and dotted keys, key/value pair termination, and key-redefinition rules for the TOML 1.0.0 decoder. |
| Phase       | 1 |

## Purpose

Decode TOML keys and key/value pairs into the tagged JSON contract defined by `ARCHITECTURE.md`, and reject key forms and key redefinitions that the TOML 1.0.0 specification forbids.

## Behavior

- Bare keys contain only ASCII letters, ASCII digits, underscores, and dashes (`A-Za-z0-9_-`) and are non-empty. A bare key made only of digits is a string key.
- Quoted keys follow the basic-string or literal-string rules. An empty quoted key is valid.
- Dotted keys are sequences of bare or quoted keys joined by dots. Whitespace around dot-separated parts is ignored.
- Dotted keys create an implicit table for every part before the last, unless that table was already created.
- Defining a key more than once, including through dotted keys, is invalid. An integer value cannot be extended into a table.
- Each key/value pair must be followed by a newline or end of file. Whitespace is ignored around keys and values.
- Invalid input exits 1 with a diagnostic on stderr and no stdout.

Source: `sources/toml-v1.0.0.md` (Key/Value Pair, Keys).

## Dependencies

Consumes `toml.Decode`. Quoted keys reuse the string scanners from `FEATURE-Strings.md`.

## Programmatic Acceptance

=== AC keys-slice ===
Intent: The bare, quoted, and dotted key cases and the key-definition cases owned by the keys story decode or reject as the authoritative suite requires.
Suite: scoped

import subprocess
import sys

result = subprocess.run(
    ["sh", "sources/stage_test.sh", "valid/key/**|invalid/key/**"],
    capture_output=True,
    text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC keys-slice ===

=== AC keys-dotted-tables-decode ===
Intent: A dotted key creates the implicit tables before its last part and stores the value at the leaf.

import json
from drydock_go import cli_runner

color = "red"
source = f'fruit.apple.color = "{color}"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert decoded["fruit"]["apple"]["color"] == {"type": "string", "value": color}
=== END AC keys-dotted-tables-decode ===

=== AC keys-duplicate-rejected ===
Intent: Defining the same key twice in one document is rejected with a diagnostic and no output.

from drydock_go import cli_runner

first = "Tom"
second = "Pradyun"
source = f'name = "{first}"\nname = "{second}"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 1, (code, out, err)
assert out == ""
assert err != ""
=== END AC keys-duplicate-rejected ===

=== AC keys-dotted-into-integer-rejected ===
Intent: A key that holds an integer cannot be extended into a table through a dotted key.

from drydock_go import cli_runner

source = "fruit.apple = 1\nfruit.apple.smooth = true\n"
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 1, (code, out, err)
assert out == ""
assert err != ""
=== END AC keys-dotted-into-integer-rejected ===

=== AC keys-missing-newline-rejected ===
Intent: Two key/value pairs on one line without a separating newline are rejected with a diagnostic and no output.

from drydock_go import cli_runner

source = 'first = "Tom" last = "Preston-Werner"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 1, (code, out, err)
assert out == ""
assert err != ""
=== END AC keys-missing-newline-rejected ===

## User Acceptance

- None.

## Guardrails

- Never import a third-party TOML module.
- Never filter, skip, or reinterpret conformance cases to make this slice pass.
- Reject invalid key forms and redefinitions with a non-zero exit status and a diagnostic on stderr. A permissive key parser fails the suite.
- Never assert a conformance case count.
