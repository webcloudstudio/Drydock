# MEMORY: UAT FxRates_RefitTest

| Field | Value |
|---|---|
| Version | 2026-11-13 V2 |
| Description | Refit release kit diagnosis: F00 baseline, F01 History delta and F02 Load intake. |
| Target | FxRates (kit FxRates_RefitTest; the copied Target keeps its name) |
| Evidence root | /mnt/c/Users/barlo/projects/drydock/uat/FxRates_RefitTest |

## Intent

Preserve evidence-backed diagnosis of the first Refit release runs for Ed's review and rerun.

## Guardrails

- `2026-11-02` · UAT and published evidence are owned by Ed; diagnosis never executes or mutates them.

## Details

### Current contract

`2026-11-12` · Ed's process: Copy App → Pretest App (from the record) → Patch App → Score App.
F00 is copy → `refit` → build (nothing owed) → `copied-pass`; copies B/C, git clone, store
transfer and F13 were removed. Prior RT-010, RT-012 and RT-017 concern removed copy-B steps.

The kit is governed by its `README.md` and `uat.json`, and Refit behavior by
[refit](../../../commands/refit.md) and [uat](../../../commands/uat.md). F00 must establish a
passing baseline before any change. Generated Target names say FxRates, the kit name is distinct.

### Run 20261105.034406 (fresh copy 2026-11-13 20:18–21:14 local, framework `bc44a6d`, codex/gpt-5.6-luna) — F12 contract change reset no caller

Recorded `failed`, execution PASS, acceptance FAIL. Terminal: `132-refit-F12-3-oracle` exit 1. Not clean. F00–F11 passed, so RT-REBIND-01, RT-INTEG-01, RT-STORE-01, RT-OWED-01 and RT-LIMIT-01 each passed their affected stage in this run.

- RT-DBCALLER-01 (Drydock, root cause, unverified, fix in the commit recording this entry): F12-1 changed `rates.upsert` (FEATURE-ECB-003) to `Compatibility | rebuild` and added Output `id`. The edit is correct (`workspace/targets/FxRates/blueprint/DATABASE.md:75-101`). F12-2 `refit` printed only `[reset:foundational] DATABASE.md: 1 blocks -> pending (persistence-foundation)`. The fingerprint change was detected (the owner was reset), but `refit._database_reset_ids` finds callers only from `## Database Interface` sections. `FEATURE-ECB-Loader.md` has none and declares the call in its header `| Consumes | rates.upsert |` (line 13). Only `FEATURE-API-History.md` has the section in this Target. So no caller was seeded, and the oracle (Manifest `pending` stories implementing the `load_ecb_file` owner) found none. Reproduction: `_database_reset_ids` on Target commit `2686807` plus the F12 DATABASE.md returns `('persistence-foundation',)` at HEAD. With the fix it returns persistence-foundation, ecb-loader, fetch-command, load-command, refit_001, automated-tests and full-verification, and does not reset the History or Health owners. Fix: header `Consumes` names of rebuilding operations' repository operations also seed callers. Tests `tests/test_refit_database_consumers.py` (one red before, both green after). This settles the refit.md "uncertain frozen expectation" for F12. Latent: planning does not require the section (refit.md Actions). Rerun: resume at F12 (the edit step re-applies it) or fresh run.
- RT-STOP-01 (Drydock reporting, unverified, same commit): after the oracle failed, `run_refit_phase` returned False and the runner still ran `133-test` and `134–136 score`, so the run ended with `score release PASSED 10/10` and the box line `Release Sea Trials: PASSED`. Ed's direction (2026-11-13): stop or repair, never continue. Fix: a failed campaign check raises an internal stop. Final test and scoring are skipped and `release_verdict` stays empty. Test `test_failed_oracle_ends_the_run_without_final_test_or_scoring` (replaces the old "still scores" test).
- RT-CKPT-01 (Drydock, independent, unverified, same commit): the kit repo had 867 uncommitted run files and an empty `.git/index.lock` from 21:20. `checkpoint_kit_repository` ran `git add --all` with a 60 s limit. Git was killed and left the lock, and `checkpoint_kit_repositories` swallowed the error. Reproduced: the same call failed with `timed out after 60 seconds`. With the limit raised, the commit took 9 min 12 s (kit `5113d2a`, which also carries the oracle wording change below). Fix: 30-minute stage/commit limit, a timed-out git removes only its own lock, and a failure prints `WARNING: UAT kit not committed`. Tests in `tests/test_uat_git.py`.
- Kit wording (not a rule change): `contract-owed` and `storage-only` failure messages now name the story and the operation in plain English. The checks are unchanged.

### Run 20261105.034406 (fresh copy 2026-11-13 14:36 local, framework `9b23ea2`, codex/gpt-5.6-luna) — F00 copy lost its passing record

Recorded `failed`; not clean. Terminal: `08-refit-F00-4-oracle` exit 1 `FAIL: no passing build`. 09–12 (test, score) are the runner's final scoring, not F00 evidence.

- RT-REBIND-01 (Drydock regression from RT-PERF-01, unverified; fix in the commit recording this):  `uat_original._rebind_passing_record` checks the original's recorded `resources` digest against `environment_digest(<original>/.venv)`. The record was written under the old byte digest (`.venv` `c7b69ad2…`); `9b23ea2` made the digest stat-based, so it now returns `9a0b4769…`. HEAD and `files` matched. The guard returned `None` silently, `original_run.json` shows `"passing_record": null`, and the copied record still names `uat/FxRates/runs/…/build/FxRates`. Refit then found nothing owed, status said `14 built (await verify)`, and the oracle (`scenario.py:365`, filter `workspace == UAT_APP`) found zero records. Reproduction: the guard checks in a Python snippet against the two runs (head True, files True, resources differ). Repair implemented: (a) fail `copy_original_run` closed with the failing guard named instead of returning `None`; (b) compare the original and copy environments with the current algorithm (or version the digest and recompute when the version differs) rather than trusting a digest from an older framework — implemented as versioned digests (`stat1:`), other versions recomputed. An original with no record still copies with none. Tests in `tests/test_uat_original.py` (3 red before, green after): a record carrying a digest from a different algorithm is still rebound, and a real `.venv` change is refused with a message.
- RT-REPORT-01 (Drydock reporting, unverified; same commit): after the oracle failed, the runner still ran `test` and `score ac/build/release`, so the last screen is `score release PASSED 10/10` followed by a box whose only reason is `no passing build: <path>`. The failure reason and the F00 purpose never appear together. Implemented: the failure box adds with phase/step title and purpose from `uat.json`, the oracle's message, and labels the release verdict as not overriding the failed step. Test `test_failed_refit_step_names_its_phase_title_and_purpose`. Verify: fresh `--original-run` copy shows `passing_record` = `add4d0fb-…` and F00-4 passes.

