---
drydock_blueprint_id: aa06b1c2-14ba-4074-bab1-d5f6b1e70f27
drydock_core_id: aa06b1c2-14ba-4074-bab1-d5f6b1e70f27
---
# FEATURE: Datetimes

| Field       | Value |
|-------------|-------|
| Version     | 20261120 V1 |
| Description | Offset date-time, local date-time, local date, and local time values with millisecond precision and truncation for the TOML 1.0.0 decoder. |
| Phase       | 1 |

## Purpose

Decode TOML date and time values into the tagged JSON contract defined by `ARCHITECTURE.md`, with the type tokens `datetime`, `datetime-local`, `date-local`, and `time-local`, and reject malformed date and time forms.

## Behavior

- Offset date-times follow RFC 3339 with a `T` or a space as the date/time delimiter. They encode as type `datetime` in RFC 3339 form.
- Fractional seconds beyond millisecond precision are truncated, never rounded.
- Local date-times, local dates, and local times omit the offset. They encode as `datetime-local`, `date-local`, and `time-local`.
- Invalid input exits 1 with a diagnostic on stderr and no stdout.

Source: `sources/toml-v1.0.0.md` (Offset Date-Time, Local Date-Time, Local Date, Local Time).

## Dependencies

Consumes `toml.Decode`. Depends on the array and inline-table rules in `FEATURE-Arrays-Inline.md`.

## Programmatic Acceptance

=== AC datetimes-slice ===
Intent: The offset and local date and time cases owned by the datetimes story decode or reject as the authoritative suite requires.
Suite: scoped

import subprocess
import sys

result = subprocess.run(
    ["sh", "sources/stage_test.sh", "valid/datetime/**|invalid/datetime/**|invalid/local-date/**|invalid/local-datetime/**|invalid/local-time/**"],
    capture_output=True,
    text=True,
)
print(result.stdout)
print(result.stderr, file=sys.stderr)
assert result.returncode == 0
=== END AC datetimes-slice ===

=== AC datetimes-offset-truncated-not-rounded ===
Intent: Fractional seconds beyond millisecond precision are truncated, so the offset date-time keeps the first three fractional digits.

import json
from drydock_go import cli_runner

base = "1979-05-27T00:32:00"
fraction = "9999999"
offset = "-07:00"
source = f"odt = {base}.{fraction}{offset}\n"
expected = f"{base}.{fraction[:3]}{offset}"
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
node = json.loads(out)["odt"]
assert node["type"] == "datetime"
assert node["value"] == expected
=== END AC datetimes-offset-truncated-not-rounded ===

=== AC datetimes-offset-space-delimiter ===
Intent: An offset date-time written with a space delimiter decodes to the same instant as the T-delimited form.

import json
from datetime import datetime, timezone
from drydock_go import cli_runner

source = "odt4 = 1979-05-27 07:32:00Z\n"
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
node = json.loads(out)["odt4"]
assert node["type"] == "datetime"
instant = datetime.fromisoformat(node["value"].replace("Z", "+00:00").replace(" ", "T"))
assert instant == datetime(1979, 5, 27, 7, 32, 0, tzinfo=timezone.utc)
=== END AC datetimes-offset-space-delimiter ===

=== AC datetimes-local-datetime ===
Intent: A local date-time without an offset decodes with the local date-time type and keeps its written value.

import json
from drydock_go import cli_runner

ldt_text = "1979-05-27T07:32:00"
source = f"ldt1 = {ldt_text}\n"
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
node = json.loads(out)["ldt1"]
assert node == {"type": "datetime-local", "value": ldt_text}
=== END AC datetimes-local-datetime ===

=== AC datetimes-local-date ===
Intent: A local date decodes with the local date type and keeps its written value.

import json
from drydock_go import cli_runner

ld_text = "1979-05-27"
source = f"ld1 = {ld_text}\n"
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
node = json.loads(out)["ld1"]
assert node == {"type": "date-local", "value": ld_text}
=== END AC datetimes-local-date ===

=== AC datetimes-local-time ===
Intent: A local time decodes with the local time type and keeps its written value.

import json
from drydock_go import cli_runner

lt_text = "07:32:00"
source = f"lt1 = {lt_text}\n"
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
node = json.loads(out)["lt1"]
assert node == {"type": "time-local", "value": lt_text}
=== END AC datetimes-local-time ===

## User Acceptance

- None.

## Guardrails

- Never import a third-party TOML module.
- Never filter, skip, or reinterpret conformance cases to make this slice pass.
- Truncate fractional seconds beyond millisecond precision; never round them. Reject malformed date and time forms with a non-zero exit status and a diagnostic on stderr.
- Never assert a conformance case count.
