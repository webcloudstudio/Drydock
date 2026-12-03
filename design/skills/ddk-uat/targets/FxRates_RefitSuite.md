# MEMORY: UAT FxRates_RefitSuite

| Field | Value |
|---|---|
| Version | 2026-11-15 V6 |
| Description | FxRates Refit suite kit: one phase per Refit path (reset, supersede, conflict, ownership). |
| Target | FxRates (kit FxRates_RefitSuite; the copied Target keeps its name) |
| Evidence root | /home/barlo/projects/drydock/uat/FxRates_RefitSuite |

## Intent

Preserve evidence-backed diagnosis of FxRates Refit suite runs for Ed's review and rerun.

## Guardrails

- None.

## Details

### Current contract

Inbox routing follows `design/commands/refit.md` (2026-11-14): committed ownership catalog; unknown
or ambiguous owners stop before ticket registration. Multi-owner free-form requests split per owner
(72e5c4a). Precedence between tickets on one Core is the durable per-Core ordinal; a later passing,
measured-overlapping, review-`incompatible` criterion retires the earlier one (`refit.md` Stage 4,
`refit_conflicts.filter_conflicts`). Batching tickets before one `refit` does not remove ordinals.

### Gates

| # | Stage / gate | Owner | Consumes | Produces | Proof | Status |
|---|---|---|---|---|---|---|
| 1 | Original build and baseline | [build](../../../commands/build.md), FxRates source | Original run | Copied application | Original run receipt | passed original; environment differs |
| 2 | R01–R12 route, split, write, verify, plan, Manifest and graph | [refit](../../../commands/refit.md), kit scenario | Changes and ownership | Scheduled work | Commands 01–111 and oracles | passed 20261105.034406 resume |
| 3 | Scheduler, version preflight, persistence and build | [build](../../../commands/build.md) | Refit work | Published candidate | Commands 38, 88, 100; R07 isolated negative | passed 20261105.034406 resume |
| 4 | Final external oracle and acceptance | kit sources/run.sh; [score](../../../commands/score.md) | Published application | 35 checks and acceptance verdict | Commands 112–113 | passed 6d61f57b resume |
| 5 | Release score | [score](../../../commands/score.md) | Sea Trials and acceptance | Release verdict | Command 115 | passed 6d61f57b resume |

### Run history

| Run | Drydock rev | Provider / model | Furthest gate passed | Failing gate | Finding | Outcome |
|---|---|---|---|---|---|---|
| 20261105.034406, 2026-11-24 22:32 EST refit resume | 6d61f57b | claude / claude-haiku-5-5 | Gate 5, release 10/10 | None | RS-18 fixed at final grader | passed, clean refit execution |
| 20261105.034406, 2026-11-24 21:50 EST resume | 734b31ff | claude / claude-haiku-5-5 | R12 no-op | Final external oracle | RS-18 recurred | unverified fix |
| 20261105.034406, 2026-11-24 resume | c933b208 | claude / claude-haiku-5-5 | R12 no-op | Final external oracle | RS-18 | open |

### RS-18 — Final grader lacks Target environment (fixed at UAT grader, orchestrator and product launcher)

- The resumed suite completed R01–R12; command 112 failed the supplied grader at server startup,
  `No module named uvicorn`. Acceptance 45/46 and release 8/10 consequently fail. Command 115
  documents a successful 35/35 diagnostic with `.venv/bin` on PATH. The phase oracle explicitly
  prepends that directory (`tests/scenario.py:test`), explaining commands 11–106 passing; the
  final grader does not. The launcher uses `#!/usr/bin/env python3`; it is identical in the
  original build, so this run does not establish a Refit-induced regression. Source
  `uat/FxRates/sources/INSTRUCTIONS.md` requires `./fxrates serve` and the supplied unmodified
  grader; VERIFICATION.md invokes the grader unfiltered. Environment-dependent interpreter
  selection violates that observed invocation on this host.
- Proposed: correct the generated FxRates root launcher to select its installed application
  environment without relying on caller PATH; preserve arguments, exit codes, and the supplied
  harness. Regression: run the unchanged grader with a PATH whose python lacks uvicorn and expect
  35/35; retain a passing normal environment neighbor. Determine the general Drydock authoring
  or verification change only after tracing how the original foundation was admitted; no general
  framework defect is proved. Product correction needs a new authorized build; a fresh run is
  required to prove a changed original plan or authoring contract.
