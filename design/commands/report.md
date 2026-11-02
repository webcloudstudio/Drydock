# MEMORY: drydock report

| Field | Value |
|---|---|
| Version | 2026-10-15 V1 |
| Description | Present existing Target state and evidence through a common, named report interface. |
| Route | report |
| Modules | `report.py`, `report_render.py`, `llm_report.py`, `build_report.py`, `report_uat_runs.py` |
| Prompts | — |
| Tests | `tests/test_report*.py`, `tests/test_llm_report.py` |
| Topics | — |
| Pending spec | 0 |
| Pending impl | 0 |

## Intent

Present existing Target state and evidence through a common, named report interface.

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
drydock report help
drydock report <name> <Target>
drydock report --all [<Target>]
drydock report uat_report
drydock report uat_summary
```

Names, in registry order: `status`, `manifest`, `run`, `build`, `history`, `llm`, `token`,
`scores`. Workspace reports, listed after them in `report help`: `uat_summary`, `uat_report`.

### Rules

`2026-10-05` · **Reports derive from recorded facts.** Each report function reads the existing
Manifest parser, workflow state, build evidence, command history, LLM accounting, or score
summary. It does not execute a build, acceptance check, model, or UAT run. Cost when broken: a
report changes the fact it claims to describe or spends model credits unexpectedly.

`2026-10-05` · **One registry names every report.** The registry supplies help rows, selection,
and the `--all` order. Cost when broken: advertised reports and executable reports drift.

`2026-10-05` · **Artifacts live under the selected Target.** A named report writes
`reports/<name>.txt`; `--all` covers every initialized Target unless one is named. For each
Target, all reports render before any are persisted. A workspace sweep continues after a Target
failure and returns nonzero. The CLI displays paths relative to the caller's directory when
possible. Cost when broken: output is hard to find, an error hides another Target's reports, or a
failed report leaves a partially refreshed set.

`2026-10-05` · **The Manifest report summarizes the work graph.** It shows plan state, counts,
groups, step states, failures, and the buildable frontier through `build_status()`. It does not
reproduce QuarterDeck's editing controls or context-cost presentation. Cost when broken: a
console report becomes coupled to a browser renderer or claims a different frontier.

`2026-10-13` · **The token report lists every LLM call.** One row per execution in start order:
stage, call, model, prompt bytes, estimated prompt tokens, run time, and status. It includes
failed and incomplete calls, since a failed call still spent the prompt. Cost when broken: the
largest prompts and slowest calls hide inside per-stage roll-ups.

`2026-10-20` · **`report uat_report` compares only passed UAT runs, reads only, and prints.** It lists
every `<workspace>/uat/<Kit>/runs/<run-id>/result.json` whose `status` is `passed`, newest first,
keyed by Project (kit directory), Date (run id), and Model (`environment.model`), in three tables:
Drydock LLM calls — Stories (Manifest story nodes), Build (`build` `attempt` 0), Repair (`build`
`attempt` > 0, `diagnose`), Plan (synthesis, continuation, lineage), Plan Rep (plan
artifact/declaration/coverage repair passes, `plan repair`), Other, Calls; Tokens — fresh input,
cache read, output, total, with cache writes omitted because Codex does not report them; Tool
calls and time — Shell, Edit, Other from raw transcripts, normalized across providers, and LLM
minutes summed over every execution, resumes included. Run wall-clock is omitted because a resume overwrites command
times. It covers the workspace, takes no Target, writes no `reports/` file, and is outside `--all`.
Exits `1` when `<workspace>/uat` is absent. *Broken:* failed runs skew the comparison, or
a report write invalidates published kit evidence.

`2026-10-23` · **`report uat_summary` prints a 30-day passed-kit matrix.** The first line is
`# 30 Day UAT Summary Report`; every table line starts with `#`. Sorted kit directories form
rows, with fixed Claude and Codex columns. A cell is `Y` when any `passed` receipt for that
`environment.provider` completed in the inclusive UTC interval `[now - 30 days, now]`; it is
blank otherwise. `environment.finished_at` supplies completion time; receipts without it use
`run_id` (or the run directory name) as a UTC timestamp. Invalid dates, malformed receipts,
other providers, and future runs do not qualify. Later failures do not erase a qualifying pass.
Files such as `README.md` are excluded. Only result receipts are read, with no transcript scans,
UAT execution, or writes. Like `uat_report`, it takes no Target, is excluded from `--all`, and
exits `1` when the UAT root is absent. Cost when broken: stale or failed runs appear as recent
passes, or a summary changes the evidence it describes.

### Mechanism

1. Resolve one initialized Target or enumerate every initialized Target under the workspace.
2. Select one registry entry or all entries in registry order.
3. Render text from existing projections and evidence readers.
4. Write `targets/<Target>/reports/<name>.txt` and print the resulting paths.

### Exit codes

| Code | Condition |
|---|---|
| `0` | Every selected report written. |
| `1` | A report failed for any Target (the sweep continues), or no initialized Targets exist. |
| `2` | Unknown report name, or a Target that is not a name under the targets directory. |

### Spec divergence

- —

## Decisions

-

## Questions

-

## Actions

-

## Working Notes

-
