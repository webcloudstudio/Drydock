---
drydock_blueprint_id: 20c8dcba-9bd7-4cb4-b395-ec089fef55b1
drydock_core_id: 20c8dcba-9bd7-4cb4-b395-ec089fef55b1
---
# FEATURE: Decoder Contract

| Field       | Value |
|-------------|-------|
| Version     | 20261121 V1 |
| Description | Stdin, tagged JSON, diagnostic-stream, and exit-status contract of the toml-decoder command. |
| Depends On  | ARCHITECTURE.md |
| Provides    | toml-decoder stdin/stdout/stderr/exit contract, tagged JSON encoder |
| Phase       | 1 |

## Purpose

`toml-decoder` is a filter. It reads a complete TOML document from stdin, decodes it with `internal/toml`, and writes a tagged JSON document to stdout. Callers consume configuration data in one uniform typed form.

## Status

Planned. Built in the `decoder-contract` story.

## Trigger

The process starts with stdin attached to a TOML document.

## Sequence

1. Read all of stdin as bytes. On a read error, write a diagnostic to stderr, write nothing to stdout, and exit 1.
2. Call `toml.Decode` on the bytes. On a decode error, write a diagnostic to stderr, write nothing to stdout, and exit 1.
3. Encode the returned value with `encoding/json` into a buffer. On an encode error, write a diagnostic to stderr, write nothing to stdout, and exit 1.
4. Write the buffer to stdout, followed by a newline. Write nothing to stderr. Exit 0.

## Exit Status

| Condition | stdout | stderr | Exit |
|---|---|---|---|
| Valid TOML | tagged JSON | empty | 0 |
| Malformed TOML | empty | diagnostic | 1 |
| Stdin read failure | empty | diagnostic | 1 |
| Encode failure | empty | diagnostic | 1 |

The status for runtime failures is 1 by decision Q-002. Any non-zero value is acceptable under the contract; 1 is the chosen value.

## Tagged JSON Encoding

- A TOML table becomes a JSON object. An empty table becomes `{}`.
- A TOML array becomes a JSON array. An empty array becomes `[]`.
- Every TOML value becomes an object with exactly two members, `type` and `value`. `value` is always a JSON string, including for integers, floats, and booleans.
- `type` is one of `string`, `integer`, `float`, `bool`, `datetime`, `datetime-local`, `date-local`, `time-local`.
- Integer `value` is the base-10 decimal of the 64-bit value, with a leading `-` when negative and no `+`.
- Float `value` is the shortest decimal string that round-trips to the same binary64 value. Positive infinity encodes as `inf`, negative infinity as `-inf`, and NaN as `nan`.
- Bool `value` is `true` or `false`.
- String `value` is the decoded text. JSON escaping is applied by the encoder.
- Datetime `value` encoding is owned by FEATURE-Datetimes, which is not in this batch. This feature fixes only the envelope.

## Reads

- Standard input.

## Writes

- Standard output: one JSON document on success.
- Standard error: one diagnostic on failure, and empty on success.

## Programmatic Acceptance

=== AC dc-valid-exit ===
Intent: Valid TOML on stdin yields the tagged JSON form on stdout, an empty stderr, and a successful exit.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "answer"
value = "42"
source = key + " = " + value + "\n"
expected = {key: {"type": "integer", "value": value}}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert err == "", err
assert json.loads(out) == expected
=== END AC dc-valid-exit ===

=== AC dc-invalid-exit ===
Intent: Malformed TOML on stdin yields a diagnostic on stderr, nothing on stdout, and the failure exit status.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

EXIT_FAILURE = 1
source = "answer = [\n"
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_FAILURE, (code, out, err)
assert out == "", out
assert err != "", err
=== END AC dc-invalid-exit ===

=== AC dc-empty-document ===
Intent: An empty document decodes to an empty top-level table, serialized as an empty JSON object.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
source = ""
expected = {}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC dc-empty-document ===

=== AC dc-table-nesting ===
Intent: A standard table encodes as a nested JSON object whose leaves are tagged values.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
header = "tbl"
key = "a"
value = "42"
source = "[" + header + "]\n" + key + " = " + value + "\n"
expected = {header: {key: {"type": "integer", "value": value}}}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC dc-table-nesting ===

=== AC dc-array-tags ===
Intent: An array encodes as a JSON array whose elements are individually tagged, in source order.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "a"
first = "x"
second = "2"
source = key + ' = ["' + first + '", ' + second + "]\n"
expected = {key: [{"type": "string", "value": first}, {"type": "integer", "value": second}]}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC dc-array-tags ===

=== AC dc-bool-tag ===
Intent: A boolean encodes as a tagged bool whose value is the lowercase word.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "a"
flag = "true"
source = key + " = " + flag + "\n"
expected = {key: {"type": "bool", "value": flag}}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC dc-bool-tag ===

=== AC dc-empty-array ===
Intent: An empty array encodes as an empty JSON array.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
source = "a = []\n"
expected = {"a": []}
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_OK, (code, out, err)
assert json.loads(out) == expected
=== END AC dc-empty-array ===

=== AC dc-stage-gate ===
Intent: The governed contract gate for the decoder boundary passes for valid input and for malformed input.
Requires: executable=go; scope=test
Requires: executable=python3; scope=test

import subprocess
import sys

result = subprocess.run(
    ["sh", "sources/stage_contract.sh", "decoder"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0, result.returncode
=== END AC dc-stage-gate ===

## User Acceptance

- Commander confirms that a stdin read failure (for example, an unreadable or closed stdin) writes one diagnostic to stderr, writes nothing to stdout, and exits 1. The acceptance helper cannot reproduce a stdin read fault, so this path is observed by the Commander.

## Guardrails

- The program reads all of stdin before writing anything.
- Stdout is empty on every failure path. Encoding happens into a buffer, and the buffer is written only on success.
- Stderr is empty on success.
- Exit status is 0 on success and 1 on any failure. No other value is produced by the decoder.
- The decoder reads no arguments, no configuration, and no environment for behavior.
