# MANIFEST: ReadingList
updated:     2026-11-23T05:02:45+00:00
state:       approved
blocks:      7

applied_specs: |
  ARCHITECTURE.md sha256=42e47d51d3b1506a13e7ef8f0ee952bb09380b9cd05d8596877ed2e08249d8ea commit=90df616e340704b65e568f549418b04de0b59041 applied_by=block-1 applied_at=2026-11-23T05:03:44+00:00 build_sha256=5892031dca2e3caece1f0e221eea2fe43c96a289962d89cef1dd98a27964010e
  ARCHITECTURE_compact.md sha256=119b5a3b41c439aa0edc18084553a33940d95c1029c7dca6b5c9d09225211aad commit=fc4472ea6d60fef6a9b1d76c2ad8d5d0aeb6f860 applied_by=block-7 applied_at=2026-11-23T05:09:52+00:00 build_sha256=119b5a3b41c439aa0edc18084553a33940d95c1029c7dca6b5c9d09225211aad
  DATABASE.md sha256=1b64fd4456281618cc906e1138a230aa782899c5e8a6248e5237e7f9aa08ad3b commit=90df616e340704b65e568f549418b04de0b59041 applied_by=block-7 applied_at=2026-11-23T05:09:52+00:00 build_sha256=f7c449553dab0c136857cb862e124119f259a2472c4b210879a6a0448e5cee02 database_operations=FEATURE-BOOK-001:48360ac96fefcdbf95f71af1397f42ef337e0b0599e11fd3fe121fbacec43875;FEATURE-BOOK-002:212e6adfa437e2299df2d15aad17f8649d17d7f8c0b77489aa2b772da416473a;FEATURE-BOOK-003:91cca7afe9e3e24480ca8a2a2c0f7cc9eda5c32dffa236b6a4adf4709db6b987
  FEATURE-AddBook.md sha256=1c03aa1b97a02cdcc5c1347255c954505d470eff903ebab9b1711faf2c76ca91 commit=90df616e340704b65e568f549418b04de0b59041 applied_by=block-3 applied_at=2026-11-23T05:06:22+00:00 build_sha256=38578392d5432a0d3ef2c6e0d380d2b5c8aa00da0fd7baf0771819c6e2c39fbc
  FEATURE-AutomatedTests.md sha256=d47e28cd3a32679345afe2b6d12c83434f64caaff243ec44600f1e4e1c874efe commit=90df616e340704b65e568f549418b04de0b59041 applied_by=block-6 applied_at=2026-11-23T05:09:29+00:00 build_sha256=72726772b40179eecaa52692268c64099cc9fb885c47b35884ad283f526df621
  FEATURE-BookValidation.md sha256=f5c2e2a627ee1b1b1681537ef84c865ead962df708e232530483353da0605eaa commit=90df616e340704b65e568f549418b04de0b59041 applied_by=block-4 applied_at=2026-11-23T05:06:58+00:00 build_sha256=adb38f81bb42060a0d6628ec0bb484d7d497aff301945b2721b87ac4eee95596
  FEATURE-ListBooks.md sha256=0e8ccec233c42d18cbf0748f8501effb32c10b6325da85db098600f7489b7d59 commit=90df616e340704b65e568f549418b04de0b59041 applied_by=block-3 applied_at=2026-11-23T05:06:22+00:00 build_sha256=a433b613c3d2e88ed8b855a0770781bab483e8d6830f055c38d64260a5561c2a
  FEATURE-RemoveBook.md sha256=a00c8c42a15e3ec77ddd94d3dd3e317d96ae10c0f908fe70b3921ea25eed0924 commit=90df616e340704b65e568f549418b04de0b59041 applied_by=block-3 applied_at=2026-11-23T05:06:22+00:00 build_sha256=1d9bf9bb8529767fae451e08cbe3e56bcef7bb43eb9e5eceebeb5fcb0ddbcd0b
  FEATURE-TestRunner.md sha256=8f84d6928670094d4cf7717a7e74c291e3b3337b5dc49e26e763a8a88e719b59 commit=90df616e340704b65e568f549418b04de0b59041 applied_by=block-7 applied_at=2026-11-23T05:09:52+00:00 build_sha256=5c51e612e381c291a3036effa972621e826ec5cfbdd693ef2fcac5987dab317b
  SCREEN-BookList.md sha256=ba72580b073ff52f30f852f7eedd8613b24b18492a049a7f5e689ed1b90364fb commit=90df616e340704b65e568f549418b04de0b59041 applied_by=block-5 applied_at=2026-11-23T05:08:32+00:00 build_sha256=b169eacc592ef05eb2adae5c1d53e397778e1e3b015aeb748af6051d5b125f14
