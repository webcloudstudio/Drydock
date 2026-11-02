# MEMORY: drydock status

| Field | Value |
|---|---|
| Version | 2026-10-15 V1 |
| Description | Orient the operator and drive batch loops. |
| Route | status |
| Modules | `status.py`, `project_status.py`, `console.py` |
| Prompts | — |
| Tests | `tests/test_project_status*.py`, `tests/test_status*.py`, `tests/test_console.py` |
| Topics | — |
| Pending spec | 0 |
| Pending impl | 0 |

## Intent

Orient the operator and drive batch loops. Without flags it is a read-only dashboard; with
`--check` or `--ready` it is a gate whose exit status is the verdict.

## Guardrails

- None.

## Details

### Current contract

`2026-11-01` · Stage 4 extends the shared `refit_build.projection` with per-copy
`superseded=<count>`. Active Core radii use committed supersession evidence plus that copy's
adopted versions and permanent retirement set, so lagging copies retain their historical scope.
Pending publication still projects the prior passing state. Projection reads never invoke review
or change acceptance, lineage, application or Manifest state. Existing syntax and gate exit codes
remain unchanged. The approved methodology plan governs this addition; the master specification
has not been edited. Proof: connected blue→green, lagging-copy, permanent-retirement and
publication recovery cases in `tests/test_refit_build.py`, plus the wide regression gate recorded
in `design/refit_methodology_plan_done.md`.

`2026-11-01` · Stages 2–3 are implemented under the approved methodology plan: Build pins the
Core/ticket governing set and runs it in a private application repository. The existing build
loop remains the execution owner. Failed candidates retain diffs/commits and restore their private
baseline before repair; application files stay at their prior passing version. Per-copy identity
lives in Git-local metadata, so a clone begins unapplied and reprojects owed Manifest stories.
Verification is semantic-revision/environment scoped; terminal revisions remain visible and cannot
publish. Independent existing-behavior observations and executions append to `criteria.jsonl`.
Publication journals application/Manifest images, applied revisions, Python environments and
resource fingerprints; interrupted candidates recover only evidenced Manifest images. Generated
README/environment outputs are independently rechecked before final publication. Managed SQLite
mutations and external/remote stores without a safe owner stop incomplete; a newly provisioned
owned SQLite schema can publish after owner verification. Git recovery does not roll back stores.

Stage 3 measurement uses the acceptance subprocess adapter and the packaged Python producer.
Each criterion retains a versioned envelope under `refit/traces/`, exact application commit,
semantic revision, process/service correlation, structural elements/call/file-write interactions,
coverage limitations, errors and credential-redacted raw references. Python children inheriting
startup instrumentation participate; native/service coverage remains explicit unknown/unavailable.
Go execution retains its native result contract and emits a limitation envelope. Historical
criterion radii retain deleted identities; Core rollups union explicitly active revisions. Git
rename evidence is required; one selected Core is KNOWN, multiple Cores POSSIBLE. No model hints
or conflict/supersession behavior is introduced. Status/build reports distinguish effective passing
versions, terminal criteria, incomplete Manifest progress and lower-bound measured coverage.
Master-specification differences are recorded here; no specification block was edited.

`2026-11-01` · Versioned Build uses `refit_build.BuildPublication` around the existing loop.
Committed governing proofs include selected and applied revisions with persistent criterion IDs.
Application-copy identity lives in local Git metadata; clones begin with empty applied state.
Private candidate repositories retain failed work. Only a nonempty fully passing governing set
and passing declared independent gates authorize publication. Application files (including owned
ignored outputs), candidate commit, Manifest and `refit/builds/<id>.json` are journaled together.
Recovery rejects competing files/heads; SQLite content changes require their resource owner and
cannot be published as a Git rollback. Status/build reports distinguish passing state and terminal
criteria. The stage-wide regression and completion evidence are recorded in the methodology plan.
The master specification is unchanged; these are approved methodology-plan behavior additions.

### Syntax

```text
drydock status                      dashboard of all Targets
drydock status <Target>             validation summary and plan state
drydock status <Target> --check     completion gate: exit 0 / 1 / 2
drydock status <Target> --ready     build-loop guard: exit 0 while buildable
drydock status console              terminal capability report and glyph samples
```

Flags may precede or follow `<Target>`. `console` is a reserved operand.

### Rules

`2026-10-24` · **Blueprint formatting advisories follow the literal comparison contract.**
A computed string compared with a literal is not itself reported as a retyped expectation;
the literal still receives the normal checks. Warnings remain separate from readiness and
product-coverage evidence. Cost when broken: the dashboard recommends renaming a Python
expression that never exercised the Go application.

`2026-08-13` · **Completion and buildability are separate observations.** `--check` reports
completion: `COMPLETE` (0) when every executable block is `closed/verified` and no blocking
decision is open; `RETRYABLE` (1) when the Manifest is approved and work is pending, implemented,
failed, or a `DISPUTED` criterion awaits repair; `BLOCKED` (2) for no, unparsable, draft, or empty
Manifest, or a verified Manifest with open blocking decisions. `--ready` reports only whether a
build can advance the frontier: `0` when buildable, `1` when complete, not ready, or blocked by
`BLOCKERS.md` ([process_stops](../topics/process_stops.md)), which outranks buildable work.
`closed/implemented` ends scheduling but is incomplete under governed verification. Cost when
broken: a build loop that never ends on a stalled Target, or ends on an unverified one.

`2026-08-15` · **A gate verdict is a successful report.** Every `--check` and `--ready` outcome
prints one line to stdout; the exit status carries the verdict and stderr is reserved for command
failures. Cost when broken: loop scripts misread a verdict as an error.

`2026-08-30` · **The standing state honors named supersession.** The dashboard reads project status
through `project_status.standing_state`, so an unanswered earlier failure remains the frontier
(see [diagnose](diagnose.md)). Cost when broken: the dashboard shows progress past a failed gate.

`2026-06-10` · **Status never mutates the Target and never calls a model.** Cost when broken: an
orientation command changes what it reports.

### Mechanism

1. Separate `--check`/`--ready` from operands; reject both together.
2. `console` → terminal report; no operand → workspace dashboard; `<Target>` → validation summary,
   plan state, analysis quality, and next step.
3. Gates read `completion_check` / `execution_state` and print one verdict line.

### Exit codes

| Code | Condition |
|---|---|
| `0` | Dashboard printed; `--check` `COMPLETE`; `--ready` buildable. |
| `1` | `--check` `RETRYABLE`; `--ready` complete, not ready, or `STOPPED`. |
| `2` | `--check` `BLOCKED`; usage error, including an unknown Target with a gate flag. |

### Spec divergence

- The specification does not give the `--check` exit codes, the `--ready` semantics for a complete
  Target, or `status console`.

## Decisions

-

## Questions

-

## Actions

-

## Working Notes

-
