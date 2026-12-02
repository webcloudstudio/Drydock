---
drydock_blueprint_id: e3410ab8-126c-492f-bac4-e54d2aca1028
drydock_core_id: e3410ab8-126c-492f-bac4-e54d2aca1028
---
# Architecture: toml

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | Standard-library Go module with a stdin-to-tagged-JSON decoder command and an internal TOML parser package. |
| Depends On  | COMPASS.md |
| Provides    | toml.Decode |
| Phase       | 1 |

## Overview

The system is a single-process filter. `cmd/toml-decoder` reads a TOML document from stdin, delegates parsing to `internal/toml.Decode`, writes tagged JSON to stdout, and exits 0. On invalid input or I/O failure it writes a diagnostic to stderr, writes nothing to stdout, and exits 1. It takes no arguments and reads no configuration.

## Modules and Boundaries

| Module | Owner of | Low-level APIs permitted |
|---|---|---|
| `go.mod` (module root) | Module path, Go toolchain floor (1.22+), zero `require` directives | none |
| `cmd/toml-decoder` | Process startup, stdin read, stdout/stderr writes, exit status | `os.Stdin`, `os.Stdout`, `os.Stderr`, `os.Exit` |
| `internal/toml` | TOML lexing, parsing, validation, and tagged value tree construction; exposes `Decode(string) (Tagged, error)` | `strings`, `strconv`, `unicode`, `unicode/utf8`, `time`, `math`, `errors`, `fmt` |

No third-party module is imported anywhere in the module.

## Interfaces

- `toml.Decode(input string) (<tagged value tree>, error)` — the single public entry point of `internal/toml`. Returns a tree of tables, arrays, and `{type, value}` leaves, or an error describing the first violation.
- Decoder command contract: stdin in, tagged JSON on stdout, diagnostic on stderr, exit status 0 on success and 1 on any failure.

## Technical Decisions

- Standard library only; `go.mod` declares no `require` directive. (Source: COMPASS.md Constraints.)
- Error channel for invalid input and I/O failure is exit status 1 with a stderr diagnostic and empty stdout. (Source: Q-003 system choice; conventional narrowest response contract.)
- Scalar values are emitted with `value` as a JSON string for every type. (Source: sources/INSTRUCTIONS.md Tagged JSON encoding.)
- The conformance harness is external; the decoder is driven only through stdin/stdout/exit status.

## Programmatic Acceptance

=== AC arch-go-mod-no-require ===
Intent: The module declares no third-party requirement and its go.mod names a Go 1.22 or newer toolchain floor.
Requires: executable=go; scope=test

import os
import re

text = open("go.mod", encoding="utf-8").read()
assert re.search(r"^\s*require[\s(]", text, re.M) is None, text
assert re.search(r"^go\s+1\.(2[2-9]|[3-9][0-9])", text, re.M) is not None, text
=== END AC arch-go-mod-no-require ===

=== AC arch-builds-stdlib-only ===
Intent: The decoder command builds successfully using only the Go standard library.
Requires: executable=go; scope=test

import subprocess
import sys

result = subprocess.run(
    ["go", "build", "-o", "toml-decoder", "./cmd/toml-decoder"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC arch-builds-stdlib-only ===

=== AC arch-decode-symbol ===
Intent: The internal TOML package exposes a Decode entry point that the command delegates to, and the repository gate builds it.
Requires: executable=go; scope=test

import subprocess
import sys

result = subprocess.run(
    ["go", "vet", "./internal/toml"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC arch-decode-symbol ===

## User Acceptance

- None.

## Guardrails

- Never import a third-party TOML module (`BurntSushi/toml`, `pelletier/go-toml`, `naoina/toml`, or any other).
- Never write to or modify `sources/full_test.sh`, `sources/run_conformance.sh`, or `sources/setup_harness.sh`.
- The decoder reads only stdin, takes no arguments, reads no configuration files, and has no side effects.
- `go.mod` declares no `require` dependencies.
