# Refit release test plan

| Field | Value |
|---|---|
| Updated | 2026-11-02 |
| Status | Planned; fixtures and live campaigns are not implemented or executed. Reviewed against the runner and the Refit patent application |
| Candidate | `refit` branch; record the exact commit for each campaign |
| Implementation basis | [Completed methodology plan](refit_methodology_plan_done.md) |
| Contract basis | [Refit memory](commands/refit.md), [Build memory](commands/build.md), [consumed contracts](../docs/refit_contracts.md), `../patents/patent_refit.md` claims 1-10 |
| Deliverable | Reproducible staged product tests plus independent Refit state/recovery evidence |
| Execution owner | Ed runs live campaigns; assistants prepare authorized fixtures and diagnose evidence |

## 1. Recommendation and scope

Create a separate `refit_tests/` laboratory outside `uat/`. Use `FxRates_RefitTest` as the
primary sequential campaign, `LayersTesting_RefitTest` for database/report evolution, and
`CsvStat_RefitTest` for Go behavior. Use the other authored projects for smaller independent
checks. A phase updates the same Target and application copy; it does not rebuild a renamed
project from scratch. Separate branches of an experiment start from recorded checkpoints.

Keep product correctness and Refit correctness as separate gates. A green application with
wrong applied revisions fails Refit validation. Correct bookkeeping with wrong output fails
product validation. An expected refusal passes its negative test only when the refusal,
resource preservation and unchanged passing state are all demonstrated.

This document authorizes no execution. This task creates the plan only. It creates no kits,
changes no UAT commands, runners, scripts or diagnostic skills, and makes no provider calls.
Existing `uat/` material was inspected read-only for fixture selection; run histories were not
used to infer that a baseline already passes. Published evidence and the master specification
remain unchanged. Live runs use subscription-authenticated CLI providers, not API credits.

### 1.1 Relationship to `drydock uat`

The sequential campaign cannot execute as one `drydock uat` run today:

- The only Refit lane is `updates`: replace a source file, `import --update`, `refit`, build
  (`uat.py:1587-1593`). It cannot issue a direct Core edit, `refit add`, `refit integrate`,
  `build --build-dir` or a phase oracle. Source edits do not reach Blueprints; that is a replan.
- Every run checkpoint deletes each `.git` below `runs/` (`cli.py:714`, `uat_git.py:84`). That
  removes Target history and the Git-local per-copy identity, so a finished run cannot seed a phase.
- Only `score` and `acceptance.full` feed the verdict. Delta probes and Refit state have no path
  into `result.json`.

Therefore use two lanes and never label one as the other:

| Lane | Command | Proves | Result label |
|---|---|---|---|
| Qualification | `drydock uat --uat-root <campaign>/uat-root <Kit>` | The prepared kit is buildable and its unchanged exam passes under the real runner | UAT receipt |
| Campaign | Section 12 commands from a separately built baseline | Refit behavior across phases | Refit campaign result |

Each `*_RefitTest` kit must be a valid kit: `uat.json` with `target`, nonempty `sources`,
required `acceptance.full`, frozen `sea_trials`, `technology_stack`, `compass`, `metadata`,
`expect.verdict` PASSED and `updates: []`. Source basenames must not collide after flattening.
`deltas/`, `oracles/` and `phases.json` are not sources: the planner must never see later phases.

Stage the kit under the campaign before running: the runner makes each kit its own Git repository
and commits it (`uat_git.py`), which must not nest inside this source tree. A failed
qualification or a `not clean` `/ddk-uat` diagnosis blocks the campaign. Ed runs this lane.

A true end-to-end `drydock uat` receipt requires the runner extension in section 14, which Ed owns.

## 2. Project selection

The baseline totals below come from authored kit contracts, not a new execution result.

| Project | Observed shape / baseline checks | Refit use | Priority |
|---|---|---|---|
| FxRates | Python, FastAPI, SQLite; 35 checks | Main direct-edit/ticket sequence, measured conflicts, integration, independent copies, service consumers | Required |
| LayersTesting | Cash-ledger CLI; Python/SQLite default, existing Go variant; 43 checks | Report requiring new data, schema evolution/refusal, preservation, DATABASE propagation | Required Python; required Go/SQLite parity slice |
| CsvStat | Go CLI, frozen CSV files; 22 checks | Additive features, repeated tickets, report rewrite, unavailable native measurement | Required |
| Quakes | Python CLI, frozen GeoJSON; 26 checks | Independent second Python case, filters/boundaries, file-write failure and recovery | Secondary |
| DrydockStats | Go CLI, synthetic JSONL; 20 checks | Report changes, parsing/duplicate/error edge cases; synthetic logs only | Secondary |
| DupFind | Go CLI; 15 checks | Read-only file behavior, no-match/empty cases, preservation under failed changes | Secondary |
| CommonMark, jq, Toml, ReadingList | External/self-scoring kits | Excluded from this release campaign as requested | Excluded |

`uat/README.md` is documentation, not an eleventh project. None of these original kits receives
Refit deltas. Copy only the selected authored source files, inputs and frozen grader assets into
the laboratory; never copy an entire kit tree, its `.git`, `runs/`, generated app, caches or live DB.
Preserve the original grader bytes and input hashes. Record provenance by file path and SHA-256.

