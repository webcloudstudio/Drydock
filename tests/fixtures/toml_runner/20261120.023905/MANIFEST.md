# MANIFEST: toml
updated:     2026-11-20T02:42:13+00:00
state:       approved
blocks:      10

applied_specs: |
  ARCHITECTURE.md sha256=94590f70bb0d598a5135877679b48384caaf35a8457efb1999477d4b21949024 commit=25f6cfe7a2d36b96fd593d75f2f2b0afa6284881 applied_by=block-1 applied_at=2026-11-20T02:45:02+00:00 build_sha256=f5ce8a70a747b63fc8469eb0425933ba219b202dcbe6f9ef35dd03abbd79186f

## story 1: Standard-library Go module with the decoder command boundary and a parser entry stub.
id:           architecture
evidence: evidence/block-1.md
summary:      Standard-library Go module with the decoder command boundary and a parser entry stub.
type:         foundational
kind:         capability
phase:        1
block:        1
implements:   ARCHITECTURE.md
instructions: |
  Create go.mod with the module path and a Go 1.22+ toolchain line and no require directives.
  Create cmd/toml-decoder/main.go as a package main that reads stdin and delegates to internal/toml.Decode.
  Create internal/toml with a Decode(string) function that returns a tagged value tree and an error.
  The module must build with the standard library only.
stack:        common.md, go.md
stack_mode:   builder
size:         13058
provides:     toml.Decode
acceptance:   no
state: closed/verified

## story 2: Parse booleans, integers, and floats, and emit their tagged values with minimal top-level table output.
id: parser-lexical-scalars
finding: step block-2 failed: d21e10cd-b634-54fe-b4d5-93bfefcd2aac, 9858adf1-39c8-50c7-ad7d-ce547f4c347d, 25466c67-f0e8-54a8-997f-a6593b53cb9c
evidence: evidence/block-2.md
summary: Parse booleans, integers, and floats, and emit their tagged values with minimal top-level table output.
type: service
kind: capability
phase: 1
block: 2
implements: FEATURE-Lexical-Scalars.md
covers: SCL-001, SCL-002, SCL-003, SCL-004, SCL-005
accepts: st-001
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 7701
consumes: toml.Decode
instructions: |
  Implement scalar value parsing in internal/toml per the TOML 1.0.0 specification sections Boolean, Integer, and Float.
  Emit each value as {"type": ..., "value": "<string>"} with the value always a JSON string.
  Emit the minimal top-level object needed for scalar key/value pairs so the scalar slice can run through the decoder.
  Reject integers outside the signed 64-bit range and reject any other spelling of booleans, integers, or floats.
  Scalar stories run only the scoped stage_test.sh slices for valid/integer, valid/float, valid/bool and their invalid counterparts.
acceptance: yes
depends: architecture
state: closed/failed

## story 3: Complete the stdin, tagged JSON, diagnostic-stream, and exit-status contract, including table and array emission.
id: decoder-contract
summary: Complete the stdin, tagged JSON, diagnostic-stream, and exit-status contract, including table and array emission.
type: service
kind: capability
phase: 1
block: 3
implements: FEATURE-Decoder-Contract.md
covers: ARCH-001, ARCH-002, ARCH-003
accepts: st-001
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 7020
consumes: toml.Decode
instructions: |
  Wire cmd/toml-decoder so that valid input writes tagged JSON to stdout and exits 0 with an empty stderr.
  Invalid input writes a non-empty diagnostic to stderr, writes nothing to stdout, and exits 1.
  Emit TOML tables as JSON objects, empty tables as {}, arrays as JSON arrays, and empty arrays as [].
  Run the decoder gate with stage_contract.sh decoder.
acceptance: yes
depends: architecture, parser-lexical-scalars
state: pending

## story 4: Comments, whitespace, newline handling, control-character rejection, and UTF-8 validation.
id: parser-lexical-boundaries
summary: Comments, whitespace, newline handling, control-character rejection, and UTF-8 validation.
type: service
kind: capability
phase: 1
block: 4
implements: FEATURE-Lexical-Boundaries.md
covers: LEX-001, LEX-002
accepts: st-001
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 7058
consumes: toml.Decode
instructions: |
  Treat # as a comment start outside strings, with tab and space as whitespace and LF and CRLF as newlines.
  Reject disallowed control characters in comments and strings and reject input that is not valid UTF-8.
  Run the scoped slice valid/comment, invalid/control, invalid/encoding via stage_test.sh.
acceptance: yes
depends: decoder-contract
state: pending

