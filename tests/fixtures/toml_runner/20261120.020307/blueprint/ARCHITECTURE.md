---
drydock_blueprint_id: 354232d9-2fdd-43cd-86ba-56d0c4f84851
drydock_core_id: 354232d9-2fdd-43cd-86ba-56d0c4f84851
---
# ARCHITECTURE: TOML Decoder

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | A standard-library-only Go module whose command reads TOML from stdin and writes tagged JSON to stdout through the internal/toml parser. |

## Purpose

The product is a filter. `cmd/toml-decoder` reads all of standard input, passes the text to `toml.Decode`, and encodes the result as tagged JSON on standard output. This story establishes the module, the command boundary, the tagged-JSON encoder, and a stub `Decode`. The stub is replaced by the scalar parser in the next story.

## Modules

| Path | Owns | Allowed callers |
|---|---|---|
| `go.mod` | Module path, Go toolchain floor, and the absence of requirements | Go toolchain |
| `cmd/toml-decoder/` (package `main`) | Process startup, reading stdin, calling `toml.Decode`, encoding stdout, writing the stderr diagnostic, and the exit status | Process entry only; the only caller of `os.Exit` |
| `internal/toml/` (package `toml`) | The `Decode` entry point, the tagged value model, and the tagged-JSON encoder | `cmd/toml-decoder`, and tests inside `internal/toml` |

Persistence, configuration, file-store, and external-service boundaries do not exist in this product. No module reads configuration, opens a file, or makes a network call.

## Interfaces

- `toml.Decode(input string)` returns a tagged document value and an error. The returned value is an exported type in `internal/toml` that the encoder can serialize. In this story `Decode` returns a not-implemented error for every input.
- The command takes no arguments and no configuration. It reads all of stdin as text, calls `toml.Decode`, and encodes the result to stdout. On any error it writes the error message to stderr and exits with status 1. It writes nothing to stdout on error.
- The encoder is `internal/toml` code that turns the tagged document value into JSON. Its output rules are listed below.

## Tagged JSON Encoding

- A TOML table encodes as a JSON object. An empty table encodes as `{}`.
- A TOML array encodes as a JSON array. An empty array encodes as `[]`.
- Every TOML value encodes as an object with `type` and `value` keys. `value` is always a JSON string, including for integers, floats, and booleans.
- `type` is one of `string`, `integer`, `float`, `bool`, `datetime`, `datetime-local`, `date-local`, `time-local`.
- The package provides a test named `TestEncodeTaggedJSON` that covers an empty table, an empty array, a nested table, an array of scalars, and a scalar of each `type` value the encoder emits. The acceptance check runs this exact test name.

## Toolchain and Dependencies

- `go.mod` declares a module path of `github.com/owner/toml-decoder` and a `go` directive of `1.22`.
- `go.mod` declares no `require` directives.
- The standard library is the only permitted import: `encoding/json`, `io`, `os`, `fmt`, `strings`, `errors`.
- The module must build with `go build ./cmd/toml-decoder`.

## Programmatic Acceptance

=== AC architecture-gate ===
Intent: The module builds as a standard-library-only Go module with the decoder command boundary in place.
Suite: scoped
Requires: executable=go; scope=test

import subprocess
import sys

result = subprocess.run(
    ["sh", "sources/stage_contract.sh", "architecture"],
    capture_output=True,
    text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
=== END AC architecture-gate ===

=== AC go-module-declares-no-requirements ===
Intent: The module manifest names a Go toolchain of 1.22 or newer and declares no third-party requirements.

import re

with open("go.mod", encoding="utf-8") as stream:
    text = stream.read()
print(text)
assert re.search(r"^\s*require[\s(]", text, re.MULTILINE) is None
match = re.search(r"^go\s+(\d+)\.(\d+)", text, re.MULTILINE)
assert match is not None
assert (int(match.group(1)), int(match.group(2))) >= (1, 22)
=== END AC go-module-declares-no-requirements ===

=== AC tagged-json-encoder ===
Intent: The tagged-JSON encoder writes tables, arrays, and scalars in the required shape, including empty tables and empty arrays.
Requires: executable=go; scope=test

from drydock_go import run_test

result = run_test("./internal/toml", "TestEncodeTaggedJSON")
assert result.passed, (result.status, result.stdout, result.stderr)
=== END AC tagged-json-encoder ===

## User Acceptance

- None.

## Guardrails

- Import no third-party TOML module, including `github.com/BurntSushi/toml`, `github.com/pelletier/go-toml`, and `github.com/naoina/toml`.
- Declare no `require` directive in `go.mod`.
- The command accepts no arguments, flags, or configuration files.
- The `Decode` stub that returns a not-implemented error exists only until the scalar story. Later stories replace it and must not depend on it.
- Do not modify the protected paths in the build-write guardrail, the `sources/` scoring assets, or `sources/full_test.sh`.
