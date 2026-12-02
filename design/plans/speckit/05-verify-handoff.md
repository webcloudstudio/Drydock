# 05 · Verify the portfolio offline and hand live execution to Ed

Use `/home/barlo/projects/drydock` on branch `speckit`. Read AGENTS.md, the review register, plan 04 and each kit README/config. Validate the committed product and five committed kit revisions. Use temporary directories, fake providers and direct test APIs. Ed alone invokes `drydock uat`, including its report and diagnostic forms.

## Independent verification

| Check | Procedure and passing evidence |
|---|---|
| Discovery and isolation | Discover the five exact lowercase-suffix names through the real fixture loader. Resolve each kit's assets from another working directory. Check distinct Targets, no duplicate casing, no cross-kit input or expected-output exposure. Compare source hashes before and after the simulated phases. |
| Dispatch and phases | Drive the application with a recording/fake runner and real temporary layouts. Assert exact command order, source binding and reuse, original receipt selection, changed revision, rebuild of the same Target and final score/report evidence. Capture equivalent traces for a native fixture. |
| Oracle validity | Exercise each actual kit grader against temporary controlled implementations or outputs via its documented entry point. A known-good baseline passes baseline cases and fails the feature delta for the intended reason. A good revised control passes both. A revised control that breaks one legacy output fails baseline. Also prove each grader rejects an absent/broken application. Keep controls outside admitted sources. |
| Recovery | Simulate missing/failed baseline, wrong receipt or kit, invalid source root, grading failure, interruption after R01 and resume, repeat unchanged Refit and a concurrent source edit. Check exit, stage, retained evidence and no duplicate scheduling. Verify SQLite row continuity and an unaffected story explicitly. |
| Cross-command regression | Replay plan 02 native control cases and plan 03 failing-then-passing proofs. Run targeted and full offline suites, lint and package smoke from an isolated install. Compare failures by test ID, environment and cause with the recorded baseline. Document gaps requiring a live model separately. |

## Operator packet

Write `design/plans/speckit/uat-handoff.md`. Include tested product and kit commit IDs, verified provider/workspace prerequisites, and one copy/paste command sequence per kit. Derive exact CLI forms from the implemented parser and fixture contracts. If a baseline invocation and a separate Refit invocation or original-run reference are required, show both, in order, and how Ed obtains the reference. Give first-run, failed-run and resume instructions using the existing runner. State the expected baseline and R01 verdict, independent grader results, unchanged-intake result, and where to read the real receipts and logs. Include a blank results table for Ed's five baseline/refit run IDs and verdicts.

Record offline commands, pass/fail/skip counts and any inherited failures. Fail the handoff gate if a kit cannot be discovered, its oracle accepts a bad product, a native control regresses, or any required phase lacks an assertion. Correct the owning plan's deliverable and rerun affected checks. Commit the packet and update topic Actions. Mark live execution pending until Ed supplies actual run IDs. Live success and release readiness are distinct decisions.