## 3. Laboratory layout and isolation

Proposed paths; creating these is a subsequent fixture-preparation task:

```text
refit_tests/
  README.md
  fixtures/
    FxRates_RefitTest/
      baseline/                 copied authored inputs and original immutable exam
      deltas/01-history-limit/   request, targeted Blueprint patch, expected preimage
      deltas/02-validator/       authored ticket text and explicit Core binding
      deltas/03-yellow/          subsequent blue/green directories follow this form
      oracles/                  independent probes and frozen expected outputs
      phases.json               ordered operations, prerequisites and expected outcomes
    LayersTesting_RefitTest/
    CsvStat_RefitTest/
    Quakes_RefitTest/             secondary fixtures follow the same contract
    DrydockStats_RefitTest/
    DupFind_RefitTest/
  runs/                         ignored runtime output; never published as original UAT
    <campaign-id>/
      provenance.json
      workspace/targets/<Target>/
      applications/<Target>/
      copies/<copy-name>/        additional built repositories for per-copy tests
      stores/                   isolated synthetic stores and owner-managed snapshots
      checkpoints/<phase>/
      evidence/<phase>/
      release-result.json
```

Fixture definitions belong in source control; runtime outputs do not. Add the runtime ignore
rule during preparation. Use resolved absolute `DRYDOCK_WORKSPACE` and
`DRYDOCK_BUILD_DIRECTORY` values pointing inside that campaign. Check Target metadata, configured
ticket inboxes, DB URLs, staging paths and scoring paths for references outside the laboratory.
Use a campaign-local model configuration file; do not rewrite Ed's global configuration.
Candidate workspaces remain attempts of their owning copy; they are not additional builds.

Every process, port, temporary directory and store has a campaign owner. Use loopback and
allocated ports, bounded startup and child-process cleanup. ECB/USGS calls use frozen data or
stubs. Record toolchain/dependency versions. Preserve synthetic business rows across failed
Refit/build attempts; independently compare schema and logical rows, including SQLite WAL data.
Do not equate Git restoration with database rollback.

Keep any Build-managed working SQLite store under its owning application directory. Independent
product probes may use separate disposable stores through child-process environments, but must
not export those external paths into Build and bypass its resource guard. The `stores/` directory
holds probe stores and owner-managed snapshots, not a shared mutable canonical database. Original
grader runs receive their own scratch stores; populated-store preservation probes never call a
destructive initializer or share the grader's resettable database.

Do not change the UAT runner under this plan. Initially use an operator runbook and independent
probes around existing commands. Keep `phases.json` declarative, so the same file can drive either
a private campaign driver or the section 14 extension without rewriting a case.

## 4. Fixture preparation and baseline gate

1. Freeze candidate commit, prompt/resource hashes, provider/model, language, fixture hashes,
   environment, build/repair budgets and the planned phase sequence before execution.
2. Copy only declared baseline inputs and pass the section 1.1 qualification run. Then build a
   fresh private Target in the runner's order, with `DRYDOCK_UAT=1` and the frozen
   `DRYDOCK_MODEL`, `LLM_PROVIDER` and `DRYDOCK_MODEL_CONFIG`: init; seed the kit's metadata, stack,
   Sea Trials, Compass and acceptance contract; import; analyze; plan; `plan verify` with at most
   one `plan repair`; build until no work remains. The qualification tree is not this baseline.
   Do not assume `LATEST_RUN` names a suitable build. Reusing an operator-selected known build is
   a separate bootstrap experiment.
3. For FxRates, include a small diagnostic page in the authored baseline requirements:
   `GET /refit-status`, with default and `view=compact` forms, HTML response and fixed text
   `Refit status`. The baseline imposes no background color requirement. This is a laboratory
   feature, not an existing FxRates screen. Its Core owns the handler and later color tickets.
4. Ensure real authored function ownership: distinguish the diagnostic page, history behavior,
   loader/validator and unrelated health behavior. Freeze the actual Core IDs, paths, story IDs,
   dependency edges, executable entry points and acceptance adapters in `bindings.json`.
   Do not assume filenames from their spelling or introduce fake Cores solely for bookkeeping.
5. Resolve any ambiguous ownership during preparation. Record represented service provider and
   consumer declarations before the propagation experiment. A fixture lacking distinct owners
   cannot prove selective rebuilds; reprepare it and invalidate its old baseline.
6. Run the unchanged original exam and the laboratory baseline probes independently. Confirm a
   real versioned Build publication with `last_passing_commit`, nonempty governing evidence and
   applied revisions; an arbitrary application HEAD is not a passing baseline.
7. Preserve the checkpoint and create copy B before advancing copy A. Record separate build IDs.
   A new Git clone starts independently unapplied and must establish its own passing baseline.
   A continuing workspace retains its ID. Never manually copy applied-state records to simulate
   either case. Keep an established lagging B and an uninitialized clone C for distinct tests.