### Run 20261105.034406 (rerun 2026-11-13 11:39–12:53 local, framework `1a0aee9`, codex/gpt-5.6-luna) — F10 integrate refused by its own blocker

Recorded `failed`; not clean. Terminal: `108-refit-F10-3-oracle` exit 1. F01–F09 passed.

- RT-INTEG-01 (Drydock, unverified, fix in the commit recording this entry): F10-2 `drydock refit` correctly blocked (direct Load edit with the active validator ticket) and wrote `BLOCKERS.md` owned by `refit FxRates`, prescribing `drydock refit integrate <Target> FEATURE-ECB-Load-Command.md --ticket <ID>`. F10-3 ran exactly that and the CLI stop gate (`cli._process_stop_gate`) refused it: integrate is not the owner identity, the decision had no Commander Resolution, and no terminal → `refit refused: FxRates is blocked`. A self-deadlock: the prescribed resolution was gated by the blocker it resolves. 110–112 `score` exit 1 are consequences (same blocker). Fix: `refit integrate` is admitted as owner of Refit's own decision blockers (not environmental ones, not other owners); a successful integration settles the file via `_settle_owner_run`. Tests `test_refit_integrate_runs_past_the_refit_decision_it_resolves` (red before, green after) and `test_plain_refit_and_other_owners_stay_refused`. Rerun: resume at F10 or fresh run.
- RT-PERF-01 (Drydock, unverified, same commit): each Refit build took 6.5–8.5 min, of which agent 1–2 min, checks <1.3 min, "other" 4.3–6.4 min. Live sample: build process 2.7% CPU, waiting in `p9_client_rpc` (WSL `/mnt/c`), 447 MB read. Causes: (a) every candidate ran `uv sync` into a new 1,361-file `.venv` and `cleanup` `rmtree`d it (F09: 2m20s after `build complete`); (b) `environment_digest` read every `.venv` byte (18.8 s each, ~6–8 calls per build). Git is not material: `git status` 0.15–0.2 s on both trees. Fix: candidate `.venv` is a symlink to the application's when `pyproject.toml`/`uv.lock` match and no editable install exists; diverged inputs replace the link with an own sync; digest is stat-based via `scandir` (~14–19 s on this tree, still 9P-bound). Tests in `tests/test_target_environment.py`. Verify: rerun "other" time per build.
- RT-STORE-01: F05 build exit 0, no store unlink. Outcome `fixed`.
- RT-OWED-01: F09 build ran and `105-refit-F09-5-oracle` passed. Outcome `fixed`.
- RT-REPAIR-F02: F02 one initial call; second call is the conflict review. Outcome `fixed`.

### Run 20261105.034406 (rerun 2026-11-13 ~09:48 local, framework `10e9e27`) — F05 managed store deleted by agent

- Recorded: stopped at `52-refit-F05-3-build-1` exit 1, `feature-ecb-load-command-refit-001` closed/failed `managed-state violation`. F00–F04 passed; F09 fix (RT-OWED-01) not reached. Not clean.
- RT-STORE-01 (Drydock, unverified, fix in the commit recording this entry): the candidate's managed store `data/app.db` is a WAL store (`persistence/sqlite.py:67`). Opening it, even `?mode=ro`, creates `app.db-wal`/`app.db-shm`. The build ignore contract (`Rigging/gitignore`, copied to `.git/info/exclude`) ignored `*.db` but not sidecars, so `git status` showed `?? data/`. Codex (`20261113.150005.727Z_fxrates_build_codex.raw.jsonl`), after passing 50 tests and 35/35, ran `find data` then `unlink data/app.db data/app.db-shm data/app.db-wal` to tidy the tree. `AgentStore.__exit__` correctly found the store missing. Published `build/FxRates/data/app.db` and the retained snapshot are identical (empty `rates`); no data lost. Same class as RT-017 (`.drydock-tests/` hidden). Fix: sidecar patterns in `Rigging/gitignore`; `build_git.prepare` now refreshes the Drydock block so existing repositories (the published FxRates tree already had the old block) receive it. Test `test_wal_store_sidecars_stay_hidden_from_git_status` (red before, green after). Rerun: resume F05 build or fresh run.
- Algorithm location (Ed asked 2026-11-13): the store contract is recorded in [build](../../../commands/build.md) (AgentStore entries 2026-10-26, 2026-11-12) and [stabilization](../../../topics/stabilization.md) line 33: canonical store snapshotted before each call, agent tests on a disposable copy via `DATABASE_URL`/`DATABASE_PATH`, canonical fingerprint + logical compare after; change or loss fails closed with the snapshot retained.

### Run 20261105.034406 (rerun 2026-11-12 20:00–21:13 local, framework `4e926c4`, kit `4dd5551`) — F09 edit never built

- Recorded: status failed, execution PASS, acceptance FAIL, release PASSED; not clean. Terminal: `102-refit-F09-4-oracle` exit 1 `FAIL: not existing behavior`. F00–F08 all passed (6 builds, 62 min).
- RT-OWED-01 (Drydock, unverified, fix in the commit recording this entry): F08 integration removed `FEATURE-API-History.md` from Manifest `applied_specs` (Target commit `a2d53d2`). The F09 direct edit became Core revision 4, but drift detection compares against that record, so `refit` printed `1 revised, 0 reset` and `status --ready` exit 1. The runner skipped the build, so the new 404 criterion has no `existing_behavior` or `execution` row. Only `drydock build` knew the work was owed (`reconcile_manifest`). Reproduction on a copy of the run's `refit/` and `MANIFEST.md`: build rule reports `api-history` owed (satisfied 3, latest 4); `_reopen_owed_revisions` resets it. Fix: Refit applies the same rule to work every passing copy owes. Tests: the two `test_refit_reopens_story_*` cases in `tests/test_refit_integration.py` (red before, green after; the first runs the whole F09 flow through build). F10 has the same shape (integration with a pending direct edit, then refit, then build) and is covered by the second test. Rerun: resume at F09 `refit` or fresh run.
- RT-LIMIT-01: `43-refit-F03-5-oracle` exit 0. Outcome `fixed`.
- RT-015: `92-refit-F08-5-oracle` exit 0. Outcome `fixed`.
- RT-016: no `is stale` warning in any build stream. Outcome `fixed`.
- RT-REPAIR-F02 recurred (open, undetermined): F02 build call 2 was `kind=repair(1/6)`. F03 used 3 calls. Cause unread. The second calls in F06 and F07 are the supersession conflict review, which is expected.
- Not reached: F10, F11, F12, F14. Static reading only: F11/F12 will now also show `persistence-foundation` pending after a `DATABASE.md` edit at refit time (Build already reopened it at start). The `storage-only` oracle allows that story.
- Timing: "other" is 4m34s–6m01s per build against 1m23s–2m43s agent time. Not diagnosed.

