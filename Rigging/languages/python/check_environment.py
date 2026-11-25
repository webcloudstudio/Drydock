"""Copy into the application; call check_environment before third-party imports."""

import importlib.util
import sys


def check_environment(required_modules=(), minimum_python=(3, 11)):
    """Return actionable problems for the interpreter running this process."""
    problems = []
    if sys.version_info < minimum_python:
        version = ".".join(map(str, minimum_python))
        problems.append(f"Python {version} or newer is required; running {sys.executable}.")
    for name in required_modules:
        try:
            available = importlib.util.find_spec(name) is not None
        except (ImportError, ModuleNotFoundError, ValueError):
            available = False
        if not available:
            problems.append(f"Missing Python module '{name}' in {sys.executable}.")
    return problems


def require_environment(required_modules=(), minimum_python=(3, 11)):
    problems = check_environment(required_modules, minimum_python)
    if problems:
        print("Environment check failed:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        print(
            "Use the application's Python environment and install its declared dependencies.",
            file=sys.stderr,
        )
        return False
    return True


if __name__ == "__main__":
    sys.exit(0 if require_environment() else 1)