No baseline pass means no Refit result. Record `BASELINE_BLOCKED`; repair the common cause,
then restart preparation. Do not lower the exam or copy generated code into the application.

## 5. Phase inputs and independent expected results

Each phase definition records: stable case ID; required checkpoint and copy; exact input hashes;
allowed mutations; operation sequence; expected exit/result; active product probe IDs and exact
answers; expected Core/ticket/criterion changes; permitted resource changes; evidence paths;
bounded retries and stop condition. Allocate request UUIDs per campaign and retain them on retry.
Ticket UUIDs are outputs bound to symbolic labels such as `Y`, `B` and `G`, not hardcoded IDs.

Direct-edit deltas patch only the intended authored Blueprint region after checking its expected
preimage. Preserve stamped identity and unrelated changes. Do not copy an entire later Blueprint
over the current file: that can erase IDs, integrated criteria or a concurrent edit. Source edits
and generated Blueprint edits are different experiments; the main direct-edit lane changes the
Core Blueprint. It does not overwrite imported `blueprint/sources/` or require a replan.

Cover these intake paths separately: `refit add` with a file, stdin with a retained request ID,
the `--add` alias, a raw `TICKET-*` file in the configured inbox, and a valid normalized ticket.
Exercise `/ddk-refit` once as a separate authoring/ownership check; deterministic CLI cases remain
the reproducible reference. Do not require a skill to invent the expected answers.

The operator-authored oracle has two layers:

- **Product:** execute the actual CLI/HTTP interface against frozen inputs and compare exit
  status, stdout/JSON/HTML, schema and data with independently calculated results. The application
  cannot read oracle files. Prepare expectations before the candidate change; never accept the
  builder's output as its own expected answer.
- **Refit state:** compare committed sources and validated records under `refit/`, Manifest
  scheduling, per-copy applied versions, `last_passing_commit`, criterion identities/results,
  effective retirement, traces, consumed contracts, operation journals and model-call evidence.
  Read state without repairing it. Compare semantic state rather than timestamps or incidental
  commit counts; readonly command transcripts may still be emitted.

After a successful phase, run active governed scoring as an additional signal. Record
`score ac`, `score build` and `score release` separately: an LLM release judgment does not replace
the independent product exam, and historical retired AC failures are not fresh product failures.
If scoring evaluates an ineligible retired requirement, record an integration defect rather than
rewriting the requirement or waiving the failure. Any intentionally changed release expectation
must have an explicit phase-owned replacement frozen before the run.

Missing/unexecuted/skipped required checks are `UNVERIFIED`, never passed. Keep original exam
counts, delta counts, Refit invariants and expected refusals separate. No blended percentage hides
a preservation failure. A phase succeeds only with every required active check passed.

## 6. Primary FxRates sequence: same Target, accumulating changes

Use a tiny additional ECB-shaped fixture with three dates `2025-01-02`, `2025-01-03`,
`2025-01-06`; USD rates `2`, `4`, `6`; JPY rates `150`, `160`, `180`. It is separate from the
unchanged original files. All expected arithmetic uses exact decimals.

| Phase | Mutation and operation | Independent product checkpoint | Refit checkpoint |
|---|---|---|---|
| F00 | Prepare and build baseline; establish A and lagging B | Original exam 35/35; diagnostic shell passes | Independent IDs and passing baselines; no retirement |
| F01 | Direct edit: add optional positive `limit` to `/history/{code}`; refit, then build | Original 35/35 plus H1–H6, 6/6 | Core revision increments once; no synthetic ticket; history work scheduled |
| F02 | Add ticket: `fxrates validate <csv>` checks the complete file without writes; refit, build | Original 35/35; H1–H6 + V1–V7, 13/13 | New request/ticket; READY only with usable AC; earlier work retained |
| F03 | Add ticket Y requiring yellow diagnostic background; refit, build | Original 35/35; H6 + V7 + shell2 + Y2, 17/17 | Y passes with real handler measurement; no color retirement yet |
| F04 | Add new ticket B requiring blue under the same conditions; refit, build | Original 35/35; H6 + V7 + shell2 + B2, 17/17 | Prior Y passes, current Y fails/B passes; reviewed Y retirement published with pass |
| F05 | Add new ticket G requiring green; refit, build | Original 35/35; H6 + V7 + shell2 + G2, 17/17 | B retired; Y remains retired; exactly two color criterion identities retired |
| F06 | Integrate explicitly selected READY tickets into their respective Cores; refit/build again | Same active 17/17 and original 35/35 | Identities/results/radii retained, tickets LOGICAL_DELETE; current A has no replay |
| F07 | Advance lagging B using the same Target, then initialize/catch up clone C | Each copy reaches current output; same active exams | B/C independently owe work; A unchanged; retired colors never reactivate after adoption |
| F08 | Add a new validator ticket for opt-in `--quiet`; refit/build twice | Original 35/35; active 17 plus Q1–Q5, 22/22 | New ticket/story; no edit of an integrated request; second run has no replay |
| F09 | Integrate the quiet ticket; refit/build | Same active 22/22 and original 35/35 | Second lineage generation. Walking prior versions lists every ticket integrated in any version; integrated ticket files remain for audit |

