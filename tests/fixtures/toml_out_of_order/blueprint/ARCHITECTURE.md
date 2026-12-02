---
drydock_blueprint_id: 0d8f1415-3d4e-46c3-979f-2f39d668da5e
drydock_core_id: 0d8f1415-3d4e-46c3-979f-2f39d668da5e
---
# ARCHITECTURE: Toml

| Field       | Value |
|-------------|-------|
| Version     | 20261121 V1 |
| Description | Standard-library-only Go module with the cmd/toml-decoder command and the internal/toml parser package. |
| Depends On  | — |
| Provides    | go module layout, cmd/toml-decoder build |
| Phase       | 1 |

## Purpose

The deliverable is one Go module that builds a single CLI binary, `toml-decoder`. The binary reads a TOML 1.0.0 document from standard input and writes its tagged JSON form to standard output. The parser is written from `sources/toml-v1.0.0.md` and uses only the Go standard library.

## Modules

| Path | Package | Kind | Responsibility |
|---|---|---|---|
| `go.mod` | module `github.com/owner/toml-decoder` | module | Declares the module path and the Go toolchain floor. Declares no `require` directives. |
| `cmd/toml-decoder/` | `main` | command | Process startup: read stdin, call `toml.Decode`, encode tagged JSON, set the exit status. Only `main` calls `os.Exit`. |
| `internal/toml/` | `toml` | library | The TOML 1.0.0 parser and the tagged value model. Not importable outside this module. |

## Toolchain

- Go 1.22 or newer. The `go` directive in `go.mod` states the minimum.
- Standard-library packages only. The permitted set is the one named in `sources/INSTRUCTIONS.md`.
- No vendored toolchain. No launcher under `bin/` is required by this boundary.

## Interfaces

- `cmd/toml-decoder` calls `internal/toml.Decode(input string) (any, error)`. The returned value marshals with `encoding/json` into the tagged form defined in FEATURE-DecoderContract.md.
- `Decode` receives the complete stdin contents. It validates UTF-8 before parsing (FEATURE-LexicalBoundaries.md).
- The package boundary is `internal/toml`. Parser internals are not exported beyond `Decode` and the tagged value model.

## Build and Layout Rules

- `go build ./cmd/toml-decoder` produces the executable `toml-decoder`.
- The module contains one `main` package. Application packages live under `internal/`.
- `*_test.go` files may sit beside packages. The acceptance gate runs the built executable, not `go run`.

## Module Ownership

| Boundary | Owner | Low-level access |
|---|---|---|
| Persistence | None. The program has no persistent state. | None |
| Configuration | None. The binary reads no configuration files and no environment. | None |
| File store | None. The binary performs no file I/O beyond stdin, stdout, and stderr. | None |
| External service | None. The binary makes no network calls. | None |

## Deployment

A CLI binary built with `go build`. No server, daemon, or container.

## Programmatic Acceptance

=== AC arch-go-mod ===
Intent: The module declares a Go toolchain of at least 1.22, a module path, and no required third-party dependency.

import re
from pathlib import Path

text = Path("go.mod").read_text(encoding="utf-8")
print(text)
minimum = (1, 22)
assert re.search(r"^module\s+\S+", text, re.M) is not None, text
go_match = re.search(r"^go\s+(\d+)\.(\d+)", text, re.M)
assert go_match is not None, text
assert (int(go_match.group(1)), int(go_match.group(2))) >= minimum, text
assert re.search(r"^\s*require\b", text, re.M) is None, text
=== END AC arch-go-mod ===

=== AC arch-main-package ===
Intent: The command boundary is a main package at cmd/toml-decoder.
Requires: executable=go; scope=test

import subprocess
import sys

result = subprocess.run(
    ["go", "list", "-f", "{{.Name}}", "./cmd/toml-decoder"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0, result.returncode
assert result.stdout.strip() == "main", result.stdout
=== END AC arch-main-package ===

=== AC arch-gate ===
Intent: The architecture boundary builds the decoder command using the standard library alone.
Requires: executable=go; scope=test

import subprocess
import sys

result = subprocess.run(
    ["sh", "sources/stage_contract.sh", "architecture"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0, result.returncode
=== END AC arch-gate ===

## User Acceptance

- None.

## Guardrails

- `go.mod` declares no `require` directive, including block form.
- No third-party TOML module or any other third-party module is imported (`BurntSushi/toml`, `pelletier/go-toml`, `naoina/toml`, and others).
- The program takes no arguments, reads no configuration files, and produces no side effects beyond stdout and stderr.
- Only `cmd/toml-decoder`'s `main` calls `os.Exit`.
- The scoring entry point and harness under `sources/` are read-only and are never edited.
