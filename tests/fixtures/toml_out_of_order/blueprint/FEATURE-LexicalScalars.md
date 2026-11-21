---
drydock_blueprint_id: 1e88bd6c-4d31-4f34-a512-33e84b9ddf51
drydock_core_id: 1e88bd6c-4d31-4f34-a512-33e84b9ddf51
---
# FEATURE: Booleans, Integers, and Floats

| Field       | Value |
|-------------|-------|
| Version     | 20261121 V1 |
| Description | Decoding of boolean, integer, and float values, including prefixes, underscores, 64-bit range, binary64 floats, and special float tokens. |
| Depends On  | FEATURE-Strings.md |
| Provides    | boolean, integer, float decoding |
| Phase       | 1 |

## Purpose

Scalar values other than strings are decoded here and emitted as tagged `bool`, `integer`, and `float` values. Rules follow the Boolean, Integer, and Float sections of `sources/toml-v1.0.0.md`.

## Status

Planned. Built in the `parser-lexical-scalars` story.

## Trigger

The value parser encounters a token that is not a string, array, inline table, or datetime and begins with a sign, digit, `t`, `f`, `i`, or `n`.

## Sequence

1. Lex the token: `true` or `false`, a special float (`inf`, `nan`), a prefixed integer, a decimal integer, or a float.
2. Validate against the rules below.
3. Return the tagged value.

## Booleans

- Exactly `true` or `false`, lowercase.
- `True`, `TRUE`, and other spellings are rejected.

## Integers

- Decimal: optional `+` or `-`, then digits. Leading zeros are not allowed, except for the single digit zero. `+0`, `-0`, and `0` are valid and encode as `0`.
- Underscores: allowed only between two digits. Not leading, trailing, doubled, or adjacent to a prefix, sign, or decimal point.
- Prefixes: `0x` (hexadecimal, digits case-insensitive), `0o` (octal), and `0b` (binary). Prefixes are lowercase only. Prefixed values take no sign. Leading zeros are allowed after the prefix. An underscore may not sit between the prefix and the first digit.
- Range: every integer value must lie within −2^63 through 2^63 − 1. Values outside that range are rejected, including prefixed values above 2^63 − 1.
- Encoding: `value` is the base-10 decimal of the integer. `0xDEADBEEF` encodes as the decimal string of 3735928559.

## Floats

- Binary64 values, parsed with correct rounding.
- Form: an integer part under the decimal integer rules, followed by a fractional part, an exponent part, or both. A fractional part is a `.` with at least one digit on each side. An exponent part is `e` or `E`, an optional sign, and one or more digits; leading zeros are allowed in the exponent.
- Underscores follow the integer rules and are allowed between digits in either part.
- Special values, lowercase only: `inf`, `+inf`, `-inf`, `nan`, `+nan`, `-nan`.
- Encoding: `value` is the shortest decimal string that round-trips to the same binary64 value. Infinity and NaN encode as stated in FEATURE-DecoderContract.md. The sign of a NaN is not preserved.
- A finite decimal literal that rounds to infinity is rejected. Underflow to zero is accepted.

## Reads

- Value tokens from the decoder input.

## Writes

- Boolean, integer, and float values in the decoded tree.

## Programmatic Acceptance

=== AC sc-bool ===
Intent: The two lowercase boolean tokens decode to tagged bool values, and a capitalized spelling is rejected.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
EXIT_FAILURE = 1
key = "a"
for text in ("true", "false"):
    source = key + " = " + text + "\n"
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(text, out)
    print(err, file=sys.stderr)
    assert code == EXIT_OK, (text, code, out, err)
    assert json.loads(out) == {key: {"type": "bool", "value": text}}, (text, out)
source = key + " = True\n"
code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
print(out)
print(err, file=sys.stderr)
assert code == EXIT_FAILURE, (code, out, err)
assert out == "", out
=== END AC sc-bool ===

=== AC sc-integer-forms ===
Intent: Signed, underscored, hexadecimal, octal, and binary integers decode to the decimal string of their value.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "a"
cases = [
    ("+99", 99),
    ("0", 0),
    ("-0", 0),
    ("+0", 0),
    ("-17", -17),
    ("1_000", 1000),
    ("1_2_3_4_5", 12345),
    ("0xDEADBEEF", 0xDEADBEEF),
    ("0xdead_beef", 0xDEADBEEF),
    ("0o755", 0o755),
    ("0b11010110", 0b11010110),
]
for text, number in cases:
    source = key + " = " + text + "\n"
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(text, out)
    print(err, file=sys.stderr)
    assert code == EXIT_OK, (text, code, out, err)
    assert json.loads(out) == {key: {"type": "integer", "value": str(number)}}, (text, out)
=== END AC sc-integer-forms ===

=== AC sc-integer-range ===
Intent: Integers at the signed 64-bit bounds decode losslessly, and integers outside that range are rejected.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
EXIT_FAILURE = 1
key = "a"
maximum = 2 ** 63 - 1
minimum = -(2 ** 63)
for number in (maximum, minimum):
    source = key + " = " + str(number) + "\n"
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(out)
    print(err, file=sys.stderr)
    assert code == EXIT_OK, (number, code, out, err)
    assert json.loads(out) == {key: {"type": "integer", "value": str(number)}}, (number, out)
