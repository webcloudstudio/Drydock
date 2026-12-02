# MANIFEST: toml
updated:     2026-11-21T01:36:34+00:00
state:       approved
blocks:      10
planning_feedback:(none)

applied_specs: |
  ARCHITECTURE.md sha256=5403e9c9eeb666ec46e63b07bb71d5e4ad790ad1db1354b7f788dba446c12140 commit=9857cf47006d945db9bd824755846ea1ebd5e68f applied_by=block-1 applied_at=2026-11-21T01:39:02+00:00 build_sha256=69e45fbce14d40f4a7e7127d303a98791ed7aad78743278e67cd033895e5a709

## story 1: Standard-library-only Go module and cmd/toml-decoder command boundary.
id:           architecture
evidence: evidence/block-1.md
summary:      Standard-library-only Go module and cmd/toml-decoder command boundary.
type:         foundational
kind:         capability
phase:        1
block:        1
implements:   ARCHITECTURE.md
instructions: |
  Create go.mod with no require directives and the cmd/toml-decoder main package
  skeleton. Establish the internal/toml package boundary. Build with the standard
  library only.
stack:        go.md, common.md
stack_mode:   builder
size:         13407
provides:     go module layout, cmd/toml-decoder build
acceptance:   yes
state: closed/verified

## story 2: Stdin, tagged JSON, diagnostic-stream, and exit-status contract.
id: decoder-contract
finding: governed acceptance failed: decoder-contract: AssertionError: (1, '', 'toml-decoder: decode: parser not built: TOML grammar is provided by a later build block\n')
evidence: evidence/block-2.md
summary: Stdin, tagged JSON, diagnostic-stream, and exit-status contract.
type: service
kind: capability
phase: 1
block: 2
implements: FEATURE-DecoderContract.md
covers: AN-DECODER-CONTRACT
context: ARCHITECTURE_compact.md
stack: go.md, common.md
stack_mode: consumer
size: 11027
provides: toml-decoder stdin/stdout/stderr/exit contract, tagged JSON encoder
consumes: toml.Decode
instructions: |
  Read all of stdin, delegate to internal/toml Decode, encode tagged JSON to stdout,
  write diagnostics to stderr and exit non-zero on failure. Valid input exits 0 with
  empty stderr. Invalid input writes nothing to stdout.
acceptance: yes
depends: architecture
state: closed/failed

## story 3: TOML string forms: basic, multi-line basic, literal, multi-line literal.
id: parser-strings
summary: TOML string forms: basic, multi-line basic, literal, multi-line literal.
type: feature
kind: capability
phase: 1
block: 3
implements: FEATURE-Strings.md
covers: AN-STRINGS
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 11587
provides: string value decoding
consumes: toml value encoder
instructions: |
  Implement the four string forms, escape rules, line-ending backslash trimming,
  and the leading-newline trimming for multi-line forms. Reject reserved escapes
  and control characters.
acceptance: yes
depends: decoder-contract
state: pending

## story 4: Booleans, integers, and floats.
id: parser-lexical-scalars
summary: Booleans, integers, and floats.
type: feature
kind: capability
phase: 1
block: 4
implements: FEATURE-LexicalScalars.md
covers: AN-SCALARS
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 10469
provides: boolean, integer, float decoding
consumes: toml value encoder
instructions: |
  Decode booleans, signed/prefixed/underscored integers within signed 64-bit range,
  and binary64 floats including inf and nan. Reject malformed numbers.
acceptance: yes
depends: parser-strings
state: pending

## story 5: Comments, control characters, and UTF-8 encoding rules.
id: parser-lexical-boundaries
summary: Comments, control characters, and UTF-8 encoding rules.
type: feature
kind: capability
phase: 1
block: 5
implements: FEATURE-LexicalBoundaries.md
covers: AN-BOUNDARIES
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 10244
provides: comment handling, control-character and UTF-8 rejection
consumes: string and scalar decoding
instructions: |
  Handle comments and whitespace. Reject forbidden control characters and invalid
  UTF-8 in every context that forbids them.
acceptance: yes
depends: parser-lexical-scalars
state: pending

## story 6: Bare, quoted, and dotted key forms with definition rules.
id: parser-keys
summary: Bare, quoted, and dotted key forms with definition rules.
type: feature
kind: capability
phase: 1
block: 6
implements: FEATURE-Keys.md
covers: AN-KEYS
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 7688
provides: key parsing, duplicate-key and redefinition rejection
consumes: string and scalar decoding
instructions: |
  Decode bare, quoted, and dotted keys. Reject duplicate definitions and
  integer-to-table redefinitions.
acceptance: yes
depends: parser-lexical-boundaries
state: pending

## story 7: Standard tables, implicit creation, arrays of tables, and redefinition rules.
id: parser-tables
summary: Standard tables, implicit creation, arrays of tables, and redefinition rules.
type: feature
kind: capability
phase: 1
block: 7
implements: FEATURE-Tables.md
covers: AN-TABLES
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 7902
provides: table headers, arrays of tables, table redefinition rejection
consumes: key parsing
instructions: |
  Implement [table], [a.b.c] implicit creation, and [[array]] headers. Reject table
  redefinition and array/table conflicts. Empty tables encode as {}.
acceptance: yes
depends: parser-keys
state: pending

## story 8: Arrays and inline tables with closure rules.
id: parser-arrays-inline
summary: Arrays and inline tables with closure rules.
type: feature
kind: capability
phase: 1
block: 8
implements: FEATURE-ArraysInline.md
covers: AN-COMPOSITE
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 7819
provides: array and inline-table decoding
consumes: table parsing, value decoding
instructions: |
  Decode mixed, nested, and multi-line arrays with trailing commas. Empty arrays
  encode as []. Inline tables are single-line and closed to later extension.
acceptance: yes
depends: parser-tables
state: pending

## story 9: Offset and local date/time forms.
id: parser-datetimes
summary: Offset and local date/time forms.
type: feature
kind: capability
phase: 1
block: 9
implements: FEATURE-Datetimes.md
covers: AN-DATETIMES
context: ARCHITECTURE_compact.md
stack: go.md
stack_mode: consumer
size: 7658
provides: datetime, datetime-local, date-local, time-local decoding
consumes: value decoding
instructions: |
  Decode the four datetime forms with RFC 3339 encodings. Truncate fractional
  seconds beyond millisecond precision rather than rounding.
acceptance: yes
depends: parser-arrays-inline
state: pending

## story 10: Complete unfiltered toml-test suite run.
id: conformance
summary: Complete unfiltered toml-test suite run.
type: feature
kind: test harness
phase: 1
block: 10
implements: FEATURE-Conformance.md
covers: AN-CONFORMANCE
context: ARCHITECTURE_compact.md
stack: common.md
stack_mode: consumer
size: 8638
provides: full conformance verdict
consumes: toml-decoder
instructions: |
  Terminal story. Runs the complete unfiltered suite through sh sources/full_test.sh
  and gates on its exit status alone.
acceptance: yes
depends: parser-datetimes
state: pending
