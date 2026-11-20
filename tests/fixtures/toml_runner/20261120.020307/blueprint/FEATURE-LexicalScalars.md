---
drydock_blueprint_id: 997787ca-156e-492c-b990-98009af859c8
drydock_core_id: 997787ca-156e-492c-b990-98009af859c8
---
# FEATURE: Lexical Scalars

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | Parses TOML booleans, integers, and floats into tagged values and replaces the Decode stub with the document parser core. |

## Purpose

This feature adds the document lexer and parser core to `internal/toml`. Each line of the form `key = value` whose value is a scalar is decoded into a tagged value. The key may be any bare key. This feature does not add string, quoted-key, table, array, or datetime parsing beyond what the scalar values require.

## Behavior

- Each key/value pair ends at a newline or end of input. Full-line and trailing `#` comments are accepted here; their boundary rules are owned by the lexical-boundaries feature.
- Booleans are exactly the lowercase tokens `true` and `false`. A boolean encodes with type `bool` and value `"true"` or `"false"`.
- Integers take an optional `+` or `-` sign on decimal form. Decimal forms have no leading zeros except the single value `0`; `+0` and `-0` are valid. An underscore is allowed only between two digits.
- The prefixes `0x` (hexadecimal, case-insensitive digits), `0o` (octal), and `0b` (binary) take no sign. Leading zeros after the prefix are allowed. No underscore may sit between a prefix and its first digit.
- An integer must fit the signed 64-bit range. Values outside that range are errors.
- An integer encodes with type `integer` and the decimal text of its exact value.
- A float has an integer part, then a fractional part and/or an exponent (`e` or `E`, an optional sign, and digits). A decimal point needs at least one digit on each side. Forms such as `.7`, `7.`, and `3.e+20` are errors. Underscores are allowed only between digits.
- The special values `inf`, `+inf`, `-inf`, `nan`, `+nan`, and `-nan` are accepted in lowercase only.
- A float encodes with type `float` and decimal text that round-trips the IEEE 754 binary64 value. Infinities and NaN are encoded in the representation the suite expects.

## Programmatic Acceptance

=== AC scalar-stage-gate ===
Intent: Boolean, integer, and float cases from the supplied conformance suite run through the scoped stage gate.
Suite: scoped

import subprocess
import sys

