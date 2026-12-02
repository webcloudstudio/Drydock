# MEMORY: UAT FxRates

| Field | Value |
|---|---|
| Version | 2026-11-04 V12 |
| Description | FxRates source fidelity, grader lifecycle and managed-state diagnosis. |
| Target | FxRates |
| Evidence root | /mnt/c/Users/barlo/projects/drydock/uat/FxRates |

## Intent

Preserve evidence-backed diagnosis and the operator review handoff for FxRates.

## Guardrails

- `2026-10-27` · UAT and published evidence are owned by Ed; diagnosis never executes or mutates them.

## Details

### Current contract

Approved source intent governs generated criteria and implementation. See
[build](../../../commands/build.md), [foundations](../../../topics/foundations.md),
[uat](../../../commands/uat.md) and [diagnostic contract](../../ddk-uat.md).
Investigation writes only this memory and its index. Repairs require explicit authorization.
Managed state is preserved; a fingerprint alert does not establish logical data loss.

### Run 20261027.152427

Receipt: failed / execution ERROR / acceptance NOT_RUN; initial-build-1 exit 1;
24 built, 1 failed, block-16 accept-001-grader. Not clean. Framework receipt revision
c62f2e158c62b51800e7a80ad02746d14a40f381; claude haiku build / sonnet plan.
Source revision unknown independently of the receipt. All paths below are relative to the run.

**FX-001 — source-to-plan init contract conflict; open.**
`workspace/targets/FxRates/blueprint/sources/INSTRUCTIONS.md:22,67` explicitly specifies a
fresh grader database and init dropping/recreating rates. `sources/run.sh:27` unconditionally
sets DATABASE_URL to a new mktemp directory. Generated FEATURE-InitCommand.md:15-19 instead
requires DELETE through rates.delete_from_date against provisioned schema and forbids DDL.
Its acceptance seeds a pre-existing schema and never checks fresh-store init. This is a proved
source fidelity defect, not proof the supplied grader independently invented an unauthorized
scratch store. Ed now states the intended workflow is grading the working provisioned database;
that differs from the preserved kit brief and must be resolved at the governed input rather than
patching the application to satisfy the incompatible generated and imported contracts.
Execution 20261027.170854.522Z-c29cd1c4 returns provider rc=0 but reports grader 11/35;
its scratch-only schema probe reports 35/35, without a persisted implementation fix.
Evidence: evidence/prompt_outputs/20261027.170854.522Z_fxrates_build_claude.output.txt;
evidence/provider_raw matching stem; generated FEATURE-InitCommand.md; source brief/run.sh.
Deterministic proof to implement: source-contract comparison and fresh/unprovisioned versus
provisioned-store grader neighbor; never execute the published grader during diagnosis.
Drydock AgentStore separately provisions its disposable schema: this grader overrides that DSN.
Fix: none. Outcome: open. Spec divergence: generated Blueprint contradicts imported source;
master specification not edited.

**FX-002 — managed-state fingerprint alert; causal mechanism undetermined; open.**
Terminal gate is managed-state violation before deterministic acceptance, separate from FX-001.
Agent raw Bash explicitly opens sqlite3.connect('data/app.db') to inspect sqlite_master outside
its disposable DSN. It reports no tracked file changes, which does not cover ignored DB/WAL.
AgentStore compares SHA256 of main file and WAL, not logical SQLite content. Snapshot is
workspace/targets/FxRates/evidence/managed-state/sqlite-e5ov3t78/app.db.
Read-only immutable inspection of snapshot and current build/FxRates/data/app.db finds identical
sqlite_master definitions (rates plus three indexes) and zero rates rows in each. No logical
loss is established; immutable inspection excludes any still-live WAL contents. A WAL checkpoint
or journal lifecycle change remains a hypothesis, not a proved cause or permission to restore.
Deterministic proof needed: temporary WAL database, snapshot/fingerprint, agent-equivalent
read/close, logical comparison and deliberate committed-write/deletion neighbors. Inspect all
remaining sidecars read-only before any operator recovery decision. No automatic overwrite.
Fix: none. Outcome: open; prior 938021a detection/recovery is active but not cleanly verified.

**FX-003 — planning executable declarations; independent advisory; open.**
04-plan.stdout.log:115-118 reports two FEATURE-OfflineTestRun criteria without Requires
executable=sh. No evidence connects these warnings to FX-001 or FX-002. The third warning is
successful SQLite construction/connectivity information, not a defective recovery.
Fix: none. Outcome: open.

### Continuation

Verified from cli.py _uat_resume_selection and uat.py default_resume_stage:
`drydock uat resume FxRates --run 20261027.152427` resumes the failed lifecycle stage.
There is no --resume option. Explicit equivalent:
`drydock uat FxRates --run 20261027.152427 --stage build`.
Build block-16 is not UAT step 16. The recorded build command is UAT step 10;
resuming Build retains completed stories rather than restarting init/plan.
These commands are handoff syntax, not a claim that unresolved causes are repaired.

### Authorized source repair — 2026-10-27

Ed explicitly authorized edits to the kit sources and supplied grader, then required a complete
fresh run because instructions changed. This exception permits kit input changes, not historical
run mutations. Changed kit files: sources/INSTRUCTIONS.md, bin/run.sh, README.md.
The brief assigns schema provisioning to DATABASE and defines init as deleting all rates through
the persistence interface, preserving schema. The grader preserves configured DSNs, resolves
DATABASE_URL then DATABASE_PATH then APP/data/app.db, and refuses missing stores/tables through
a read-only preflight. It creates no replacement store or schema. Its 35 checks and expected
answers are unchanged. Grading explicitly owns and resets the dedicated test store's rows;
agent grading uses the inherited Drydock-provisioned test store.

Verification uses only /tmp/fxrates-grader-check-vd9ry9n9: copied application code, a SQLite backup
of provisioned data, and the corrected copied grader. No UAT command or historical grader was
executed. Shell syntax and missing/empty-store negative checks pass without schema creation;
full grader passes 35/35 in each of three configurations: default path, sqlite:// DATABASE_URL
with a conflicting DATABASE_PATH, and DATABASE_PATH alone. The conflicting path is never created.
All 35 checks and expected answers are byte-identical to the preserved grader.
This verifies grader compatibility, not a clean newly planned UAT.

Kit commit blocked: git add reported pre-existing uat/FxRates/.git/index.lock; no lock was removed
or modified. Source repair is unverified by UAT, and remains uncommitted in the kit until the
owner resolves the lock. Root memory/changelog commit records this handoff separately.

FX-001 now has an implemented source correction (Outcome: unverified); a fresh import/analyze/
plan/build/score is required, never a resume of 20261027.152427. The old Continuation section
above documents syntax only and is superseded for this repair. Operator command:
`drydock uat FxRates --llm-provider claude --model haiku --plan-override-model sonnet`.

FX-002 remains undetermined, not evidence requiring database restoration. Canonical deletion
protection and testing against a provisioned isolated store are separate concerns. SQLite supports
WAL; physical bytes can change without changed rows. No Drydock mutation-gate change is made
within this source repair. The fresh grader no longer discards the inherited provisioned DSN.
A recurrence of the alert needs a logical-state versus physical-file reproduction, not blind
restoration. FX-003 is unchanged.

### Final explicit-initialization repair — 2026-10-27

Ed corrected the earlier provisioned-store workaround: init creates missing schema, and testing
on a fresh store is valid after initialization. This supersedes the earlier authorized repair
entry's preservation of the grader DSN and clearing of rates. Canonical authority is Ed's latest
instruction; no master specification block is edited. DATABASE generates the script/package;
Python persistence.initialize_database(dsn) applies only idempotent creation, returns an open
database, preserves existing rows/definitions, and resolves schema.sql independently of cwd.
Ordinary opens do not initialize. The generated creation path joins acceptance rollback;
ordinary arbitrary execute_script is still forbidden there.

Kit commit `abbbb22` changes sources/INSTRUCTIONS.md, bin/run.sh and README.md: fresh temporary
grader DSN, application init before load, no harness DDL, no canonical store mutation, temporary
store cleanup. All 35 check bodies and expected answers are unchanged. The former kit index lock
cleared without assistant intervention and the three-file commit succeeded.

