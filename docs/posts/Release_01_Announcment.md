# Drydock 1.0 GA — Build working software from specs with Codex Luna or Claude Haiku

Drydock 1.0 is generally available. Drydock is an MIT-licensed builder for turning specifications and rough design notes into tested Python or Go software. It runs on your existing Codex or Claude subscription. The flagship build is **jq, built from specification with Codex Luna**. The same setup built CommonMark, TOML, and a SQLite web app. The projects and their build evidence are public. [jq](https://webcloudstudio.github.io/drydock-example-jq/) · [CommonMark](https://webcloudstudio.github.io/drydock-example-commonmark/) · [TOML](https://webcloudstudio.github.io/drydock-example-toml/) · [Reading List](https://webcloudstudio.github.io/drydock-example-readinglist/)

On a large build, a mistake in an early story can become an assumption in every story downstream. Drydock uses Agile decomposition to keep each assignment small, a dependency graph to give the model the contracts it needs, and executable tests to decide when dependent work can start. A screen that calls a web service needs the routes and response shapes. The story implementing the service gets the full specification.

![The first build turns notes or a Spec Kit project into Blueprints. Later changes go through Refit as tickets or Blueprint revisions. Both paths use the same Builder and executable acceptance checks.](Release_01_Workflow.png)

- **Full change management with Refit.** Start from a passing application. File a change ticket, submit a change from revised notes, or edit the owning Blueprint. Refit routes requests to the affected Blueprints and records direct edits as new revisions. Drydock pretests the new criteria against the existing application, rebuilds the affected steps, and verifies the result. Once the change passes, integrate its tickets and tests into the Blueprint with their history.

- **Import specifications as raw text or GitHub Spec Kit.** Both use `drydock import`. Give it a text file and Drydock stages the source for Agile decomposition and planning. Give it a directory containing `.specify/` and `specs/` and Drydock reads the Spec Kit project in place, derives build steps from its stories and tasks, and turns its Given/When/Then scenarios into runnable checks. It adds checks for requirements the scenarios leave uncovered. Refit can pick up later story edits from the same tree. Spec Kit intake supports Python projects with SQLite or without a database.

      drydock import MyApp ./requirements.txt
      drydock import MyApp ./my-speckit-project

- **Agile planning.** The raw-text path takes an epic or a set of design notes through decomposition, product-owner review, and story planning.

  - `drydock analyze` — **Decomposition.** Break the source into features and buildable stories. Surface missing decisions as questions and blockers.
  - `drydock run quarterdeck` — **Product-owner review.** Answer blocking questions, approve the technology stack, and inspect stories, the Kanban board, and build progress in the local web console.
  - `drydock plan` — **Feature and story planning.** Write Blueprints with scope, interfaces, and acceptance criteria. Record their dependencies in the Manifest so the Builder knows what can run and which contracts belong in each step.

- **Test Driven Development.** Each story carries executable acceptance criteria before implementation. Drydock checks the tests, builds the story, and uses measured failures to drive repairs.

  - `drydock plan verify` and `drydock plan repair` — **Check the criteria before building.** Find defects that prevent a check from exercising the intended behavior and repair supported test defects.
  - `drydock build` — **Implement, test, and repair.** Pretest the criteria to detect checks that pass on an empty application or behavior already present in the code. Execute the tests outside the model and feed failures back into a bounded repair loop. Passing acceptance gates unlock dependent work.
  - `drydock score ac` — **Verify the built application.** Run the story acceptance criteria against the application. A passing run on a clean, committed build can record the baseline for the next Refit.

- **Database encapsulation.** `DATABASE.md` defines named operations and their input and output contracts. Applications call those operations through the persistence library for SQLite or PostgreSQL. A SQL or index change can stay inside the database layer when operation contracts still match. If a currency-rate lookup changes what it returns, Refit schedules the Blueprints that consume that operation.

The published 0.8 test matrix records passes across ten projects with Luna and Haiku, with Sonnet used for planning on two of the Haiku builds. The Refit suite separately exercised 12 changes to a working currency-rate service with Luna, including multi-Blueprint requests, conflicting requirements, and changes to database contracts.

Install with `uv tool install drydock-sdd`. [GitHub](https://github.com/webcloudstudio/Drydock) · [Web Cloud Studio Quick Start](https://webcloudstudio.com/project-docs/drydock/QUICK_START.html) · [Drydock overview](https://webcloudstudio.com/drydock/)
