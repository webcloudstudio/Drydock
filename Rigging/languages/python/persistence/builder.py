"""Builder entry points: snapshot, restore and reset the store.

Shipped by Drydock and copied into the build unchanged. Do not edit it here.

These are builder operations, not Blueprint operations: no ``db.<table>.<op>`` reaches them and
the application never calls them. Only Drydock's build harness invokes them::

    python -m persistence.builder snapshot <file>
    python -m persistence.builder restore <file>
    python -m persistence.builder reset

The store is the one the application opens: ``DATABASE_URL``, else ``DATABASE_PATH``, else
``data/app.db``. Exit 0 on success, 1 on a refused or failed operation, 2 on a usage error.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .db import PersistenceError, reset_store, restore_store, snapshot_store
from .schema import SCHEMA

USAGE = "usage: python -m persistence.builder snapshot <file>|restore <file>|reset"


def main(argv: list[str]) -> int:
    dsn = os.environ.get("DATABASE_URL") or os.environ.get("DATABASE_PATH") or "data/app.db"
    if argv[:1] in (["snapshot"], ["restore"]) and len(argv) == 2:
        action = snapshot_store if argv[0] == "snapshot" else restore_store
        arguments: tuple = (dsn, argv[1])
    elif argv == ["reset"]:
        sql = (Path(__file__).resolve().parent.parent / "schema.sql").read_text(encoding="utf-8")
        action, arguments = reset_store, (dsn, SCHEMA, sql)
    else:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        action(*arguments)
    except (PersistenceError, OSError) as exc:
        print(f"{argv[0]} failed: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - a driver error is reported, not raised
        print(f"{argv[0]} failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
