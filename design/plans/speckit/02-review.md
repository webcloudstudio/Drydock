# 02 · Audit the merged Spec Kit builder

Run this plan in `/home/barlo/projects/drydock` on branch `speckit`. Begin at the current HEAD containing merge `11db5345`. Deliver the reviewed contract, a prioritized functional gap register and a repeatable offline baseline. This session is a review. Product fixes belong in plan 03.

## Establish the baseline

1. Read AGENTS.md, `design/topics/speckit.md` (especially Decisions 1–8), and the current contracts for speckit, build, plan, import, refit, score and uat. Use the dated November branch notes as history. Check git status, branch, merge ancestry, Python version and package location. Keep user edits intact.
2. Record the Spec Kit template release/tag and commit used to assess compatibility. Compare the actual feature layout, story/scenario headings, task syntax, checkbox meaning and optional artifacts with the parser. Identify hand-authored variants separately. Limit conclusions to observed templates and stacks.
3. Use the checkout interpreter, absolute PYTHONPATH and temporary Targets. Use fake model execution. Capture the commands, exit statuses, failed test IDs and reproduction inputs. Run targeted tests first and the full offline suite at the end. Baseline at the merge was 5,176 passed, two skipped and five failed. See the topic Actions for failure identities. Reproduce differences against the merge before attributing them to subsequent work.

## Trace these contracts through normal entry points

| Boundary | Required probes and observations |
|---|---|
| CLI and admission | Init then speckit with spec only, spec + plan, full tasks tree, two features reusing local IDs, missing language, missing spec, unsupported stack, mixed native/Spec Kit input and existing app. Check exit code, Questions, partial writes, supported Python/no DB and greenfield SQLite scope. |
| Ownership and derivation | Inventory admitted paths including constitution, contracts and data model. Compare input hashes before/after. Trace each requirement, scenario and task to coverage, companion and Manifest. Check setup, prerequisites, cycles, integration, checked tasks and an uncovered obligation. Verify one executable Manifest. |
| Acceptance and Build | Demonstrate an authored scenario survives additive acceptance. Exercise red/green, vacuous, empty-tree, genuine existing behavior and failing governed gate. Verify actual product output, closure state, evidence and skipped agent calls. Exercise changed/missing pinned input between intake and build. |
| Refit and recovery | On a built two-story Target edit one bound input. Follow intake, revision selection, impact, acceptance history, candidate build, failure, retry and publication. Inspect changes to tasks, dependencies, contracts, constitution and SQLite data model. Check deletion, a clarification answer, repeated unchanged intake and edits during execution. Record where the current path stops. |
| Shared process | Trace ordinary native import → plan → build, native ticket Refit, store snapshots, score/status/report, UAT fixture discovery, original-run lookup, stage numbering and resume. Compare state/evidence before and after. Inventory shared call sites and potential regressions from proposed changes. |
| Installation | Check CLI and prompt/resource resolution both from source and from a wheel installed into a disposable environment outside the repository. Record unavailable build dependencies as environment findings. |

## Handoff and gate

Write `design/plans/speckit/review-results.md`. Include a support matrix (works, broken, missing, unsupported by design, or unverified), evidence per row, exact replay commands and an artifact ownership map. For each gap assign a stable ID, severity, expected/observed behavior, minimal reproducer, affected native callers, regression control, owner, proposed fix and passing condition. Separate baseline failures and operator-only evidence. Do not classify an unread path as working. Persist unresolved decisions in the topic memory. Commit the report. Plan 03 starts when every row has a disposition and every blocking gap has a discriminating test or a documented reason it requires Ed.
