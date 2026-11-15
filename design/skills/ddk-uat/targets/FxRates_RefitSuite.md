# MEMORY: UAT FxRates_RefitSuite

| Field | Value |
|---|---|
| Version | 2026-11-15 V2 |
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

### RS-02 — R07 "unresolvable conflict" resolved as supersession (open, owner: kit vs contract)

- Same run, Drydock `72e5c4a`, codex `gpt-5.6-luna`. Step 71 `refit-R07-3-drydock` exit 0,
  kit expects 1 (`uat.json` R07, README row R07). Terminal error of the run.
- Mechanism (proved from step 71 stdout + `refit_conflicts.py:93-150`): `r07_change` adds blue
  (request …e01) then orange (…e02) to Health-Stats; each gets its own ordinal. Build scheduled
  them as block-12 (blue, 5/5 PASS, becomes baseline) then block-13 (orange: blue check
  `d610d611` FAIL, orange `9997450b` PASS). Filter admits the pair (same Core, later ordinal,
  prior pass on baseline), review returned incompatible, blue's AC superseded by orange's AC, story closed. Identical
  shape to R06, which the kit expects to supersede.
- R07 workspace was restored (isolated phase), so its conflict-review artifacts are not preserved;
  the verdict is inferred from the closed story. The R06 review (`logs/20261115.053428.803Z_refit-conflict-review_codex.output.txt`) shows the same path.
- Disposition: Drydock behavior matches the written contract; the kit asserts an outcome the
  contract does not produce. Kit defect unless Ed decides tickets in one refit batch carry no
  precedence (Drydock contract change).
- `unresolved` oracle never ran. Fix: none.

### RS-03 — Validator applies Core rules to REFIT ticket Blueprints (open, Drydock)

- Every status after a `refit add`: `FEATURE-*_refit_NNN.md missing ## Programmatic Acceptance`,
  `## Guardrails`, `| Version |` (steps 42, 55, 65). Run not clean.
- `validate_specification.py:319-335` exempts compacts, generated, AC/PATCH files but not
  `<Core>_refit_<NNN>.md`; ticket files carry acceptance in records, not those sections.
- Proposed: skip `_refit_\d{3}\.md` in Terminal sections and Typed headings checks (or apply a
  ticket template check). Test: validator on a temp blueprint with a ticket file emits no such
  warning; a Core missing Guardrails still warns.

### RS-04 — Refit failure line prints `(None)` (open, Drydock, reporting)

- Step 46 (R05, expected exit 1): `see logs/ (None)`. `cli.py:1004` (and `:878`) format
  `item.execution_id` when routing failed before any LLM call.
- Proposed: omit the `see logs/ (...)` suffix when `execution_id` is None. CLI test on an
  unresolved-owner request.

## Decisions

- None.

## Questions

- `2026-11-15` · RS-02: two tickets queued before one `refit` carry contradictory AC on one Core. Should the later ticket's AC supersede the earlier ticket's AC by ordinal (current contract, kit R07 wrong), or must that AC conflict stay unresolved (Drydock change)? Tickets themselves are never superseded.

## Actions

- `2026-11-14` · RS-01: *Closed 2026-11-15* (run 20261105.034406 step 44 PASS R04).
- `2026-11-15` · RS-02: Ed decides kit rewrite vs batch-no-precedence contract; closes when R07 passes.
- `2026-11-15` · RS-03: implement validator exemption for REFIT ticket files; closes on warning-free status after refit add.
- `2026-11-15` · RS-04: drop `(None)` suffix; closes on R05 output without it.

## Working Notes

- None.