### Run 20261105.034406 (rerun 2026-11-12 16:56 local, framework `4e37604`) — F03 limit oracle failed

- Recorded: status failed, execution PASS, acceptance FAIL (28/29), release PASSED; not clean. Terminal: `43-refit-F03-5-oracle` exit 1 `limit measurement does not match passing execution`.
- RT-FINISH-01 now passes on affected stage: F02 build exit 0. Outcome `fixed`.
- RT-LIMIT-01 (unverified, kit fix `4dd5551` in FxRates_RefitTest; replay on preserved data passes, mismatched measured_commit still fails): F03 publish reused the step's execution (`a53d1cc` contract). The final `execution` row for criterion `bec221ab` sits at publish commit `b25a8e4e` with `reused_from`, `measured_run_id f47a51fa` and `measured_commit 7705afff`. Its envelope `refit/traces/e8ca961c…/measurement.json` records `application_commit 7705afff`, which is correct. `tests/scenario.py:626` (`limit_pass`) compares the envelope with `execution["application_commit"]` and ignores `measured_commit`/`measured_run_id`. Repair (proposed): compare with `execution.get("measured_commit", execution["application_commit"])` and `execution.get("measured_run_id", execution["run_id"])`. Rerun: resume F03 oracle or fresh run.
- RT-REPAIR-F02 (open, undetermined): F02 build needed a repair call after check `c874874c-c77f-5efe-81d8-ac351ff500f6` FAIL (2 agent calls). Cause unread.
- Timing: each build spends about 4m in "other" against 1m–2m agent time (F01 4m23s, F02 4m03s, F03 4m16s). Not diagnosed.

### Run 20261105.034406 (rerun 2026-11-12 ~13:40, framework `089e4b2`) — F02 final candidate refused

- F01 now builds one story in 6m41s (was 3 stories, 19m35s): reuse plus owner-only reset worked.
- RT-FINISH-01 (fixed, proved by F02 build exit 0 in the 16:56 rerun): F02 `drydock build` exit 1 `Final candidate failed independent governing verification`. Cause: `a53d1cc` publish-time reuse still called `review()`. The reused `execution` rows at the final commit had no traces, so `filter_conflicts` found no pair and dropped the provisional retirement of `c874874c` (limit 100) by `32a91b24` (limit 200). Fix: the reused final candidate keeps the step decision and records rows carrying `measured_commit`. The fix commit is in the git log after `089e4b2`. Verify on the next run that F02 publishes with one conflict review.
- The "Uat Stage" box is the UAT runner's blocker (`blockers.UAT_STAGE`) that records the failed build. `--override` is the unattended policy (`lifecycle._override`).

### Run 20261105.034406 (rerun started 2026-11-12 11:24 local, framework `772c5b6`) — copy-and-patch, in progress

- Mode: no rebuild. `original/` holds the FxRates receipt; F00 verified carried passing record `add4d0fb` at `235cc4398d7f` (oracle 35/35, refit no-op, no frontier).
- Builds so far, each one story: F01 block-3 `api-history` (drift reset, 1 call); F02 block-7 ticket-001 (1 call); F03 block-8 `feature-api-history-refit-001` (2 calls); F05 `feature-ecb-load-command-refit-001` (1 call, 8/8).
- Finding RT-REPAIR-F03 (open, undetermined): F03 call 1 failed check `68e09625-7dfe-5bd4-9e64-d9195569fd6f` (4/5), repair call passed. Run is not clean. Cause unread; needs call-1 output and check definition.
- At diagnosis: step 60 (F06-1 oracle) running, no `result.json`; verdict pending.
- Timing (to step 63): 5 builds = 62 min wall. Build-agent LLM time 950 s (~16 min, 25%). The rest is criterion measurement: each criterion of the affected Core is measured about 3 times per build (one `existing_behavior` pre-measurement and roughly two `execution` runs, from `refit/traces/*/measurement.json`): F01 13, F02 16, F03 21, F05 24, F06 19 measurements. Around 3 min before the agent call and around 5 min after it in every build. This follows the recorded contract (existing-behavior observation plus repeated final candidate verification), but it is the dominant cost. Open question RT-TIME-01 (raised 2026-11-12): is each repeat necessary?
- F01 rebuilt 3 stories (`api-history`, `automated-tests`, `full-verification`; ~20 min). This matches the 2026-09-22 refit decision (drift resets consumers and their transitive dependents). The two dependent stories cost about 9 min of extra agent work for a History default change.
- Run setup: launched 11:24, first step 11:31 (the copy plus relocation takes about 7 min).
- Report fix: phase titles and step purposes added (framework change plus kit `uat.json`). They take effect on the next run, not this one.

### Run 20261105.034406 (resumed 2026-11-12 13:55Z, framework `ec21d5f`) — copy B store deleted by agent

Recorded failed, execution ERROR, acceptance NOT_RUN; `10-refit-F00-6-drydock` (copy B build) exit 1
at block-5 `automated-tests`; not clean. Blocks 1-4 passed. Block-5 agent reported 47 + 35 tests
passing, then ran `find .drydock-tests -type f -delete; ... find data -name app.db -delete`
(raw `20261112.145128.929Z_fxrates_build_codex.raw.jsonl`), calling them "temporary harness/runtime
artifacts". `AgentStore` found the store missing and stopped: guard worked. Snapshot and current
`copies/B/FxRates/data/app.db` are byte-identical (empty `rates`). F08 (RT-015) not reached.

**RT-017 — `.drydock-tests/` visible in `git status` invites agent cleanup of the store; Drydock +
provider; unverified.** The prompt forbids deleting the working database (prompt lines 346, 465);
the model violated it. `data/app.db` is excluded but `.drydock-tests/` was not, so the agent saw
untracked harness files and swept both. Fix: `AgentStore` writes `.drydock-tests/.gitignore`;
regression `test_harness_test_store_folder_is_invisible_to_git_status` (red then green). Residual:
the model can still delete the store unprompted; the guard catches it. Rerun: resume `refit`.

### Run 20261105.034406 (resumed 2026-11-12) — F08 integration oracle

Recorded execution PASS, acceptance FAIL, step 95 `refit-F08-5-oracle` exit 1; not clean.
F08 integrated History Core `99293ea3-3d76-4af6-a9b5-599a9e42a1d5` revision 3,
transferred criterion identities and logically deleted four tickets. The no-replay check passed.
The release Sea Trials passed independently. Stale `sqlite_compact.md` warnings recurred in
F00 builds; no link to this failure is established. Target status also reports missing terminal
sections and Version headers for the four ticket Blueprints; their causal relevance is unproved.