## story 1: Stand up the Python project tree, environment, and Flask application factory.
id:           foundation
finding: ADVISORY: implemented, not verified — no governed acceptance command covers this story. Declare one in ACCEPTANCE.json to gate it.
evidence: evidence/block-1.md
summary:      Stand up the Python project tree, environment, and Flask application factory.
type:         foundational
kind:         capability
phase:        1
block:        1
implements:   ARCHITECTURE.md
instructions: |
  Create pyproject.toml with pytest as a dev dependency and a committed uv.lock. Create the .venv with uv venv.
  Implement the app_server package: create_app() returns a Flask application, and app_server/testing.py exposes web_client().
  Register no product routes here; each route story registers its own.
stack:        python.md, flask.md
stack_mode:   builder
size:         4605
provides:     app_server.create_app
acceptance:   yes
state: closed/implemented

## story 2: Provision the books store through the generated persistence package.
id:           database
finding: ADVISORY: implemented, not verified — no governed acceptance command covers this story. Declare one in ACCEPTANCE.json to gate it.
evidence: evidence/block-2.md
summary:      Provision the books store through the generated persistence package.
type:         foundational
kind:         capability
phase:        1
block:        2
implements:   DATABASE.md
instructions: |
  Declare table books with id INTEGER PK, title TEXT NOT NULL, and author TEXT NOT NULL.
  Declare access patterns books.create, books.list (ordered by id ascending), and books.delete (matched by id).
  The generated persistence package is the only store access; write no persistence code in this story.
stack:        persistence.md, sqlite.md
stack_mode:   builder
size:         15888
provides:     books.create, books.list, books.delete
depends:      foundation
acceptance:   yes
state: closed/implemented

## story 3: Add a book with a title and an author and store it.
id: BOOK-LIST-001
finding: ADVISORY: implemented, not verified — no governed acceptance command covers this story. Declare one in ACCEPTANCE.json to gate it.
evidence: evidence/block-3.md
summary: Add a book with a title and an author and store it.
type: service
kind: capability
phase: 1
block: 3
implements: FEATURE-AddBook.md
covers: BOOK-LIST-001
accepts: st-002
context: ARCHITECTURE_compact.md, DATABASE_compact.md
stack: flask.md
stack_mode: consumer
size: 7501
provides: POST /books
consumes: app_server.create_app, books.create
instructions: |
  Implement POST /books accepting a title and an author. Store the book through books.create and return 201 with the stored book.
  Accept only submissions that pass the existing field rules; empty-field rejection belongs to VALIDATION-001.
acceptance: yes
depends: foundation, database
state: closed/implemented

## story 4: List books in the order they were added.
id: BOOK-LIST-002
finding: ADVISORY: implemented, not verified — no governed acceptance command covers this story. Declare one in ACCEPTANCE.json to gate it.
evidence: evidence/block-3.md
summary: List books in the order they were added.
type: service
kind: capability
phase: 1
block: 3
implements: FEATURE-ListBooks.md
covers: BOOK-LIST-002
accepts: st-003
context: ARCHITECTURE_compact.md, DATABASE_compact.md
stack: flask.md
stack_mode: consumer
size: 7125
provides: GET /books
consumes: app_server.create_app, books.list
instructions: Implement GET /books returning every stored book through books.list in insertion order (id ascending) with status 200.
acceptance: yes
depends: foundation, database
state: closed/implemented

## story 5: Remove a book so the next read omits it.
id: BOOK-LIST-003
finding: ADVISORY: implemented, not verified — no governed acceptance command covers this story. Declare one in ACCEPTANCE.json to gate it.
evidence: evidence/block-3.md
summary: Remove a book so the next read omits it.
type: service
kind: capability
phase: 1
block: 3
implements: FEATURE-RemoveBook.md
covers: BOOK-LIST-003
accepts: st-004
context: ARCHITECTURE_compact.md, DATABASE_compact.md
stack: flask.md
stack_mode: consumer
size: 7164
provides: DELETE /books/{id}
consumes: app_server.create_app, books.delete
instructions: Implement DELETE /books/{id} through books.delete. Return 204 when a book is removed and 404 when no book matches the id.
acceptance: yes
depends: foundation, database
state: closed/implemented

