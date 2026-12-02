---
drydock_blueprint_id: 9f982ec3-bcfc-4431-9a5d-10ca62ee3923
drydock_core_id: 9f982ec3-bcfc-4431-9a5d-10ca62ee3923
---
# FEATURE: Decoder Contract

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | Defines the stdin, tagged-JSON, stderr-diagnostic, and exit-status contract of toml-decoder. |

## Purpose

`toml-decoder` is a filter. It reads all of standard input as UTF-8 TOML text, writes only tagged JSON to standard output, and exits 0 on success. On invalid TOML it writes one diagnostic line to standard error, writes nothing to standard output, and exits 1.

## Behavior

- The program reads all of stdin before decoding.
- Standard output is written only after a successful decode, so a failed decode never leaves partial output.
- On success, standard error is empty.
- On invalid TOML, exactly one diagnostic line is written to standard error. Standard output is empty.
- The program takes no arguments and reads no configuration files. No flags or option parsing are added.
- Output for scalar-only documents follows the tagged JSON encoding in ARCHITECTURE.md.
- An empty document decodes to an empty object, `{}`.

## Programmatic Acceptance

=== AC decoder-contract-gate ===
Intent: The decoder answers a valid scalar document with tagged output and refuses a malformed document with a diagnostic, through the governed contract gate.
Requires: executable=go; scope=test

import subprocess
import sys

result = subprocess.run(
    ["sh", "sources/stage_contract.sh", "decoder"],
    capture_output=True,
    text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
=== END AC decoder-contract-gate ===

=== AC scalar-document-tagged-output ===
Intent: A scalar-only document is decoded to tagged JSON on the output stream, with nothing written to the diagnostic stream.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

value_text = "42"
source = "answer = " + value_text + "\n"
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert err == "", err
assert json.loads(out) == {"answer": {"type": "integer", "value": value_text}}
=== END AC scalar-document-tagged-output ===

=== AC malformed-document-refused ===
Intent: A malformed document produces no output and exactly one line of diagnostic text.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

code, out, err = cli_runner(input="answer = [\n")
print(out)
print(err, file=sys.stderr)
assert code == 1, (code, out, err)
assert out == "", out
assert len(err.strip().splitlines()) == 1, err
=== END AC malformed-document-refused ===

=== AC empty-document-decodes-to-empty-table ===
Intent: An empty input decodes to an empty object.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

code, out, err = cli_runner(input="")
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == {}
=== END AC empty-document-decodes-to-empty-table ===

=== AC every-stdin-line-contributes ===
Intent: Every key/value line of standard input contributes to the decoded document.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

pairs = [("first", "1"), ("second", "2")]
source = "".join(key + " = " + value + "\n" for key, value in pairs)
expected = {key: {"type": "integer", "value": value} for key, value in pairs}
code, out, err = cli_runner(input=source)
print(out)
print(err, file=sys.stderr)
assert code == 0, (code, out, err)
assert json.loads(out) == expected
=== END AC every-stdin-line-contributes ===

## User Acceptance

- None.

## Guardrails

- Add no command-line flags, arguments, environment reads, or configuration files.
- Never write partial output to standard output before a decode succeeds.
- Keep standard error to one line for an invalid document.