**RT-015 — F08 oracle demands a changed publication record for pure integration; kit source; unverified.**
`tests/scenario.py:854` compares the raw applied Core revision to the new revision. Build A's
passing record `ccb0fd86-1ab1-4af9-be26-8da1b60fedd3.json` retains revision 2 and all four
selected ticket revisions. `refit_governing.equivalent_versions` computes revision 3 from those
exact parents; the latest Core is revision 3. Integration explicitly reports unchanged applied
state, and `design/commands/refit.md` requires no replay and publication-owned applied state.
Direct read-only reproduction: load Registry and the build record, compare raw applied revision 2,
`equivalent_versions(...)[core_id]` 3, and latest revision 3. The private connected integration
test asserts the passing state is unchanged and a lagging copy must build. No evidence establishes
a recurrence of this exact oracle defect; earlier RT-015 is not present in this memory.

Proposed kit-authoring repair: in `integrated_history`, independently check unchanged published
state and exact integration ancestry against the previously applied Core and selected ticket
revisions; reject missing or mismatched parents and direct edits, while retaining identity,
retirement and no-replay assertions. Cover exact parents and missing/mismatched parent neighbors
in private kit tests. A compatible resume at F08 oracle requires Ed to review the kit change and
confirm frozen scenario inputs; otherwise start fresh. Diagnosis did not change kit tests or
published evidence. Framework/provider revision: unknown; provider codex, model gpt-5.6-luna as
reported in prior run history. Fix: kit `a480dd7`; 28 private kit tests and Ruff pass. Outcome: unverified until Ed runs the affected stage.

Re-diagnosis 2026-11-12 (no new run): the fixed `integrated_history` was executed read-only
against this run's preserved Registry, build record and receipt (env `UAT_RUN`, `UAT_TARGET_DIR`,
`UAT_APP=build/FxRates`): PASS, rc 0, kit `git status` count unchanged. 22 kit tests pass. RT-015
stays `unverified` until Ed reruns F08.

The receipt's 3 failed assertions are expected supersession observations, not defects: blocks 7,
10 and 11 each show one prior History default-limit criterion RED (e.g. `c874874c` asserts 100,
ticket sets the new limit), resolved by refit conflict review; final `score ac` 38/38 PASS.
`acceptance_status` FAIL derives from step 95 alone.

**RT-016 — stale `sqlite_compact.md`/`postgres_compact.md` provenance; Drydock Rigging; unverified.**
Every F0x build warned `sqlite_compact.md is stale`. `760149f` regenerated both compacts from
`f881ef8` sources; `20ee448` then added the identical shared-store paragraph to source and compact
by hand without restamping `sha256=`, so `_is_stale` fell back to the full file. Content matched;
no behavior link to RT-015. Fix: restamped both headers; guard
`test_shipped_compacts_record_their_current_source` (red before, green after). Outcome: unverified
until a rerun build shows no stale warning.

### Run 20261105.034406 (resumed 2026-11-10) — F03 published-path write

Recorded failed, execution ERROR, acceptance NOT_RUN, `40-refit-F03-4-build-1` exit 1; not
clean. F02 passed on this resume; F03's first agent call updated candidate `app_server/main.py`
and published `tests/test_api_contract.py` in one file-change operation (raw transcript
`20261110.220322.891Z_fxrates_build_codex.raw.jsonl`, item 8). The agent later edited the candidate
test, and its second call passed 5/5 checks; publication correctly detected the separate published
edit. The agent first regressed the established 200-point default and repaired it on call 2;
that recovery is independent of the published-path stop. Stale SQLite compact warning recurred.

**RT-014 recurrence — candidate nested within published Git directory; Drydock/provider; unverified.**
Build placed the candidate under the published `.git/drydock-candidates/` tree. This exposes the
published worktree as an enclosing path to patch tooling; the exact internal path-resolution choice
of the provider is not recorded. Build now places candidates beside the application, scoped by
build identity, retains old journal recovery and detects real concurrent writes. Local regression
tests cover isolation and publication recovery; only a later affected-stage UAT proves the
provider no longer makes this error. An unrestricted agent can still explicitly write elsewhere.
Verification: 11 focused candidate, recovery, cleanup and concurrent-write tests passed;
repository-wide Ruff passed. The full suite was interrupted during worker startup and did not
produce a result.
Fix: `03832a2`; outcome: unverified pending affected-stage UAT.
The failed run's published test remains modified; reconcile it with the passing baseline before
resuming, rather than overwriting evidence automatically.

### Run 20261105.034406 (resumed 2026-11-10) — published file modified during F02

Recorded failed, execution ERROR, acceptance NOT_RUN; `27-refit-F02-3-build-1` exit 1; not clean.
F00 clone B and its build now pass, exercising RT-012's kit fix; F01 rebuild and its 35-case
oracle pass. The final F02 publication refuses a changed published `tests/test_service_block.py`.

**RT-014 — agent wrote to the published application; provider/execution boundary; open.** Raw
provider transcript `evidence/provider_raw/20261110.180849.349Z_fxrates_build_codex.raw.jsonl`,
item 6, records an update to the published test path while updating `app_server/main.py` in the
candidate. Item 10 subsequently updates the candidate test. Publication detects the published
change and preserves the candidate; this is a genuine outside-candidate write, not a database
snapshot failure. The transcript does not establish why the agent selected the published path or
whether an enforceable containment mechanism can prevent it without obstructing legitimate work.
Inspect the assembled prompt and execution adapter and reproduce the write boundary before
selecting a repair; do not silently overwrite a potentially independent published change. The
stale `sqlite_compact.md` warning recurred independently; no causal link is established.

Ed directs that acceptance snapshot and restore the store and that builds/clones receive the
latest database even when it is not tracked by Git. The existing per-criterion snapshot and kit
clone backup implement parts of that intent; their general coverage and failure recovery require
an end-to-end audit before claiming this contract is complete. No product repair was made in this
diagnosis. RT-012 remains unverified until clean affected-stage evidence, despite clone B passing.

### Run 20261105.034406 (resumed from `refit`, framework `f3f6cbb`) — clone lacks managed store, 2026-11-10

Recorded ERROR, acceptance NOT_RUN, step `10-refit-F00-6-drydock` exit 1; not clean.
F00 rebuild passed 14 stories and 35/35 verification cases; clone B passed its Git clone step.
`status --ready` and `--check` exit 1 are expected no-frontier / closed-implemented signals.
The prior RT-010 path correction is exercised: Build now names `copies/B/FxRates`.