The first three generated-initializer regressions fail before implementation with ImportError.
Focused verification: 175 passed, 1 skipped; includes initialization and acceptance rollback,
source prompt/header and memory checks. Six integration regressions cover fresh/repeat
preservation, cwd-independent script lookup, missing script and ordinary-open behavior,
canonical acceptance rollback, destructive SQL refusal before any script statement executes,
and scratch-fixture product initialization. The isolated fresh-store grader passes 35/35 with the generated initializer and a matching init
caller. Installed-wheel resource resolution, fresh/repeat initialization and packaged diagnostic prompt
V11 pass. Both wheel and sdist builds pass; the wheel is refreshed after final prompt wording.
Repository Ruff lint/format, skill validation and diff checks pass.
Full suite: 4,633 passed, 2 skipped, 4 failed in 953.07s. Three failures were the contract-example
test helper selecting the wrong fence/example; corrected to explicit markdown/acceptance-heading
selection with actual AC blocks, preserving all expected criteria/assertions. The fourth selected
system Python 3.10 in validation child scripts because the first invocation used the venv Python
without putting venv/bin on PATH. All four checks pass on the corrected targeted rerun (7.56s).
No full-suite rerun is claimed after those fixture/environment corrections. A copied application under /tmp uses the generated library
and an explicit init caller solely for compatibility verification; no application under runs/
is patched. Fix commits: `d8b82d0` (Drydock initializer/contracts and skill handoff), `abbbb22` (kit inputs).
Outcome: unverified until clean fresh UAT evidence.

The /ddk-uat prompt V11 and skill 1.6.0 now require concrete verified recommendations for the
separate implementation loop: observed failure/owner/evidence, exact file and behavior change,
invariants, regression/passing neighbor, and fresh-run/resume boundary. Unproved or low-value
ideas stay notes. Explicit repair authorization still requires completing the repair in the
active pass. This fixes the handoff failure demonstrated by this conversation.

### Run 20261027.190646 — 2026-10-27

Receipt: failed / ERROR / acceptance NOT_RUN; initial-build-1 exit 1, block-4
managed-state violation, not clean. Framework 9024185c80f14633e56d709968c8d86cfaaea238;
Claude haiku build, sonnet plan; source revision not independently established. Paths below
are relative to this run. This is the fresh run after d8b82d0 / kit abbbb22.

**FX-002 — managed-state fingerprint alert recurred; mechanism undetermined.** AgentStore
provisioned a disposable DSN and fingerprints the canonical SQLite main file and WAL. The
provider transcript for 20261027.193228.463Z-05a4d299 records an explicit
`sqlite3.connect('data/app.db')` and sqlite_master read, bypassing the supplied DSN; WAL
sidecars were present at the beginning of the call. The physical fingerprint changed before
acceptance; the pre-call logical backup is evidence/managed-state/sqlite-2rqgxlo6/app.db
under workspace/targets/FxRates. The exact write or checkpoint and logical difference are not
established. A separate temporary SQLite reproduction shows last-connection WAL checkpoint
changes main/WAL fingerprints while preserving the row; it does not prove this run's cause.
Prior 938021a detects physical changes, and this is a recurrence of the alert, not a proved
recurrence of a logical mutation. Do not restore or weaken detection on this evidence. Next
proof: compare consistent logical backups including any WAL without mutating published evidence,
and reproduce read/close with the same connection lifecycle; deliberate committed-write and
deletion neighbors must still stop. Fix: `eebf518` logical-state comparison and agent helper delivery. Outcome: unverified pending affected-stage UAT.

**FX-004 — inaccurate vacuous-criterion warning; reporting; open.** Plan stdout flags
FEATURE-LiveVisibility.md#live-load-visible-in-rates as passing when the endpoint does nothing
because the initial probe accepts 404. The same criterion requires `load` success and then
HTTP 200 with the expected date and rate, so an absent endpoint fails the final assertions.
No causal connection to the build stop. The warning generator is `acceptance.py` and `planning_session.py`; fix `eebf518` describes the assertion rather than claiming the whole criterion passes. UAT outcome unverified; accepting 404 before data exists is not itself a
proved defect. Plan verify independently warns dispatch-exit-codes hides output; no downstream
causal link established. Plan lineage corrected unknown story id cli-usage-placeholder-none;
its effect is undetermined and requires inspecting the attribution artifacts.

**Setup evidence.** DATABASE block-2 closed/implemented before block-4; generated root
`schema.sql`, persistence package, `initialize_database(dsn)`, and Drydock-managed disposable
store already exist. FEATURE-Init requires the product's init handler to call that initializer.
The agent reports 155 tests and nine criteria passing, but the managed-state gate prevented
Drydock from executing any of block-4's 12 post-call checks. Three init criteria require the
Drydock acceptance harness and the agent did not execute them verbatim. Thus agent self-report
is not independent acceptance proof. Previous FX-001 initializer repair remains unverified.
The provided grading harness is intentionally deferred until the application is complete.
Exact setup guidance alone cannot enforce filesystem isolation. The available evidence does
not prove that schema generation or provisioning was skipped.

### Run 20261103.033142 — environment publication repair, 2026-11-02

Receipt: failed / execution ERROR / observed ERROR; initial-build-1 exit 1; framework
f881ef8589d1e39b28037b370c8b1a2e9f7751bd; Claude haiku Build / sonnet Plan.
Source revision is not independently established; preserved inputs are under this run's
sources/ and workspace/targets/FxRates/blueprint/sources/. Evidence paths below are relative
to /mnt/c/Users/barlo/projects/drydock/uat/FxRates/runs/20261103.033142. Not clean.
No UAT command was run and no published evidence was modified during diagnosis or repair.

**FX-005 — Drydock dependency-environment publication collision; implemented, locally verified;
UAT outcome unverified.** Build runs against one private application candidate for successive
blocks. publish() staged a full copy of .venv at a fixed resources/.venv/after path.
recover() skipped replacing an already identical application environment, leaving that staging
directory. The next block's copytree refused the existing directory before writing a new
publication journal. This is framework resource handling, not failed FxRates behavior or a
provider error. Owning code: src/drydock/refit_build.py BuildPublication construction,
begin, restore_attempt, publish and recover; src/drydock/target_environment.py;
src/drydock/build_run.py pre-acceptance synchronization.

Direct evidence: evidence/commands/10-initial-build-1.stdout.log records foundation 4/4,
block-2 13/13 and store-config 17/17 passing, followed by DONE and step_completed.
The matching stderr names FileExistsError on
build/FxRates/.git/drydock-candidates/f259ff43-a12f-4adc-a8c5-831ecb05fb60/resources/.venv/after.
The preserved staging directory exists; before does not. Candidate outcome.json says unpublished.
refit/builds/274bbd96-d929-4a68-9225-5d29893b3ab8.json under the Target workspace still identifies
block-2 application commit 7d8a07bd5db75634800fc2183941ef7c06ec1dd3 as the passing baseline.
MANIFEST has five closed/implemented stories, including store-config, and sixteen pending.
The console emitted DONE before publication; it does not establish that store-config reached
the application. Acceptance and scoring were never reached. The build provider returned rc=0.

Deterministic reproduction: a disposable private Target and candidate with an unchanged
environment produces publication 1 OK (no after), publication 2 OK (after retained),
publication 3 FileExistsError at resources/.venv/after. The initial new regression fails on the
old implementation because an application-only environment file appears in the candidate.
The original run is never used as an execution fixture.

Ed explicitly authorized the recommended environment redesign with "please implement".
The repair eliminates all .venv copying, relocation, per-block snapshots and before/after
resource staging. Candidate environments are reconstructed at their own paths from
pyproject.toml and uv.lock with uv sync --locked, including before post-agent acceptance.
Failed attempts restore candidate files, discard private environments and sync restored inputs.
Publication synchronizes the application environment at its actual path before advancing
Git, Manifest and passing state. Journal schema 2 adds environment completion; failed syncs
retain the files-phase journal and record their partial environment image for retry.
Concurrent operator changes remain refused and preserved. Abrupt termination inside uv can
leave an unrecorded image requiring reconciliation rather than an automatic overwrite.
Existing passing states remain readable; in-flight schema-1 journals are refused.
The governing contract is [Build](../../../commands/build.md); foundations/acceptance memory,
README and changelog document the change. No product assertions or source requirements changed.