pattern = "valid/bool/**|valid/integer/**|valid/float/**|invalid/bool/**|invalid/integer/**|invalid/float/**"
result = subprocess.run(
    ["sh", "sources/stage_test.sh", pattern],
    capture_output=True,
    text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
=== END AC scalar-stage-gate ===

=== AC bool-tokens-decode ===
Intent: The boolean tokens true and false decode to boolean values carrying the same token text.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

def run(source):
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    return code, out, err

for token in ["true", "false"]:
    code, out, err = run("flag = " + token + "\n")
    assert code == 0, (token, code, out, err)
    assert json.loads(out) == {"flag": {"type": "bool", "value": token}}, token
=== END AC bool-tokens-decode ===

=== AC bool-rejects-non-tokens ===
Intent: Boolean spellings other than the lowercase tokens are refused without any output.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

def run(source):
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    return code, out, err

for token in ["True", "TRUE", "yes"]:
    code, out, err = run("flag = " + token + "\n")
    assert code == 1, (token, code, out, err)
    assert out == "", (token, out)
=== END AC bool-rejects-non-tokens ===

=== AC integer-forms-decode ===
Intent: Decimal, hexadecimal, octal, and binary integers with signs and underscores decode to the decimal text of their exact value.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

def run(source):
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    return code, out, err

tokens = [
    "+99", "42", "0", "-17", "+0", "-0", "1_000", "5_349_221", "53_49_221",
    "1_2_3_4_5", "0xDEADBEEF", "0xdeadbeef", "0xdead_beef", "0o01234567",
    "0o755", "0b11010110",
]
for token in tokens:
    code, out, err = run("value = " + token + "\n")
    assert code == 0, (token, code, out, err)
    expected_text = str(int(token, 0))
    assert json.loads(out) == {"value": {"type": "integer", "value": expected_text}}, token
=== END AC integer-forms-decode ===

=== AC integer-range-boundaries ===
Intent: Integers at the signed 64-bit limits decode exactly, and integers one step beyond either limit are refused.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

def run(source):
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    return code, out, err

low = -(1 << 63)
high = (1 << 63) - 1
for token in [str(high), str(low)]:
    code, out, err = run("value = " + token + "\n")
    assert code == 0, (token, code, out, err)
    assert json.loads(out) == {"value": {"type": "integer", "value": str(int(token))}}, token

for token in [str(high + 1), str(low - 1)]:
    code, out, err = run("value = " + token + "\n")
    assert code == 1, (token, code, out, err)
    assert out == "", (token, out)
=== END AC integer-range-boundaries ===

=== AC integer-malformed-rejects ===
Intent: Integers with leading zeros, misplaced underscores, misplaced signs on prefixed forms, or invalid digits are refused without any output.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

def run(source):
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    return code, out, err

for token in ["007", "1__2", "_1", "1_", "+0x1", "-0x1", "0x_1", "0x1_", "0o8", "0b2"]:
    code, out, err = run("value = " + token + "\n")
    assert code == 1, (token, code, out, err)
    assert out == "", (token, out)
=== END AC integer-malformed-rejects ===

=== AC float-forms-decode ===
Intent: Fractional, exponent, signed-zero, and underscore-separated floats decode to type float with a value that equals the source number.
Requires: executable=go; scope=test

import json
import math
import sys
from drydock_go import cli_runner

def run(source):
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    return code, out, err

tokens = [
    "+1.0", "3.1415", "-0.01", "5e+22", "1e06", "-2E-2", "6.626e-34",
    "224_617.445_991_228", "+0.0", "-0.0",
]
for token in tokens:
    code, out, err = run("value = " + token + "\n")
    assert code == 0, (token, code, out, err)
    decoded = json.loads(out)["value"]
    assert decoded["type"] == "float", token
    source_number = float(token.replace("_", ""))
    assert float(decoded["value"]) == source_number, token
    assert math.copysign(1.0, float(decoded["value"])) == math.copysign(1.0, source_number), token
=== END AC float-forms-decode ===

=== AC float-specials-decode ===
Intent: The lowercase special float values decode to type float, with positive and negative infinity and not-a-number preserved.
Requires: executable=go; scope=test

import json
import math
import sys
from drydock_go import cli_runner

def run(source):
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    return code, out, err

for token in ["inf", "+inf", "-inf", "nan", "+nan", "-nan"]:
    code, out, err = run("value = " + token + "\n")
    assert code == 0, (token, code, out, err)
    decoded = json.loads(out)["value"]
    assert decoded["type"] == "float", token
    if token.endswith("inf"):
        assert float(decoded["value"]) == float(token), token
    else:
        assert math.isnan(float(decoded["value"])), token
=== END AC float-specials-decode ===

=== AC float-malformed-rejects ===
Intent: Floats with a missing digit beside a decimal point, an incomplete exponent, misplaced underscores, or non-lowercase special spellings are refused without any output.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

def run(source):
    code, out, err = cli_runner(input=source)
    print(out)
    print(err, file=sys.stderr)
    return code, out, err

for token in [".7", "7.", "3.e+20", "1.e5", "1e", "1__0.0", "1.0_", "Inf", "NaN"]:
    code, out, err = run("value = " + token + "\n")
    assert code == 1, (token, code, out, err)
    assert out == "", (token, out)
=== END AC float-malformed-rejects ===

## User Acceptance

- None.

## Guardrails

- Do not add string, quoted-key, table, array, or datetime parsing in this feature.
- Do not import any third-party TOML module.
- Do not use floating-point rounding to change an integer's encoded text; the text is the exact value.
