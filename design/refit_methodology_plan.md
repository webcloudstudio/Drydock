# Refit methodology implementation plan

Date: 2026-10-17. Branch inspected: `Refit`. Status: proposal; implementation has not started.

Source: `../patents/patent_refit.md`, SHA-256
`d4e7096bc9e7c2bac557a3225df494a29e80c564a5937a897cb6ec12297cb420`.
This is an engineering interpretation of the methodology, not a patent analysis.

## Readiness

The source defines the workflow and principal invariants sufficiently to plan implementation.
It does not define runtime tracing coverage, storage schemas, transaction recovery, or every
state transition. The proposed engineering contracts below fill those gaps. Product decisions
remain on tracing coverage and the treatment of unusable criteria. Recommendations are not
recorded as approved decisions or current command behavior.

## Current implementation and required changes

| Area | Inspected implementation | Required methodology |
|---|---|---|
| Tickets | `refit_ticket.py` uses filename identity and chains; `refit.py` also normalizes `changes/TICKET-*` | One conformed ticket model, persistent IDs, request relationships, revisions and lifecycle |
| Direct edits | `refit.py::_normalize_blueprint_drift` converts drift into tickets | Commit a new Core Specification version with active criteria carried forward (§7) |
| Acceptance | Empty baseline, current-tree observations, code digests, repair and regression sweeps exist | Separate verification state from `is_existing_behavior`; select the complete applicable set by Core Specification and applied versions (§§3–5) |
| Completion | `build_run.py` advances `applied_specs` for steps neither failed nor blocked; unusable criteria can be excluded | Advance last passing commit and Applied Version only after governing criteria pass (§5) |
| Build evidence | `build_lineage.py` records attempt commits, file deltas, spec hashes and results | Persistent Blueprint versions, passing baseline, element changes, individual traces and confidence (§8) |
| Specification evidence | `lineage.py` tracks imported source versions and consumption | Separate Specification Lineage for Core versions and integrated tickets (§7) |
| Conflict | Ticket text says later ticket governs; no criterion supersession mechanism found | Measured candidate filtering, incompatibility review, persistent SUPERSEDED state (§6) |
| Impact | Dependency traversal and database operation fingerprints exist | Per-criterion measured radius, Core rollups, catalog routing, general provider contracts (§§2,8) |

The September design decisions that all input paths produce tickets and direct edits become
ticket deltas conflict with §7. Their replacements must be recorded explicitly when implemented.
Existing source-lineage history and build-attempt receipts remain distinct from Specification
Lineage and the last passing baseline.

## Proposed engineering contracts

1. **Identity and ownership.** A functional authored Blueprint maps to one Core Specification;
   conformed tickets are also Blueprints. Stack, rules and compact context are not automatically
   Core Specifications. Use persistent IDs independent of paths. Preserve criterion IDs through
   integration; record revisions and code digests separately from identity.
2. **Order.** Store request ID, UTC timestamp and an explicit per-Core order, including order
   within a shared step. Detect concurrent allocation conflicts rather than silently changing
   precedence. Related tickets share a request ID; they impose no cross-Core chronology dependency.
   Specify revision ordering and equal-time tie handling in the first slice.
3. **Storage.** Retain Markdown authoring and the Manifest. Use versioned JSON/JSONL records for
   specification lineage, acceptance events, traces and per-build applied state. No graph database
   is needed. Derived catalog and status views must be reproducible from authoritative records.
4. **Lifecycle.** PROPOSED means criteria authored; READY_TO_BUILD means verified; BUILT is a
   per-Target-Build fact; LOGICAL_DELETE retains the integrated ticket, date and reason. Integration
   cannot erase the work still owed by a lagging Target Build. Ticket lifecycle, build execution
   status and criterion verification/supersession are separate state dimensions.
5. **Committed inputs.** Commit Blueprint and criterion revisions before planning consumes them.
   Store source commit IDs in a subsequent evidence record to avoid a self-referencing commit ID.
   Use idempotent operation IDs and recovery journals across source and application repositories.
6. **Applied state.** Each built copy has a stable build identity, last passing application commit
   and applied Blueprint versions. Treat a roll-in as equivalent to the prior Core plus integrated
   ticket versions; compare lineage closure to identify outstanding work. A direct semantic edit
   is new work. A roll-in alone must not replay already applied changes.
7. **Criteria.** Pretest only new/revised criteria against an empty acceptance environment and,
   where eligible, last passing software. Record existing behavior independently of verification.
   Post-test active Core criteria plus selected and previously built ticket criteria, deduplicated
   by persistent identity. Exclude future unselected changes and superseded criteria. Preserve
   the existing wider regression sweep as additional protection, subject to the same eligibility.
8. **Failure recovery.** Preserve failed commits and evidence; restore passing software before
   repair and leave Applied Version unchanged. Use an isolated build worktree or equivalent
   recoverable workspace. Define treatment of untracked outputs, database state and external
   effects explicitly; Git restoration alone cannot restore those resources.
9. **Trace evidence.** Record each criterion independently, its revision, software commit,
   observed elements and interactions, and coverage limitations. Python is the recommended first
   adapter. Include application child processes and instrumented services in coverage design;
   tracing only the criterion wrapper is insufficient. Missing traces are unknown, not empty.
