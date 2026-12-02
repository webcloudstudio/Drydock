---
drydock_blueprint_id: e260b88a-5387-4a79-952c-4657595b5c67
drydock_core_id: e260b88a-5387-4a79-952c-4657595b5c67
---
# FEATURE: Datetimes

| Field       | Value |
|-------------|-------|
| Version     | 20261119 V1 |
| Description | Offset date-times, local date-times, local dates, and local times, with millisecond truncation and calendar and clock validation. |

## Purpose

Parse the four TOML date and time forms into tagged values, keep fractional seconds to millisecond
precision by truncation, and reject calendar and clock values out of range.

## Behavior

- An offset date-time follows RFC 3339: date, `T` or a single space, time, then `Z` or a numeric offset. It encodes as RFC 3339 with its offset.
- A local date-time omits the offset and encodes as RFC 3339 without an offset.
- A local date is `YYYY-MM-DD` and encodes as the date part. A local time is `HH:MM:SS` with optional fractional seconds and encodes as the time part.
- Fractional seconds are kept to millisecond precision. Further digits are truncated, not rounded.
- Month, day for the month (including leap years), hour, minute, and second are validated. Second 60 is accepted as a leap second. Out-of-range values are rejected.

## Programmatic Acceptance

=== AC datetime-offset-forms ===
Intent: Offset date-times with a Z suffix, a numeric offset, or a space delimiter encode as RFC 3339 with their offset.

import json
from drydock_go import cli_runner

odt1_text = "1979-05-27T07:32:00Z"
odt2_text = "1979-05-27T00:32:00-07:00"
odt4_text = "1979-05-27 07:32:00Z"
source = f'odt1 = {odt1_text}\nodt2 = {odt2_text}\nodt4 = {odt4_text}\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert decoded["odt1"] == {"type": "datetime", "value": odt1_text}
assert decoded["odt2"] == {"type": "datetime", "value": odt2_text}
assert decoded["odt4"] == {"type": "datetime", "value": "1979-05-27T07:32:00Z"}
=== END AC datetime-offset-forms ===

=== AC datetime-fraction-truncated ===
Intent: Fractional seconds beyond millisecond precision are truncated rather than rounded in offset and local times.

import json
from drydock_go import cli_runner

source = 'odt3 = 1979-05-27T00:32:00.999999-07:00\nlt2 = 00:32:00.999999\n'
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert decoded["odt3"] == {"type": "datetime", "value": "1979-05-27T00:32:00.999-07:00"}
assert decoded["lt2"] == {"type": "time-local", "value": "00:32:00.999"}
=== END AC datetime-fraction-truncated ===

=== AC datetime-local-forms ===
Intent: Local date-times, local dates, and local times encode without an offset as their date or time part.

import json
from drydock_go import cli_runner

source = (
    'ldt1 = 1979-05-27T07:32:00\n'
    'ldt2 = 1979-05-27T00:32:00.999999\n'
    'ld1 = 1979-05-27\n'
    'lt1 = 07:32:00\n'
)
code, out, err = cli_runner(input=source)
print(out)
print(err)
assert code == 0, (code, out, err)
decoded = json.loads(out)
assert decoded["ldt1"] == {"type": "datetime-local", "value": "1979-05-27T07:32:00"}
assert decoded["ldt2"] == {"type": "datetime-local", "value": "1979-05-27T00:32:00.999"}
assert decoded["ld1"] == {"type": "date-local", "value": "1979-05-27"}
assert decoded["lt1"] == {"type": "time-local", "value": "07:32:00"}
=== END AC datetime-local-forms ===

=== AC datetime-calendar-clock-validation ===
Intent: Valid leap days and leap second 60 are accepted, and out-of-range calendar and clock values are rejected.

from drydock_go import cli_runner

code, out, err = cli_runner(input="d = 2024-02-29\nlt = 23:59:60\n")
print(out)
print(err)
assert code == 0, (code, out, err)

import json
decoded = json.loads(out)
assert decoded["d"] == {"type": "date-local", "value": "2024-02-29"}
assert decoded["lt"] == {"type": "time-local", "value": "23:59:60"}

rejected = [
    'd = 1979-02-30\n',
    'd = 1979-13-01\n',
    'lt = 24:00:00\n',
    'lt = 07:60:00\n',
]
for source in rejected:
    code, out, err = cli_runner(input=source)
    print(out)
    print(err)
    assert code == 1, (source, code, err)
=== END AC datetime-calendar-clock-validation ===

=== AC datetimes-stage-slice ===
Intent: The parser passes the conformance cases for offset, local, and invalid date and time forms.
Suite: scoped

import subprocess

result = subprocess.run(
    ["sh", "sources/stage_test.sh",
     "valid/datetime/**|invalid/datetime/**|invalid/local-date/**|invalid/local-datetime/**|invalid/local-time/**"],
    capture_output=True, text=True,
)
print(result.stdout)
print(result.stderr)
assert result.returncode == 0, result.returncode
=== END AC datetimes-stage-slice ===

## User Acceptance

- None.

## Guardrails

- Never import a third-party TOML module, including a date or time library that changes the encoded form.
- Never filter, skip, or reinterpret a conformance case.
- Truncate fractional seconds; never round them.