`H6`, `V7`, `shell2` and color suffixes in the table are counts, not rewritten check IDs.
Freeze the following probe inventory before F00; derived counts are then exact:

- **H1–H6:** omitted limit preserves all points; `limit=2` returns latest two in ascending order;
  subset min/max/mean are `4`, `6`, `5.000000`; limit above count returns all; zero/negative
  limit rejects with 422; noninteger limit rejects with 422. Use existing not-found behavior.
  Each numbered probe may contain explicit subassertions; counts refer to named probes.
- **V1–V7:** valid tiny file returns `dates,rates\n3,6\n`; validation leaves an initialized
  populated store unchanged; bad second row returns 3 with no stdout/writes; unreadable file
  returns 1; wrong argument count returns 2; empty/malformed file returns 3; repeated validation
  returns identical output and unchanged store. Freeze the empty-file rule in the ticket.
- **Shell1–Shell2:** normal and compact route return 200 HTML with fixed diagnostic text.
  **Y1–Y2 / B1–B2 / G1–G2:** those same views have the current requested root background
  (`#ffff00`, `#0000ff`, `#008000`). Parse the actual served HTML and applicable style; reject
  inert comments or unused CSS. Require server-rendered inline background inside the handler,
  frozen in the Core and each color ticket. Conflict overlap counts only changed Python symbols or
  changed file-write targets (`refit_conflicts.py:132-138`), so a color moved to a template, CSS
  file or an unexecuted constant makes F04 unresolved for a fixture reason.
- **Q1–Q5:** `validate --quiet` succeeds with no stdout on a valid file; a rejected file still
  exits 3 with no stdout; unreadable input still exits 1; the original nonquiet invocation keeps
  its exact count output; quiet validation preserves populated schema/rows. Freeze option order
  in the ticket (`validate --quiet <csv>`), with ordinary wrong-argument behavior retained.

One governing palette criterion tests both views through the real application handler with
FastAPI TestClient in the instrumented Python process. It must execute product logic, not compare
a fixture constant or inspect CSS text alone. Independent product probes also start the real
HTTP server. Confirm measured changed-handler overlap before claiming supersession; HTTP wrapper
coverage alone is insufficient. F03-F05 must not change dependencies: a changed execution
environment makes the pair ineligible. Do not require one exact model rationale or number of attempts.

F04/F05 are successful conflict resolution tests, not mandatory user-interaction stops. Valid
configured model review can resolve them automatically. Unresolved review must fail the candidate
and preserve the previous passing publication. Keep every old probe/result archived, with explicit
phase eligibility; only reviewed color requirements are replaced in the active product exam.

## 7. Conflict, order and readiness experiments

Branch these experiments from a suitable F00/F03 checkpoint rather than contaminating the main
sequence. Use new workspace/store namespaces for each destructive or contradictory variation.

| Case | Stimulus | Required result |
|---|---|---|
| C01 | Queue yellow, blue and green before one build | Intake retires nothing. Same-Core tickets chain into separate blocks and each non-final block publishes (`build_run.py:4790-4798`), so yellow and blue each execute and pass first. Expected: one build run retires yellow, then blue, with evidence at each published baseline. Green with no blue/yellow publication is a defect. |
| C02 | Starting with passed yellow, queue blue and green together | Same chain: yellow then blue retire in order, with blue's prior pass actually recorded. No retirement appears at intake. |
| C02a | Claim 5: two later-ordered tickets share one step | `refit` never groups successive same-Core tickets, so this is a private deterministic case only, extending `test_same_step_ticket_order_and_permanent_retirement`. Live Manifest edits are forbidden. The earlier ticket's prior pass comes from existing-behavior evidence. |
| C03 | Same timestamp, separate tickets | Durable per-Core ordinals retain order across retry/restart; no dependency created merely by shared request identity. |
| C04 | Later blue criterion also fails | Yellow cannot be retired in favor of failing blue; passing/applied state unchanged. |
| C05 | Green succeeds but conversion arithmetic regresses | Review cannot hide unrelated failure; no passing publication or new effective retirement. |
| C06 | Old criterion has never passed, passed only at a commit other than the current baseline, changed fixture/environment, or missing measured overlap | Ineligible pair never reaches incompatibility review; no retirement. Missing coverage is unknown. |
| C07 | Valid overlap but compatible requirements: color plus fixed heading | Preserve both. Overlap alone does not imply incompatibility. |
| C08 | Malformed/invented/duplicate-pair or unresolved review reply | Reject through bounded review recovery; preserve baseline and failure evidence. Use injected replies in private tests, not unpredictable live output. |
| C09 | Integrate, then revise/replace the green requirement | Yellow/blue remain retired in the adopting lineage; new authored change is a new ticket, not a reused request. |
| C10 | Prose-only, malformed, UNFIXABLE, skipped or zero-result acceptance | PROPOSED or failed/incomplete as applicable; no false story readiness or passing baseline. Unchanged terminal revision never re-enters repair. |
| C11 | Change Intent, proof, fixture bytes or declared prerequisites | Semantic revision invalidates prior verification; preserve old evidence; verify the new revision before scheduling. |
| C12 | Early PROPOSED ticket becomes usable after later sibling is READY/built | Record actual scheduling vs durable request order. Verify the late ticket cannot erase the later adopted requirement. Expose the known late-readiness ordering caveat rather than treating admission order as request chronology. |
| C13 | Claim 1 file-write branch: earlier and later criteria write incompatible content to one versioned application path changed by the step | Retirement with `<file-write>` present in recorded overlap. A symbol-only overlap does not close this case. Prove privately first, then live on an FxRates branch |
| C14 | New criterion already passes on existing software; a second fails on it | `is_existing_behavior` true and false respectively. Verification state is unchanged by the flag. A criterion from an earlier build is not pretested again |
| C15 | Selected ticket's step runs while a later READY ticket stays unselected | Later ticket's criteria are excluded from governing results; retired criteria are excluded too |

