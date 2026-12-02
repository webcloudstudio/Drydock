# Blueprint Analysis: Toml

## Commander Expectations

- assert the product reads TOML v1.0.0 from stdin and writes tagged JSON to stdout
- assert the product rejects invalid TOML as strictly as it accepts valid TOML
- assert the product passes the complete unfiltered toml-test suite through the supplied scoring entry point
- assert the product uses no third-party TOML module

## Crew

| Crew | Charge |
|---|---|
| Commander | Defines intent and decides what done means. |
| Team Lead | Confirms epic completeness and stakeholder expectations. |
| Planning Crew | Authors atomic specifications and the ordered Manifest. |
| Shipyard Crew | Builds the tickets without synchronous Commander access. |

## Story List

### Feature: Decoder Contract

| ID | Story | High-level AC |
|---|---|---|
| architecture | Compilable standard-library-only Go module and decoder command boundary | `cmd/toml-decoder` builds from a module that declares no required modules |
| decoder-contract | Stdin, tagged JSON, diagnostic-stream, and exit-status contract | Valid input yields tagged JSON on stdout and exit 0; invalid input yields a stderr diagnostic and a non-zero exit |

### Feature: Scalar Values

| ID | Story | High-level AC |
|---|---|---|
| parser-strings | TOML string cases | All supplied basic, multi-line basic, literal, and multi-line literal string cases pass |
| parser-lexical-scalars | Booleans, integers, and floats | All supplied boolean, integer, and float cases pass |
| parser-datetimes | Offset and local date and time forms | All supplied datetime, local-date, local-datetime, and local-time cases pass |

### Feature: Lexical Boundaries

| ID | Story | High-level AC |
|---|---|---|
| parser-lexical-boundaries | Comments, control characters, and encoding | All supplied comment, control, and encoding cases pass |

### Feature: Keys and Tables

| ID | Story | High-level AC |
|---|---|---|
| parser-keys | Key forms and key-definition semantics | All supplied key cases pass, including rejected redefinitions |
| parser-tables | Standard tables, redefinition, arrays of tables, and ordering | All supplied table cases pass, including rejected redefinition and array-of-tables conflicts |

### Feature: Composite Values

| ID | Story | High-level AC |
|---|---|---|
| parser-arrays-inline | Arrays, inline tables, and inline-table closure | All supplied array and inline-table cases pass |

### Feature: Conformance Verification

| ID | Story | High-level AC |
|---|---|---|
| conformance | Complete unfiltered suite after every implementation stage | The unfiltered toml-test suite runs through the scoring entry point and exits zero |

## Story Guidance

Named stories planning must produce. Authoritative record: `STORY_GUIDANCE.json`.

| Story ID | Provenance | Gate | Note |
|---|---|---|---|
| architecture | commander | `sh sources/stage_contract.sh architecture` | — |
| decoder-contract | commander | `sh sources/stage_contract.sh decoder` | — |
| parser-lexical-scalars | commander | `sh sources/stage_test.sh valid/bool/**,valid/integer/**,valid/float/**,invalid/bool/**,invalid/integer/**,invalid/float/**` | — |
| parser-strings | commander | `sh sources/stage_test.sh valid/string/**,invalid/string/**` | — |
| parser-lexical-boundaries | commander | `sh sources/stage_test.sh valid/comment/after-literal-no-ws,valid/comment/at-eof,valid/comment/at-eof2,valid/comment/noeol,valid/comment/nonascii,invalid/control/**,invalid/encoding/**` | — |
| parser-keys | commander | `sh sources/stage_test.sh valid/key/dotted-01,valid/key/dotted-02,valid/key/empty-01,valid/key/empty-02,valid/key/empty-03,valid/key/equals-nospace,valid/key/numeric-01,valid/key/numeric-02,valid/key/numeric-03,valid/key/numeric-04,valid/key/numeric-05,valid/key/numeric-06,valid/key/numeric-07,valid/key/numeric-08,valid/key/quoted-unicode,valid/key/special-chars,valid/key/special-word,valid/key/zero,invalid/key/**` | — |
| parser-tables | commander | `sh sources/stage_test.sh valid/table/**,valid/key/dotted-03,valid/key/space,valid/key/escapes,valid/key/dotted-empty,valid/key/dotted-04,valid/key/alphanum,valid/key/case-sensitive,valid/key/like-date,valid/key/quoted-dots,invalid/table/**` | — |
| parser-arrays-inline | commander | `sh sources/stage_test.sh valid/array/**,valid/inline-table/**,valid/comment/everywhere,valid/comment/tricky,valid/key/start,invalid/array/**,invalid/inline-table/**` | — |
| parser-datetimes | commander | `sh sources/stage_test.sh valid/datetime/**,invalid/datetime/**,invalid/local-date/**,invalid/local-datetime/**,invalid/local-time/**` | — |
| conformance | commander | `sh sources/full_test.sh` | — |