- Evidence: `evidence/commands/{106-refit-R10-6-oracle,112-test,113-score-acceptance,115-score-release}.stdout.log`;
  original and suite `build/FxRates/fxrates`; `uat/FxRates_RefitSuite/tests/scenario.py:851`.
  Provider score output reports wrapper recovery; its relation to the launcher is not established.
  R05 unknown owner and R07 contradictory criteria are isolated expected negative cases. The
  historical Block 5 repair in command 114 belongs to inherited original evidence, not this run's
  refit build. Fix: none. Outcome: open.
- 2026-11-24 21:50 EST resume on `734b31ff` repeats the same error. Earlier language
  guidance cannot repair the copied original launcher. `uat.run_fixture` passed its host PATH to
  the final test and score children, while scenario.py prepended the Target environment.
  Fix: UAT selects the existing Target `.venv` on PATH for final test and scoring only, and
  reports an incomplete environment before execution; build and other children remain unchanged.
  An untouched scratch copy of this run's application, with its existing `.venv` linked read-only
  and no bytecode writes, passed the unmodified `sh sources/run.sh` 35/35 with local loopback;
  this does not establish that the standalone launcher works without activation. Tests: 123 passed,
  one unrelated pre-existing blocker-banner test failed equally on the previous implementation.
  Fix commit: `4ab7d96c`. Outcome: unverified until Ed runs the affected UAT stage.
- Verified on the 22:32 EST refit resume. Command 112 passed 35/35, 113 recorded 45 PASS and one
  already-green full-verification criterion, 115 exited zero at 10/10. Outcome: fixed for UAT.
  The isolated failures at 46 (unowned Slack bot) and 71 (blue/orange conflict, two unsuccessful
  repairs, no publication per oracle 72) match the kit. Nine pairs of readiness/completion probes
  report an empty build frontier and implemented stories awaiting verification. Command 114's
  Block 5 repair is inherited. Command 115 normalized earlier-turn text and a JSON fence;
  execution 20261125.034536.769Z-bf2984cc records no payload repair or defect.


- R04 split succeeded and R09 derived the three FEATURE-ECB contracts and built successfully;
  this is affected-stage evidence for RS-17 and RS-15/16, not the previously required fresh clean
  full-run proof. Run is not clean due to RS-18.

### RS-01 — R04 multi-owner request refused (unverified)

- Run `20261105.034406` (resumed from `refit`, original run `uat/FxRates/runs/20261105.034406`),
  Drydock `000de9d`, codex `gpt-5.6-luna`. Step 35 `refit-R04-2-drydock` exit 1.
- Request `uat-strict-dates.md` names `GET /rates/{date}` and `GET /convert`. Each route
  resolves uniquely (FEATURE-API-Rates, FEATURE-API-Convert), so `matches` holds two names and
  `_match_source_ticket` (`src/drydock/refit.py:161`) returns `None` → "cannot resolve a unique
  Blueprint from the ownership catalog".
- Ruled out: the directory move to `/home/barlo/projects`. Catalog resolution is relative to the
  Target. Paths play no part in the match.
- Owner: undecided. Either Drydock lacks multi-owner splitting (kit R04, R05 imply: one owner per
  resolved route, refuse only none/ambiguous route) or the kit asserts behavior the refit contract
  refuses. Ed decides.
- Fix: Ed decided 2026-11-14 that free-form multi-owner requests split one ticket per owner with partitioned AC; implemented in `src/drydock/refit.py` (commit below). Outcome `unverified` until a clean R04 rerun.
- Not reproduced on a copy (sandbox denied the scratch run). Cause established by code reading.
- 2026-11-15 run `20261105.034406` resume on `72e5c4a`: R04 refit conformed TICKET-002 (Convert)
  and TICKET-003 (Rates), step 36 `PASS scheduled exactly`, step 44 `PASS R04`. Outcome `fixed`.

### RS-02 — R07 contradictory tickets split into two Build Steps (open, Drydock)

- Run `20261105.034406`, Drydock `72e5c4a`, codex `gpt-5.6-luna`. Step 71 `refit-R07-3-drydock`
  exit 0, kit expects 1. Terminal error.
- Intent (Ed 2026-11-15, `/home/barlo/projects/patents/patent_refit.md` §4, §6): tickets queued in one refit build
  in one Build Step. Conflict detection needs a criterion that passed on existing software and
  then fails, so AC that conflict inside one step cannot supersede each other. The step keeps
  repairing and fails. Kit R07 is correct.
