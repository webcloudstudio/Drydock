"""Check Drydock's runtime before importing the command dispatcher."""

import sys

from drydock.check_environment import require_environment


def main():
    if not require_environment(("fastapi", "markdown", "pydantic", "dotenv", "yaml", "uvicorn")):
        print(
            "Repair the Drydock installation: uv tool install --reinstall drydock-sdd (or pipx reinstall drydock-sdd)",
            file=sys.stderr,
        )
        raise SystemExit(1)
    from drydock.cli import main as cli_main

    cli_main()