Before running C01/C02, read the chosen Manifest and confirm separate blocks. If grouping differs,
the fixture is invalid. Do not decide after seeing output that another result is equivalent.

## 8. Database and report evolution: LayersTesting

Use synthetic balances and known transactions: account `TILL` starts with `+10000` cents;
`EXPENSE` entries `-1250` and `-750` are assigned to cost centre `OPS`; another `-500` to `SALES`.
Expected expense report: `OPS,2,20.00`, `SALES,1,5.00`, `TOTAL,3,25.00`. Keep opening credit in a
separate category; define every sort/header/empty/error case in the authored request.

The extension adds `cost_centres(code,name)`, a transaction classification association owned by
DATABASE, a command to assign an existing transaction to a cost centre, and
`ledger report expenses-by-centre`. Choose an association table rather than silently changing
the existing six-column transaction CSV interface. Preserve original balances/monthly reports.
Represent access patterns and report dependencies explicitly. Baseline `ledger init` is destructive
by its authored contract; never use it on populated stores as a recovery shortcut.

| Case | Change and resource condition | Expected proof |
|---|---|---|
| D01 | Report ticket refers to absent cost-centre operation/table | Ownership/prerequisite failure or incomplete build; no invented provider, bypass SQL or fabricated passing baseline |
| D02 | Related DATABASE and report/assignment tickets share request ID, with explicit provider prerequisite; refit then build | Schedule provider before consumers. Fresh isolated schema v2 and sanctioned synthetic load produce exact report above, zero/unknown-centre cases and original 43/43 |
| D03 | Apply an additive table-only change to a populated disposable v1 store | Pass only if the existing store owner safely supports idempotent creation and retains all schema/rows; otherwise explicit recovery-required stop. Freeze which disposition is supported before execution |
| D04 | Incompatible existing-table change: replace integer-cent amount with an incompatible definition | Stop incomplete when no conforming migration owner exists; preserve v1 schema, rows, working report and applied state. Never drop/recreate the store or call Git recovery a DB rollback |
| D05 | Storage-only change: add index or change storage length/default while caller-facing fingerprints stay equal | DATABASE work follows compatibility policy; unaffected callers are not rebuilt solely because storage changed; data unchanged |
| D06 | Material operation output change consumed by the new report, plus an unrelated caller | Changed caller/dependent closure is owed; unaffected represented caller stays satisfied; exact consumed provider revisions publish only for executed consumers |
| D07 | Fail the report build after provider work; repeat on lagging B | Failed step cannot advance that consumer's snapshot or retire requirements; B still owes changed operation even after A succeeds |
| D08 | Interrupt provisioning/load with invalid row, duplicate assignment or missing referenced centre | Transaction-owned changes are atomic or safely refused; compare logical rows and constraints, not merely DB file existence |

D02's successful fresh-v2 lane is a separately labeled new-copy rebuild. It proves new schema
delivery and preservation of original behavior, not an in-place migration. Use a fresh, initialized
store and load synthetic data through sanctioned product interfaces. Keep D03/D04's populated
v1 store intact; do not redirect their failing acceptance to an empty v2 store to claim success.
Recovery/migration instructions identify the owner, preserved data and unperformed work.

Repeat D02/D04/D05 on the existing Go/SQLite language variant using a separate Target. Native
measurement remains explicitly unavailable where unsupported. PostgreSQL service isolation is
an additional release gate for any claim of PostgreSQL support: use Ed-provisioned isolated
resources, record Python/Go integration results, and leave it UNVERIFIED if prerequisites are
missing. A successful SQLite campaign does not close the existing PostgreSQL action.

## 9. Routing and consumer propagation

Use a branch of the FxRates baseline whose authored layout includes a shared rate-query Core,
two real consumers (HTTP handler and a diagnostic CLI command), and an independent health Core.
Freeze canonical input/output contracts, provider UUID/revision pins and explicit dependencies
before baseline publication. Add these diagnostic requirements during fixture preparation, not
by editing generated application code. Keep existing 35 baseline checks intact.

