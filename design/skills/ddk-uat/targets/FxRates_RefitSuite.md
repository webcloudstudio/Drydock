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

### RS-01 — R04 multi-owner request refused (open)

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
- Not reproduced on a copy (sandbox denied the scratch run). Cause established by code reading.

## Decisions

- None.

## Questions

- `2026-11-14` · RS-01: should one raw request whose routes each resolve to a unique, distinct
  owner be split into one normalized ticket per owner (kit R04), or refused (refit memory line 47)?
  Closes with Ed's choice.

## Actions

- `2026-11-14` · RS-01: after Ed's decision, either implement per-owner splitting in
  `_normalize_source_tickets` with a `tests/test_refit_routing.py` regression (two owners → two
  tickets, same AC blocks partitioned by route), or change kit R04. Closes on a clean R04 rerun.

## Working Notes

- None.