Other run diagnostics: three undeclared-sh warnings recur in ARCHITECTURE.md arch-test-script,
FEATURE-TestSuite.md suite-runs-green and VERIFICATION.md grader-passes (FX-003 advisory).
Four route-coverage warnings are advisory and do not prove absent indirect coverage.
The DATABASE construction/connectivity message is successful verification.
sqlite_compact.md was stale and Build used sqlite.md; that fallback does not cause the fixed-path
collision. Those warnings are retained as observations, not invented prerequisites to this repair.
The pre-existing operator edits to persistence/postgres/sqlite compact files were preserved.

Resume boundary: no governed inputs or plan changed, and the failure left no publication journal.
After the repair, Ed may resume the failed Build stage:
drydock uat resume FxRates --run 20261103.033142.
Build recovers the interrupted candidate Manifest and repeats uncommitted store-config work;
earlier passing state is retained. Frozen inputs do not refresh on resume.
Close FX-005 only after clean affected-stage UAT evidence on or after the repair.

Fix: `3e9b132` — Rebuild Python environments from locked dependency inputs.
Outcome: unverified by UAT.
Verification: 13 environment-publication tests, 30 environment/prerequisite tests and 243
Build/Refit regressions passed. Repository lint, changed-file formatting, diff checks and the
extracted-wheel offline environment/prompt checks passed. Full suite: 4,933 passed, 2 skipped
in 1,194.14 seconds. All 48 memory-structure checks passed after the diagnosis update.

### Run 20261103.033142 resume — Git evidence checkpoint, 2026-11-03

Resumed Build (framework 2efcd60, claude haiku/sonnet) ran 2h7m, 305 assertions passed, then
initial-build-1 exited 1 after block-11 call 1 reported 64/64:
`Cannot isolate a path-scoped Refit commit; operator work was preserved: git failed`.
Execution ERROR, acceptance NOT_RUN. Not clean. FX-005 publication collision did not recur.

**FX-006 — Git checkpoint failure diagnostics discarded; Drydock; open.**
`target_git._invoke` (src/drydock/target_git.py:68-84) maps `subprocess.TimeoutExpired` and
`OSError` to `(1, "")`; `_commit_scoped` then substitutes `git failed`. Real git non-zero exits
print to stderr, so empty output indicates the exception path; timeout versus OSError is
undetermined. Caller: refit_transaction.py:339-343 evidence commit after phase COMPLETE.
Target repo state: refit/criteria.jsonl and operation c39448b5 staged (add succeeded, commit
did not); refit/ is 88 MB with 3,113 trace files on /mnt/c. A 30 s `commit -- <paths>` timeout
on that tree is the leading, unproved hypothesis. No lock file exists; lock-clearing is not
implicated, so the prior session's lock-retry recommendation is not supported.
Recovery: `_commit_unrecorded_evidence` (refit_transaction.py:396) recommits COMPLETE operations
lacking a committed record, so resume should recover this checkpoint.

Repair recommendation (proposed): `_invoke` returns a diagnostic naming the exception
(`timed out after Ns: git commit ...` / OSError text); callers keep their messages. Regression:
fake `subprocess.run` raising TimeoutExpired yields an error containing `timed out`; neighbor:
real non-zero git keeps stderr. Timeout sizing for commit only after that diagnostic shows a
timeout. Rerun boundary: resume Build.

Diagnosis note: an unguarded read-only `git status` on the published Target repo may have
refreshed its index stat cache; no content, ref or object changed.
Ed directed (2026-11-03) that Git checkpoint failures never stop Build and locks are
cleared. Fix: see Actions commit. Outcome: unverified.

### Run 20261103.033142 resume — FX-007 recurred via acceptance child, 2026-11-03

Resumed Build (framework 661d5b0) closed block-11 `verify-tests` (64/64 checks PASS, 32m56s),
then publication refused: `Build changed the provisioned database data/app.db during this step`.
Exit 1 at initial-build-1. Execution ERROR, acceptance NOT_RUN. Not clean. FX-008 sidecar refusal
did not recur (sidecars still present, baseline accepted): FX-008 repair (1) reached its stage.

**FX-010 — acceptance children write the provisioned store; Drydock; open. Recurrence of FX-007 by a second path.**
- Evidence: published `build/FxRates/data/app.db` `rates`=0; new candidate
  `.git/drydock-candidates/9a84531e…/application/data/app.db` holds `(1,'1999-05-03','ZZO','1.2300')`,
  mtime 2026-11-03 15:00:43Z, before the only agent call (15:11:44Z, execution 23b5d160). Same row
  as FX-007, from `tests/test_config.py:67` `committed_session()`. Read with immutable URIs.
- Cause (proved path, writer timing highly probable): 6c0c414 gave `disposable_store` only to gates
  (`acceptance_contract.py:272`). Acceptance criteria run with `{**os.environ}`
  (`acceptance.py:2717`), so AC `suite-runs-green` (FEATURE-TestSuite.md) launches `sh bin/test.sh`
  against the real `data/app.db`; the grandchild's `committed_session` autocommits (the
  `DRYDOCK_ACCEPTANCE_TRANSACTION` transaction does not span a launched process). Gates were
  fingerprint-checked and PASS, which rules them out.
- Repair (proposed): `acceptance.run_*` wraps the acceptance run in `acceptance_contract.disposable_store`
  (one copy per acceptance run, not per AC — keeps drydock-ac-rollback-per-ac), sets the child
  `DATABASE_URL` to the copy, and fails the run with the gate's message when the original store
  fingerprint changes. Regression: fixture AC launching a script that commits via
  `committed_session`; original store digest unchanged, publication succeeds. Neighbor: in-process
  `db_session` AC still sees prepopulated rows and is rolled back.
- Rerun boundary: compatible; affected-stage resume of block-11 after discarding the candidate.
- Fix (Ed-directed, 2026-11-03): acceptance runs use `store_snapshot` (snapshot → run ACs →
  restore) instead of a disposable DSN; publication refusal of a changed store removed, steps may
  change the database. Commit in git log. Outcome: unverified.

### Run 20261103.033142 resume — performance observations, 2026-11-03 (in progress)

Build closed block-11 (43m45s; agent call 7m19s) and block-12 (35m31s; agent call 27s); build
complete, post-build work running. FX-010 publication refusal did not recur.

**FX-011 — step overhead dominates; Drydock; open, undetermined in part.**
- Each step runs the full project set (64–65 ACs), not only the story's 2 (TestSuite) or 1
  (VERIFICATION), as regression. Each AC is a fresh candidate-`.venv` Python process on `/mnt/c`
  (~4.5 s each, ~5 min a pass, trace dirs 11:39–11:43, 11:58–12:03, 12:16–12:20). Block-11 ran two passes.
- Unexplained ~13–15 min gaps with no trace writes: 11:43→11:58 and 12:20:47
  (`persistence-verification.json`)→12:33:32 (`evidence/block-12.md`). Likely gates
  (`bin/test.sh`, grader) plus env sync and Git, unproved; discriminating check: per-phase
  timestamps in build stdout or a py-spy dump during the gap.
- Target Git checkpoint timeouts (30 s, `target_git._commit_scoped`, `commit -- <paths>`): the
  Target repo tracks `refit/` (177 MB, 1,344 trace dirs, ~6.7k files, one new dir per AC run),
  `BUILD_LINEAGE.jsonl` 2.5 MB and `refit/criteria.jsonl` 1.3 MB rewritten per commit, with 6,402
  loose objects and no pack, on 9p `/mnt/c`. No hooks. Pathspec commit re-stats the worktree.
- Fix (Ed-directed, 2026-11-03): step-only criteria, candidate cleanup at build end, `refit/traces/`
  ignored in Target Git. Commit in git log. Gaps not separately explained. Outcome: unverified.

### Run 20261103.185750 — foundation verification dead end, 2026-11-03

Receipt: failed / execution ERROR / acceptance NOT_RUN; initial-build-1 exit 1 at
foundation-python (block-1), zero built; not clean. Framework receipt revision
`f9ed7ad28ed9c47b5b5df24f50f136a88fa9086f`; Claude sonnet Plan / haiku Build and
inline diagnosis. Source revision unknown independently; preserved source authority is
`uat/FxRates/runs/20261103.185750/sources/INSTRUCTIONS.md`. Canonical Target spelling
and this memory's evidence-root identity were checked against actual directory entries.
All evidence paths below are relative to that run. No UAT was executed or evidence changed.