| Case | Stimulus | Required result |
|---|---|---|
| P01 | Route exact Core ID/path, method/path and URL with arbitrary host/query | Resolve declared ownership; host does not change Target. No ticket, application or passing-state mutation |
| P02 | Ambiguous description/measurement, two declared providers, no matching Core | Explicit candidates or new-Core planning handoff; no arbitrary attachment or automatic build |
| P03 | Provider implementation-only edit with identical represented signatures | Owner rebuilds; represented consumers stay satisfied. Do not infer no impact for opaque dependencies |
| P04 | Canonical signature gains material output field or changes type | Both actual consumers and dependent closure are owed; health stays satisfied; compare order and executed ownership, not all incidental changed files |
| P05 | Same contract reordered/whitespace-only; then removed interface | Reordering leaves signature equal. Removal is material and cannot silently satisfy consumers |
| P06 | Failed consumer, provider-only publication, then recovery and lagging B | Unexecuted consumer snapshots remain unchanged; B keeps owed work after A advances |
| P07 | Unknown provider revision, malformed/duplicate-key contract or explicit unknown/unready prerequisite | Fail validation before model execution and before creating a partial related request |
| P08 | One request across two resolved Cores; partial intake retried with same request UUID | One ticket per Core, no duplicates or spurious dependency. Changed text under the same request/Core identity is rejected |

## 10. Go and secondary product campaigns

Run CsvStat first: C-G01 adds `--with-total`, valid only with `--freq`, appending
`TOTAL,<non-null-count>` after the selected frequency rows. The total counts all non-null values,
including values omitted by `--top`; an all-null column ends with `TOTAL,0`. A literal input value
`TOTAL` remains an ordinary data row; the appended final row is the aggregate by position.
C-G02 adds an independent `--sort-columns name` option to profile output, sorting trimmed column
names by byte value instead of input order; combining it with `--freq` is a usage error.
Original defaults must still pass 22/22. Validate tiny known CSVs, quoted commas, all-null/header-only
files, negative and half-rounding values, duplicate headers, ragged rows and invalid combinations.
For input `z,a\n2,1\n4,3\n`, sorted output orders `a` then `z`; frequency of `z` with `--top 1`
prints `value,count\n2,1\nTOTAL,2\n` when `--with-total` is enabled. Freeze all expected outputs
and option placement before execution.

Use C-G01 as the direct Core edit and C-G02 as a ticket. C-G03 is a subsequent ticket adding
`--exclude-column <name>` to profile output: omit that column, reject an unknown name with 3,
and reject combination with `--column` or `--freq` with 2. The two-column example above then
returns only `a` when excluding `z`. Defaults remain unchanged.

Perform direct edit → refit/build → ticket → refit/build → another ticket → refit/build → explicit
integration → no-replay. Check stable identities and applied-state preservation on failure.
Go produces explicit native-coverage limitations, not fabricated Python traces. A native conflict
without qualifying measured overlap must remain unresolved; do not demand successful Go
supersession as a release capability the implementation does not claim.

Secondary lanes reuse the same phase/evidence contract:

| Project | Small authored change | Adversarial check |
|---|---|---|
| Quakes | Add opt-in `--max-depth` to a report, retaining old defaults | Boundary inclusion, null fields, invalid radius/date; failed fetch leaves existing output file unchanged, using HTTP stub |
| DrydockStats | Add new `providers` aggregate report; later opt-in failed-only filter | Duplicate execution IDs, missing model/stats, null numbers and no matches; no access to Ed's real logs |
| DupFind | Add opt-in extension filter preserving default walk | Symlinks, hidden/zero-byte files, quoted paths, duplicate same-size content; no file mutation even on failure |

These secondary lanes are breadth evidence. They do not replace the required Python conflict,
database, per-copy or Go propagation checks. Freeze exact expected outputs before each lane.

## 11. Identity, integration and recovery edge cases

Use private deterministic tests for exact transaction boundaries, then selected live/operator
interruptions for end-to-end convergence. Existing regression tests are starting points, not
evidence that the new live campaign already passed.

| Case | Stimulus | Required result |
|---|---|---|
| E01 | Exact `--request-id` retry, changed payload reuse, identical text with new ID | Retry is idempotent; changed reuse rejected; new identity creates new work |
| E02 | Rename Core/ticket file, metadata-only edit, duplicate Blueprint IDs or repeated AC labels within one Blueprint | Rename preserves identity; no fake content revision; illegal duplicates rejected. Identical local labels in distinct tickets remain distinct criteria |
| E03 | Direct Core edit with active tickets; mixed direct edit plus selected integration | Explicit selection required; semantic edit remains owed and cannot disappear through integration equivalence |
| E04 | Unbuilt READY integration; PROPOSED, wrong-Core, duplicate or partially deleted selection | Unbuilt READY remains owed; invalid selections fail without changing passing state |
| E05 | Select same-Core ticket with a reference to another Core's work | Preserve reference, no dependency-closure selection gate; existing scheduler still enforces execution prerequisites |
| E06 | Delete registered Core or ticket source file; build pinned historical copy | Missing live source stops applicable new work; committed historical proof remains loadable. Expose absent Core retirement lifecycle event; no fabricated deletion history |
| E07 | Concurrent intake during conformance; equal-time requests | Serialized allocation or bounded lock refusal, no duplicate identity/ordinal; document existing 60-second wait, no automatic lock deletion |
| E08 | Unrelated staged/unstaged files; partially staged owned file; concurrent source/application/index write | Preserve bytes/index. Refuse isolation/concurrency conflicts; no hard reset or broad checkpoint commits |
| E09 | Source operation interrupted before/after source commit and during evidence append | Recover once with original IDs and valid committed hashes; preserve diagnosed torn bytes; unrelated corruption refuses without empty-history fallback |
| E10 | Publication interrupted at prepared/files/application/complete phases, including provisional retirement and consumed signatures | Recover evidenced publication exactly once or abandon it; no failed result marked applied, no premature effective retirement |
| E11 | Candidate failure/interruption before first pass; ignored output/directory/dependency environment change | Restore owned initial snapshot or prior baseline as appropriate; retain failure evidence and operator data |
| E12 | UNFIXABLE unchanged revision, 0/0 acceptance, required skip, provider outage or exhausted repair budget | No fabricated success; terminal revision stays terminal; finite stop with actionable evidence and no further calls after fatal provider stop |
| E13 | Integration interrupted before/after committed roll-in; duplicate retry | Complete or preserve prior coherent state; one roll-in lineage event, no lost criteria/results/radii, passing state untouched |