for source in [
    key + " = " + str(2 ** 63) + "\n",
    key + " = " + str(-(2 ** 63) - 1) + "\n",
    key + " = 0x8000000000000000\n",
]:
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(repr(source), out)
    print(err, file=sys.stderr)
    assert code == EXIT_FAILURE, (source, code, out, err)
    assert out == "", (source, out)
=== END AC sc-integer-range ===

=== AC sc-integer-invalid ===
Intent: Integers with leading zeros, misplaced underscores, misplaced signs, bad prefixes, or invalid digits are rejected.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

EXIT_FAILURE = 1
for text in ["01", "+0x1", "0X1F", "1__0", "_1", "1_", "0x_1", "0o", "0b2", "1-0", "0xG", "-0x1"]:
    source = "a = " + text + "\n"
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(text, out)
    print(err, file=sys.stderr)
    assert code == EXIT_FAILURE, (text, code, out, err)
    assert out == "", (text, out)
=== END AC sc-integer-invalid ===

=== AC sc-float-forms ===
Intent: Fractional, exponent, signed, and underscored floats decode to the binary64 value their decimal text denotes.
Requires: executable=go; scope=test

import json
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "a"
cases = [
    ("+1.0", 1.0),
    ("3.1415", 3.1415),
    ("-0.01", -0.01),
    ("5e+22", 5e22),
    ("1e06", 1e6),
    ("-2E-2", -2e-2),
    ("6.626e-34", 6.626e-34),
    ("224_617.445_991_228", 224617.445991228),
]
for text, number in cases:
    source = key + " = " + text + "\n"
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(text, out)
    print(err, file=sys.stderr)
    assert code == EXIT_OK, (text, code, out, err)
    decoded = json.loads(out)[key]
    assert decoded["type"] == "float", (text, decoded)
    assert float(decoded["value"]) == number, (text, decoded)
=== END AC sc-float-forms ===

=== AC sc-float-special ===
Intent: The special float tokens decode to infinity or NaN with the sign the token names.
Requires: executable=go; scope=test

import json
import math
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "a"
cases = [
    ("inf", math.inf),
    ("+inf", math.inf),
    ("-inf", -math.inf),
    ("nan", math.nan),
    ("+nan", math.nan),
    ("-nan", math.nan),
]
for text, number in cases:
    source = key + " = " + text + "\n"
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(text, out)
    print(err, file=sys.stderr)
    assert code == EXIT_OK, (text, code, out, err)
    decoded = json.loads(out)[key]
    assert decoded["type"] == "float", (text, decoded)
    value = float(decoded["value"])
    if math.isnan(number):
        assert math.isnan(value), (text, decoded)
    else:
        assert value == number, (text, decoded)
=== END AC sc-float-special ===

=== AC sc-float-signed-zero ===
Intent: Negative zero keeps its sign, and positive zero has no sign.
Requires: executable=go; scope=test

import json
import math
import sys
from drydock_go import cli_runner

EXIT_OK = 0
key = "a"
for text, sign in [("-0.0", -1.0), ("+0.0", 1.0)]:
    source = key + " = " + text + "\n"
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(text, out)
    print(err, file=sys.stderr)
    assert code == EXIT_OK, (text, code, out, err)
    value = float(json.loads(out)[key]["value"])
    assert value == 0.0, (text, out)
    assert math.copysign(1.0, value) == sign, (text, out)
=== END AC sc-float-signed-zero ===

=== AC sc-float-invalid ===
Intent: Floats with a missing digit beside the decimal point, a missing exponent digit, hex form, leading zeros, bad underscores, or an out-of-range magnitude are rejected.
Requires: executable=go; scope=test

import sys
from drydock_go import cli_runner

EXIT_FAILURE = 1
for text in [".7", "7.", "3.e+20", "1e", "1.0e", "1.0e+", "0x1.0", "01.0", "1__0.0", "1._0", "1_.0", "1.0_", "inf1", "1e400"]:
    source = "a = " + text + "\n"
    code, out, err = cli_runner(input=source, package="./cmd/toml-decoder")
    print(text, out)
    print(err, file=sys.stderr)
    assert code == EXIT_FAILURE, (text, code, out, err)
    assert out == "", (text, out)
=== END AC sc-float-invalid ===

=== AC parser-lexical-scalars-slice ===
Intent: The boolean, integer, and float cases this story owns pass in the supplied toml-test suite.
Suite: scoped
Requires: executable=go; scope=test

import subprocess
import sys

result = subprocess.run(
    [
        "sh",
        "sources/stage_test.sh",
        "valid/bool/**,valid/integer/**,valid/float/**,invalid/bool/**,invalid/integer/**,invalid/float/**",
    ],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0, result.returncode
=== END AC parser-lexical-scalars-slice ===

## User Acceptance

- None.

## Guardrails

- Float decoding uses the standard library's correctly rounded parser at 64-bit width. No hand-written rounding.
- Integers are never converted through binary64. Values stay exact within the 64-bit range.
- Special float tokens are lowercase only.
- Prefixes `0x`, `0o`, and `0b` are lowercase only.
