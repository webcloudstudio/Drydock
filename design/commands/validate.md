# MEMORY: drydock validate

| Field | Value |
|---|---|
| Version | 2026-12-03 V2 |
| Description | Structurally validate a Target's Blueprint without a model: required files for the current SAIL phase, `METADATA.md` fields, naming, typed headers, relationships, and Programmatic Acceptance syntax. |
| Route | validate |
| Modules | `validate_specification.py` |
| Prompts | — |
| Tests | `tests/test_validate*.py` |
| Topics | — |
| Pending spec | 0 |
| Pending impl | 0 |

## Intent

Structurally validate a Target's Blueprint without a model: required files for the current SAIL
phase, `METADATA.md` fields, naming, typed headers, relationships, and Programmatic Acceptance
syntax.

## Guardrails

- None.

## Details

### Syntax

```text
drydock validate <Target> [--verbose]
```

`--verbose` also prints passing checks.

### Rules

`2026-10-24` · **Literal comparisons report the literal expectation only.** When a computed
string is compared with a string literal in either order, the expression is not reported as
retyped; the literal retains its escaping checks. This removes a misleading formatting warning,
not the empty-tree baseline's product-coverage check. Cost when broken: a Python formatting
expression is labelled as retyped and the suggested binding change leaves its Go story untested.

`2026-10-22` · `VERIFICATION.md` is a standard release-verification Blueprint name. Cost when broken: a generated release gate produces a spurious naming warning.

`2026-12-03` · **A Spec Kit binding exempts the native deliverables.** When `SPECKIT.json` exists,
`README.md` and `ARCHITECTURE.md` are not required at Implement: intake never runs import and
refuses a native `ARCHITECTURE.md`. `METADATA.md` and its fields stay required. Proof:
`tests/test_speckit.py::test_bound_target_validates_without_native_deliverables`,
`test_native_target_at_implement_phase_still_requires_its_deliverables`. Cost when broken: every
Spec Kit build reports `Blueprint ✗` errors no step can clear (CSS-002).

`2026-06-10` · **Required files are gated by phase.** The phase is read from the filesystem:
Set Up (empty Blueprint), Arrange (content, no `MANIFEST.md`), Implement (Manifest exists).
`METADATA.md` is required in every phase; `README.md` and `ARCHITECTURE.md` only from Implement.
Cost when broken: a new Target fails validation for files no step has produced yet.

`2026-06-10` · **Findings are PASS, WARN, or FAIL, and only FAIL gates.** Each failure states its
own remediation; deterministic single-cause findings never reach standoff diagnosis. Cost when
broken: warnings block work, or a failure gives no next action.

`2026-08-10` · **Facts fail; predictions do not.** A Programmatic Acceptance snippet that does not
parse is a failure. Predicting that a snippet would fail is not done here: the analyzers that did
were retracted after false positives, and a snippet that cannot exercise the code reports
`UNVERIFIED` when it runs. The one authoring signal kept is a re-typed expected value, reported and
never gated. Cost when broken: specifications that validated for weeks begin failing on a
judgment.

`2026-10-18` · Stack-file validation resolves language bundles as well as stack guidance. Cost when broken: valid language resources are omitted or acceptance evidence is misclassified.

### Mechanism

1. Reject forbidden Blueprint files; check directories.
2. Determine the phase; check required files.
3. Check `METADATA.md` fields, naming conventions, template leftovers, terminal sections.
4. Parse Programmatic Acceptance snippets; check typed headers and relationship consistency.
5. Print findings; exit on failures.

### Exit codes

| Code | Condition |
|---|---|
| `0` | No `FAIL` findings. |
| `1` | Any `FAIL`, or the Target is missing. |
| `2` | Usage error. |

### Spec divergence

- The specification does not document `drydock validate`.

## Decisions

-

## Questions

-

## Actions

-

## Working Notes

-
