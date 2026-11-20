---
drydock_blueprint_id: 6503b7c6-175c-4cab-b130-5c7f13c02c60
drydock_core_id: 6503b7c6-175c-4cab-b130-5c7f13c02c60
---
# FEATURE: Decoder Contract

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | Complete the stdin, tagged JSON, diagnostic-stream, and exit-status contract, including table and array emission. |
| Depends On  | ARCHITECTURE.md, FEATURE-Lexical-Scalars.md |
| Provides    | toml-decoder command contract; table and array emission |
| Phase       | 1 |

## Purpose

Wire `cmd/toml-decoder` so that the command satisfies the stdin → tagged JSON → exit-status contract in `sources/INSTRUCTIONS.md`, and complete table and array emission in `internal/toml`.

## Behavior

- Valid input: tagged JSON written to stdout, exit 0, empty stderr.
- Invalid input or I/O failure: non-empty diagnostic on stderr, nothing on stdout, exit 1.
- TOML tables become JSON objects; empty tables become `{}`.
- TOML arrays become JSON arrays; empty arrays become `[]`.
- Every value is `{"type": <TOML_TYPE>, "value": "<string>"}`.

## Trigger

Process invocation of `toml-decoder` with TOML on stdin.

## Sequence

1. `cmd/toml-decoder` reads all of stdin.
2. `toml.Decode` parses and returns the tagged tree.
3. The tree is encoded as JSON to stdout, or a diagnostic is written to stderr and the process exits 1.

## Routes

- None.

## Reads

- Standard input only.

## Writes

- Standard output (tagged JSON) or standard error (diagnostic).

## Programmatic Acceptance

=== AC decoder-gate ===
Intent: The decoder accepts a valid document with empty stderr and rejects malformed input with a diagnostic, empty stdout, and a non-zero exit.
Requires: executable=sh; scope=test

import subprocess
import sys

result = subprocess.run(
    ["sh", "sources/stage_contract.sh", "decoder"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC decoder-gate ===

=== AC decoder-empty-table-and-array ===
Intent: An empty table is emitted as an empty JSON object and an empty array as an empty JSON array.
Requires: executable=sh; scope=test

import subprocess
import sys

result = subprocess.run(
    ["sh", "sources/stage_test.sh", "valid/table/**|valid/array/**"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC decoder-empty-table-and-array ===

## User Acceptance

- None.

## Guardrails

- Only `cmd/toml-decoder` calls `os.Exit`; the decoder never writes diagnostics to stdout.
- The decoder takes no arguments and reads no configuration files.
- Never modify `sources/stage_contract.sh` or the other scoring assets.