10. **Conflicts.** Candidates must be later, same-Core criteria with an intersection among the
    failed criterion's measured radius, candidate radius and current step's changed elements or
    file-write targets. Retain prior passing traces for deleted/unreachable elements. Send only
    filtered pairs to the configured CLI model; validate its structured result. Record the pair,
    evidence and reason before retiring the earlier criterion. Overlap alone never proves conflict.
    Ambiguous results remain unresolved failures. Re-evaluate remaining governing criteria before
    advancing the passing baseline. Define transactional handling of decisions from failed attempts.
11. **Attribution.** Record created/updated/deleted/uses with KNOWN for one-Blueprint build scope,
    POSSIBLE for shared scope, and HINT for unsupported model suggestions. Count Blueprints, not
    Manifest stories. Rollups are unions of active relationships; preserve historical evidence.
12. **Contracts.** Represent provider inputs/outputs in a canonical comparable form and record
    consumers explicitly. Schedule consumers when the consumed contract changes. Reuse database
    operation fingerprints where applicable; general services need an equivalent contract schema.

## Delivery sequence

Each slice includes deterministic tests, temporary-repository integration tests, command tests
where relevant, current design Behavior updates, user documentation and a local commit.

| Slice | Deliverable | Acceptance evidence |
|---|---|---|
| 1. Versioned inputs and unified tickets | Identity/schema contracts; catalog seed; one conformed ticket path; direct-edit versioning; committed source references | Requests split by Core; IDs survive rename; repeat invocation is idempotent; direct edits create versions rather than tickets; missing/unverified criteria cannot masquerade as ready |
| 2. Governing criteria and passing state | Append-only criterion events; separate existing-behavior flag; per-build Applied Version; complete applicable criteria selection; restore/recovery | Future tickets excluded; prior applicable criteria retained; failed steps do not advance state; interruption resumes consistently; two builds retain independent baselines |
| 3. Measured impact | Trace adapter boundary; first supported runtime; element delta extraction; interaction capture; confidence and rollups | Each criterion has an independent trace; multi-Blueprint attribution stays POSSIBLE; absent coverage is explicit; deleted elements and file-write targets are retained |
| 4. Conflict resolution | Deterministic candidate filter; versioned review prompt; validated decisions; SUPERSEDED ledger state | Blue-to-green replacement retires only the incompatible earlier criterion; unrelated regression stays failed; same-step chronology works; superseded criteria never enter repair or later execution |
| 5. Integration and version equivalence | Explicit ticket selection; deterministic chronological append; criterion transfer; logical deletion; Specification Lineage traversal | Roll-in preserves IDs/results/radii; current builds avoid duplicate work; lagging builds still receive integrated changes; failed consolidation cannot advance applied state |
| 6. Routing and contract propagation | Impact/catalog-assisted request routing; provider contract comparison; consumer scheduling; public CLI and skill alignment | Multi-Core requests retain related IDs; no-match request enters new-Core planning; contract changes schedule consumers; implementation-only changes avoid gratuitous dependency resets |

Suggested CLI ownership: `refit` conforms requests and detects source versions; an explicit
`refit integrate` operation selects tickets for roll-in; `plan` selects unapplied versions and
orders steps; `build` owns pretest, execution, traces, conflict handling and applied-state advancement.
Exact syntax, file formats and exit behavior are deliverables of slice 1. These are proposals.

## Decisions needed

- **Tracing coverage:** recommend Python first with a runtime adapter contract. Other runtimes
  must report unsupported coverage and must not claim measured conflict resolution. Full runtime
  support substantially expands the first release.
- **Unusable criteria:** recommend incomplete status until repaired or explicitly retired under
  a recorded operator decision. Current exclusion of UNFIXABLE criteria can yield clean status;
  retaining that policy requires an explicit account of what remains governing under §§3–5.

## Remaining design work

- Finalize Core eligibility for shared artifacts such as `DATABASE.md`, contract schemas, stable
  element IDs across renames, criterion revision chronology and mixed direct-edit/ticket ordering.
- Define initial-build baseline before any passing commit exists, multi-build storage and selection,
  recovery of external test state, and publication of conflict decisions after an incomplete step.
- Define ticket revision versus new ticket, integration of unbuilt tickets, and the user selection
  path when a modified Core is requested for build. Preserve semantic identity during optional
  model consolidation; implement deterministic append first.
- Resolve the existing recorded Manifest optimizer failure before relying on its grouping behavior:
  `tests/test_manifest_edit.py::test_computed_manifest_normalization_uses_shared_build_block_optimizer`.
  Its current failure has not been reproduced in this planning session.
- Prepare exact master-specification block edits for Ed's individual approval under AGENTS.md.
  Design divergence remains explicit until those edits are approved.

## Verification and completion

Use fake CLI runners for model-assisted tests and temporary repositories for build/version tests.
Inspect test reach before execution: no test may invoke `drydock uat` or reach published `uat/`.
Run focused unit/CLI/integration checks per slice, lint, and the permitted regression suite after
reviewing its reach. Package verification is required when changing shipped prompts/resources or
launch behavior. Ed alone performs UAT.

The methodology is complete only when a request can be routed, conformed, pretested, built,
traced, conflict-reviewed and integrated while preserving per-build applied versions and audit
history. Shipping ticket syntax alone does not meet that completion criterion.