**RT-012 — Git clone omits the managed SQLite store; kit source; unverified.** `tests/scenario.py:534-547`
clones copy A using Git alone. Both Git trees track `.drydock-persistence.json` but do not track
`data/app.db`; copy A has the store, copy B has no `data/`. `build_state.AgentStore.__enter__`
resolves the default managed path and refuses a provenance-bearing tree without that store before
calling the build agent. The traceback in the diagnosis prompt proves that boundary. Direct
reproduction: compare `git ls-files .drydock-persistence.json data/app.db` in both copies and
check the two paths; no database open is required. This is not evidence that the DATABASE owner
failed to provision copy A. Proposed kit repair: clone an independent consistent SQLite backup of
copy A's managed store, including committed WAL contents, to the same relative path in the new
clone; refuse a missing source rather than fabricate an empty store. Cover populated data and WAL,
independence after writes, and missing-source refusal in private kit tests; verify a storeless
non-persistence clone remains valid. Resume at clone B only after removing the failed B copy and
confirming compatible source state; otherwise start fresh. Fix: kit `ef6d458`; snapshot and restore use the generated builder, with 11 private scenario tests passing including WAL contents, independence, missing-source refusal and a non-persistence clone. Outcome: unverified pending Ed’s affected-stage UAT.

**RT-013 — diagnosis incorrectly attributes missing clone store to DATABASE owner; Drydock reporting;
open.** Inline diagnosis asserts the owner did not provision the store, although it sees only a
missing path and the source build did provision it. The diagnosis prompt also reports `BUILD_DIR: -`
despite the explicit CLI option. Determine why this field is absent and provide the resolved build
path and clone context before recommending a specific reporting implementation; causal correction
is RT-012. The diagnosis provider returned 0, but its conclusion is unsupported.

Independent warning: `sqlite_compact.md` was stale in blocks 3–5; Build used the full source file.
No causal link to the missing clone store is established. Refresh the governed compact artifact
through its normal authoring workflow; no compact-generation run was performed here.

### Run 20261105.034406 (resumed from `refit`, framework `d0d303a`) — copy B wrong build dir, 2026-11-08

Receipt: failed, execution ERROR, acceptance NOT_RUN, `10-refit-F00-6-drydock` exit 1. Not clean.
Provider recorded as `claude` while calls ran `CODEX/gpt-5.6-luna`. F00-4 and clone-B passed.

- **RT-010** (kit source, unverified, fix kit `2cb7491`): `uat.json:63` (and `:570`, `:578`) passes `--build-dir {run}/copies/B`,
  but `scenario.py:535` clones to `copies/B/<Target>` and `--build-dir` names the application
  directory itself (`cli.py:3461`, `config.py:186` = `<root>/<Target>`). Build ran in `copies/B`,
  which holds only `FxRates/`: `provision_uv_environment` (`target_environment.py:71`) found no
  `pyproject.toml`/`uv.lock`, and `evidence/block-1.md` reports no `app_server/`. The agent said
  checks passed because it ran `FxRates/bin/test.sh` from the parent. Reproduction: compare
  `copies/B` listing with the clone destination. Repair: change the three steps to
  `{run}/copies/<X>/{target}`. Rerun boundary: resume `refit` (kit-only change, copies are fresh).
- **RT-011** (Drydock, unverified, reporting): the stop diagnosis told the operator to add
  `pyproject.toml`/`uv.lock` under `workspace/targets/FxRates/`, the Target directory, not the build
  directory. Not causal. Proposed: include the resolved build directory in the provisioning
  failure detail (`target_environment.py:72`) so diagnosis cannot misplace it.
- Undetermined: run tree `build/FxRates` shows uncommitted edits from this resume; not examined.

### Run 20261105.034406 (resumed, framework `9571185`) — release gate st-002/st-009, 2026-11-06

Receipt: failed, execution PASS, acceptance FAIL at `36-score-release` exit 1. Not clean. RT-008
stage passed (`refit-F00-4`). Refit worked: F01 revised `FEATURE-API-History.md` and reset 3
blocks (3 built); F02 conformed TICKET-001 into one story (1 built); all F01/F02 oracles and
`33-test` (35/35) passed. Ruled out: Refit story generation.

**RT-009 — per-test store isolation hides cross-test pollution in the product suite; Drydock; unverified.** Fix: `criterion_store_snapshot` replaces per-test copies; populated agent store; stack test-authoring rule (commit below). Regression `tests/test_criterion_store_snapshot.py`.
`sh bin/test.sh` (whole suite, one store): 54 passed, 1 failed. `tests/test_offline_suite.py:103`
asserts `/rates/latest == 2098-04-03`; `tests/test_api_contract.py:41` seeds `2099-04-01` into the
same committed store. Both authored by block-5 builds (`0e7ba60`, `1856788`). Story gates run
pytest through `build_state._per_test_isolation` (RT-006, `e57961b`), so each test saw a fresh
store and the conflict never surfaced before `score release`, which runs `bin/test.sh` un-isolated.
Undetermined: why build HEAD is a block-5 `[candidate]` (`1856788`) after block-7 `[built]`, and
why block-7 closed with `4/5 checks passed` (`24-refit-F02-3-build-1`).
Repro: product tree at `1856788`, `sh bin/test.sh` → 1 failed; `pytest tests/test_offline_suite.py` alone → pass.