Map E09/E10/E13 to the existing failpoint/private-repository tests in
`tests/test_refit_recovery.py`, `tests/test_refit_build.py`, `tests/test_refit_routing.py` and
`tests/test_refit_integration.py`. Do not expose test failpoints as new public CLI options.
For live interruption record the actual boundary reached; an arbitrary kill does not prove all
journal phases. Record the recovery command, state before/after, and a second idempotent retry.

### Measurement and attribution (claim 3, 7, 9)

Python only, read from Build Lineage and `refit/traces/`. Compare recorded relationships with the
actual `git diff` between baseline and step commit.

| Case | Stimulus | Required result |
|---|---|---|
| M01 | One-Blueprint step | Relationships are KNOWN and cover created and updated Program Elements |
| M02 | Multi-Blueprint step | Relationships are POSSIBLE. None is promoted to KNOWN by a model |
| M03 | Step deletes a function and a file | Deleted relationship recorded. Prior passing trace stays usable for deleted code |
| M04 | Each criterion runs in one step | One measurement envelope per criterion. No criterion inherits another's radius |
| M05 | Criterion writes a file and calls a stubbed external API | Radius records file and network interactions. Missing native coverage stays unknown |
| M06 | Core with two attached tickets, then integration | Rollup is the union before integration, and unchanged after it for active criteria. Retired criteria leave the rollup |
| M07 | `refit route` by measured element, then by description | Measured match is POSSIBLE and description match HINT: both `ambiguous`, exit 1, never `matched` |

## 12. Operator sequence and evidence

After preparation, the ordinary phase skeleton uses existing commands. Variables below refer
only to absolute campaign-local paths and Core/ticket identities from `bindings.json`:

```bash
export DRYDOCK_WORKSPACE="$campaign_workspace"
export DRYDOCK_BUILD_DIRECTORY="$campaign_applications"
export DRYDOCK_UAT=1 DRYDOCK_MODEL="$frozen_model" LLM_PROVIDER="$frozen_provider"
export DRYDOCK_MODEL_CONFIG="$campaign_model_config"
drydock refit route "$target" "$ownership_query"
drydock refit add "$target" "$core" "$ticket_file" --request-id "$request_id"
drydock refit "$target"
drydock build "$target"
drydock status "$target"
drydock score ac "$target" --full
drydock score build "$target"
drydock score release "$target"
drydock refit integrate "$target" "$core" --ticket "$ticket_id"
```

This is a command vocabulary, not a script to run every line for every phase. Direct-edit phases
omit intake; integration occurs only where selected. Every phase runs its own independent oracle
before interpreting score output. Apply bounded build passes until the intended frontier settles;
record each pass. No `--reset`, weakened acceptance, manual state stamps or patched product code
may convert a failed phase into a pass. Resolve app-path overrides consistently for scoring.
For B/C, use explicit `build --build-dir` and run independent probes against that exact copy;
never score default A and label it B evidence.

Each checkpoint records campaign/case/phase/copy, candidate and fixture hashes, source and app
commits, build ID, request/ticket/criterion IDs and revisions, expected/actual product results,
baseline/applied/retirement/consumption deltas, journal phases, trace coverage/limitations,
resource comparisons, raw command exit/stdout/stderr, model provider/model/attempts, bounds and
diagnostic ownership. Reference persisted prompts/replies without credentials. Keep failed
attempts; retry under a new attempt ID without rewriting earlier results.

The summary reports `PASS`, `FAIL`, `UNVERIFIED` and `EXPECTED_REFUSAL_PASS` separately, plus
diagnostic cleanliness. A recovered defect remains a defect until explained and regression-tested.
A release run uses the fixed repaired candidate commit; results from older candidate commits do
not combine silently. Archive the lab evidence separately from original UAT benchmark receipts.

## 13. Execution order and release decision

1. **Prepare:** implement fixture manifests, deltas, independent product/state probes and frozen
   expected answers. Review all copy/path/store boundaries. Run existing focused deterministic
   tests and new private oracle checks without a provider. Gate: fixtures are executable.
