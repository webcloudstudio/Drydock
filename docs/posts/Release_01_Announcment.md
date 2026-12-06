# Drydock 1.0: Tested Software from a Specification, Built by Small Models

Drydock 1.0 is out. Give it a specification, design notes, or a GitHub Spec Kit project, and it
builds a working Python or Go application, along with the tests that prove the application does
what the specification says. It runs on the Claude or Codex subscription you already have. It is
open source under the MIT license.

**The headline result:** Drydock built a working clone of `jq`, the command-line JSON processor,
from jq's own manual and grammar. The clone passes 537 of the 550 cases in jq's official 1.8.2
test suite with zero failures; the other 13 cases test command-line options that are out of
scope and are skipped. Every line of code was written by Codex Luna, a low-cost model. A larger
model (Terra) was used only for planning. The run took 75 minutes, unattended, and its complete
record (prompts, model responses, test output) is public.

| Project | Specification and test suite | Result | Models |
|---|---|---|---|
| [jq](https://webcloudstudio.github.io/drydock-example-jq/) | jq 1.8.2 manual and official test suite | 537 passed, 0 failed, 13 skipped | Luna builds, Terra plans |
| [Markdown renderer](https://webcloudstudio.github.io/drydock-example-commonmark/) | CommonMark 0.31.2, the Markdown standard, and its test suite | 655 of 655 passed | Haiku builds, Sonnet plans |
| [TOML parser](https://webcloudstudio.github.io/drydock-example-toml/) | TOML 1.0 and the official `toml-test` suite | 679 of 679 passed | Haiku |
| [Reading List web app](https://webcloudstudio.github.io/drydock-example-readinglist/) | A one-paragraph description | Working web app with SQLite | Luna; Haiku |

## The Problem

Language models write small programs well. They break down on large ones, for two reasons.

1. **Errors compound.** A build is a chain of steps, and each step builds on the previous ones.
   If each step is right 95% of the time, a 40-step build is fully right about 13% of the time.
   One wrong assumption early on is copied into everything built after it.
2. **Long prompts degrade quality.** A large specification fits in a model's context window, but
   models miss constraints, mix up similar sections, and lose material in the middle of a long
   prompt.

Frontier models push both limits back. They do not remove them, and they cost much more.

## How Drydock Works

Drydock applies standard engineering practice to the model's work.

- **Break the specification into small stories.** Drydock uses Agile practice: the specification
  is the epic, which is broken into features and then user stories. Each story is small enough
  to build correctly in one step. Anything the specification does not say becomes a question for
  you, not a guess by the model.
- **Write the tests first.** Each story gets executable acceptance tests before any code is
  written. Drydock checks the tests themselves first. It rejects a test that passes against an
  empty project, because that test proves nothing.
- **Let tests, not the model, decide when work is done.** Drydock runs the tests outside the
  model. When a test fails, the failure output goes back to the model to fix. A story is done
  only when its tests pass, and only then can the stories that depend on it start.
- **Give each step only what it needs.** Stories are linked in a dependency graph. The step that
  builds a web service gets that service's full specification. The step that builds a screen
  calling the service gets only the service's routes and response formats. Prompts stay small,
  which keeps a small model accurate and keeps costs down.

Drydock calls each planned story, with its tests, a **Blueprint**. You review the plan in
**QuarterDeck**, a local web console that shows the stories, open questions, the build board, and
progress.

    drydock init MyApp
    drydock import MyApp ./my-spec.md      # a text file, a folder of notes, or a Spec Kit project
    drydock analyze MyApp                  # break the spec into stories; list open questions
    drydock run quarterdeck MyApp          # answer questions and approve the plan in the browser
    drydock plan MyApp                     # write the Blueprints, tests, and dependency graph
    drydock build MyApp                    # build, test, and repair each story in order

![The first build turns notes or a Spec Kit project into Blueprints. Later changes go through Refit as tickets or Blueprint revisions. Both paths use the same builder and the same tests.](Release_01_Workflow.png)

## Changing Software After It Is Built

Most specification-driven tools stop at the first build. After that you can rebuild everything
from an edited specification, which throws away verified work, or patch the code by hand, which
leaves the specification out of date.

Drydock's **Refit** handles change. Edit your notes, file a change request, or edit a Blueprint
directly. Refit works out which stories the change affects, tests the new requirement against the
current application, and rebuilds only those stories. The specification stays the source of
truth. Refit was tested on 12 changes to a working currency-rate service, including changes that
touched several stories, requests that conflicted with existing requirements, and changes to the
database.

Database access goes through named operations, such as "get the rate for a date", defined in one
file. Changing a query or an index rebuilds only the database layer. Code that calls the database
is rebuilt only when an operation's inputs or outputs change.

## Spec Kit Projects

[GitHub Spec Kit](https://github.com/github/spec-kit) helps you write a specification, a plan, and
a task list, but it does not check that the finished code meets them. Point `drydock import` at a
Spec Kit project and Drydock builds it from those files without modifying them. Each acceptance
scenario in the Spec Kit files becomes an executable test, and Drydock adds tests for any
requirement the scenarios do not cover. Five Spec Kit projects build and pass independent tests
with Luna and with Haiku. Spec Kit support currently covers Python, with SQLite or no database.

## Limits

- Generated languages: Python and Go. Databases: SQLite and PostgreSQL.
- Small models need help planning large projects. Two of the ten Haiku test builds used Sonnet
  for planning, and the jq build used Terra.
- Drydock drives your subscription's command-line tool (`claude` or `codex`), so your plan's usage
  limits apply.

## Try It

    uv tool install drydock-sdd

[Quick Start](https://webcloudstudio.com/project-docs/drydock/QUICK_START.html) (builds a small
web app in a few commands) · [GitHub](https://github.com/webcloudstudio/Drydock) ·
[Overview](https://webcloudstudio.com/drydock/)