Correction 2026-11-06 (Ed): per-test store copies (`93acdf6`, RT-006 `e57961b`) violate the
2026-10-24 decision: one populated store, harness BEGIN/ROLLBACK per AC, never per-AC/per-test
copies. Recommendation (1) below is withdrawn. Replacement, proposed: remove per-test copies; a
subprocess AC (cannot join the transaction) runs against the one populated store, which the
harness snapshots before and restores after (rollback-equivalent). Product tests must assert
owned keys or relative to a pre-read baseline, never an absolute `/rates/latest`. Supersession
not implicated: st-002/st-009 unchanged by F01/F02; the conflict is two tests from one story.
0. Withdrawn: keep per-test isolation for
   criterion-launched pytest, but the suite-level gate (the story implementing a "bin/test.sh exits
   zero" criterion and the final verification block) also runs `bin/test.sh` once without the
   isolation plugin against a fresh template store; a failure fails the story with the test name.
   Regression: two tests seeding conflicting "latest" rows → isolated pass, suite gate fail;
   neighbour: independent tests pass both. Rerun: fresh run (block gates change).

### Run 20261105.034406 (resumed, framework `e57961b`) — F00 false "no frontier" halt, 2026-11-06

Receipt: failed, ERROR, acceptance NOT_RUN, stopped at `refit-F00-4`. Not clean. RT-006 stage now
passes: `03-refit-F00-3-drydock` (`build --override`) exit 0, 14 built, 0 failed, block-5 AC
`abe60271` PASS. Ruled out: Refit did not lose the frontier. F00 `refit` correctly reported
nothing to do, and the explicit `build --override` step rebuilt and closed all 14 stories.

**RT-008 — lifecycle halts a complete-but-ungoverned build as "no buildable frontier"; Drydock; unverified.** Fix: `lifecycle._finished_unverified` (`6039c1c`); regressions in `tests/test_lifecycle.py`.
F00 step 4 (`{"build": true}`) runs after the explicit build: `status --ready` exit 1 (nothing
pending, correct), so `passes == 0`. `status --check` exits 1 `INCOMPLETE (14 closed/implemented)`
because only `closed/verified` counts as complete (`status.py:632`), and no story gate is a
governed oracle. `lifecycle.py:277-312`: with `passes > 0` this state returns `INCOMPLETE` and
the run proceeds; with `passes == 0` it halts with the DECISIONS.json text. DECISIONS.json has no
blocker (check would exit 2). Same Manifest end state as the original run, which passed.
Repro: lifecycle unit with a Manifest of all `closed/implemented` stories, ready=1, check=1.

1. `src/drydock/lifecycle.py` build stage: when unstarted and check exits 1 and every executable
   block is in `FINISHED_STATES` with no disputed criteria, return `INCOMPLETE` (as the
   `passes > 0` path does) instead of halting. Keep the halt for genuine pending/blocked work.
   Regression: all-`closed/implemented` + zero passes → INCOMPLETE; neighbour: a `pending` story
   with ready=1 still halts. Rerun boundary: resume at `refit-F00-4`; build state is compatible.
2. Optional kit note: the F00 `build --override` step precedes `{"build": true}`, which always
   arrives complete. Not a defect once (1) lands.

### Run 20261105.034406 (resumed from `refit`) — F00 rebuild block-5 stall, 2026-11-06

Receipt: failed, execution ERROR, acceptance NOT_RUN; `03-refit-F00-3-drydock` (`build --override`)
exit 1 after 12 built, 1 failed. Framework `09649ad`, codex/gpt-5.6-luna. RT-005 binding is gone:
F00 oracle exit 0, `refit` reported nothing to do. F01/F02 not reached. Not clean.

**RT-006 — project pytest launched by a criterion shares one persistent store; Drydock; unverified.** Fix: `build_state.criterion_store_isolation` wired into `acceptance.py` (commit below); regression `tests/test_criterion_store_isolation.py`.
AC `abe60271` (FEATURE-Test-Suite.md) runs `sh bin/test.sh`. Pre-build observation: 43/45, with
`test_fetch_load_commands.py:78` and `test_loader_edge_cases.py:16` finding row
`(2099-01-02, ZZZ, 0.943)`, which `tests/test_service_block.py:11,30` commits. Candidate changes list
`data/app.db{,-wal,-shm}`. Established: residue from committed project tests reaches later tests
in the harness-run suite. The agent's own runs pass 45–48 because `AgentStore` gives the agent
per-test store copies (`build_state.py:_per_test_isolation`); the acceptance child gets none.
`runner.py:_begin_store_transaction` documents that a launched process "commits normally against
whatever store it names". Undetermined: which DSN the nested pytest received (conftest honors an
inherited `DATABASE_PATH`/`DATABASE_URL`, else uses a fresh temp store). Same symptom as the copied
source's recovered block-5 ("tests assuming an unseeded database"): recurrence across builds.

**RT-007 — generated runner exits before printing its log; product (model); open.** All three
calls rewrote `bin/test.sh` to run pytest inside `{ ...; exit "$STATUS"; } >"$LOG"`. A brace group
runs in the current shell, so `exit` ends the script before `cat "$LOG"`: stdout and stderr are
empty (post-build `stdout='', stderr=''`, rc 1). Repairs 1–2 saw no failure text, kept claiming 48
passed, and stalled (`flat_calls=2`). Consequence of RT-006 for the red; independent for the blind repair.

Repair recommendations (1 implemented, locally verified; UAT unverified):
1. RT-006, `src/drydock/acceptance.py` child env: when a criterion may launch the project's test
   suite, inject the same `_per_test_isolation` environment (template = provisioned store copy,
   `-p drydock_store_isolation`) the agent receives, so harness and agent observe identical suite
   semantics; the provisioned store stays unmodified. Regression: fixture suite where test A commits
   a row and test B asserts absence, launched from a criterion via `sh`, must pass; neighbor:
   in-process criterion keeps its rollback transaction. Rerun: resume F00 block-5.
2. RT-007: none in Drydock beyond (1); the harness already records rc. Optional note only.

### Run 20261105.034406 — incompatible source binding, 2026-11-05

Receipt: failed, execution PASS, acceptance FAIL; F00 original oracle exit 1. Framework
`fdc0fc04c6b9b7b511e6d260da2586faf7881289`, codex/gpt-5.6-luna. Source provenance
`FxRates/runs/20261105.034406`; the kit's `inputs/baseline.json` instead binds source run
`FxRates/runs/20261026.202600` and exact authored History and Load bytes. Its README explicitly
requires matching bytes or a reviewed kit update for a different source. The copied target has
`FEATURE-API-History.md` and `FEATURE-ECB-Loader.md`, not the bound `FEATURE-History.md` and
`FEATURE-Load.md`. `tests/check.py::main` reads the bound path before the exam and fails with
ENOENT; F00's remaining steps and F01/F02 never run. This is a rejected incompatible input,
not evidence of a Refit product defect. The separate original exam passed 35/35, AC 32/32,
and release 10/10 after the failure; these do not establish Refit acceptance.

**RT-005 — kit incorrectly binds a selected source to a previous run; open.** Ed clarified on
2026-11-05 that this kit must test changes to the run passed by the operator, not require a
specific earlier run or its hashes. The earlier interpretation below is superseded: the selected
input is valid and the fixed binding is a kit defect. F01's complete replacement also embeds the
old run's dependencies, database operation IDs and acceptance criteria, and F02 names an old
Load Core. The selected run's Manifest identifies `FEATURE-API-History.md` for `api-history`
and separates `FEATURE-ECB-Load-Command.md` from `FEATURE-ECB-Loader.md`; ownership for F02
must be resolved from the actual selected plan rather than presumed from the old file. Preserve
the selected Core's existing content and identity and apply the test delta to that Core; resolve
owners from the selected Target and fail clearly on ambiguity. Verify on differing plans and
preserve original behavior and independent checks. No repair has been implemented.