**FX-012 — foundation provisioning skips required criterion verification; Drydock; unverified.**
- Source/AC audit: the source selects Python/FastAPI/SQLite and offline tests. ARCHITECTURE
  criteria project-manifest, project-imports and project-environment measure foundation-owned
  dependency inputs, imports and `.venv` creation. No source contradiction is established for
  those three assertions. Build owns provisioning; application files and evidence are not an
  operator workaround. Governing contracts: [Build](../../../commands/build.md) and
  [acceptance](../../../topics/acceptance_criteria.md).
- Direct cause: `build_run.py:3112-3201` substitutes `baseline unavailable` observations for
  **all** checks when any authorized requirement is missing, and skips the empty baseline.
  `acceptance_status.classify_baseline` returns None for those observations. Consequently
  `BuildPublication.verification` appends no verification records. After the agent provisions
  the environment, all three post-build executions PASS, but `BuildPublication.passes`
  requires an exact-revision/environment VALID verification for every required criterion.
  Build never closes the deferred verification gap and fails after successful execution.
- Evidence: `workspace/targets/FxRates/evidence/block-1.md`, sections Pre-build observation,
  Post-build acceptance and Failure; `evidence/commands/10-initial-build-1.stdout.log`;
  `workspace/targets/FxRates/refit/criteria.jsonl` contains three execution PASS events for
  `28b711f0-fa21-55e2-9574-1d316d722525`, `e84b803d-cace-5943-a6ad-c250d72267ed`,
  `73ca979e-9698-5370-8470-eef016c2e3b4`, and zero verification events for them.
  Publication therefore preserves the prior application; cleanup removes the private candidate.
- Deterministic direct replay (2026-11-03): parse the preserved ARCHITECTURE proofs, bind their
  persistent IDs from execution events, classify synthetic observations with the exact recorded
  baseline-unavailable error: all three return None. Call current `BuildPublication.passes`
  on an uninitialized in-memory instance carrying those three pinned revisions, the recorded
  environment and preserved ledger, with all three PASS observations and no gates: False.
  This calls no constructor, runner, subprocess, Git operation or evidence writer. Initial local
  replay used local AC labels instead of persistent IDs; corrected binding produced the results above.
- Recommendation 1 (proposed): correct `build_run.py` baseline orchestration, with
  `acceptance_status.py` / `target_environment.py` adapters as needed. Before product mutation,
  execute usable checks independently rather than suppressing the block wholesale. Distinguish
  missing foundation-owned deliverables (including dependencies/environment the step creates)
  from an unavailable verification runner. Use the authorized active interpreter for a fresh
  Python foundation; classify demonstrated missing deliverables as product-missing. If tooling
  truly prevents verification, preserve/replay the pre-step image with authorized verification
  tooling before publication, excluding candidate product imports. Persist exact-revision VALID
  verification only from actual observations; retain empty-tree/vacuity checks and terminal
  UNFIXABLE protection. Never synthesize RED from an unavailable result or force an already
  satisfied valid requirement to fail. Do not weaken `passes` to accept missing verification.
- Regression/passing neighbor: private fresh Python foundation with initially absent authorized
  packages and `.venv`, fake agent/provisioner creates locked inputs and environment, real
  observation adapter records valid missing-product proofs and three PASS executions; publication
  succeeds. A mixed block must still observe checks whose tools exist. Missing actual runner,
  vacuous proof, UNFIXABLE revision, or failed governed gate must still prevent publication.
- Fix: authorized implementation below. Outcome: unverified. Compatible correction can resume this run's failed Build stage after
  narrow regressions pass; no governed input changed. Candidate cleanup means work may repeat.
  A source/AC change instead requires fresh planning; frozen inputs do not refresh on resume.

**FX-013 — incomplete governing-set error produces unsafe recovery advice; Drydock reporting; unverified.**
- `build_run.py:4361` emits only the generic governing-set failure. The text-only inline
  diagnosis receives block evidence but no exact verification rejection, then recommends
  manually recording pre-build RED after implementation, changing httpx2 conditionally, and
  retrying. That cannot establish historical execution provenance or repair FX-012. This is a
  consequence/reporting defect, not evidence of failed product code or provider transport.
- Evidence: `evidence/prompts/20261103.192440.259Z_fxrates_diagnose_claude.prompt.md`, matching
  output/raw/stderr and workspace `.llm.log`; `evidence/commands/10-initial-build-1.stderr.log`.
  The assembled prompt contains only job, generic failure/recovery and block evidence, despite
  `prompts/diagnose.md` describing code/Target state as supplied. Build and diagnose both return
  provider rc=0. httpx2 is explicitly authorized in the block and current
  `acceptance_requirements.py` recognizes it; the preserved agent transcript demonstrates
  TestClient import and an HTTP round-trip with it. No package substitution is justified.
- Recommendation 2 (proposed): expose per-criterion missing/invalid verification and gate reasons
  from `refit_build.py` to `build_run.py` failure detail; route this deterministic condition to
  framework recovery rather than speculative model instructions. In `diagnose.py` / `prompts/diagnose.md`,
  prohibit retrospective evidence fabrication and unsupported dependency substitutions. Preserve
  actual execution/verification records, require tool-backed verification through the owning path.
- Regression/neighbor: three PASS executions with missing VALID records must name those three
  IDs and missing verification; mocked inline diagnosis must not prescribe manual RED edits.
  A genuine failing criterion/gate must identify its own failure rather than missing baseline.
  Same affected-stage boundary as FX-012. Fix: authorized implementation below. Outcome: unverified.

Additional observations: all 14 preserved LLM rows report success with rc=0 and no truncation.
Plan warns once for missing executable=sh on VERIFICATION verify-grader-and-suite (FX-003),
plus four advisory GET /health coverage messages; SQLite construction/connectivity succeeds.
None causes FX-012. The build transcript records recovery from a Bash launcher invoked as `sh`
(COMPASS.md:37 requires `sh bin/test.sh`) and inherited parent pytest options; the candidate
adds a POSIX launcher and local pytest configuration and subsequently passes eight tests.
These recovered authoring errors are additional cleanliness observations; no broader framework
repair is proved by them. The post-failure build-status exit 1 is the standing block gate, not
an independent build failure. `index.html` is absent; no claim about rendered report links is made.
Earlier FX-005 through FX-011 fixes are not reverified because this run stops at foundation.

### FX-012 / FX-013 authorized implementation — 2026-11-03

Ed authorized both proposed repairs with “implement”. `build_baseline.py` now executes actual
pre-step and empty-tree observations despite pending authorized packages; fresh Targets use a
stdlib-only temporary verification interpreter, outside the application. Missing build-owned
package imports are product-missing during baseline attribution only; original declarations and
post-build provisioning checks remain enforced. Missing external tools affect only their checks.
`refit_build.passing_defects` identifies every missing/nonpassing execution, invalid/missing
verification and failing gate without weakening publication. `build_run.py` persists the details
with governing-verification phase and framework recovery; `diagnose.py` bypasses speculative
inline calls for this deterministic category. Inline prompt V2 also forbids retrospective evidence
edits and unsupported dependency substitutions; this wording is guidance, not output validation.

Initial private regressions reproduced publication failure and absent failure detail before
implementation. Verification: 171 focused acceptance/diagnosis/prompt/memory checks pass, followed by the
additional deterministic-recovery regression (1 passed). The full suite reports 4,958 passed,
2 skipped and 5 failures, all reproduced against the saved pre-repair source: existing step-only
behavior contradicts prior-sweep expectations (`test_build_recovery_scenario.py:88` and
`test_build_run.py:1645,1673,1727,1756`). These tests are unchanged; the owning Build memory
records the discrepancy. Ruff lint, changed-file formatting and diff checks pass. Repository-wide
formatting still flags unrelated `build_plan.py`, `test_database_emit.py` and
`test_shipped_database.py`. Wheel and sdist builds pass; an extracted-wheel subprocess resolves
prompt V2 and executes an isolated dependency baseline as VALID without creating Target `.venv`.
Fix: `d32b643` — Verify fresh foundation baselines before build publication.
Outcome for both findings: unverified until Ed supplies clean affected-stage UAT evidence.
No UAT command was executed and no published evidence was changed. Compatible failed-Build
resume remains the rerun boundary; original criterion assertions and governed inputs are unchanged.

