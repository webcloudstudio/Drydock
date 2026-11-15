# MEMORY: UAT FxRates_RefitSuite

| Field | Value |
|---|---|
| Version | 2026-11-14 V1 |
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
or ambiguous owners stop before ticket registration. Kit phase R04 expects one plain request that
touches two Blueprints to yield one ticket per owner. Those two contracts conflict.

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

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-11-14` · RS-01: rerun FxRates_RefitSuite from R04; closes when R04 schedules Rates and Convert tickets and passes.

## Working Notes

- None.