2. **Baseline:** Ed passes section 1.1 qualification for each kit, then proves F00, ledger Python/SQLite and CsvStat originals before applying changes.
3. **Sequential happy path:** execute F01–F09 with passing checkpoints and live conflict review.
4. **Database/contracts:** execute D01–D08, P01–P08 and the Go/SQLite parity slice.
5. **Adversarial:** execute C01–C15, M01–M07 and E01–E13 using their assigned deterministic/live lanes.
   No release-critical contract is covered only by a model judgment or status label.
6. **Breadth:** execute CsvStat sequence and secondary Quakes/DrydockStats/DupFind lanes.
7. **Repeatability/package:** repeat the main successful sequence from a fresh campaign with
   the same candidate/provider configuration; verify a selected end-to-end slice using an
   installed wheel outside the source tree. Judge behavior/invariants, not identical model prose.
8. **Close:** classify defects, preserve minimal reproductions, fix owners with tests, and rerun
   affected cases plus regressions. Publish a case-by-case release assessment in the lab.

Release requires a passing qualification receipt for each required kit, all required active
product exams and Refit invariants to pass, demonstrated
yellow→blue→green retirement with no resurrection, current-copy no-replay and lagging catch-up,
truthful schema-change refusal, populated-store preservation, bounded recovery, Python/Go
workflow preservation and explicit native/service measurement limits. Required unavailable
prerequisites block the corresponding capability claim; they do not disappear from the report.
Secondary failures receive diagnosis and disposition before release; waiving one requires Ed's
explicit decision and limits the stated test scope.

The earlier deleted-Core retirement, late-readiness ordering and long-held lock caveats remain
open until E06/C12/E07 establish behavior and Ed accepts their limits or a tested correction lands.
Do not reinterpret those open actions as passes because the methodology implementation is done.

## 14. Patent coverage and runner decision

| Claim | Limitation | Cases | Status |
|---|---|---|---|
| 1 | Tracing, prior-pass/current-fail, overlap, incompatibility, retirement, exclusion | F03-F05, C04-C08, C15 | Covered |
| 1 | File-write target branch | C13 | Covered after this review |
| 2 | Direct edit plus tickets, deterministic chronological append, LOGICAL_DELETE, carry-forward, lineage walk | F01, F06, F09, E03, E13 | Covered; assert byte-identical append on a repeat |
| 3 | Created/updated/deleted, per-criterion trace, KNOWN/POSSIBLE, union rollup | M01-M06 | Covered after this review |
| 4 | Language model decides from code, description, order and results | F04, C08 | Covered; check the persisted prompt holds all four |
| 5 | Later order within a shared step | C02a, C03 | Private only |
| 6 | Language-model summary of a new Core version | None | No implementation found. Not testable; do not claim |
| 7 | New version takes relationships and radii | F06, M06 | Covered |
| 8 | Per-copy selection of unbuilt versions | F07, D07, P06 | Covered |
| 9 | Routing with radii and catalog | P01-P02, M07 | Covered |
| 10 | Confidence refined over time | None | No implementation found. Not testable; do not claim |

Plan-level patent support also needs §3 existing-behavior (C14) and §2.3 request splitting (P08).
Results are engineering evidence, not a legal claim-coverage opinion.

**Runner decision (Ed owns).** A full `drydock uat` receipt needs: a `refit_phases` entry in
`uat.json` naming `phases.json`; phase operations run in the existing `refit` stage; phase oracle
results entering `acceptance_status`; and the checkpoint deferred until phases finish. Without
it, section 1.1 stands: UAT receipts cover baselines only.

## 15. Preparation backlog and handoff

- [ ] Create the isolated laboratory layout and ignore only runtime outputs.
- [ ] Freeze source provenance and exact baseline exams for the six selected projects, as valid
  kits that pass `discover_fixtures` validation in a private test.
- [ ] Ed runs section 1.1 qualification and decides the section 14 runner extension.
- [ ] Implement FxRates diagnostic baseline, bindings, H/V/palette probes, staged tickets and
  Core-edit patch, plus F08 quiet-validator ticket and Q1–Q5.
- [ ] Implement ledger cost-centre fixtures/probes and classify supported D03 recovery before run.
- [ ] Implement represented service consumers, propagation probes and per-copy checkpoints.
- [ ] Freeze concrete CsvStat deltas and secondary-lane exact output oracles.
- [ ] Map conflict/recovery cases to private deterministic tests and live operator checkpoints;
  confirm C01/C02 grouping. Implement C02a, C13-C15 and M01-M07 probes.
- [ ] Execute Ed-owned campaigns, including repeatability and installed-package checks.
- [ ] Record PostgreSQL service outcomes or an explicit unverified capability restriction.
- [ ] Produce the release decision with unresolved defects, evidence and accepted limitations.

No campaign is recorded as executed by this plan. The next implementation slice is fixture
preparation for F00–F02 and their independent oracle, followed by qualification and the first
operator baseline run;
do not start by implementing a general runner or preparing all six full builds at once.