- Proved mechanism: `refit_ticket._append_story` (`src/drydock/refit_ticket.py:192-207`) chains
  each ticket's story onto the previous ticket's story (`depends`) and assigns
  `block = max + 1`. Blue went to block-12, orange to block-13 (step 71 stdout). Blue passed in
  block-12, became baseline, then failed in block-13 while orange passed. The Stage 4 filter
  admitted the pair, the review returned incompatible, and blue's AC was superseded.
- Proposed: a pending (unbuilt) earlier ticket on the same Core shares the new ticket's block
  instead of becoming a `depends` parent; built tickets remain parents. The ordinal keeps
  chronological order inside the step (patent §4). Test: two `refit add` calls on one Core leave
  both stories in one block; a ticket added after the first is built still gets a later block.
  A neighbor R06 test still supersedes. Rerun boundary: resume from R07.
- Fix (2026-11-15, commit below): `refit_ticket._append_story` joins unbuilt same-Core tickets;
  `plan_graph.group_blocks` force-merges them. Outcome `unverified`.
- 2026-11-15 run `20261105.034406` resume on `f5d0de7`: blue and orange shared block-12, step 71
  exit 1 (orange AC failed, blue kept), step 72 `PASS ... nothing was published`. Outcome `fixed`.

### RS-03 — Validator applies Core rules to REFIT ticket Blueprints (open, Drydock)

- Every status after a `refit add`: `FEATURE-*_refit_NNN.md missing ## Programmatic Acceptance`,
  `## Guardrails`, `| Version |` (steps 42, 55, 65). Run not clean.
- `validate_specification.py:319-335` exempts compacts, generated, AC/PATCH files but not
  `<Core>_refit_<NNN>.md`; ticket files carry acceptance in records, not those sections.
- Proposed: skip `_refit_\d{3}\.md` in Terminal sections and Typed headings checks (or apply a
  ticket template check). Test: validator on a temp blueprint with a ticket file emits no such
  warning; a Core missing Guardrails still warns.
- Fix (2026-11-15): `_REFIT_TICKET_RE` exemption; `TestRefitTicketFiles`. Outcome `unverified`.
- 2026-11-15 run on `f5d0de7`: every target status reports `0 errors · 0 warnings`. Outcome `fixed`.

### RS-04 — Refit failure line prints `(None)` (open, Drydock, reporting)

- Step 46 (R05, expected exit 1): `see logs/ (None)`. `cli.py:1004` (and `:878`) format
  `item.execution_id` when routing failed before any LLM call.
- Proposed: omit the `see logs/ (...)` suffix when `execution_id` is None. CLI test on an
  unresolved-owner request.
- Fix (2026-11-15): `cli._logs_hint`; `tests/test_cli_logs_hint.py`. Outcome `unverified`.
- 2026-11-15 run on `f5d0de7`: step 46 blocked line has no `(None)`. Outcome `fixed`.

### RS-05 — R10 direct edit on a Core with an active ticket (open, Drydock)

- Run `20261105.034406` resume on `f5d0de7`, codex `gpt-5.6-luna`. Step 96 `refit-R10-2-drydock`
  exit 1, expected 0. Terminal error.