### Run 20261103.185750 resume — candidate builder wrote the published tree, 2026-11-03

Resumed Build (framework `f822dc2`, claude haiku build) exited 1 in 26s at initial-build-1,
frontier load-validate / serve-http: `Application files differ from passing baseline; preserve
operator changes` (`src/drydock/refit_build.py:285`). Not clean. FX-012 stage passed (blocks 1-6
committed, last passing `092652a`), so FX-012/013 have partial supporting evidence only.

**FX-014 — candidate build prompt authorizes the published application directory; Drydock; open.**
- Evidence: baseline `workspace/targets/FxRates/refit/builds/b384c504….json` vs
  `files(build/FxRates)` differ only by untracked `tests/test_load_validate.py` and
  `tests/test_serve.py` (mtime 16:01 -0500). Writer proved: block-7 call
  `workspace/logs/20261103.205926.481Z_fxrates_build_claude.raw.jsonl` wrote all source files
  under `.git/drydock-candidates/4e70eb77…/application/` but Wrote/Edited those two tests at
  `build/FxRates/tests/`. Its prompt names the candidate as BUILD_DIRECTORY/WORKING_DIRECTORY
  (lines 24-25) yet the COMPASS guardrail (line 98) says `Authorized build directory:
  …/build/FxRates`.
- Cause (proved): `compass_guardrail.guardrail_text` renders `build_dir_for(target)` into
  COMPASS.md at import/analyze; Build injects that static block unchanged during candidate
  builds, so the agent is told the published tree is writable. No enforcement detects a write
  outside the candidate until the next BuildPublication construction refuses it.
- Consequence: the block-7 candidate lacked its two test files (effect on block-7 verdict
  undetermined: no terminal event after `step_completed`; why the original run ended before the
  22:10Z resume is undetermined). Resume is bricked until the two files are removed.
- Reporting defect: refusal names no paths and no remedy.
- Repair (proposed): (1) Build renders the guardrail per step with `build_dir=` the active
  candidate (replace the managed COMPASS block in the assembled prompt; published tree listed as
  protected). Regression: candidate step prompt contains the candidate path as the only authorized
  build directory and not `build/<Target>`; neighbor: non-candidate guardrail text unchanged.
  (2) After each agent call, compare `files(application)` with `self.initial`; on change fail the
  step naming the paths (`Build agent wrote the published application: tests/test_serve.py; work
  belongs in the candidate`). (3) Baseline refusal at `refit_build.py:285` lists added/changed/
  removed paths. Regression: published file created mid-step → step fails naming it; neighbor
  candidate-only writes publish.
- Rerun boundary: Ed removes the two untracked files from `build/FxRates/tests/` to resume, or
  fresh run after (1). Compass is frozen in the run, so (1) must apply at prompt assembly, not
  only at analyze, for a resume to benefit.
- Fix (authorized 2026-11-03): repairs (1)-(3) implemented; (2) detects at publication of
  the same step rather than per agent call. Commit in git log. Outcome: unverified.

### Run 20261104.001056 — plan acceptance-order dead end, 2026-11-03

Framework `c0c476a`, claude/haiku (sonnet for some calls). Receipt failed / ERROR / acceptance
NOT_RUN; stopped at 06-plan-repair (`acceptance criteria still cannot run after one repair pass`).
04-plan rc 0 but wrote a draft, unbuildable Manifest; 05/07 plan verify rc 1; 08 build-status rc 1
is the standing gate. Not clean. FX-014 stage not reached; its fix remains unverified.

**FX-015 — Plan authors forward-CLI acceptance and never repairs it in-session; Drydock; unverified.**
- Observed: `FEATURE-Dispatch.md` AC `dispatch-help` loops `cli_runner(cmd, "--help")` over
  init/load/fetch/serve while story `cli-dispatch` builds at block 3 and the providers build at
  blocks 5–7. `plan verify` reports four `acceptance-order` defects
  (`evidence/commands/05-plan-verify.stdout.log`). The source asks for per-command help, not for
  the dispatcher story to own it, so this is a planning-authoring defect, not kit contamination.
- Mechanism (proved): `_cli_order_defects` (`src/drydock/plan_verify.py:451`) runs only in
  terminal verification (`planning_session.py:6323`, `:7441`). The in-session artifact repair
  loop (`planning_session.py:~4170-4230`) raises criteria-missing, operation-untested and other
  kinds but not acceptance-order, so the authoring model never receives the defect while its
  batch can be re-emitted. `plan repair` then classifies acceptance-order as
  `requires_replanning` (`plan_verify.py:172-186`, `plan_repair.py:688`) and makes no LLM call
  (06 `llm_executions: []`), by contract (design/commands/plan.md, 2026-10-25 entry). The kit's
  plan → verify → repair sequence therefore cannot recover; Stage 1 prose guidance is the only
  enforcement and haiku ignored it.
- Repair (proposed): in `planning_session.py`, add an `acceptance-order` producer to the artifact
  repair defect tuple, mirroring `_criteria_missing_defects` (which exists for the same reason),
  computing blocks from the in-session `plan` and reusing `acceptance_order.cli_arguments` and the
  provider matching from `_cli_order_defects` (factor one shared pure function; do not duplicate).
  The repair instruction is the existing defect text: test the story's own interface, move CLI
  integration to a later consumer, no dependency cycle. Keep `plan repair` behavior unchanged.
- Regression: planning-session unit with a fake runner whose first batch emits a block-3 AC
  calling a block-6 `provides` command → artifact repair receives `acceptance-order`; second
  emission moving coverage passes and terminal verify is ok. Neighbor: same-block provider and
  nonzero-exit usage checks raise nothing (existing `tests/test_acceptance_order.py` cases).
- Rerun boundary: fresh run (plan output is the defect; no compatible resume).
- Fix (authorized 2026-11-03): implemented as proposed; `_acceptance_order_defects` in
  `planning_session.py` over shared `plan_verify.cli_order_findings`. 888 plan tests pass.
  Commit in git log. Outcome: unverified until a fresh FxRates run plans cleanly.

Advisory plan warnings (not causal to FX-015): `live-load-new-date-visible` accepts [200, 404];
`web-uvicorn-importable` undeclared python-package=uvicorn; Currencies AC omits GET /health.

### Run 20261104.015104 — vacuous criterion blocks versioned publication, 2026-11-04

Framework `48dfbb5`, claude haiku Build / sonnet Plan. Receipt failed / ERROR / acceptance
NOT_RUN; 10-initial-build-1 rc 1 at block-3; 11 build-status rc 1 is the standing signal.
Plan (04) and plan verify (05) clean: 77 criteria, all runnable. Blocks 1-2 closed/implemented
with foundation checks PASS. Not clean. Paths relative to the run.

**FX-016 — Plan authors a negative-only criterion that passes on an empty tree; Drydock; open.**
- Observed: `FEATURE-TestSuite.md` AC `test-suite-runner-forwards-status` (052ef83d) runs
  `sh bin/test.sh tests/no_such_test_file_for_status.py` and asserts only `returncode != 0`.
  With no `bin/test.sh`, `sh` fails, so the criterion passes with no product
  (`workspace/targets/FxRates/evidence/block-3.md:87-91`, "cannot open bin/test.sh").
- Mechanism (proved): baseline records `PREBUILD_PASSES` (`acceptance_status.py:149`).
  Versioned publication requires `VALID` for every required criterion
  (`refit_build.py:883-915`), which a prepassed criterion can never reach, so
  `build_run.py:4339` fails the block after a 7m52s call whose product passed 7/7 and 68 tests.
  The outcome was fixed before the LLM call (baseline 3/7 recorded pre-call). Plan memory
  (`design/commands/plan.md`, 2026-10-24 Criteria) relies on the build empty-tree baseline as the
  only detector; no plan-stage check or criterion-repair route exists, so rerunning
  `--step block-3` deterministically fails again.
