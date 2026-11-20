---
drydock_blueprint_id: 171b3c62-d4c1-4f53-989f-e2161cb54bd2
drydock_core_id: 171b3c62-d4c1-4f53-989f-e2161cb54bd2
---
# FEATURE: Keys

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | Bare, quoted, and dotted keys, with the key-definition redefinition rules of TOML v1.0.0. |

## Purpose

Parse every TOML key form into the tagged-JSON tree produced by `toml.Decode`, and reject key
definitions that the specification forbids.

## Behavior

- A bare key matches `A-Za-z0-9_-` and is non-empty. An all-digit bare key such as `1234` is valid and is a string key.
- A quoted key follows the basic or literal string rules. The empty quoted keys `""` and `''` are valid.
- A dotted key joins bare or quoted keys with `.`. Whitespace around dots is ignored. Each dotted part before the last creates a table if it does not already exist.
- A bare key and a quoted key with the same spelling name the same key.
- Defining the same key twice in one table is an error.
- A dotted key cannot redefine an integer or other value, and cannot redefine a table defined in `[table]` form.
- A key/value pair uses `=` with optional surrounding whitespace and must end at a newline or EOF.

## Programmatic Acceptance

=== AC keys-dotted-nesting ===
Intent: A dotted key creates a table for each leading part and stores its tagged value at the final part, with whitespace around the dots ignored.

import json
from drydock_go import cli_runner

color_value = "orange"
source = f'name = "Orange"\nphysical . color = "{color_value}"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert decoded["physical"]["color"] == {"type": "string", "value": color_value}
=== END AC keys-dotted-nesting ===

=== AC keys-empty-quoted-and-digit ===
Intent: The empty quoted key and the all-digit bare key are accepted as string keys under their own spelling.

import json
from drydock_go import cli_runner

empty_key = ""
digit_key = "1234"
value = "blank"
source = f'"{empty_key}" = "{value}"\n{digit_key} = "{value}"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert decoded[empty_key] == {"type": "string", "value": value}
assert decoded[digit_key] == {"type": "string", "value": value}
=== END AC keys-empty-quoted-and-digit ===

=== AC keys-duplicate-rejected ===
Intent: A key defined twice in the same table is rejected, with the diagnostic written to stderr and nothing written to stdout.

from drydock_go import cli_runner

source = 'name = "one"\nname = "two"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 1, (code, out, err)
assert out == ""
assert err != ""
=== END AC keys-duplicate-rejected ===

=== AC keys-bare-quoted-same-key ===
Intent: A bare key and a quoted key with the same spelling are the same key, so the second definition is rejected.

from drydock_go import cli_runner

source = 'spelling = "favorite"\n"spelling" = "favourite"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 1, (code, out, err)
=== END AC keys-bare-quoted-same-key ===

=== AC keys-dotted-redefinition-rejected ===
Intent: A dotted key cannot redefine an integer value or a table that was already defined in table-header form.

from drydock_go import cli_runner

cases = [
    'fruit.apple = 1\nfruit.apple.smooth = true\n',
    '[fruit.apple]\ncolor = "red"\n[fruit]\napple.taste = "sweet"\n',
]
for source in cases:
    code, out, err = cli_runner(input=source)
    print(out)
    print(err)
    assert code == 1, (source, code, err)
=== END AC keys-dotted-redefinition-rejected ===

=== AC keys-line-end-required ===
Intent: Two key/value pairs on one line without a separating newline are rejected.

from drydock_go import cli_runner

source = 'first = "Tom" last = "Preston"\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 1, (code, out, err)
=== END AC keys-line-end-required ===

=== AC keys-stage-slice ===
Intent: The parser passes the conformance cases for key forms and key-definition rules.
Suite: scoped

import subprocess

result = subprocess.run(
    ["sh", "sources/stage_test.sh", "valid/key/**|invalid/key/**"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr)
assert result.returncode == 0, result.returncode
=== END AC keys-stage-slice ===

## User Acceptance

- None.

## Guardrails

- Never import a third-party TOML module.
- Never filter, skip, or reinterpret a conformance case.
- Reject invalid key definitions with the same weight as accepting valid ones.