## Surfaced Acceptance Criteria

| ID | Story ID | Criterion |
|---|---|---|
| AC-001 | decoder-contract | An empty stdin document decodes to an empty JSON object and exits zero. |
| AC-002 | decoder-contract | A decode failure writes no bytes to stdout, so no partial tagged JSON is emitted. |
| AC-003 | parser-lexical-boundaries | A carriage return that is not followed by a line feed, outside a string, is rejected as invalid input. |
| AC-004 | parser-datetimes | An offset or local date-time written with a space in place of the `T` delimiter is encoded with `T`, as RFC 3339 specifies. |
| AC-005 | parser-tables | An empty array-of-tables element encodes as an empty JSON object within its array. |
| AC-006 | parser-keys | The empty quoted key `""` encodes as a JSON member whose name is the empty string. |

## Source Inventory

| Path | Content kind | Disposition | Reason |
|---|---|---|---|
| `sources/INSTRUCTIONS.md` | markdown | analyzed | readable UTF-8 |
| `sources/full_test.sh` | code | analyzed | readable UTF-8 |
| `sources/run_conformance.sh` | code | analyzed | readable UTF-8 |
| `sources/setup_harness.sh` | code | analyzed | readable UTF-8 |
| `sources/stage_contract.sh` | code | analyzed | readable UTF-8 |
| `sources/stage_test.sh` | code | analyzed | readable UTF-8 |
| `sources/toml-v1.0.0.md` | markdown | analyzed | readable UTF-8 |

## Relationship Model

| Source or group | Relationship type | Related source or group | Evidence | Delivery implication |
|---|---|---|---|---|
| sources/INSTRUCTIONS.md | instruction-to-test | sources/full_test.sh | "Run Harness" names the same scoring entry point | The conformance story runs the entry point unmodified. |
| sources/full_test.sh | dependency | sources/run_conformance.sh | `exec sh sources/run_conformance.sh` with `DECODER` set | Both scripts are staged together for the conformance story. |
| sources/run_conformance.sh | dependency | sources/setup_harness.sh | Requires `toml-test` and checks its version against `TOML_TEST_VERSION` | The one-time harness install precedes every suite run. |
| sources/stage_test.sh | test-kit-to-implementation | sources/run_conformance.sh | Passes its `$1` pattern as `-run` to the harness | Scoped stories may bind to a selector; the full run does not. |
| sources/stage_contract.sh | test-kit-to-implementation | cmd/toml-decoder | `architecture` and `decoder` gates build the binary and check stdin, stdout, and exit status | Verifies `architecture` and `decoder-contract` without the corpus. |
| sources/toml-v1.0.0.md | reference-to-implementation | parser-strings, parser-lexical-scalars, parser-lexical-boundaries, parser-keys, parser-tables, parser-arrays-inline, parser-datetimes | Normative grammar and type rules, cited by section | Each parser story is written from its specification sections. |
| sources/INSTRUCTIONS.md | instruction-to-implementation | parser-* stories | "Governed Stage Boundaries" and "Suggested Implementation Order" | Story boundaries and sequencing follow the governed list. |

## Source Roles

| Path | Role | Plan disposition | Build disposition |
|---|---|---|---|
| sources/INSTRUCTIONS.md | author intent | compass | prompt-only |
| sources/toml-v1.0.0.md | normative specification | context | prompt-only |
| sources/full_test.sh | conformance harness | context | stage |
| sources/run_conformance.sh | conformance harness | context | stage |
| sources/setup_harness.sh | test helper | context | stage |
| sources/stage_contract.sh | test helper | context | stage |
| sources/stage_test.sh | test helper | context | stage |

## Planning Instructions

### Delivery Shape

The system is a stdin-to-stdout filter with a single entry point and no arguments. It reads UTF-8 TOML from stdin. `cmd/toml-decoder` delegates to `internal/toml.Decode`, which returns a tagged structure. `main` encodes that structure as JSON on stdout and exits 0. On any error it writes a diagnostic to stderr and exits non-zero. The product has no persistence, network, or configuration inputs. The execution flow is: build `cmd/toml-decoder`, install the harness once, then run the scoring entry point.

### Story Realization Map