## story 6: Reject a submission with an empty title or author and report the reason.
id: VALIDATION-001
finding: ADVISORY: implemented, not verified — no governed acceptance command covers this story. Declare one in ACCEPTANCE.json to gate it.
evidence: evidence/block-4.md
summary: Reject a submission with an empty title or author and report the reason.
type: service
kind: capability
phase: 1
block: 4
implements: FEATURE-BookValidation.md
covers: VALIDATION-001
accepts: st-005
context: ARCHITECTURE_compact.md, DATABASE_compact.md
stack: flask.md
stack_mode: consumer
size: 7643
consumes: POST /books
instructions: Reject POST /books when the title or the author is empty or whitespace-only. Respond 400 with a message that names the empty field. Store nothing on rejection.
acceptance: yes
depends: BOOK-LIST-001
state: closed/implemented

## story 7: Render the reader's book list with add and remove controls.
id: screen-book-list
finding: ADVISORY: implemented, not verified — no governed acceptance command covers this story. Declare one in ACCEPTANCE.json to gate it.
evidence: evidence/block-5.md
summary: Render the reader's book list with add and remove controls.
type: service
kind: capability
phase: 1
block: 5
implements: SCREEN-BookList.md
context: ARCHITECTURE_compact.md, DATABASE_compact.md
stack: flask.md
stack_mode: consumer
size: 8001
provides: GET /
consumes: POST /books, GET /books, DELETE /books/{id}
instructions: |
  Serve GET / as an HTML page listing books in order, with a form to add a title and an author, a remove control per book, and visible error text for rejected submissions.
  The page calls the provided routes and shows the rejection reason returned by POST /books.
acceptance: yes
depends: BOOK-LIST-001, BOOK-LIST-002, BOOK-LIST-003, VALIDATION-001
state: closed/implemented

## story 8: Provide automated tests covering add, ordered listing, removal, and empty-field rejection.
id: TESTS-001
finding: ADVISORY: implemented, not verified — no governed acceptance command covers this story. Declare one in ACCEPTANCE.json to gate it.
evidence: evidence/block-6.md
summary: Provide automated tests covering add, ordered listing, removal, and empty-field rejection.
type: feature
kind: test harness
phase: 1
block: 6
implements: FEATURE-AutomatedTests.md
covers: TESTS-001
accepts: st-006
context: ARCHITECTURE_compact.md, DATABASE_compact.md
stack: python.md
stack_mode: consumer
size: 7577
instructions: |
  Assemble the pytest suite under tests/ with at least one test per behavior: adding a book, listing in insertion order, removing a book, and rejecting an empty title or author.
  Tests exercise the application through web_client() and the database fixture.
acceptance: yes
depends: BOOK-LIST-001, BOOK-LIST-002, BOOK-LIST-003, VALIDATION-001
state: closed/implemented

## story 9: Provide a POSIX bin/test.sh that runs the complete automated test suite and exits zero only when every test passes.
id: TESTS-002
finding: ADVISORY: implemented, not verified — no governed acceptance command covers this story. Declare one in ACCEPTANCE.json to gate it.
evidence: evidence/block-7.md
summary: Provide a POSIX bin/test.sh that runs the complete automated test suite and exits zero only when every test passes.
type: feature
kind: test harness
phase: 1
block: 7
implements: FEATURE-TestRunner.md
covers: TESTS-002
accepts: st-001
context: ARCHITECTURE_compact.md, DATABASE_compact.md
stack: python.md
stack_mode: consumer
size: 6189
instructions: |
  Create bin/test.sh as a POSIX sh script at the application root. It runs pytest -q from .venv and exits with pytest's status.
  This is the terminal story. Its Programmatic Acceptance is the single full-suite gate, which runs sources/full_test.sh unfiltered.
acceptance: yes
depends: foundation, database, BOOK-LIST-001, BOOK-LIST-002, BOOK-LIST-003, VALIDATION-001, screen-book-list, TESTS-001
state: closed/implemented