## story 5: Basic, multi-line basic, literal, and multi-line literal strings with their escape and trimming rules.
id: parser-strings
summary: Basic, multi-line basic, literal, and multi-line literal strings with their escape and trimming rules.
type: service
kind: capability
phase: 1
block: 5
implements: FEATURE-Strings.md
covers: STR-001, STR-002, STR-003, STR-004
accepts: st-001
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 7132
consumes: toml.Decode
instructions: |
  Decode basic string escapes \b \t \n \f \r \" \\ \uXXXX \UXXXXXXXX and reject any other escape.
  Apply the multi-line basic rules: trim the opening newline, honor the line-ending backslash, and enforce quote placement.
  Literal strings are verbatim and single-line. Multi-line literal strings are verbatim, trim the opening newline, and reject three or more consecutive single quotes.
  Run the scoped slice valid/string and invalid/string via stage_test.sh.
acceptance: yes
depends: parser-lexical-boundaries
state: pending

## story 6: Bare, quoted, and dotted keys, key/value pair termination, and key-redefinition rules.
id: parser-keys
summary: Bare, quoted, and dotted keys, key/value pair termination, and key-redefinition rules.
type: service
kind: capability
phase: 1
block: 6
implements: FEATURE-Keys.md
covers: KEY-001, KEY-002, LEX-003
accepts: st-001
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 7561
consumes: toml.Decode
instructions: |
  Accept bare keys over A-Za-z0-9_- and quoted keys that follow string rules, including the empty quoted key.
  Dotted keys create implicit tables. Redefining a defined key, including through dotted keys, is rejected. An integer cannot become a table.
  Each key/value pair must be followed by a newline or EOF.
  Run the scoped slice valid/key and invalid/key via stage_test.sh.
acceptance: yes
depends: parser-strings
state: pending

## story 7: Standard table headers, implicit super-tables, arrays of tables, and table-versus-array conflicts.
id: parser-tables
summary: Standard table headers, implicit super-tables, arrays of tables, and table-versus-array conflicts.
type: service
kind: capability
phase: 1
block: 7
implements: FEATURE-Tables.md
covers: TBL-001, TBL-002, TBL-003, TBL-004
accepts: st-001
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 8217
consumes: toml.Decode
instructions: |
  Implement [a.b.c] headers with implicit parents, empty tables, and super-tables defined later.
  Reject redefinition via a header or dotted key, but allow sub-tables inside dotted-key tables.
  Implement [[name]] arrays of tables, attach nested arrays to the most recent element, and reject appending to a static array.
  Reject table/array name conflicts and child headers under an array element that is not yet defined.
  Run the scoped slice valid/table, valid/array-of-tables if present, and invalid/table via stage_test.sh.
acceptance: yes
depends: parser-keys
state: pending

## story 8: Arrays with mixed types and nesting, inline tables, and inline-table closure.
id: parser-arrays-inline
summary: Arrays with mixed types and nesting, inline tables, and inline-table closure.
type: service
kind: capability
phase: 1
block: 8
implements: FEATURE-Arrays-Inline.md
covers: ARR-001, ARR-002, ARR-003
accepts: st-001
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 7741
consumes: toml.Decode
instructions: |
  Decode arrays of mixed types and nested arrays, ignoring whitespace and newlines, and allowing a trailing comma.
  Decode single-line inline tables with no trailing comma and no newline between braces.
  Reject keys added to an inline table outside its braces or after its definition.
  Run the scoped slice valid/array, valid/inline-table, invalid/array, invalid/inline-table via stage_test.sh.
acceptance: yes
depends: parser-tables
state: pending

## story 9: Offset, local date-time, local date, and local time values with millisecond precision and truncation.
id: parser-datetimes
summary: Offset, local date-time, local date, and local time values with millisecond precision and truncation.
type: service
kind: capability
phase: 1
block: 9
implements: FEATURE-Datetimes.md
covers: DT-001, DT-002
accepts: st-001
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 7855
consumes: toml.Decode
instructions: |
  Decode RFC 3339 offset date-times with a T or space delimiter, typed as datetime. Truncate fractional seconds beyond millisecond precision without rounding.
  Decode local date-time, local date, and local time as datetime-local, date-local, and time-local.
  Run the scoped slice valid/datetime, invalid/datetime, invalid/local-date, invalid/local-datetime, invalid/local-time via stage_test.sh.
acceptance: yes
depends: parser-arrays-inline
state: pending

## story 10: Run the complete unfiltered toml-test suite through the supplied scoring entry point.
id: conformance
summary: Run the complete unfiltered toml-test suite through the supplied scoring entry point.
type: feature
kind: test harness
phase: 1
block: 10
implements: FEATURE-Conformance.md
covers: CONF-001
accepts: st-001
context: ARCHITECTURE_compact.md
stack: common.md
stack_mode: consumer
size: 8337
instructions: |
  This is the terminal story. It runs sh sources/full_test.sh unfiltered with Suite: full and requires exit status 0.
  It assembles the complete decoder and gates the whole conformance corpus.
acceptance: yes
depends: parser-lexical-scalars, decoder-contract, parser-lexical-boundaries, parser-strings, parser-keys, parser-tables, parser-arrays-inline, parser-datetimes
state: pending