- R10 edits `FEATURE-API-Convert.md` directly. TICKET-002 (Convert, from R04's split) is still
  active: R11 integrates later. `specification_lineage.py:421-427` refuses the edit
  (`registry.active_tickets`), the transaction rolls back TICKET-005 (History inbox) too, and
  refit reports `1 blocked`. This conforms to `refit.md` I7 ("Direct edit while a ticket is
  active: refused, then integration") and "Direct edit with active tickets" failure rule.
- Ed 2026-11-15: the contract changes instead of the kit. A direct edit rolls in the Core's
  active tickets (appended with dated heading and builder note, LOGICAL_DELETE, ticket stories
  `closed/implemented`), then build proceeds. Owner reclassified to Drydock. See `refit.md`
  "Direct edit with active tickets".
- Kit: R10 keeps its Convert edit and adds oracle `scenario.py integrated FEATURE-API-Convert.md`
  after the refit step.
- Fix (2026-11-15, commit below): `refit._absorb_direct_edits`. Outcome `unverified`; closes when
  `refit-R10-2-drydock` exits 0, the `integrated` oracle passes and `PASS R10`. Resume from R10.

### RS-06 — R03 refit model refuses: `## Amended Sections` treated as an input (fixed, Drydock prompt)

- Run `20261105.034406` (fresh, `refitsuite.sh`), Drydock `1cf16cd`, codex `gpt-5.6-luna`. Step 24
  `refit-R03-2-drydock` exit 1, expected 0. Terminal. LLM `20261115.175021.639Z-887c01e1` rc=0,
  output only `REFIT_ERROR.txt` (missing-information: no `## Amended Sections`).
- Proved contract gap: `prompts/refit.md:73` says an `amending` ticket "supersedes only the sections
  it lists under `## Amended Sections`", but the ticket body template (`prompts/refit.md` "Ticket
  body") never asks the model to emit that section, and inbox tickets
  (`refit_ticket`) never carry one. Code accepts an empty list (`change_ticket.py:158`), so only the
  prompt makes it look required. The model read it as a missing input.
- Prompt unchanged since before R03 passed earlier; outcome is model variance on an ambiguous rule.
- Proposed: add `## Amended Sections` to the body template for `amending` scope — the model derives
  it, listing exact existing parent headings the change alters — and state that its absence from the
  input ticket is never a REFIT_ERROR. Test: prompt-contract test asserting the template carries the
  heading and the no-error rule; neighbor `validate_amended_sections` rejects a non-existent heading.
  Rerun: fresh run (R03 is early).
- Fix (2026-11-15, commit below): `prompts/refit.md` template carries `## Amended Sections`, model-derived, never an error when absent; `TestRefitAmendedSectionsContract`. Outcome `unverified`; closes on a clean R03 refit.
- 2026-11-15 run `20261105.034406` on `7c8c59b`: step 24 exit 0. Outcome `fixed`.

### RS-07 — R09 schema change routed to the Rates Core only (open, Drydock refit routing)

- Run `20261105.034406` (resumed from `refit`), Drydock `7c8c59b`, codex `gpt-5.6-luna`. Step 85
  refit exit 0 wrote one ticket `TICKET-004-Uat-Rates-Source.md`: `Amends FEATURE-API-Rates.md`,
  `Depends On ... DATABASE.md`, Guardrails carry the kit's `source TEXT NOT NULL DEFAULT 'ECB'`
  column. No `DATABASE.md` ticket. Step 86 kit oracle `scheduled` PASS (`['FEATURE-API-Rates.md']`).
- Consequence: the Rates block cannot add a column. `schema.sql`/`persistence/schema.py` are
  generated from `DATABASE.md`, and init only creates missing tables. Repair agent
  `20261115.194804.535Z-d4478c9e` hand-edited both, hit `store differs from schema.sql;
  initialization changed nothing: rates: store has (date, currency, rate, id), schema.sql declares
  (date, currency, rate, source, id)`, then proved its work on a private temp store.
- Contract: `design/commands/refit.md` Methodology — `DATABASE.md` is a Core; multi-Core requests
  split per Core. Undetermined: whether the inbox ownership catalog offers `DATABASE.md` at all.
- Kit conflict: step 86 expects only Rates scheduled. A `DATABASE.md` ticket fails that oracle
  unless `scheduled` excludes DATABASE. Ed decides the kit side.
- Proposed: inbox routing (`refit_ticket` / `prompts/refit.md` catalog) lists `DATABASE.md` when the
  Manifest has a DATABASE owner, and a table/column change splits a `DATABASE.md` ticket from the
  API ticket. Test: routing unit with SOURCE_PROSE yields two tickets; neighbor R03 single-owner
  request stays one. Rerun: fresh run after the kit oracle is settled.
- Fix (2026-11-15, Ed authorized): `1a2ec48` `refit._resolve_source_owners` adds `DATABASE.md` when
  prose changes a column/table/index; kit `c9ad7fb` makes `DATABASE.md` required in the step-86
  oracle. Outcome `unverified`; closes on a two-ticket R09 refit and green R09 build.

- 2026-11-15 run `20261105.034406` on `1a2ec48`: step 85 refit exit 1 before any ticket; see RS-09.
  Outcome stays `unverified` (two-ticket routing never reached the build).

### RS-09 — R09 split refused: one AC block names both DATABASE.md and Rates (open, Drydock refit; regression of RS-07 fix)

- Run `20261105.034406` (resumed from `refit`), Drydock `1a2ec48`, codex `gpt-5.6-luna`. Step 85
  `refit-R09-2-drydock` exit 1: `uat-rates-source.md: cannot assign each acceptance block to exactly
  one owning Blueprint`. No LLM call. Steps 1-84 (R01-R08) passed; R10 not reached.
- Cause (proved, read-only repro on the run workspace): `_resolve_source_owners` now returns
  `['DATABASE.md', 'FEATURE-API-Rates.md']`. `_split_source_text` gives the single AC block
  `_named_owners` = `{DATABASE.md}` (`persistence.testing`/`db.rates` seed) plus Rates via the
  `/rates/2097-05-05` literal; candidates = 2 → `None` → refused (`src/drydock/refit.py:240`).
- Contract: a schema change needs a DATABASE ticket and the behavior ticket; acceptance proves
  behavior. Seeding through the store is a dependency, not ownership.
- Proposed: in `_split_source_text`, when candidates contain `DATABASE.md` and exactly one other
  owner, assign the block to the other owner; DATABASE ticket may carry zero AC blocks (verify
  `_split_ticket_text`/render accept an empty list). Test: R09 SOURCE_PROSE + this AC yields
  DATABASE (0 blocks) and Rates (1 block); neighbor R04 two-feature split unchanged; a block
  naming only DATABASE still goes to DATABASE. Rerun: resume `refit` at R09 after the fix.
- Fix (2026-11-15, Ed authorized, commit below): `_split_source_text` drops `DATABASE.md` when it ties with one other owner; `test_inbox_schema_ac_seeding_the_store_goes_to_behavior_owner`. Run-workspace repro now splits DATABASE 0 / Rates 1. Outcome `unverified`; closes on R09 refit exit 0 with two tickets.

### RS-10 — R09 DATABASE split ticket parked `proposed` (unverified, Drydock refit; consequence of RS-09 fix)

- Run `20261105.034406` (resumed from `refit`), Drydock `bd31cdd`, codex `gpt-5.6-luna`. Step 85 refit
  exit 0: `[proposed] TICKET-004-Uat-Rates-Source-DATABASE.md: no acceptance criteria`,
  `[conformed] TICKET-005-...-FEATURE-API-Rates.md`. Step 86 oracle exit 1: `FAIL: refit did not
  schedule ['DATABASE.md']`. RS-09 routing held (two tickets, AC on Rates).
- Cause (proved): `refit_ticket.verify_ticket` returns PROPOSED for any ticket with no criteria; the
  RS-09 split deliberately gives the DATABASE sibling none, so it never became READY or scheduled.
  Latent second defect: the Rates ticket story depended only on Rates owner stories, so it could
  build before the DATABASE story that adds the column.
- Fix (2026-11-15, Ed authorized, commit below): an AC-less split ticket takes the readiness verdict
  of its sibling carrying criteria (`_split_sibling_with_criteria`); `_patch_computed_manifest`
  makes a behavior split story depend on its `DATABASE.md` sibling's story
  (`_database_sibling_stories`). Tests: `test_split_database_ticket_without_ac_shares_sibling_readiness`,
  `test_unsplit_ticket_without_ac_stays_proposed`, `test_behavior_split_story_depends_on_database_sibling_story`.
  Outcome: step 86 PASS observed on `2d0ca0e`; dependency ordering superseded by RS-11 fold.
- Residual: dependency needs the DATABASE row patched before the Rates row (ticket order 004<005 holds).

### RS-11 — R09 build refused: AC-less DATABASE split story (unverified, Drydock refit; consequence of RS-09/RS-10 fixes)

- Run `20261105.034406` (resumed from `refit`), Drydock `2d0ca0e`, codex `gpt-5.6-luna`. Steps 85-87 exit 0
  (RS-10 closed its oracle: `PASS scheduled exactly ['DATABASE.md', 'FEATURE-API-Rates.md']`). Step 88
  `refit-R09-4-build-1` exit 1 before any LLM call: `plan verify` — story `ticket-004-record-rate-source`
  implements `changes/TICKET-004-Uat-Rates-Source-DATABASE.md`, which declares no Programmatic Acceptance criterion.
- Why a Blueprint has no AC (proved): the kit source `uat-rates-source.md` carries one AC block. RS-09 assigns
  it to the Rates sibling, so the DATABASE ticket is AC-less by construction. RS-10 then scheduled that
  ticket as its own story. `plan_verify.stories_without_criteria` refuses any story whose Blueprints carry
  no criterion, and `DrydockManifest` allows one owning story per Blueprint, so adding `DATABASE.md` to the story
  is not an option. Not a kit or model defect.
- Fix (2026-11-15, Ed authorized, commit below): `refit._fold_database_split_stories` merges the pending
  AC-less DATABASE split story into the sibling story (implements both tickets, instructions schema-first,
  dependents redirected); replaces `_database_sibling_stories`. Tests:
  `test_acless_database_split_story_folds_into_behavior_story`, neighbor
  `test_database_split_story_with_its_own_ac_stays_separate`. Replay on the run workspace not performed
  (denied). Note the oracle at step 86 still sees both amended Blueprints scheduled. Outcome `unverified`;
  closes on a green R09 build. Rerun: resume `refit` at R09.

### RS-12 — R09 refit rejects its own Manifest: fold leaves a block gap (unverified, Drydock refit; regression from RS-11 fix)

- Run `20261105.034406` (resumed from `refit`, finished 2026-11-16T01:35Z), Drydock `f556f86`, codex
  `gpt-5.6-luna`. Step 85 `refit-R09-2-drydock` exit 1 after both model calls rc=0:
  `Invalid MANIFEST.md ... computed block numbers are not contiguous from 1, expected [1..12]`. No files changed.
- Cause (proved, reproduced): TICKET-004 (DATABASE) row is scheduled at new block 11, TICKET-005 (Rates) at 12;
  `_fold_database_split_stories` removes the block-11 story and keeps the merged story at 12, so `graph.save()`
  validation sees `[1..10, 12]`. RS-11 tests used block-less Manifests and missed it.
- The `=== ... ===` ticket and `MANIFEST_ROWS` text on stdout is the model's raw reply streamed live (`on_text`);
  it is the proposal, not the written Manifest. The module rejected it at save.
- Fix (2026-11-15, Ed authorized): `refit._compact_story_blocks` renumbers story blocks 1..n after the fold;
  unchanged prefix blocks keep their numbers. Test `test_folded_database_split_leaves_contiguous_computed_blocks`
  (failed before, passes). Outcome `unverified`; closes on step 85 exit 0 and a green R09 build. Rerun: resume `refit` at R09.

### RS-13 — R09 fold rejected by the block scheduler: two specifications per story (unverified, Drydock; regression from RS-11 fix)

- Run `20261105.034406` (fresh, `refitsuite.sh`), Drydock `b5e8b2f`, codex `gpt-5.6-luna`. Step 85
  `refit-R09-2-drydock` exit 1 after model rc=0: `Cannot optimize build blocks: ticket-005-record-each-rates-source:
  implements lists 2 specifications (...TICKET-004-...-DATABASE.md, ...TICKET-005-...-FEATURE-API-Rates.md)`.
  RS-12 held (no block-gap error).
- Cause (proved, reproduced): the RS-11 fold makes one story implement both tickets by design, but
  `plan_graph.verify_graph` refuses any multi-specification story; `_patch_computed_manifest` then runs
  `optimize_build_blocks`. RS-11/RS-12 tests used legacy (untyped) Manifests, which the scheduler skips.
- Why not passing (pattern): RS-09→RS-13 each patched one gate in isolation. The AC-less DATABASE ticket conflicts with
  three plan invariants (criterion per story, one owner per Blueprint, one Blueprint per story). RS-13 closes the last
  known one; build-side consumers iterate `implements` as a tuple (inspected, not live-proved).
- Fix (2026-11-16, Ed authorized): `plan_graph.folded_database_split` exempts exactly that shape. Tests
  `test_folded_database_split_story_passes_the_block_scheduler` (red before, green after, typed Manifest),
  `test_unrelated_multi_specification_story_is_still_refused`. Outcome `unverified`; closes on step 85 exit 0 and a
  green R09 build. Rerun: resume `refit` at R09.

### RS-14 — R09 build: refit DATABASE change never reaches generated persistence (open, Drydock refit/build design gap)

- Run `20261105.034406` (fresh), Drydock `358abd0`, codex `gpt-5.6-luna`. Step 85 refit exit 0 (RS-13 held). Step 88
  `refit-R09-4-build-1` exit 1: block-12 `ticket-005-record-each-rates-source` `persistence verification failed`,
  `schema not applied: sqlite3.OperationalError: near "ECB": syntax error`; acceptance 0/8 (baseline 7/8).
- Proved chain: (1) `DATABASE.md` is unchanged (no `source` column); TICKET-004's amendment exists only under `changes/`.
  (2) `build_run.py:3232` generates persistence only when a step implements `DATABASE.md` itself; a
  `changes/TICKET-*-DATABASE.md` story never triggers it. (3) The folded story's agent therefore hand-edited Drydock-owned
  `schema.sql`, `persistence/schema.py`, `schema-verification.json` (output `...222718.840Z_fxrates_build_codex.output.txt`
  lines 14-16), first failing on `FEATURE-ECB-003 does not accept source`. Its DDL broke `database_apply`. The exact
  unquoted text was not recovered (rolled back; transcript holds no DDL).
- Consequence: RS-11/RS-13 fold is wrong in principle, not just in gates: no Refit path amends `DATABASE.md` before build.
  Ed (2026-11-16): the DATABASE ticket must carry Programmatic Acceptance; refit must not stream the raw reply to stdout.
- Repair (proposed, needs Ed's decision on mechanism): DATABASE split ticket gets its own store-level AC and its own story;
  remove fold/compact/`folded_database_split`/`_split_sibling_with_criteria`; the DATABASE ticket's story regenerates
  persistence from `DATABASE.md` with the ticket's amended sections applied. Plus refit stdout shows progress only.
- Fix (2026-11-16, Ed authorized, commit below): change sets per `refit.md` Decision "DATABASE change sets":
  refit Conform requires and dry-runs `## Change Set` + `## Contract Changes` + store AC (one stated retry); build migrates
  the store and generates persistence from baseline + change sets before the agent; refit stdout no longer streams the
  reply. Outcome `unverified`; closes on step 85 exit 0 with TICKET-004 carrying `## Change Set`, step 88 build green.
  Rerun: fresh `helpers/uat_refit_suite.sh` (ticket format changed).

### RS-15 — R09 build refused: conform rewrite left TICKET-004 PROPOSED (unverified, Drydock refit; regression from RS-14 fix)

- Run `20261105.034406`, steps 85→88, codex/gpt-5.6-luna. Refit exit 0 (`2 conformed`); build step 88 exit 1: `Pending stories implement tickets that are not READY_TO_BUILD: ticket-005-record-each-rate-source`.
- Cause (proved): Verify recorded TICKET-004 rev 1 READY_TO_BUILD (`refit/specifications.jsonl:39`) before the model call. Conform then wrote the RS-14 change set and a new AC `rates-source-default` into the ticket (commit `2acfee2`). Build preflight synced it as rev 2 → PROPOSED (`specifications.jsonl:41-42`, op `51480e88`), and `version_preflight` refused.
- Systemic cause of the R09 loop (RS-10→RS-15): each fix added a write after the readiness verdict, and refit tests asserted only refit exit 0, never the build gate that runs next.
- Fix: `refit._settle_conformed_revisions` syncs and re-verifies inside Refit; new test runs `version_preflight` after refit. Commit: see Actions. Outcome: unverified.
- Independent (reporting): refit printed agent tool calls; `show_text=False` now suppresses activity lines (`llm._run_streaming_process`).

### RS-16 — R09 refit fails: model cannot author the Compatibility enum (unverified, Drydock refit; consequence of RS-14 design)

- Run `20261105.034406` rerun, step 85 exit 1. Validator accepts only `unchanged|data|rebuild` (`database_contract.py:57`). `prompts/refit.md` never states it, and the retry repeats the defect without the allowed values. The model wrote `output adds \`source\``, then `changed: output adds \`source\``. Correct value: `rebuild`.
- Latent: the prior run's `unchanged` passed although output adds `source`. Compatibility is never checked against the column delta.
- Systemic: RS-14 asks the model to hand-author `## Contract Changes` in a closed grammar. Tests use canned replies written against the validator, so they always agree with it.
- Fix (2026-11-17, Ed-approved): Refit is Write -> Verify -> Plan. `refit_change_set` prompt writes SQL and store AC; `database_changeset.derive_contract_changes` writes Contract Changes and `rebuild` from the dry-run delta; Plan writes only Manifest rows. Also proved: the RS-14 model contract (table only) would have failed R09 build with `'RatesGetOutput' object has no attribute 'source'`. Derived against the real run's `DATABASE.md` (read-only): FEATURE-ECB-001/002/003 gain `source`, validator clean. Commit: see Actions. Outcome: unverified.
- R07 blue failure (step 71) is the kit's intended negative test (oracle step 72 PASS). Blue never passed on existing software, so patent §6 cannot supersede it. Reporting only: build prints full recovery advice for an expected failure.

### RS-17 — R04 refit refuses: Plan prompt demands an input it never supplies (unverified, Drydock refit prompt)

- Run `20261105.034406` rerun, step 35 `refit-R04-2-drydock` exit 1, codex/gpt-5.6-luna, execution `20261117.133417.081Z-dc32cfa0`. TICKET-003 (Rates) returned `REFIT_ERROR` `missing-information`: `BLUEPRINTS_CONTRACT.md` not in context; Manifest story ids not provided. TICKET-002 rolled back with it.
- Cause (proved): `prompts/refit.md:73` orders the scope sentence "exactly as `BLUEPRINTS_CONTRACT.md` specifies", but that file is never injected. The same prompt passed R04 on the prior run, so the refusal is nondeterministic. The missing-ids complaint contradicts the prompt's own fallback (leave `depends:` empty).
- Systemic: Plan receives only normalized tickets (`_refit_target` selection), and the conform reply's ticket block is written only when the ticket is *not* normalized (`refit.py:1684`). Every ticket rewrite the prompt asks for (header table, scope sentence, `## Amended Sections`, body reorganization) is discarded, yet any refusal over it fails the whole refit.
- Fix (2026-11-17, Ed-approved): `prompts/refit.md` 20261117 V2 asks for `MANIFEST_ROWS` only and names no uninjected input; `_parse_refit_output` ignores other blocks; dead ticket write removed. Prompt-contract test fails on V1. Model refusals are nondeterministic, so proof is a clean R04 on rerun. Commit: see Actions. Outcome: unverified.

### RS-08 — Managed-state violation on the R09 repair call (open, undetermined)

- Step 88 `refit-R09-4-build-1` exit 1, terminal. Attempt 0 (`...194458.413Z-ac05d197`) failed AC
  `3147cf9f` (`KeyError: 'sources'`). Attempt 1 (`...194804.535Z-d4478c9e`) reported 56 passed,
  but `AgentStore.__exit__` (`src/drydock/build_state.py:226`) flagged canonical `data/app.db`.
  block-12 lists `data/app.db` and `data/app.db-wal` as changed.
- "changed or could not be verified" is the default diagnosis: the logical compare never proved a
  schema/data difference (unstable or raised). Retained snapshot equals the pre-build store.
- No transcript command names `data/app.db`. All pytest/init calls inherited the disposable
  `DATABASE_URL`. Writer undetermined. Missing: the candidate's `data/app.db*` at exit (candidate
  deleted) and which compare branch fired.
- No verified repair. Discriminating check: on violation, retain canonical `-wal`/`-shm` and log the
  compare branch/exception. Possibly a consequence of RS-07; not proved.

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-11-17` · RS-17 fix unverified: closes when R04 refit exits 0 on rerun with prompt `refit` 20261117 V2 (and no Plan `REFIT_ERROR` in R01-R12).

- `2026-11-17` · RS-16 fix unverified: closes on fresh run with R09 refit printing `[change set] ... contract derived: FEATURE-ECB-001, FEATURE-ECB-002, FEATURE-ECB-003 -> rebuild`, refit exit 0, and `refit-R09-4-build-1` exit 0. Also closes RS-15 if the build gate passes.
- `2026-11-17` · Expected next failure after R09: RS-05 (R10 direct edit on a Core with an active ticket) is still open.
- `2026-11-17` · Risk (unproved): two unbuilt change sets built in different steps out of ticket order. Build applies only built sets plus the step's own.

- `2026-11-17` · RS-15 fix unverified: closes on fresh run with R09 refit exit 0 and step `refit-R09-4-build-1` exit 0. If refit now fails with `did not re-verify`, the `rates-source-default` AC failed empty-baseline verification; diagnose that AC, not the gate.

- `2026-11-14` · RS-01: *Closed 2026-11-15* (run 20261105.034406 step 44 PASS R04).
- `2026-11-15` · RS-02, RS-03, RS-04: *Closed 2026-11-15* (run 20261105.034406 on f5d0de7).
- `2026-11-15` · RS-05 fix unverified (not reached: run stopped at R09, RS-07/RS-08): closes when R10 refit exits 0 and `integrated` oracle passes.
- `2026-11-15` · RS-06: *Closed 2026-11-15* (run 20261105.034406 on 7c8c59b, step 24 exit 0).
- `2026-11-15` · RS-07 open: refit routes a column change to Rates only; closes on a two-ticket R09 refit and a green R09 build.
- `2026-11-15` · RS-09 fix unverified: DATABASE+behavior AC block ambiguity in `_split_source_text`; closes on R09 refit exit 0 with two tickets.
- `2026-11-15` · RS-09 run on bd31cdd: refit exit 0, two tickets; closes with RS-10 on step 86 PASS.
- `2026-11-15` · RS-10 fix unverified: closes on step 86 PASS and a green R09 build.
- `2026-11-16` · RS-14 fix unverified: closes on fresh run with R09 refit exit 0 and R09 build green.
- `2026-11-16` · RS-13 fix verified at refit (step 85 exit 0) but superseded by RS-14: closes on step 85 exit 0 and green R09 build.
- `2026-11-15` · RS-08 open/undetermined: add compare-branch evidence to `AgentStore.__exit__`; closes when the writer is named.

## Working Notes

- None.
