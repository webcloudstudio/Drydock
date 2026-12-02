---
drydock_blueprint_id: 80dc5259-2040-43b7-a7d7-7a3f87947787
drydock_core_id: 80dc5259-2040-43b7-a7d7-7a3f87947787
---
# FEATURE: Keys

| Field       | Value |
|-------------|-------|
| Version     | 20261120 V1 |
| Description | Decodes bare, quoted, and dotted keys and rejects duplicate definitions and integer-to-table redefinitions. |
| Depends On  | FEATURE-LexicalBoundaries.md |
| Provides    | key parsing, duplicate-key and redefinition rejection |
| Phase       | 1 |

## Purpose

Decode the key side of a TOML key/value pair into the tagged JSON object tree, following the
Keys section of `sources/toml-v1.0.0.md`. Bare keys use `A-Za-z0-9_-`. Quoted keys follow basic
or literal string rules, including the empty quoted key. Dotted keys create the intermediate
tables they name. Whitespace around dot-separated parts is ignored.

## Behavior

- A key defined twice in the same table is rejected.
- A dotted key that reaches a value already defined as an integer, and then treats it as a table, is rejected.
- Dotted keys define each intermediate table, provided no earlier definition has fixed that table.
- Key parsing shares the string and scalar decoding of earlier stories.

## Programmatic Acceptance

=== AC keys-conformance-slice ===
Intent: The decoder passes the toml-test key cases this story owns, run through the scoped runner.
Suite: scoped
Requires: executable=go; scope=test
Requires: executable=toml-test; scope=test
Probe: -v
Probe Count: lines

import os
import subprocess

KEY_SELECTION = "valid/key/dotted-01,valid/key/dotted-02,valid/key/empty-01,valid/key/empty-02,valid/key/empty-03,valid/key/equals-nospace,valid/key/numeric-01,valid/key/numeric-02,valid/key/numeric-03,valid/key/numeric-04,valid/key/numeric-05,valid/key/numeric-06,valid/key/numeric-07,valid/key/numeric-08,valid/key/quoted-unicode,valid/key/special-chars,valid/key/special-word,valid/key/zero,invalid/key/**"

build = subprocess.run(["go", "build", "-o", "toml-decoder", "./cmd/toml-decoder"], capture_output=True, text=True)
print(build.stdout)
print(build.stderr)
assert build.returncode == 0

result = subprocess.run(
    ["sh", "sources/run_conformance.sh", "-run", KEY_SELECTION],
    capture_output=True, text=True,
    env={**os.environ, "DECODER": os.path.abspath("toml-decoder"), "TOML_TEST": os.path.abspath("toml-test")},
)
print(result.stdout)
print(result.stderr)
assert result.returncode == 0
=== END AC keys-conformance-slice ===

=== AC keys-duplicate-rejection ===
Intent: Input that defines a key twice, or redefines an integer as a table through dotted keys, is rejected with no output on stdout.
Requires: executable=go; scope=test

import os
import subprocess

build = subprocess.run(["go", "build", "-o", "toml-decoder", "./cmd/toml-decoder"], capture_output=True, text=True)
print(build.stdout)
print(build.stderr)
assert build.returncode == 0

decoder = os.path.abspath("toml-decoder")
rejected_inputs = [
    'name = "Tom"\nname = "Pradyun"\n',
    'fruit.apple = 1\nfruit.apple.smooth = true\n',
]
for source in rejected_inputs:
    result = subprocess.run([decoder], input=source, capture_output=True, text=True)
    print(result.stdout)
    print(result.stderr)
    assert result.returncode != 0, source
    assert result.stdout == "", source
=== END AC keys-duplicate-rejection ===

## User Acceptance

- None.

## Guardrails

- Key parsing is derived from `sources/toml-v1.0.0.md`; no third-party TOML module is imported.
- Key cases owned by later stories (table headers, array of tables) are not part of this slice.
- Scoring entry point and staged harness assets under `sources/` are never modified.