- Repair (proposed, ordered): (1) Build: before the agent call, when a required criterion of a
  versioned-publication step records `PREBUILD_PASSES`, fail the step naming the criterion and
  stating that the criterion, not the product, must change (Plan rewrite), without spending the
  call. Regression: fake runner never invoked, error names 052ef83d; neighbor: `VALID
  product-missing` criteria proceed. (2) Plan: run the existing empty-tree observation per
  criterion in the in-session artifact repair loop and raise a `prebuild-passes` defect so the
  author adds a positive discriminator (here: the runner exists and a passing path exits 0, the
  missing path exits pytest's nonzero code). This revises the plan memory's "no new static
  gates" entry; Ed approves. Regression: fake planning batch with this exact criterion receives
  the defect; neighbor: a criterion red on empty tree raises nothing.
- Rerun boundary: fresh run (plan output carries the defect).

**FX-017 — failure provenance names the wrong story; Drydock reporting; open.**
`evidence/commands/10-initial-build-1.stdout.log:64` attributes the failure to `cli-usage`;
the only defect is 052ef83d, owned by `test-suite`. Recovery text advises
`drydock build FxRates --step block-3`, which cannot succeed for a prepassed criterion (see
FX-013). Repair (proposed): derive Story from the owner of each defective criterion in
`passing_defects`; for `PREBUILD_PASSES` name Plan rewrite as recovery. Regression: report for a
two-story block names the owning story.

**FX-014 — stray write to the published tree recurred, self-corrected.** The block-3 agent wrote
`build/FxRates/tests/test_cli_dispatch.py` (path slip omitting the candidate segment), noticed,
deleted it and rewrote it in the candidate (block-3 build summary). The prompt fix held (agent
named the published path as protected); there is still no per-call detector. Outcome: recurred
(recovered); publication refusal not exercised.

**FX-016 / FX-017 fix (authorized 2026-11-04, Ed chose A + C).** A: baseline treats an
expected-failure pass caused by a missing launched script as product-missing, not
PREBUILD_PASSES. C: defect lines name the owning story. Plan-stage check and Build pre-call
refusal dropped. Not done: post-build pass with a missing script is not rejected; Provenance
"Story:" line still shows the block's first story. Commit in git log. Outcome: unverified.

**Prior outcomes.** FX-015 fixed (plan verify clean). FX-012 fixed (block-1 foundation checks
verified and published). FX-013 unverified (advice still generic; see FX-017).

### Run 20261104.043122

Receipt: failed / execution ERROR / acceptance NOT_RUN; initial-build-1 exit 1; block-3
`web-foundation` closed/failed on AC 0f88b401 (`web-module-level-app`), 6/7, stall after 3 calls.
Framework 6331c31; claude haiku build (call 3 upgraded to sonnet, prompt limit). Not clean.

**FX-018 — Plan import normalizer rewrote a correct module import; Drydock; open.**
Model output `evidence/prompt_outputs/20261104.043731.616Z_fxrates_plan_claude.output.txt:192,222`
wrote `from app_server import main` (the `app_server.main` module). `_foundation_import_rewrites`
(`src/drydock/planning_session.py:3536`) looks up `main` in `entry_owners`, finds the cli.md
foundation's entry callable `main` (package `cli`), and rewrites to `from cli import main`
(warnings `04-plan.stdout.log:121-122`). `web-module-level-app` then fails
(`'function' object has no attribute 'app'`); `web-never-initializes-store` passes vacuously
by inspecting `cli.main`'s source. Agent correctly disputed the AC; Build cannot edit criteria.
Repro: `_foundation_import_rewrites("from app_server import main\n", entry_owners(["python.md","fastapi.md","cli.md"]))`
returns the `cli` rewrite. Repair (proposed): skip the rewrite when the statement already imports
from a package some selected foundation publishes (`node.module` top package in
`{c.package for c in owners.values()}`); invented packages still rewrite. Regression: that input
returns `None`; neighbor `from marina_app import create_app` still rewrites to `app_server.main`.
Rerun boundary: fresh run (plan output changes). Fix (authorized 2026-11-04): guard implemented
as proposed with regression `test_plan_keeps_an_import_from_another_selected_foundation_package`;
commit in git log. Outcome: unverified.

FX-016 / FX-017: not exercised (run stopped at block-3 before the test-suite story); remain unverified.

### Run 20261104.055557 — import-only foundation criterion judged vacuous, 2026-11-04

Receipt: failed / ERROR / acceptance NOT_RUN; 10-initial-build-1 rc 1 at block-1 `foundation`
(closed/failed, "Refit governing set incomplete"); 11 build-status rc 1 is the standing signal.
Framework a64535b; claude haiku. Plan and plan verify rc 0. Not clean.

**FX-019 — static vacuity check ignores import failure; Drydock; open.**
- Observed: ARCHITECTURE.md AC `foundation-package-layout` (e35935be) is
  `importlib.import_module(name)` for app_server/persistence/cli, no assert. Baseline ran it red
  (0/3 on empty tree), yet `acceptance-status.json` records `ALWAYS_PASSES vacuous` "proof
  contains no assertion, raise, or failing exit"; the agent's product passed 2/3 + 25 tests.
- Mechanism (proved): `acceptance_status.py:138-141` applies `analyze_proof` before observations;
  `proof_integrity.analyze_proof` counts only assert/raise/checker/exit, so `import x`,
  `from x import y`, `importlib.import_module` and `__import__` — which raise ImportError — score
  as cannot-fail. ALWAYS_PASSES is terminal/excluded, so the governing set can never complete
  and `--step block-1` repeats deterministically.
- Repro: `analyze_proof("import app_server\n")` and the e35935be body both return ok=False.
- Not causal: the agent's "not checked in the git index" line is its own unverified-item note;
  Git checkpoints at block-1 succeeded (`10-initial-build-1.stdout.log:12-22`).
- Repair (proposed): in `proof_integrity.analyze_proof`, treat live `ast.Import`/`ast.ImportFrom`
  of a non-stdlib module and calls named `import_module`/`__import__` as meaningful failure
  paths; imports inside a swallowing `try` stay dead via `_live_block`. Regression: the
  e35935be body and `import app_server` are ok=True; neighbor: `import os` alone and
  `try: import x\nexcept ImportError: pass` stay vacuous.
- Rerun boundary: fresh run or `drydock build FxRates --step block-1` resume (status recomputes
  from code digest; verify the resume reclassifies before relying on it).
- Fix (authorized 2026-11-04): implemented as proposed in `proof_integrity.py`; regressions
  `test_import_only_product_proof_can_fail`, `test_stdlib_or_swallowed_import_stays_vacuous`;
  586 acceptance-area tests pass. Commit in git log. Outcome: unverified.
- Resume of 20261104.055557 on 3fc92fc recurred: `acceptance-status.json` kept the 06:05:53
  vacuous verdict because `record_baseline_status` preserves a terminal status while code_sha256
  is unchanged. Fix (2026-11-04): a vacuity verdict the current analyzer no longer reaches is
  replaced; regressions in `tests/test_acceptance_status.py`. Outcome: unverified.
- Second stale holder (2026-11-04): `refit_build.BuildPublication.verification` reused the
  `criteria.jsonl` ALWAYS_PASSES row over the fresh status, and the resume rule dropped a fresh
  existing-behavior status. Both now yield to a non-vacuous fresh classification; regressions
  `test_verification_replaces_a_stale_always_passes_record`,
  `test_a_resumed_green_tree_replaces_a_stale_vacuity_verdict`. Outcome: unverified.
  Unrelated pre-existing red: `test_build_recovery_scenario.py::test_partial_regression_recovery_exhaustion_and_resume`
  fails at HEAD without this change.

Prior runs: 20261104.035430 stopped at plan-repair (`arch-project-files` imported `persistence`
before its block — FX-015 class, plan verify caught it). 043122 = FX-018. 015104 = FX-016/017.
Each fresh plan surfaces a different criterion-authoring defect; none share a cause.

### Run 20261104.055557 resume — FX-019 fixed; store-init built before persistence, 2026-11-04

Resume on 393134c, finished 16:55:59Z. Receipt failed / ERROR / acceptance NOT_RUN;
10-initial-build-1 rc 1 at block-2 `store-init` (closed/failed, 3 of 7 calls, stall). Not clean.
Block-1 `foundation` closed with e35935be, 3bf2e480, b521aec3 PASS
(`10-initial-build-1.stdout.log:16-22`); `acceptance-status.json` e35935be VALID product-missing.
**FX-019 outcome: fixed.**

**FX-020 — Plan schedules a persistence consumer before the DATABASE story; Drydock; open.**
- Observed: MANIFEST story 2 `store-init` (block 2) `consumes: persistence.initialize_database`,
  `stack: persistence.md`, `depends: foundation` only. DATABASE.md story `database-schema` is
  block 3. ACs 98b16454 / 8f38302e run `./fxrates init` and fail rc 1; agent blocker: "The
  DATABASE step has not produced `persistence/`." 4/6, baseline 4/6, no call can fix it.
- Mechanism (proved): `persistence/` is generated at the DATABASE.md story's step.
  `plan_graph` interface-dependency check (`plan_graph.py:301`) only fires when some story
  `provides` the interface; nobody provides `persistence.*`, so it passes silently.
  `plan_verify._persistence_order_defects` (`plan_verify.py:380`) only inspects criteria that
  import `persistence`; these criteria launch a subprocess, so it misses them too.
- Same class as run 035430 (`arch-project-files` imported persistence early), which plan verify
  caught only because the criterion imported it directly.
- Repair (proposed): in `_persistence_order_defects`, also emit `persistence-order` for a story
  built before the DATABASE.md story whose `consumes` names `persistence.*` or whose `stack`
  includes `persistence.md`, with message "add `depends: <database story>`". Plan's in-session
  repair then re-blocks it. Regression: manifest fixture with this exact store-init/database-schema
  pair yields one defect naming `database-schema`; neighbor: same story with
  `depends: database-schema` (block 4) yields none.
- Rerun boundary: fresh run (plan must change; a resume keeps this Manifest).
- Fix (authorized 2026-11-04): implemented as proposed; regressions
  `test_a_persistence_consumer_built_before_the_database_step_is_a_defect` (red before fix) and
  `..._after_the_database_step_verifies_clean`; 1241 plan-area tests pass. Defect is a replan-class
  authoring defect, so plan verify stops the run rather than Plan repairing it in-session.
  Commit in git log. Outcome: unverified.
- Recovered note (not a finding): agent reported "the restore between passes reverts my files,
  so I reapplied them"; expected candidate reset between calls, unproved defect.

FX-016 / FX-017 / FX-018: their blocks not reached; remain unverified.

### Run 20261104.213925 — stray published-tree writes stop publication (FX-014 recurred), 2026-11-04

Receipt: failed; 10-initial-build-1 exit 1 (46m34s), 11 build-status exit 1. Not clean.
Story `load-rejection` closed/implemented, execution 20261104.222558.657Z-53576ae6, model
claude-haiku-5-5. `BuildPublication.publish` (`src/drydock/refit_build.py:986`) refused:
published tree gained `tests/test_fetch_download.py`, `tests/test_load_rejection.py`,
`tests/zz_probe.txt`.

**FX-014 — recurred (fatal).** Raw transcript
`evidence/provider_raw/20261104.222558.657Z_fxrates_build_claude.raw.jsonl`, tool calls 14-17, 26,
27, 29: Write/Edit with absolute `…/build/FxRates/tests/…` (candidate segment omitted) while cwd
and all Bash calls used the candidate. The agent then could not find the files in the candidate,
ran `find /`, wrote `zz_probe.txt` to the same wrong path to debug, and finally rewrote both tests
in the candidate by Bash heredoc. Candidate work is complete; only the published tree is dirty.
The 5188c72 prompt fix held textually (prompt line 108 lists the published path as protected), but
the absolute published path in the prompt remains a lure for Haiku path completion, and nothing
detects the stray write until publication, 46 minutes later, with no recovery.
- Recommendation (revised 2026-11-04 per Ed: reuse the existing Build Write Guardrail, add no new
  enforcement mechanism). The normal-mode guardrail authorizes exactly two directories, the build
  directory and the Target workspace, and everything else is "outside these authorized
  directories". In a candidate step, `compass_guardrail.guardrail_text` already renders the
  candidate as the authorized build directory (5188c72), but it also appends the absolute
  published path as a "Protected" entry (`published_line`). That line is not part of the normal
  guardrail and is the only absolute published-tree path in the prompt (prompt line 108). The agent
  completed its Write/Edit paths from it. Change: remove `published_line`, so a candidate step gets
  the unchanged normal guardrail with the candidate as its build directory. Keep the
  `BuildPublication.publish` refusal as the backstop. No per-call tree check, no retry loop, no
  provider deny rules.
  Regression (`tests/test_compass_guardrail.py`): candidate-bound `guardrail_text` contains no
  `build_dir_for(target)` path and is identical to the normal text except for the build directory.
  Neighbor: published-mode text is unchanged.
  Residual risk: the guardrail is prompt-only, so a model can still mistype a path. Publication
  refusal still catches it, but only at the end.
- Rerun: affected-stage resume is invalid while the published tree is dirty; fresh run after fix.
Fix: `compass_guardrail.guardrail_text` drops `published_line` (commit follows this entry); `tests/test_compass_guardrail.py` asserts candidate text equals normal text with only the build directory changed. Outcome: unverified.

### Runs 20261104.180651 and 20261104.184230 — Haiku planning is the common cause, 2026-11-04

Both on fe5085f, claude haiku, no plan override. 180651: failed at block-2 `database`, 0/5,
criteria `r["date"]` on generated `RateRow` ("not subscriptable"). 184230: plan exit 1, three
Haiku blueprint-batch refusals for DATABASE.md, retries exhausted. Not clean.

**FX-021 — planning model regressed from Sonnet to Haiku by invocation; operator/config; open.**
- 20261103.185750 (the run whose foundation passed) ran `plan FxRates --override
  --plan-override-model sonnet`: every plan call Sonnet. All 7 runs since (001056 onward) ran
  `plan FxRates --override` with no override (`result.json` 04-plan argv). No Drydock change
  between f822dc2 and c0c476a touches model selection.
- Without the override, Plan uses the Build model (haiku); Sonnet appears only by the
  prompt-limit price-tier escalation (`~/.config/drydock/model_config.jsonl` haiku row,
  limit 100,000 tokens, 98%). Batch 1 (~234-247 KB, under the limit) stays Haiku, and that
  batch authors DATABASE.md in both runs. Later batches tip over and run Sonnet (180651 batch 2-6).
- Consequence: FX-015, FX-016, FX-018, FX-019's import-only AC, FX-020 and the RateRow
  criteria are all Haiku-authored plan defects; each run surfaced a new one because the plan
  is regenerated. Each fix was valid, but they addressed symptoms of this cause.
- Repair (operator, verified by evidence): rerun with `--plan-override-model sonnet`.
  Drydock (proposed, needs Ed's decision): a configured planning model, so model choice does not
  depend on prompt size.

**FX-022 — receipt omits the plan override; Drydock reporting; open.**
185750 `environment.plan_model` is "" although Plan ran with `--plan-override-model sonnet`,
so the receipt could not show the regression. Repair (proposed): record the effective plan
model in `environment.plan_model` from the lifecycle policy. Regression: a receipt for a run
with `plan_model="sonnet"` shows it.

**FX-023 — instruction-failure retry quotes the refusal back; Drydock; open.**
184230 retries 2-3 embed the prior refusal prose; the model then answers "the task asks for the
same output the prior attempt refused" (`evidence/prompt_outputs/20261104.184408.183Z_*`).
All three retries were the same model with the same prompt plus the quote. Repair (proposed): an
instruction-failure retry escalates to the model row's `escalate_model` and does not quote
refusal prose (state only "no artifact blocks were emitted"). Regression: fake runner refusal
then success; the second job's model is the escalation model and its prompt has no quote.

**RateRow subscript criteria (180651):** a consequence of FX-021 (Haiku batch 1 authored
DATABASE.md). The prompt states rows are dataclasses (`persistence/schema.py` row) but plan
verify has no static check. Note only; not a repair recommendation yet.

## Decisions

- None.

## Questions

- `2026-11-04` · FX-021: should Plan have its own configured default model (e.g. Sonnet) instead of
  inheriting the Build model? Closes with Ed's decision.

## Actions

- `2026-11-04` · FX-021/022/023: diagnosed (runs 180651, 184230); repairs proposed. Close on a run
  planned with Sonnet passing plan and block-2.

- `2026-11-04` · FX-020: persistence consumer scheduled before DATABASE story (run 20261104.055557
  resume, block-2); repair implemented, unverified. Close on a fresh plan where store-init depends on the DATABASE story.

- `2026-11-04` · FX-019: *Closed 2026-11-04* — block-1 passed on resume at 393134c.

- `2026-11-04` · FX-018: normalizer guard implemented; unverified. Close on a fresh run whose
  plan keeps `from app_server import main` and passes block-3.

- `2026-11-04` · FX-016 / FX-017: fixes A + C implemented; unverified. Close on a clean run past block-3.

- `2026-11-03` · FX-014: candidate prompt authorizes published tree; repairs implemented
  (run 20261103.185750, block-7); unverified. Close on clean resumed block-7 after repair.

- `2026-11-03` · FX-012 / FX-013: implemented and locally verified for run 20261103.185750;
  UAT outcome remains unverified. Close only after Ed verifies clean affected-stage Build on
  or after the repair commit. Existing unrelated sweep-test failures remain in Build memory.

- `2026-11-03` · FX-010: store_snapshot fix implemented; closes on clean block-11 publication.

- `2026-11-03` · FX-006: evidence checkpoints non-fatal, git failure cause named, lock
  retries bounded at 3 (target_git.py). Unverified; close on a resumed Build passing block-11.

- `2026-11-02` · FX-005: locked-input environment reconstruction in `3e9b132` is implemented
  and locally verified; UAT outcome remains unverified. Ed can resume Build for run 20261103.033142.
  Close only on clean affected-stage evidence after the implementation commit.

- `2026-10-27` · FX-002 / FX-004: local fixes require clean affected-stage evidence in a new
  Ed-run UAT; the exact cause of the historical physical fingerprint change remains unknown.
  Inspect corrected lineage attribution separately if it affects a later stage.

- `2026-10-27` · FX-001: explicit initialization correction is implemented in kit commit
  `abbbb22` and Drydock initializer/contract repair `d8b82d0`. Outcome:
  unverified by UAT. Ed requires a fresh run; close on clean import/plan/build/scoring evidence
  using the new sources. No resume or historical evidence mutation is required.

## Working Notes

- FX-002 remains an unproved physical-fingerprint lead, not a verified repair recommendation or
  a prerequisite to a fresh run. The built store and snapshot have identical inspected schema
  and row counts; no data loss or need for restoration is established. A recurrence warrants a
  temporary logical-state-versus-file-state reproduction before recommending any gate change.
- FX-003's undeclared-sh advisory is retained as a low-value planning note. It did not cause the
  terminal failure and is not part of this repair queue.

### Run 20261103.033142 resume — managed-store publication gate, 2026-11-03

Resumed Build (framework 30964cd) closed block-11 `verify-tests` (all checks PASS, 30m59s), then
publication raised `Managed store requires its resource owner before publication: data/app.db`
(`src/drydock/refit_build.py:969`). Exit 1 at initial-build-1 after 33m11s. Not clean.
FX-006 checkpoint failure did not recur (fix 30964cd reached its stage).

**FX-007 — Drydock `committed_session` commits project-test rows into the provisioned store; Drydock; open.**
- Evidence: published `build/FxRates/data/app.db` holds `rates`=0 rows; candidate
  `.git/drydock-candidates/094bbd78…/application/data/app.db` holds `(1,'1999-05-03','ZZO','1.2300')`.
  Writer: generated `tests/test_config.py::test_open_store_reads_back_a_committed_rate`, which
  uses `persistence.testing.committed_session()` with no DSN isolation. The governed AC
  `store-config-open-roundtrip` (FEATURE-StoreConfig.md) correctly uses `db_session()`; the
  project test diverges from it.
- Cause (proved): `Rigging/languages/python/templates/testing.py.tmpl` `committed_session`
  autocommits to the configured store, default `data/app.db`, under plain pytest. The candidate
  project suite therefore mutates the provisioned store; the publication gate (correctly) refuses
  any change to an existing managed SQLite file. Contract conflict is in Drydock: a generated
  fixture documented for project tests violates the publication invariant.
- Reporting defect: message names neither the writer, the change, nor the remedy, and fires at
  publication after the 31-minute step instead of when the suite mutated the store.
- Repair (proposed): (1) the harness that runs the project test suite for a candidate measurement
  points `DATABASE_URL` at a disposable copy of the provisioned store, so `committed_session`
  keeps its semantics and `data/app.db` is never written (AC per-criterion rollback unchanged;
  see drydock-ac-rollback-per-ac). (2) Fingerprint managed stores before/after the suite run and
  fail that measurement with: `Project tests changed the provisioned store data/app.db; tests must
  use db_session() or a tmp_path store (writer unknown)` — repairable in-step, not at publication.
  Regression: fixture project test calling `committed_session` then publication succeeds and
  `data/app.db` digest unchanged; neighbor `test_candidate_store_mutation_never_reaches_existing_application_data`
  still raises.
- Rerun boundary: compatible repair; affected-stage resume of block-11 after discarding the
  candidate.
- Fix: repairs 1–3 implemented 2026-11-03 (`acceptance_contract.disposable_store`, gate
  fingerprint FAIL, publication message); commit recorded in git log. Outcome: unverified.
- Residual: an agent running pytest itself inside the candidate (outside a gate) can still write
  the store; publication then refuses with the clearer message. Writer of the FX-007 row (gate vs
  agent shell) is undetermined.

### Run 20261103.033142 resume — baseline file refusal and post-run stall, 2026-11-03

Resumed Build (framework 6c0c414) exited 1 in 0.5s at `frontier: verification`:
`Application files differ from passing baseline; preserve operator changes`
(`src/drydock/refit_build.py:273`). Not clean. FX-007 fix not reached (unverified).

**FX-008 — SQLite sidecars of the managed store break the passing baseline; Drydock + diagnosis; open.**
- Evidence: baseline `workspace/targets/FxRates/refit/builds/274bbd96….json` `files` vs
  `files(build/FxRates)` differ only by added `data/app.db-shm` (32768 B) and `data/app.db-wal`
  (0 B), both created 2026-11-03 08:23:59 -0500, after the prior resume ended and 3 minutes
  before the FX-007 diagnosis commit bd687fb (08:26:54). `app.db` mtime unchanged (11-02 22:52).
- Cause: highly probable that the FX-007 diagnosis opened the published `data/app.db` with a
  non-immutable SQLite connection to count rows; a WAL-mode database leaves `-shm`/`-wal`
  behind for read-only opens. No running holder (`fuser` empty). This mutated published
  evidence: a diagnosis-procedure defect. Independently, `refit_build.files()` hashes managed-store
  sidecars as application files, so any benign open of the store bricks resume.
- Repair (proposed): (1) `refit_build.files()`/baseline excludes SQLite sidecars
  (`-wal`, `-shm`, `-journal`) of declared managed stores; the managed-store fingerprint (logical
  content) remains the authority for store integrity. Regression: baseline recorded, create empty
  `app.db-wal`/`app.db-shm`, candidate construction succeeds; neighbor: edited `app/x.py` still
  raises. (2) `prompts/uat_diagnostic.md`: any SQLite inspection under `uat/` uses
  `file:…?mode=ro&immutable=1` URIs only.
- Rerun boundary: Ed removes the two sidecars or reruns after (1); affected-stage resume.
- Outcome: open.

**FX-009 — post-run sealing appears hung; Drydock; open.**
- Evidence: result.json 08:40:58, SHA256SUMS 08:52:35 (17,676 entries: 7,770 `.venv`, 7,735
  under abandoned `.git/drydock-candidates/`), index.html not rewritten, kit repo has no commit
  after db81daf and 31 uncommitted paths. Hashing then report/commit over ~18k files on /mnt/c
  is silent for >12 min.
- Repair (proposed): delete abandoned candidate directories when a candidate is discarded;
  exclude `.git/drydock-candidates/` and environments from SHA256SUMS; print a sealing progress
  line. Outcome: open.

- 2026-11-03 fix: FX-008 repairs (1) and (2) implemented (sidecar exclusion, immutable-open rule in
  `uat_diagnostic.md` V13). FX-009: sealing restricted to completed runs and `.git`/`.venv`/`venv`
  excluded; candidate cleanup dropped by Ed. Outcome: unverified for both.