Historical diagnosis (superseded): Direct proof: compare `original_run.json`,
`inputs/baseline.json`, and the copied Blueprint directory with the F00 stderr. No repair is
verified or implemented. Use the documented bound original in a fresh destination, or separately
review and prepare a coherent kit revision for the new run, including both bindings, frozen
authored hashes, F01 replacement derived from the actual History Core, F02 ownership, phase paths,
and independent state assertions. Do not just rename files or weaken the byte guard. Existing
destination cannot be reused as a fresh copy. Local checks should reject mismatched paths/bytes
and accept exact prepared bytes. Only a subsequent affected F00 run establishes the baseline.

The copied source's build report notes one recovered block-5 attempt (43/45 cases initially;
repair passed 42 tests). Its summary attributes this to tests assuming an unseeded database;
this predates the copied campaign and has no established link to the binding mismatch. Full
upstream cause remains undetermined; no repair recommendation is established for that observation.
RT-001 remains unverified: this run never reached its affected stage.

### Run 20261026.202600 — first Refit run, 2026-11-02

Receipt: failed / execution ERROR / acceptance NOT_RUN; refit-F00-3-drydock (`build --override`)
exit 1; Drydock 0.8.0 at 98b8d81; codex gpt-5.6-luna. F00 oracle passed. F01 and F02 not reached.

**RT-001 — Refit tracer made a FastAPI import exceed the 120s check budget; Drydock; unverified.**
Criterion 926e352e (FEATURE-AppServer.md) only imports FastAPI and constructs its client. It timed
out at exactly 120s three times (traces 19:57:31, 20:04:09, 20:06:10) with zero observations, while
the seven checks that do not import FastAPI passed under the same tracer. The agent's uninstrumented
run of the same declarations passed and its suite finished in 8.69s, so the product is not hung.
Cause: `Rigging/languages/python/acceptance/measurement.py` called `Path.resolve()` on every Python
call. The venv lies inside the measurement root, so the early prefix exit missed it and each call
statted every path component over /mnt/c. Reproduction on /mnt/c with the repository venv:
`import fastapi, pydantic` took 3.8s plain and still ran at 280s traced (killed; user+sys 25s).
Fix: per-file decision cache and lexical exclusion of the environment before resolving; the same
import takes 2.3s traced. Regression: `tests/test_refit_measurement.py::
test_tracer_does_not_touch_the_disk_for_each_call_inside_the_root`, red on the old tracer. Fix
commit: 33d193b. Outcome: unverified until F00 passes in a rerun.

### Run 20261105.034406, fresh F01, 2026-11-14 — simultaneous inputs blocked

Recorded ERROR, acceptance NOT_RUN; F01 step 2 `refit FxRates` exit 1, framework 2c84a77, codex/gpt-5.6-luna. Source run FxRates/20261105.034406; kit source revision unknown. No final receipt or SHA256SUMS. `result.json` retains release PASSED from the copied baseline; no final scoring command ran in this execution. Cleanliness: not clean.

**RT-ONEPASS-01 — simultaneous direct edit and newly registered ticket collide; Drydock; unverified.** F01 `scenario.py:343` adds a Load ticket, edits History's default limit, drops a currencies-prefix request, and edits DATABASE. Refit normalizes the inbox and `sync_registry` records the History revision and the new ticket before `refit.py:934-942` checks stale applied specs against *all* active tickets. The new ticket amends History (`evidence/llm.jsonl`); the same invocation therefore holds its direct edit, despite the kit's explicit one-refit objective. The existing direct-edit/previously-active-ticket protection remains a governing contract (`tests/test_refit_intake.py::test_direct_edit_with_active_ticket_stops_and_records_nothing`). Provider returned 0; its conformance output is not the terminal error. Direct code-path proof: the active-ticket check runs after sync without distinguishing tickets present at invocation from those registered with the edit. Implemented: prior active tickets retain the guard; a newly registered ticket proceeds alongside the newly recorded direct revision. Regression tests cover both paths. Fix commit: `2225935`; outcome unverified until a fresh UAT. Check whether routing the currencies request to History is correct separately: Manifest contains `api-currencies` and `api-history`, but the recorded model input already names History; identify the routing decision before changing routing. Narrow tests first; fresh kit run after repair because this attempt partially committed registry revisions and wrote a blocker.

**RT-ONEPASS-02 — rolled-back work reported as completed; Drydock reporting; fixed in the 2026-11-14 15:04 run.** `_refit_target_once` restores the Manifest and ticket snapshot on errors (`refit.py` after `_conform_tickets`), but returns the pre-rollback result; CLI prints `[conformed]` and `[reset:foundational]` without saying they were restored. Registry revisions were committed before the snapshot and remain; not all mutations roll back. Implemented: report restored conformance and resets as rolled back, retain revision and blocker reporting, and invalidate status when retained revisions change a Core. Regression tests cover restoration and CLI reporting. Fix commit: `2225935`; outcome unverified until a fresh UAT. The existing F01 stdout and restored Manifest provide direct proof. Implemented locally; UAT verification requires a fresh run.

The raw ticket and MANIFEST_ROWS appeared because `cli.py` passes `_stream_stdout` to `refit_target`, which passes it as `on_text` to the model runner. It is the model response, not a separate ticket-print command. Whether suppressing it is desired is an operator presentation preference, not an established contract violation. The prior RT-STOP-01 fix stopped this invocation before final scoring; stale baseline `release_verdict` in the result/banner remains a reporting uncertainty and should not be read as scoring this attempt.

### Run 20261105.034406, fresh copy at 2026-11-14 15:01–15:05 EST — wrong inbox owner

Recorded failed, execution ERROR, acceptance NOT_RUN; F01 step 2 `refit FxRates` exited 1. Framework `66eb202`, source FxRates/20261105.034406, kit revision unknown, codex/gpt-5.6-luna. Not clean. No final receipt or SHA256SUMS. The `release_verdict` PASSED is copied baseline data, not a score of this attempt (`result.json` has no score commands).