- **architecture**: `go.mod` with no requirements, `cmd/toml-decoder`, and the `internal/toml` package boundary. Evidence: `sources/INSTRUCTIONS.md` "Interface Contract" and "Definition of Done". Related: `sources/stage_contract.sh architecture`. Requires a capability and a test harness gate.
- **decoder-contract**: `main` read, delegate, and encode behavior, with the tagged JSON encoding rules. Evidence: `sources/INSTRUCTIONS.md` "Interface Contract" and "Tagged JSON encoding". Related: `sources/stage_contract.sh decoder`. Requires a capability.
- **parser-strings**: basic, multi-line basic, literal, and multi-line literal strings. Evidence: `sources/toml-v1.0.0.md` "String". Related: the `valid/string` and `invalid/string` harness groups. Requires a capability.
- **parser-lexical-scalars**: booleans, integers (including `0x`, `0o`, `0b`, and underscores), and floats (including `inf`, `nan`, and exponents). Evidence: `sources/toml-v1.0.0.md` "Integer", "Float", "Boolean". Requires a capability.
- **parser-lexical-boundaries**: comments, control-character rejection, UTF-8 validity, and line endings. Evidence: `sources/toml-v1.0.0.md` "Spec" and "Comment". Related: `control` and `encoding` harness groups. Requires a capability.
- **parser-keys**: bare, quoted, and dotted keys, plus redefinition rules. Evidence: `sources/toml-v1.0.0.md` "Keys". Requires a capability.
- **parser-tables**: `[table]`, implicit super-tables, `[[array of tables]]`, and ordering conflicts. Evidence: `sources/toml-v1.0.0.md` "Table" and "Array of Tables". Requires a capability.
- **parser-arrays-inline**: arrays, nested arrays, multi-line arrays, inline tables, and inline-table closure. Evidence: `sources/toml-v1.0.0.md` "Array" and "Inline Table". Requires a capability.
- **parser-datetimes**: offset date-time, local date-time, local date, and local time, with millisecond truncation. Evidence: `sources/toml-v1.0.0.md` "Offset Date-Time" through "Local Time". Requires a capability.
- **conformance**: the unfiltered suite through `sh sources/full_test.sh`. Evidence: `sources/full_test.sh`, `sources/run_conformance.sh`, `sources/setup_harness.sh`. Requires a test harness and an acceptance contract.

### Test and Acceptance Strategy

Focused story tests are bounded to the story's own cases. Each feature story runs its slice through the staged runner with a `-run` selector and declares `Suite: scoped`. The `architecture` and `decoder-contract` stories use `sources/stage_contract.sh` and never run the full corpus.

Exactly one terminal story, `conformance`, gates on the complete suite. It depends on every implementation story. Its acceptance declares `Suite: full` and runs `sh sources/full_test.sh` with no filter, skip, or count assertion. The Sea Trial `st-001` proves the same verdict.

### Sequencing and Dependencies

Order: `architecture`, then `decoder-contract`, then `parser-strings`, `parser-lexical-scalars`, `parser-lexical-boundaries`, `parser-keys`, `parser-tables`, `parser-arrays-inline`, `parser-datetimes`, and finally `conformance`. The decoder contract needs the module to compile. Keys and tables depend on the value model from the scalar stories. Arrays and inline tables depend on keys and tables. `conformance` depends on all implementation stories. The harness requires a one-time network install of `toml-test` v2.2.0 and Go 1.22 or later.

### Source Conflicts and Gaps

No cross-source conflicts were found. `INSTRUCTIONS.md` and `full_test.sh` agree on the entry point, the decoder contract, and the scoring rule. The governed stage boundaries are taken from `INSTRUCTIONS.md`, because `ACCEPTANCE.json` is not among the supplied inputs. The per-boundary runner selectors are not stated in the sources, so no gate scope is derived for them here.

## Analysis Notes
generated: 2026-11-20
blueprint: /home/barlo/projects/drydock/uat/Toml/runs/20261120.221453/workspace/targets/toml/blueprint

Quality: Ready
  blockers: 0
  questions: 0
  features: 6
  stories: 10
  stack: Go (standard library only; go.md)
  display_name: not proposed
  short_description: A Go decoder that reads TOML v1.0.0 from stdin and emits tagged JSON on stdout, rejecting invalid input.

- Project type detected as `cli`: a single no-argument filter with no sub-verbs. The CLI help-text baseline does not apply because no subcommand or flag surface exists.
- `SEA_TRIALS.md` entry `st-001` is preserved with its stable ID.
- `STORY_GUIDANCE.json` is omitted. The sources name feature groups, but no single runner selector covering each boundary's valid and invalid cases is stated.
- `stage_contract.sh decoder` uses `python` on PATH. This is a verification-environment requirement, not a product dependency.
- Deployment target is implied, not stated: a Go binary built from `cmd/toml-decoder`.
