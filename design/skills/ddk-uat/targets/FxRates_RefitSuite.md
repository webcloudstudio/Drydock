# MEMORY: UAT FxRates_RefitSuite

| Field | Value |
|---|---|
| Version | 2026-11-15 V4 |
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

### RS-06 — R03 refit model refuses: `## Amended Sections` treated as an input (unverified, Drydock prompt)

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

## Decisions

- None.

## Questions

- None.

## Actions

- `2026-11-14` · RS-01: *Closed 2026-11-15* (run 20261105.034406 step 44 PASS R04).
- `2026-11-15` · RS-02, RS-03, RS-04: *Closed 2026-11-15* (run 20261105.034406 on f5d0de7).
- `2026-11-15` · RS-05 fix unverified (not reached: run stopped at R03, RS-06): closes when R10 refit exits 0 and `integrated` oracle passes.
- `2026-11-15` · RS-06 fix unverified; closes on a clean R03 refit.

## Working Notes

- None.