**RT-ROUTE-ONEPASS-01 — freeform request routed by word overlap to wrong Core; Drydock; open.** F01 submits `GET /currencies` prefix filtering and a direct History edit (`tests/scenario.py:290-343`); currencies belongs to `FEATURE-API-Currencies.md` (its `Provides` header and Manifest `api-currencies`), not `FEATURE-API-History.md`. `_match_source_ticket` in `src/drydock/refit.py` counts common words across entire Blueprint contents, including acceptance code. Read-only deterministic replay on the recorded Target gives History 36 overlaps, Currencies 31 and selects History; `refit_routing.route_request(target, 'GET /currencies')` instead uniquely matches Currencies by its declared provider. The normalized ticket was committed against History before the model call. The model completed rc 0 but returned `REFIT_ERROR.txt`, correctly flagging the owner mismatch; Refit then exited 1, restoring Manifest resets while retaining both recorded Core revisions. The model also objected to absent amended-section names: whether it would still refuse after correct routing is unproved. Provider output, `02-refit-F01-2-drydock.stdout.log`, normalized ticket, and `evidence/llm.jsonl` establish this chain; no application build occurred. Fix: none. Proposed: route recognizable method/path requests through the committed provider ownership catalog before any token-overlap fallback and before ticket registration; refuse ambiguous provider matches rather than guessing, preserve explicit amends and conservative handling for requests with no exact provider. Tests: this currencies request with overlapping History resolves Currencies; ambiguous matching providers require a decision; explicit owner and an unrelated exact provider remain valid. Use a fresh run after narrow tests: this run committed the incorrect ticket identity and revisions. Outcome open.

Prior fix `2225935`: RT-ONEPASS-01's former active-ticket blocker did not recur; direct History drift reached a reset. The full affected stage failed independently, so leave its UAT outcome unverified until a clean stage passes. RT-ONEPASS-02 is fixed for the observed case: the command explicitly reported both resets as rolled back and zero resets in the result, matching the restored Manifest. This does not establish a successful Refit/build. The model's amending-section complaint requires a correctly routed follow-up observation before recommending a separate prompt change.

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-11-13` · RT-DBCALLER-01, RT-STOP-01, RT-CKPT-01 fixed locally, unverified. RT-DBCALLER-01 closes when F12-3 `contract-owed` passes and the F12 build completes. RT-STOP-01 closes when a failed campaign step ends the run with no score lines. RT-CKPT-01 closes when the next run's kit commit lands with no warning.
- `2026-11-12` · Process rewrite (Drydock + kit commits below), unverified: closes when a fresh run passes F00 `copied-pass` in minutes with no `build --override` and reaches F01.
- `2026-11-12` · RT-017 fixed locally, unverified: closes when copy B block-5 completes without a managed-state violation.
- `2026-11-12` · RT-015 kit `a480dd7` passes read-only on run 20261105.034406 evidence; RT-016 restamp (Drydock commit below). Close both on Ed's rerun: F08-5 oracle rc 0 and no `is stale` warning in build logs.
- `2026-11-10` · RT-014: inspect prompt and adapter write-path enforcement, reproduce the published-path write, and implement a verified correction without overwriting independent changes; then Ed verifies the affected F02 stage. Audit latest-store propagation and snapshot/restore across build, clone and acceptance, including untracked SQLite and WAL, against Ed's clarified requirement.
- `2026-11-10` · RT-012: kit fix `ef6d458` passed private clone tests; close on a clean affected-stage UAT. RT-013: establish why diagnosis lacks the resolved build directory and avoid unsupported provisioning claims.
- `2026-11-09` · RT-010, fixed in kit `2cb7491`, unverified: `--build-dir {run}/copies/<X>/{target}`; closes on copies B/C building and `copies-current` passing. Remove `copies/B` before resuming.
- `2026-11-09` · RT-011, fixed locally, unverified: provisioning failure names the build directory (`target_environment.py:72`, `test_provision_failure_names_the_build_directory`); closes on a rerun diagnosis naming the correct path.
- `2026-11-06` · RT-009, fixed locally, unverified (needs fresh run; block-5 tests must be regenerated under the new rule): per-test isolation masked suite pollution (`test_offline_suite.py:103` vs `test_api_contract.py:41`); closes on suite-level un-isolated gate + clean `score release`.
- `2026-11-06` · RT-008 passed `refit-F00-4` in run 20261105.034406; eligible for `fixed`.
- `2026-11-06` · RT-008 fixed locally, unverified: zero-pass build stage halts on all-`closed/implemented` Manifest (`lifecycle.py:299-312`); closes on fix + resume passing `refit-F00-4`.
- `2026-11-06` · RT-006 build stage passed in run 20261105.034406 at `e57961b` (14 built, AC `abe60271` PASS); eligible for `fixed` once the run completes.
- `2026-11-06` · RT-006 fixed locally, unverified: criterion-launched pytest gets per-test store
  copies. Closes on F00 block-5 passing `abe60271` on first call in a resumed run.
- `2026-11-06` · RT-005 kit fix `b3ff7dc` reached F00 build in run 20261105.034406 (oracle 0);
  F01/F02 routing still unverified.
- `2026-11-05` · RT-005 kit commit `b3ff7dc` resolves the selected Manifest provider, preserves its Core,
  and test an unassigned change and exact 100-to-200 criterion supersession. Private fixture tests
  pass; Ed's fresh UAT is required to verify actual routing and publication. Fix outcome: unverified.
- `2026-11-05` · RT-005: remove prior-run coupling and implement selected-run Core resolution and
  additive changes; close on independent checks and a passing compatible F00–F02 run. Investigate the copied
  source's block-5 recovery separately if assessing that original build's cleanliness.
- `2026-11-02` · RT-001: `drydock uat resume FxRates_RefitTest` must pass block-2 and F00. A
  block-2 `existing_behavior` FAIL and `baseline-red` for 926e352e were recorded under the defect
  (`refit/traces`, `evidence/acceptance-status.json`). If the resume misreads them, closure needs a
  fresh run from the original.
- `2026-11-02` · RT-002, fixed locally, unverified: a time or memory kill now stops as
  `reason=resource-limit` and states the cause is not established. Other terminal failures stay
  `kit-fault`. The stop itself is unchanged, so a killed check still gets no repair pass.
- `2026-11-02` · RT-003, fixed locally, unverified: a failed multi-story block prints `block=<id>`
  and a harness-killed check prints its classified error, with no `not captured` placeholders.
- `2026-11-02` · RT-004, open: `DATABASE.md` declares five operations and no Blueprint or
  `MANIFEST.md` declares a delete, but the published build's `persistence/schema.py` has
  `FEATURE-RATE-006` `rates.delete`, used by `services/rates.py:53,57` for `init`. The F00 rebuild
  regenerates persistence from `DATABASE.md` and removes it (`failed-*.diff`), which broke
  `tests/test_api.py`. The origin of 006 is undetermined. Closes when a rerun shows how FEATURE-Init
  passes `init-clears-store`, or the Blueprint declares the operation.

## Working Notes

- `refit` reported nothing to do, then `build --override` rebuilt from block-1 as the kit README
  intends. See RT-004 for the red suite during that rebuild.
- The candidate venv holds no `.pyc` files (0 of 930 modules), so each check recompiles. Cost not
  measured and not implicated once RT-001 is removed.
