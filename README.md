<div align="center">

<img src="docs/drydock_logo.png" alt="Drydock" width="160" />

**Drydock turns specifications into tested working software.**

Specification driven. Agile. Test driven. Dependency-aware builds. Dedicated web console.
Enterprise guardrails.

**Runs on your existing Claude or Codex subscription; Gemini is supported as a metered alternative.**

[![PyPI](https://img.shields.io/pypi/v/drydock-sdd.svg)](https://pypi.org/project/drydock-sdd/)
[![Python](https://img.shields.io/pypi/pyversions/drydock-sdd.svg)](https://pypi.org/project/drydock-sdd/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

### ▶ START HERE — [Quick Start](https://webcloudstudio.com/project-docs/drydock/QUICK_START.html)

[Specification](https://webcloudstudio.com/project-docs/drydock/index_sections/introduction.html) · [Installation](https://webcloudstudio.com/project-docs/drydock/USER_INSTALLATION.pdf) · [Comparison matrix](https://webcloudstudio.com/project-docs/drydock/papers/Product_Comparison_Matrix.html) · [Overview deck](https://webcloudstudio.com/drydock/) · [Contributing](CONTRIBUTING.md)

</div>

---

## Overview

Target generation supports Python and Go. Select the language and optional database in
`TECHNOLOGY_STACK.md`, approve the stack in QuarterDeck, then plan and build. SQLite and
PostgreSQL use shipped persistence libraries. Go uses standard-library CLI/HTTP layouts and
native tests; SQLite requires CGO and a C compiler. Start a fresh Target to change languages
after planning. Planning and building reject an invalid or unapproved stack before an LLM call.

**Drydock is a repeatable method to turn messy specifications into tested working software.**

Drydock imports your source material, defines stories using agile best practices, and then decomposes your sources into typed blueprints (stories) related using a graph database.  Drydock builds with a context aware compression based algorithm and tests stories with deterministic test driven acceptance criteria.

## Features
- **Builds working software using small, cheap models**
- **Agile Methodology** to decompose buildable stories and for product owner / llm review.
- **Test driven development** with acceptance criteria embedded in each Story/Blueprint.
- **Dependency graph** relates stories and orders builds.
- **QuarterDeck web console** to answer question and review the process
- **Runs on existing subscriptions**
- **Ingests your existing specs and notes in any format**
- **Change management — edit the spec, rebuild only what's affected**
- **Context compression** and **Grouping** for context aware builds.
- **Enterprise guardrails** with embedded branding, best practices, and build gates
- **Generates consistent apps and documentation**

## Drydock Documentation

| Resource | PDF |
|---|---|
| [Quick Start Guide](https://webcloudstudio.com/project-docs/drydock/QUICK_START.html) | [PDF](https://webcloudstudio.com/project-docs/drydock/QUICK_START.pdf) |
| [User Installation Guide](https://webcloudstudio.com/project-docs/drydock/USER_INSTALLATION.pdf) ||
| [Drydock Specification](https://webcloudstudio.com/project-docs/drydock/index_sections/introduction.html) | [PDF](https://webcloudstudio.com/project-docs/drydock/Drydock_Specification.pdf) |
| [CHANGELOG.md](CHANGELOG.md) | — |
| [CONTRIBUTING.md](CONTRIBUTING.md) | — |

## Drydock UAT Examples

UAT console output condenses plan progress and shows one build-status summary in place of the
three captured status views. Copyright banners, Git housekeeping, and session ids are suppressed
in the terminal; complete child stdout/stderr remain in `evidence/commands/`. Failed commands
appear in `#`-bordered boxes. After report links and checkpointing, each kit ends with a boxed
recorded verdict, execution/acceptance states, and any blocked state, failed command, or error.
The final verdict also appears with `--quiet`; a failed readiness probe is labelled `NOT READY`.

Read-only listing: `bash helpers/uat_list_failed_runs.sh` prints failed-run paths, one per line.
Use `--uat-root <path>` for another kit root. Counts and unreadable-receipt warnings go to stderr.
It uses the same exact `status: "failed"` selection as the cleanup helper below.

Operator cleanup: `bash helpers/uat_delete_failed_runs.sh` previews runs whose `result.json`
records `status: "failed"`; add `--delete` to remove them, or `--uat-root <path>` to select
another kit root. Requires Python 3. Stop UAT before deleting. Passed, degraded, incomplete,
and unreadable runs are retained. Kit indexes, checksums, latest-run pointers, and Git histories
are not updated by cleanup and require operator reconciliation.

The following are 4 WORKING applications built as part of the Drydock Uat Cycle - **BUILD EVIDENCE STORED IN SEPARATE REPOS**

| Project | Description | Web URL | Git URL |
| --- | --- | --- | --- |
| ReadingList | simple web app | https://webcloudstudio.github.io/drydock-example-readinglist/ | [Git](https://github.com/webcloudstudio/drydock-example-readinglist) |
| CommonMark | markdown formatter | https://webcloudstudio.github.io/drydock-example-commonmark/ | [Git](https://github.com/webcloudstudio/drydock-example-commonmark) |
| TOML | markup language | https://webcloudstudio.github.io/drydock-example-toml/ | [Git](https://github.com/webcloudstudio/drydock-example-toml) |
| jq | Flagship - full build of the jq language | https://webcloudstudio.github.io/drydock-example-jq/ | [Git](https://github.com/webcloudstudio/drydock-example-jq) |


All four built with gpt-5.6-luna on a Codex subscription. No API keys.  All build evendence should be in the separate git repo.


## Getting started

**Prerequisites**

- [ ] Python 3.11 or later — `python3 --version`
- [ ] Install `uv`
  - `curl -LsSf https://astral.sh/uv/install.sh | sh` (macOS/Linux),
  - `brew install uv`
  - `winget install --id=astral-sh.uv -e` (Windows)
- [ ] `claude`, `codex`, or `gemini` CLI, authenticated, in your `PATH`
      (`claude --version`, `codex --version`, `gemini --version`). `gemini` authenticates
      with `GEMINI_API_KEY` in the environment and bills per token.

**Install Drydock**

```bash
uv tool install drydock-sdd     # or: pipx install drydock-sdd
drydock --version
```

Drydock checks its Python runtime dependencies at startup and reports how to repair a missing
installation. Language Rigging supplies Python and Go startup-check examples for new Targets;
Python launchers must select the Target environment before importing application dependencies.

**Configure Drydock**

```bash
export PROJECTS="$HOME/projects" # main directory you keep your code/projects/git
mkdir -p "$PROJECTS/drydock"     # the drydock workspace

drydock config set drydock_model claude-opus-5  # required; the model selects the provider
                                                # (gpt-5.6-luna -> codex, gemini-3.5-flash -> gemini)
drydock config set drydock_workspace "$PROJECTS/drydock"
drydock config set drydock_build_directory "$PROJECTS"
drydock config show
```

`drydock config calibrate` reports accumulated input-token estimates by model and usage scope.
Claude first-request observations can yield a conservative calibration proposal after three runs;
`--apply` writes proposals to the live model configuration. Codex text-only turn totals are
reported separately because a turn can include multiple requests.

Build progress reports checks under their owning story. A suite's `cases=passed/selected`
and signed `change` belong to that check; scoped and full-suite case counts may overlap.
Newly planned dependent stories build after their prerequisites have been graded; independent
ready stories may share a block. Started blocks retain their grouping when resumed.
The build agent diagnoses and runs targeted tests; Drydock executes the declared acceptance gates.

Plan keeps numbered corpus cases independently measurable. For case listings with original source ranges, each numbered check cites the exact example that it executes.
Build reports when repairs make no acceptance progress and labels agent disputes as unverified. Full agent output remains in execution evidence.

Bounds on a build's acceptance runs are configurable, and each is also a `drydock build` and
`drydock uat` flag that overrides the configured value for one run.

| Key | Default | Bounds |
|---|---|---|
| `repair_attempts` | 6 | Repair passes a failed block may spend (0 disables repair) |
| `repair_stall_limit` | 2 | Consecutive passes without acceptance progress before a block stops |
| `sandbox_mem_limit` | 4096 MB | Address space for an acceptance run and everything it spawns |
| `capture_output_limit` | 8 MB | Output held from one acceptance command before it fails the gate |

```bash
drydock config set repair_attempts 12           # a target that converges slowly
drydock build MyApp --capture-output-limit 64   # a legitimately loud conformance suite
```

Claude output limits are configurable. Drydock passes them to the Claude CLI on every run and
replaces any value inherited from the shell.

| Key | Default | Effect |
|---|---|---|
| `max_output_tokens` | 128000 | Output tokens per response (`CLAUDE_CODE_MAX_OUTPUT_TOKENS`); the CLI caps it at the model maximum (Haiku 64000) |
| `haiku_thinking_tokens` | 16000 | Haiku 4.x thinking budget (`MAX_THINKING_TOKENS`), drawn from the output limit; 0 disables it. Other models, including Haiku 5.5 and the `haiku` alias, size thinking from `--effort` |

A Target whose stack selects `postgres.md` builds against the server named by `postgres_dsn`
(`drydock config set postgres_dsn postgresql://<user>:<password>@<host>:<port>/<database>`).
`drydock build`, `drydock score ac` and `drydock score release` stop with exit 1 when it is not
set; `drydock config show` masks the password. See `docs/HOW_TO_SETUP_POSTGRES.md`.

A text-only command whose response reaches the output limit fails with exit 1 and a
`FATAL ERROR - LLM OUTPUT TRUNCATED` block naming the limit, the thinking spent, the artifact
that was cut, and the setting to change. Nothing from the response is written.

Structured model responses are normalized at the shared CLI adapter when the caller declares
`output_format="artifacts"` or `output_format="json"`. Analyze and planning artifact calls,
score spec/release/drydock, and prompt review use this contract. Short wrapper narration is
removed only around complete payloads; JSON code fences are removed as well. Bodies remain
unchanged. Raw output remains in execution evidence, and `logs/llm.jsonl` records removals and
cleanup defects. An exact final `=== END ARTIFACT` missing its trailing ` ===` is completed only
when the artifact envelopes are otherwise unambiguous; the record's `output_contract.repaired`
field names the repair, and `drydock plan` prints it. Other incomplete planning artifacts remain subject
to validation and bounded retry with the filename and closing-token requirement.
Existing command validators and retry budgets still govern acceptance; malformed
JSON, duplicate keys, and ambiguous extra content are not silently extracted away.

Within one artifact response, a later block with the same filename is a complete replacement
for its earlier draft. The final body receives normal validation; unrelated files are retained.
An unclosed final update requires recovery rather than restoring the earlier draft. All drafts
remain in the original execution evidence, and artifacts accepted in earlier batches stay frozen.

## Build workflow

`plan` prints warning details in both normal and debug output. CSV success fixtures are authored
with `csv.writer` so quoted values and padding obey the source's parser contract.
A native Go test absent at baseline stays eligible to run after implementation; it cannot pass
while absent. Build repair feedback places actionable failures before a summary of excluded
checks. UAT receipts count failed assertions against the graded denominator and report unverified
checks separately.

`init` → `import` → `analyze` → `plan` → `build` → `refit` → `build`

`plan verify` checks whether acceptance criteria can run; it does not establish product coverage.
Unrecognized decimal provenance is advisory: values may come from serialized fixtures or
source-defined computations that static analysis cannot recognize. It neither blocks the plan nor
triggers a rewrite. Preserve published text exactly; apply only source-required transformations. Failure banners and stderr identify the story
owning the failed criterion when several stories share one execution.

Staged corpus probes preserve literal corpus paths and section filters. `Probe Count: json` counts
JSON array elements; use it with runners whose listing mode emits JSON, rather than counting output
lines. Probes also resolve `os.path.abspath("literal-path")` against the criterion working
directory without evaluating criterion code. Other unresolved command expressions fail as
`unresolved-probe-arguments` and are reported without a model repair call. Probe repairs receive
the implicated runner source and preserve the criterion's scope. Planning now applies this same
probe validator before finalizing the plan and sends rejected criteria through bounded source-aware
artifact repair. An exhausted authoring repair leaves the Manifest draft. Recovery advice directs
source/ordering defects to `drydock plan <Target>` and mechanical defects to `plan repair`.

Declared product interfaces also constrain the work graph: when `consumes:` exactly matches a
`provides:` entry, the consumer needs a direct or transitive prerequisite path to a provider.
External inputs remain valid, and independent stories may still share a block. The planner must
carry source-required stages into these declarations; static validation cannot infer omitted
semantics. Executable criteria live in each owning Blueprint's Programmatic Acceptance section;
the Manifest references them through `implements:` and `acceptance:`.
Criteria must observe the delivered application through its declared interfaces. A check that
passes without the product remains `PREBUILD_PASSES` and cannot verify its story. String
calculations compared with literal known answers are not flagged as retyped expressions;
escaping checks still apply to the literal expectation.

Verification steps can complete without file changes: `build` runs their declared checks even
when the agent reports a no-op failure. Already-green criteria retain PREPASSED attribution;
governed story gates retain their authority. Evidence labels bypassed grading as not executed.
`plan verify` also recognizes a local helper that directly returns `cli_runner` when every caller
asserts the returned exit code.

| Stage | Command | What it does |
|---|---|---|
| **init** | `drydock init <Target>` | Initialize Workspace<br>**Creates:** `targets/<Target>` |
| **import** | `drydock import <Target>` | import source material<br>**Creates:** `targets/<Target>/sources` |
| **analyze** | `drydock analyze <Target>` | Decompose into stories, acceptance criteria, questions, and blockers.<br>**Creates:** `ANALYSIS.md`, `SEA_TRIALS.md`, `BLOCKERS.md`, questionnaires. |
| **plan** | `drydock plan <Target>` | Create story blueprints and a graph datbase.<br>**Creates:** `blueprints/` and `MANIFEST.md`.<br>`drydock plan verify <Target>` reports acceptance criteria that cannot run; `drydock plan repair <Target>` repairs supported mechanical faults; source-authoring and dependency faults require replanning. Citation repair receives numbered source context, preserves the proof, and revalidates the citation; already-binding numeric and plain-text expectations require resolving citations without literal derivation. Go CLI criteria use `drydock_go.cli_runner(*args)` with separate string arguments; planning routes `go run`, direct package-directory launches, and invalid list/tuple arguments through artifact repair before writing the plan. Structured CLI output criteria parse CSV/JSON and assert declared data against fixture inputs. |
| **build** | `drydock build <Target>` | Executes the refit-reconciled Manifest frontier, gated by deterministic acceptance criteria. Failure reports show the complete block acceptance tally and retain criterion disputes across repairs, directing verification before another build. It first registers uncommitted Blueprint revisions, and exits with an error when any applied Blueprint changed or disappeared, or a pending story's ticket is not ready; run `drydock refit <Target>` first. Test-scoped Python acceptance dependencies are automatically authorized; runtime dependencies and external executables remain governed.<br>**Creates:** `\$drydock_build_directory/<Target>` with working software. |
| **refit** | `drydock refit <Target>` | Record edited Blueprints as committed Core revisions and reset only their affected build frontier; no ticket is created for a direct edit. A direct edit with active tickets requires explicit integration: `drydock refit integrate <Target> <Core> --ticket <ID> [--ticket <ID> ...]`. Integration appends selected READY_TO_BUILD same-Core tickets in request order, transfers active criterion identities and retains historical revisions under logical deletion. Pure integration avoids replay for satisfied builds; unbuilt tickets and direct edits remain owed. Integration preserves dependency references and does not change passing/applied build state. `drydock refit add <Target> <Blueprint> <File> [--request-id <UUID>]` commits the next REFIT ticket, `blueprint/<Blueprint>_refit_<NNN>.md`, and appends its Manifest story only when its acceptance criteria verify as usable; otherwise the ticket stays PROPOSED with no story. Identity and history live in `refit/`. Both commands automatically optimize unbuilt work in computed Manifests by shared context savings, including tickets from earlier calls. Started blocks retain their membership and numbering.<br>**Updates:** `MANIFEST.md`; continue with a `build`. |

Freeform inbox requests resolve ownership from the committed Core catalog using named Cores or
declared interfaces. Unknown or ambiguous ownership stops intake before a ticket is registered;
explicit `Amends` selects the Blueprint directly.

`drydock refit route <Target> <query>` emits JSON ownership matches, unresolved candidates or a
new-Core planning handoff without creating tickets. Related requests reuse one `--request-id`
across one acceptance ticket per affected Core; explicit references retain execution dependencies.
Represented service contracts pin consumed provider revisions and schedule callers only when their
input/output signatures change. Passing copies record independent consumed signatures; failed
builds preserve them. See [ownership and consumed contracts](docs/refit_contracts.md).

Refit readiness retains criterion verification in `refit/criteria.jsonl`. Unchanged verified
revisions reuse their evidence; changed Intent or supplied fixtures require fresh verification.
Stage 2 per-build passing publication is still under implementation.

`change_ticket_directory` defaults to `blueprint/changes` relative to the Target. Absolute paths
and `..` are accepted. An external directory is a read-only inbox: Refit captures versioned copies
inside the Target and preserves external originals. Plan reads the configured directory. Refit
uses actual ticket paths in its prompts and Manifest references.


## The Drydock CLI

`ai` calls your subscription CLI agent; all other commands are deterministic.

```text
# ── S ── SET UP ──────────────────────────────────────────────────────────
    drydock config show                        # Show configuration values and sources
    drydock config set        <var> <value>    # Set a configuration value
    drydock init              MyApp            # Create the target workspace
    drydock status                             # Status dashboard
    drydock status            MyApp            # Summary and plan state
    drydock report help                        # List deterministic Target reports
    drydock report manifest  MyApp             # Write a compact Manifest report
    drydock report token     MyApp             # Prompt size, model, and run time per LLM call
    drydock report --all                       # Write all reports for all Targets
    drydock report --all     MyApp             # Write all reports under targets/MyApp/reports/
    drydock report uat_report                  # Passed UAT runs: calls, tokens, tools, time
    drydock report uat_summary                 # passed-kit matrix: Claude / Codex

# ── A ── ANALYZE ─────────────────────────────────────────────────────────
    drydock import            MyApp <file|dir> # Import sources; a Spec Kit tree is integrated in place
ai  drydock speckit           MyApp <root>     # Same Spec Kit integration, named explicitly
ai  drydock analyze           MyApp            # Epic decomposition into stories & blockers
    drydock validate          MyApp            # Validate Build Plan
ai  drydock score spec        MyApp            # Audit imported raw specifications
    drydock run quarterdeck   MyApp            # Web interface
ai  drydock plan              MyApp --model sonnet --lineage-model haiku
                                                # Grooming and dependency graph; optional lower-cost lineage pass
    drydock plan verify       MyApp            # Report acceptance criteria that cannot run
ai  drydock plan repair       MyApp            # One pass making those criteria runnable

# ── I ── IMPLEMENT ───────────────────────────────────────────────────────
ai  drydock build             MyApp            # Iterative context-aware process
ai  drydock score release     MyApp            # Score project success criteria (EARS)

# ── L ── LOOP ────────────────────────────────────────────────────────────
ai  drydock diagnose          MyApp            # Root cause; propose Blueprint repairs (known terminal failures do not call an LLM)
ai  drydock refit             MyApp            # Blueprint drift -> affected build frontier
```

`drydock import <Target> <dir>` decides from the directory. With both `.specify/` and `specs/`
it runs Spec Kit integration (as `drydock speckit`), which replaces import, analyze and plan.
With neither it is a normal import. With only one it exits 2. `--format` is refused for a
Spec Kit tree, and `--code <app-dir>` is accepted only for one.

`drydock speckit` binds an initialized Target once. Existing native Blueprint owners or a native
Manifest block intake. Drydock prepares the Manifest, acceptance files, and optional `--code` seed
before activation. A refused intake preserves the Target and application.
Explicit task prerequisites such as `T014 depends on T012 and T013` order the Manifest owners.
Clarification markers in admitted source text create path-and-line Questions on the affected work.
An uncovered requirement blocks each story or task that cites it, or every story of its feature.
Runnable source scenarios require distinct supplemental proof for a boundary, error or interaction.
SQLite intake requires runnable acceptance for every declared repository operation before activation.

A Spec Kit Build checks its bound source files before reset and through publication. If an
admitted file appears, changes, or disappears, Build refuses the stale inputs and preserves prior
published output and evidence. For versioned Python Spec Kit Targets, edit the
bound sources in place and run `drydock refit <Target>`. Refit admits new features and supported
story, task and contract edits, refreshes Questions, and queues affected work. Build advances the
application's accepted source revision with passing publication. SQLite Refit accepts behavior edits
against a checkpointed application-owned store and its existing plan, data model and contracts. If the
store's contents changed since its passing record, verify the current copy with `drydock score ac`.

`drydock plan` freezes the topology before authoring Blueprints in batches of at most five.
Before any model call or plan rewrite, it prechecks the plan validator's imports. An import
failure exits 1 with `PRECHECK FAILURE` and an `ERRORS.md` record identifying an internal planning
failure. Import failures during validation also stop model repair and direct the operator to
repair the installation and retry in a fresh process from a consistent checkout.
Blueprint batches share the Blueprint contract and authoring instructions. Each receives the
frozen graph and decisions, applicable source evidence, current work ledger, and database
declaration where present. The console reports the model-specific request estimate before dispatch. Earlier
batch conversations are not carried forward. Stage 1 corrective calls still resume their session.

### Additional Commands

A failed Build closes with **Run Failed - Next Steps**. Copy its workspace-qualified
`drydock diagnose <Target> --no-apply` command to inspect that Target. **Run Diagnosis**
shows the stop, milestone history and evidence. **Code/Blueprint Repair** lists proposed
edits and their reasons. After review or application, the timestamped
`DIAGNOSE_<stamp>.md` and HTML report retain the repair outcomes, rebuild guidance and a link to the previous Target diagnosis.
A later plain `--apply` invocation diagnoses the current state again.

`drydock diagnose <Target> --apply` exercises delegated Commander authority to repair
specification and acceptance defects. It reads complete decision records once, prints proposed
diffs, validates acceptance syntax without executing generated code, and resets affected
consumers for rebuild. Repaired malformed-criterion blockers are retired; the next build still
verifies behavior. Routine corrections are annotated in the diagnosis report. Consequential
choices are recorded in `DECISIONS.json` for QuarterDeck review without blocking execution.
Commander answers remain binding. An unresolved stall or failed repair returns exit 1.

`drydock run builder` starts or continues a Target through to a complete build, including
Targets already stalled before build:

```bash
drydock run builder "$PROJECT" --model gpt-5.6-luna \
    --infile compass=INTENT.md --indir specs/ --infile markdown=DATABASE.md
```

It runs the same lifecycle as `drydock uat`: init, import, analyze, plan, plan verification, and
the build loop. Every stage the Target has already established is skipped. The console is the
UAT step console. Repeated `--infile` (default format `auto`) and `--indir` (default `markdown`)
arguments, each optionally prefixed `<format>=`, import in command-line order while the Target
has no sources. After a failed build or an unfinished Target, `drydock diagnose --apply` repairs
the work up to `--diagnose-attempts` times (default 3). The run ends with `BUILD COMPLETE` (exit
0); scoring is separate. Each run is journaled to `<Target>/logs/runs/<run-id>/RUN.jsonl`, one
record per step. `helpers/build_runner.sh` is a deprecated shim for `drydock run builder <target>
--model <model>`; `helpers/marina_import_and_build.sh` shows the import-list form.

`<Target>/BLOCKERS.md` is the one file that blocks a Target. A rate or usage limit, expired
login, timeout, outage, invalid model, or unrunnable provider CLI writes an environmental blocker
owned by the command that hit it; `analyze` and `refit` write decision blockers that ask the
Commander a question. While the file exists only its owner runs, and `status`, `run`, and `uat`
are exempt. `status --ready` prints `BLOCKED: <Target>` and exits 1, and `drydock status <Target>`
ends with the blockers banner. At a terminal a blocked command asks `How should we proceed?` per
blocker, writes the answer as its `Commander Resolution`, reruns the owner with the resolutions
as its primary instruction, then continues. Unattended, the owner reruns only when every decision
is resolved and every environmental blocker may auto-continue (a timeout, an outage, or a rate
limit past its stated reset), once. `plan --override` passes an analysis decision only.

Blocker messages show local timestamps, the error, a separate explanation when supplied, and
the command to rerun after resolution. Internal ownership, execution, and retry counters are
stored in a machine-readable comment rather than displayed as header fields. Refused commands
link to `BLOCKERS.md` without repeating its contents. A failed UAT build retains the child's
diagnostic output and stdout/stderr evidence paths and explains why acceptance and scoring stop.

Fatal provider failures exit `1` with the recorded blocker and error last on the console;
planning does not turn them into generation stalls. UAT reports show recorded blockers and
failed workflow attempts explicitly and distinguish conformance that was not executed from
missing configuration. UAT stops even when the failing child is an optional verification or
repair step, and an environmental halt ends a multi-kit sweep before
the next kit starts. Receipts, report links, and checkpoints precede the final blocker error,
including with `--quiet`. The UAT repair loop also stops without starting a repair session and
ends by repeating the recorded failure.

Live UAT headers show uppercase commands, followed by the exact invocation. Repeated commands
within a kit append `[2]`, `[3]`, and so on; the first occurrence has no suffix. Batch output
omits `Next:` guidance. Terminals use blue for headers/progress, green for success, and red for
failure; redirected output and `NO_COLOR` remain plain.

`drydock run builder` settles `BLOCKERS.md` before each pass and after any failing step. At a
terminal it asks `How should we proceed?` and reruns the owner. Unattended, it reruns the owner
only when the file admits it. Otherwise it ends `BLOCKED` with exit `1`.

`drydock build` checkpoints the application and Target Git repositories after each agent
execution (including repairs and failures) and completed step. Existing changes receive a
separate baseline checkpoint. Git uses the configured author identity, respects ignored files,
and never pushes. Full resets preserve application Git history.

`<Target>/BUILD_LINEAGE.jsonl` appends mechanical execution and `step_completed` records:
UTC run/execution timestamps, run and step IDs, Manifest nodes with their original fields,
`implements:` specification paths and hashes, acceptance results, available token statistics,
execution artifact paths, the command transcript, application commit SHAs, and Git file changes
(added, modified, deleted, renamed). Context, dependencies, and compacts are not attributed as
built specifications. Repeated executions retain separate rows; no model attribution is requested.
Completed-step records capture final story states and deterministic outputs; their statistics are
null so token totals count execution rows once. Ignored files and byte-identical rewrites have no
committed delta. The association is between an execution's specification set and its file delta.

Commit lines use the same block and `implements:` names as lineage:
`git: block-3 | SCREEN.md, SERVICE.md | call=2 | app=<sha> target=<sha>`.
An unchanged application reports `app=unchanged`. Target commits carry `Build-Lineage-Id`
and `Build-Run-Id` trailers: the receipt cannot contain the SHA of the commit containing itself.
Pending receipts survive checkpoint failures. The next build completes a confirmed application
checkpoint's Target receipt; an unconfirmed application commit stops for inspection instead of
inventing attribution. Command epilogue outputs receive a separate completion checkpoint.

```text
    drydock build status      MyApp            # Show build state
ai  drydock diagnose          [MyApp] --apply  # Delegated repair; important decisions enter QuarterDeck review
ai  drydock diagnose          [MyApp] --no-apply # Record amendments as decisions; change nothing
ai  drydock uat               [Project]        # Scored UAT testing
    drydock uat status        <Project>        # Current run, failure, and recovery command
ai  drydock uat resume        <Project>        # Resume the current failed run
ai  drydock uat resume        <Project> --from <stage> # Re-enter a named lifecycle stage
    drydock uat report        [Project]        # Rebuild UAT HTML proof kits
    drydock uat <Project> --steps              # List a run's numbered steps and their stages
ai  drydock uat <Project> --from-step <n>      # Resume at the stage that owns recorded step <n>
ai  drydock document          MyApp            # Project documentation automation
ai  drydock document generate MyApp            # AI pass only
    drydock document assemble MyApp            # Assembly only
    drydock publish           <Source.md>      # Render Markdown to HTML/PDF
ai  drydock rigging compact [MyApp]            # Refresh stale shipped Rigging; add Target if given
    drydock rigging verify                     # Verify rigging compliance
    drydock score ac          MyApp            # Verify Story acceptance criteria
    drydock score build       MyApp            # Post-build report: repairs, tokens, cache
    drydock score llm         [MyApp]          # Successful LLM usage since latest init; by stage/model
    drydock score llm MyApp --all              # All recorded LLM executions, including failures
    drydock score report      MyApp            # Publish the build receipt with its evidence
    drydock score             MyApp            # Summarize the scores above: last run, result,
                                               #   and output file
ai  drydock score drydock                      # Adversarial self-assessment
```

Each selected `uat/<Project>/` directory is an independent Git repository. `drydock uat`, resume
stages, and `drydock uat report` attempt to initialize it when absent and commit kit changes before
exit. Git checkpoint failures are silent and do not change the command's result.
UAT run receipts report the models recorded for executed LLM calls; a requested `--model` is
retained separately in `result.json`. A run that used multiple models lists each in first-use order.

A kit that declares `"speckit": "<kit-relative root>"` in `uat.json` is a Spec Kit kit. The run
copies that tree to `runs/<run>/speckit/` and runs `init`, `drydock speckit <Target> <copy>` and
`build` in place of import, analyze, plan and verify. `sources` is optional and defaults to the
whole tree. `{kit}` in `acceptance.full`, `test_command` and phase steps names the kit directory.
`{speckit_root}` names the run-local copy, so a Refit phase edits the copy and never the kit.
Discovery refuses a root outside the kit, without `specs/`, or holding a grader the kit runs.
The five portfolio kits set `refit_from_baseline: true`. A fresh run grades the baseline.
Supply its absolute run directory to `--original-run` to run R01 in a new directory for the
same kit and authored input revision. The [operator packet](design/plans/speckit/uat-handoff.md)
gives the commands and receipt checks for each kit. Resume after `import` keeps the bound copy. `analyze`, `plan` and `verify` are not resumable.

For other Refit kits, `drydock uat <Project> --original-run <run-directory>` copies a passing run into the selected
kit's `runs/` under its original directory name and starts that kit's Refit phases. The Target
name remains unchanged. The source is read-only; an existing destination is refused. Copied
receipt/evidence are archived under `original/`; `original_run.json` records provenance, and the
new receipt records actual execution times and new usage. Active paths are relocated. A kit
with `requires_original_run: true` requires this option for its first invocation and is skipped
by an unselected fresh-build sweep. It cannot combine
with resume/report/status or step flags. For the authored FxRates F00–F02 kit:

```bash
drydock uat FxRates_RefitTest --uat-root "$PWD/uat" \
  --original-run "$PWD/uat/FxRates/runs/20261026.202600"
```

The kit keeps changes under `inputs/` and independent checks under `tests/`. F00 verifies the
original 35-check exam and establishes this copy's passing baseline; F01 adds history limits;
F02 adds a read-only CSV validator and repeats the original and F01 checks. This kit has no
live result yet. Ordinary resume replays the complete Refit stage, including F00's baseline guard.

`$ddk-uat <Target>` investigates warnings and recovered errors as well as terminal failures,
including in successful or running UAT runs. Its diagnosis reports operational success and clean
execution separately, traces upstream warnings through later artifacts and failures, and keeps
recovered defects open until a corrected run reaches the affected stage without recurrence.

## Target reports

`drydock report help` lists report names, commands, and descriptions. `drydock report <name>
<Target>` writes one deterministic text report. `drydock report --all` writes status, Manifest,
run state, build evidence, command history, LLM usage, and score history for every initialized
Target under `targets/<Target>/reports/`; `--all <Target>` limits the run to one Target. The CLI
prints each path relative to the current directory when it can. These reports read recorded
evidence and do not run models, builds, acceptance checks, or UAT. Existing QuarterDeck views
and published receipts remain available through their current commands.

`drydock report uat_summary` prints `# UAT Summary Report` followed by an aligned
kit matrix with Claude and Codex columns. `Y` means at least one recorded run passed for
that provider, regardless of date. Every kit directory is listed. The report reads only
`result.json` receipts under `<workspace>/uat/`, writes no files, takes no Target, and is
excluded from `--all`.

## The QuarterDeck Web Server

QuarterDeck is the Agile web surface between the Commander (product owner) and Crew (LLM agents).

```bash
drydock run quarterdeck <Target>
```

![QuarterDeck Commander's Chair](docs/QuickStart_Analysis_Screen.png)

## Glossary

| Term | Meaning |
|---|---|
| **Target** | One project managed by Drydock, held in its own workspace directory. |
| **Blueprint** | The typed specification for one story: scope, contracts, and acceptance criteria. |
| **Manifest** | `MANIFEST.md`, the dependency graph that relates and orders the Blueprints. |
| **Sea Trials** | Product-level objectives and proof-of-delivery criteria — the release gate. |
| **Soundings** | The per-story acceptance-criterion verification board. |
| **Scorecard** | `SCORECARD.md`, the recorded release scoring results, verdicts, and blockers. |
| **QuarterDeck** | The web console used to review and direct each phase. |
| **Commander** | You — the product owner who approves the work. |
| **Crew** | The LLM agents that perform the work. |

## Contributing

Help test Drydock on real projects. Open [issues](https://github.com/webcloudstudio/Drydock/issues). See [CONTRIBUTING.md](CONTRIBUTING.md).

Release verification uses `uv build` to build the source distribution and then its wheel.
Both distributions include the shipped `model_config.jsonl` seed. Run
`python helpers/pypi_check_wheel_rigging.py` against the built wheel before publishing.

## License (See LICENSE)

```
MIT License

Copyright (c) 2026 Web Cloud Studio

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### Language bundles

Python and Go instructions live in `Rigging/languages/<language>/`, with their compact contracts
and acceptance helpers. Select the existing `python.md` or `go.md` name in the technology stack.
Go tests execute through `drydock_go.run_test` inside Blueprint ACs; skipped or absent tests do
not pass. Persistence implementation files are described by each language's contract.

Python and Go both generate persistence from `DATABASE.md`, using bundled SQLite/PostgreSQL
libraries. Plan authors the database declaration separately and freezes it before dependent
Features consume its compact contract. Missing source-declared tables, columns, and composite
constraints are restored; changed source column contracts are rejected during planning.
Output DTO names have one ordered field/type definition across the declaration, including
normalized Python class names. Planning rejects conflicting definitions before freezing
`DATABASE.md`, supplies the rejected draft and an operation-derived naming suggestion for repair,
and `drydock plan verify` reports any remaining conflict before build.
Go requires an existing `go.mod`, downloaded pinned drivers, CGO and a C compiler for
SQLite. Drydock links the generated `persistence/` module and applies schema through its command.
Select exactly one language and zero or one database engine. Existing-table migrations and
automatic per-criterion code tracing remain separate capabilities.

### Persistence acceptance lifecycle

The DATABASE build step provisions the configured application store and records runtime schema
verification in `evidence/persistence-verification.json`: every declared table is readable with a
nonnegative row count, and declared columns, constraints and indexes pass catalog checks.
Subsequent acceptance runs verify that store without recreating it. Missing or incompatible schema
fails the build with a persistence diagnostic; rebuild the DATABASE step after correcting its cause.

Explicit Python initialization uses `persistence.initialize_database(dsn) -> Database`. It applies
the generated `schema.sql` to the selected store, creates missing tables and indexes, and
preserves existing records and table definitions. Callers close the returned database. The
script is resolved relative to the generated package, independently of the working directory.
Ordinary `open_database` calls do not initialize schema. Init commands delegate to this API;
application code does not author DDL. Initialization does not reset data or migrate tables.

Application operations retain autocommit. The acceptance harness owns isolation: it begins one
transaction before each Python criterion and rolls it back when the criterion ends, pass or fail.
Every database the criterion's process opens joins that transaction, including
`persistence.testing.db_session()`, the application behind `web_client()`, and commands run
through `cli_runner()`, so setup, behavior and readback see one another's writes and none
persists. Criteria never commit or clean up, and assert relative to data already in the store. A
process a criterion launches cannot see the transaction, so `drydock plan verify` rejects a
criterion that both opens the store and launches a process. Go criteria use `OpenSession(ctx, "")`
and check the deferred cleanup error. `drydock plan verify` also rejects recognized DSN overrides
and schema application in criteria. `VERIFICATION.md` is an accepted standard release-gate Blueprint filename.

SQLite configuration acceptance can use the harness-owned
`drydock_acceptance.database_environment(url=None, path=None)` context manager. It tests
`DATABASE_URL` precedence/prefix handling, `DATABASE_PATH` fallback, default paths and
source-required open failures in a disposable directory, restoring cwd and both variables on
exit. Arguments are relative SQLite file names; the fixture creates no schema. Ordinary
persistence criteria continue using the provisioned application store. Source-required init
acceptance may call the product initializer inside the scratch context and verify creation,
repeated init, and preservation; the fixture itself still creates no schema.

### Acceptance authoring checks

Build records real pre-build observations before a fresh Python foundation provisions its
dependencies. A temporary stdlib-only interpreter keeps Drydock's installed packages out of that
baseline and leaves the Target's `.venv` for the build to create. An unavailable tool excludes
only its dependent checks. Publication still requires valid verification and passing executions;
failures identify missing verification, failed executions and governed gates. Recovery never
requires editing evidence to claim a historical RED result.

Story acceptance uses interfaces available in the same build block or earlier. `drydock plan verify`
rejects statically resolved CLI invocations whose declared `provides: <executable> <subcommand>`
provider builds later (`acceptance-order`). Local forwarding helpers and literal command loops are
recognized; unknown calls are left unresolved and explicit nonzero-exit checks remain allowed.
Test lower-level functions directly and retain CLI
integration checks on later stories after those commands exist. Same-block providers are allowed.
Mechanical `drydock plan repair` preserves these criteria and requires replanning their placement.

Planning and `drydock plan verify <Target>` reject statically resolvable expected repository rows
that contradict declared `Order` keys (`ordered-oracle`), and immediate spawn-only server checks
(`process-readiness`). Author ordered expectations from fixture data and verify service readiness
with a bounded endpoint/port probe. Mechanical `drydock plan repair` preserves acceptance intent;
it does not select a new order or invent a readiness contract. Re-emitted artifacts are checked
for missing criterion imports before admission.

Lineage retries invalid story identifiers once while preserving source text and valid links.
Untiered additive guidance does not require a runtime foundation. FastAPI test criteria declare
both FastAPI and the compatible TestClient transport (`httpx2` for Starlette >=1.2), with resolved
versions recorded in the application lockfile.

New UAT receipts expose `assertions.passed`, `failed`, `unverified`, and
`defect_ownership_undetermined`; the last counts failed plus unverified checks. Check outcomes alone
do not establish whether a product, criterion, source, or environment is defective.

Planning/build reliability work is tracked in [the stabilization pass](design/topics/stabilization.md).
The assistant owns assumptions review. SQLite build-agent calls receive fresh disposable test
stores; detected canonical-store changes stop the block and retain a private recovery snapshot.
Recovery never automatically overwrites possible concurrent state. Per-test fixture isolation,
PostgreSQL and other external resources remain separate obligations documented in that plan.

Python build environments are reconstructed at their own paths with `uv sync --locked` from
`pyproject.toml` and `uv.lock`; `.venv` is never copied or relocated. Build synchronizes the
candidate before acceptance and restores failed attempts by rebuilding its environment from
restored inputs. When a block passes, application files and environment synchronization complete
before passing state advances. A synchronization failure retains a pending recovery journal;
retrying Build resumes it. Concurrent environment edits are refused. An abrupt kill inside uv
can require reconciliation of an unrecorded environment change; in-flight legacy publication
journals are refused rather than migrated. No CLI syntax changes.

Versioned Refit builds use private candidates and revision-pinned acceptance. Each application
copy has independent `refit/builds/<build-id>.json` passing state; clones start unapplied.
Build reports vacuous and prepassed criteria as exclusions from publication proof. Publication
requires usable passing evidence and still blocks on failures in required proof. Publication recovery checks
application files, Git heads and Manifest images before completing. Changed managed SQLite data
requires resource-owner recovery. `status` and `report build` show passing state separately from
Manifest completion. Python criteria produce independent structural measurements under `refit/traces/`, including
instrumented Python children. Envelopes retain exact criterion revisions/application commits,
process correlation, raw references and coverage limitations. Native/service coverage can be
unavailable; missing traces mean unknown impact. Go execution retains its native result contract.
Core rollups union active criterion radii; deleted elements remain in history.
The FxRates Refit checker follows the passing execution's `measurement_runs` references and
checks the build, criterion revision and execution identity; criterion IDs are not trace paths.

`drydock score ac` scores a versioned application's adopted requirements from committed revisions,
excluding superseded criteria and unbuilt tickets. Scoped scoring uses the same set. Persistent
criterion IDs keep same-named criteria distinct and align scoring with Build history. Copies that
have not adopted a replacement retain their original requirements. Unversioned Targets retain
Blueprint-based scoring. Final UAT failure boxes show the campaign-stopping diagnostic alongside
any later scoring failure and label release Sea Trials separately from campaign acceptance.


Build reviews a possible requirement replacement only after an unchanged earlier criterion has
passed previously and now fails, a later same-Core requirement passes, and their measured radii
overlap on a changed symbol or file-write target. The configured CLI model reviews exact code,
Intent, order and evidence. An unresolved or malformed review leaves the build failed. A validated
incompatible pair remains provisional until every surviving criterion and independent gate passes;
passing publication records `SUPERSEDED` with the exact revisions and replacing version. Original
results remain in `refit/criteria.jsonl`. Lagging copies retain historical requirements until they
adopt that version; adopted retirement remains permanent after replacement changes. Publication
recovery checks ledger images alongside application and Manifest state. Status/build reports show
per-copy superseded counts. Explicit ticket integration remains stage 5.
