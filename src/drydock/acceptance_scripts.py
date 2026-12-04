"""Detect acceptance criteria that execute a script file nothing provides.

A criterion such as ``subprocess.run([sys.executable, "tests/run_suite.py"])`` exits 2 ("can't
open file") before it reaches the product when no staged source, Blueprint or Manifest story
provides ``tests/run_suite.py``. Build cannot repair it: the agent must not author staged assets,
so every repair attempt scores the same (Toml ``20261120.023905``, TOML-03).

The judgment is a fact about the files. A script operand is provided when it is a staged
``sources/`` file (copied into the build directory at the same relative path) or when its exact path is named in Blueprint prose outside Programmatic
Acceptance or in ``MANIFEST.md``, which is how a story declares a file Build will create.
Computed operands, absolute paths, module (``-m``) and inline (``-c``) invocations, and calls
with an explicit ``cwd=`` are not judged.
"""

from __future__ import annotations

import ast
import re
import shlex
from pathlib import Path, PurePosixPath

_SUBPROCESS_FUNCTIONS = frozenset({"run", "Popen", "call", "check_call", "check_output"})
_INTERPRETERS = frozenset({"python", "python3", "sh", "bash", "node", "ruby", "perl"})
_STOP_OPTIONS = frozenset({"-m", "-c", "-e"})
_SCRIPT_SUFFIXES = frozenset({".py", ".sh", ".bash", ".js", ".mjs", ".rb", ".pl"})
_ACCEPTANCE_SECTION = re.compile(r"^## Programmatic Acceptance\b.*?(?=^## |\Z)", re.M | re.S)


def declared_text(target_dir: Path) -> str:
    """Blueprint prose outside Programmatic Acceptance plus the Manifest: where files are named."""
    parts: list[str] = []
    blueprint_dir = target_dir / "blueprint"
    if blueprint_dir.is_dir():
        # A Spec Kit companion's header copies its source scenarios, which name the entry file.
        for path in [
            *sorted(blueprint_dir.glob("*.md")),
            *sorted(blueprint_dir.glob("speckit/*.md")),
        ]:
            parts.append(_ACCEPTANCE_SECTION.sub("", path.read_text(encoding="utf-8")))
    manifest = target_dir / "MANIFEST.md"
    if manifest.is_file():
        parts.append(manifest.read_text(encoding="utf-8"))
    return "\n".join(parts)


def staged_runners(blueprint_dir: Path) -> tuple[str, ...]:
    """Staged script files a criterion may execute, as build-relative paths."""
    sources = blueprint_dir / "sources"
    if not sources.is_dir():
        return ()
    return tuple(
        f"sources/{path.relative_to(sources).as_posix()}"
        for path in sorted(sources.rglob("*"))
        if path.is_file() and path.suffix in _SCRIPT_SUFFIXES
    )


def _interpreter(node: ast.expr) -> bool:
    if isinstance(node, ast.Attribute):
        return (
            node.attr == "executable"
            and isinstance(node.value, ast.Name)
            and node.value.id == "sys"
        )
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and PurePosixPath(node.value).name in _INTERPRETERS
    )


def _operand(words: list[ast.expr]) -> str | None:
    """The literal script path after an interpreter, or None when there is none to judge."""
    if not words or not _interpreter(words[0]):
        return None
    for word in words[1:]:
        if not (isinstance(word, ast.Constant) and isinstance(word.value, str)):
            return None
        if word.value in _STOP_OPTIONS:
            return None
        if word.value.startswith("-"):
            continue
        return word.value
    return None


def _command_words(expr: ast.expr, bindings: dict[str, list[ast.expr]]) -> list[ast.expr] | None:
    if isinstance(expr, ast.Name):
        values = bindings.get(expr.id, [])
        return _command_words(values[0], {}) if len(values) == 1 else None
    if isinstance(expr, ast.List | ast.Tuple):
        return list(expr.elts)
    if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        try:
            return [ast.Constant(word) for word in shlex.split(expr.value)]
        except ValueError:
            return None
    return None


def script_operands(code: str) -> list[tuple[str, int]]:
    """Literal script paths a criterion passes to an interpreter, with their line numbers."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    bindings: dict[str, list[ast.expr]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    bindings.setdefault(target.id, []).append(node.value)
    found: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name not in _SUBPROCESS_FUNCTIONS:
            continue
        if isinstance(func, ast.Attribute) and not (
            isinstance(func.value, ast.Name) and func.value.id == "subprocess"
        ):
            continue
        if any(keyword.arg == "cwd" for keyword in node.keywords):
            continue
        argv = node.args[0] if node.args else None
        words = _command_words(argv, bindings) if argv is not None else None
        if words is None:
            continue
        operand = _operand(words)
        if (
            operand is None
            or operand.startswith(("/", "$", "~"))
            or any(c in operand for c in "*?[")
        ):
            continue
        found.append((operand, node.lineno))
    return found


def unprovided_script_reasons(
    code: str, blueprint_dir: Path, declared: str, runners: tuple[str, ...]
) -> list[str]:
    """One reason per script operand no staged file, Blueprint or Manifest story provides."""
    reasons: list[str] = []
    for operand, line in script_operands(code):
        relative = operand[2:] if operand.startswith("./") else operand
        staged = relative.startswith("sources/") and (blueprint_dir / relative).is_file()
        if staged or relative in declared:
            continue
        hint = (
            f"; staged runners: {', '.join(f'`{runner}`' for runner in runners)}" if runners else ""
        )
        reasons.append(
            f"executes `{operand}` at line {line}, which no staged sources/ file, Blueprint or "
            "Manifest story provides, so the criterion exits before reaching the product; run a "
            f"staged runner or a file a Blueprint declares{hint}"
        )
    return reasons


def _base_name(node: ast.expr) -> str | None:
    """The variable a path expression is rooted at: ``root``, ``str(root)`` or ``Path(root)``."""
    if isinstance(node, ast.Name):
        return node.id
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in {"str", "Path"}
        and len(node.args) == 1
    ):
        return _base_name(node.args[0])
    return None


def _created_under(tree: ast.AST) -> dict[str, set[str]]:
    """Map each literal first path component to the variables it is joined beneath.

    ``os.path.join(root, "a")``, ``Path(root, "a")`` and ``root / "a"`` record ``a`` under
    ``root``.
    """
    created: dict[str, set[str]] = {}

    def record(base: ast.expr, part: ast.expr) -> None:
        name = _base_name(base)
        if name and isinstance(part, ast.Constant) and isinstance(part.value, str) and part.value:
            created.setdefault(PurePosixPath(part.value).parts[0], set()).add(name)

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and len(node.args) >= 2:
            func = node.func
            joined = (
                isinstance(func, ast.Attribute)
                and func.attr == "join"
                and (isinstance(func.value, ast.Attribute) and func.value.attr == "path")
            )
            if joined or (isinstance(func, ast.Name) and func.id == "Path"):
                record(node.args[0], node.args[1])
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            record(node.left, node.right)
    return created


def relative_argument_cwd_reasons(code: str) -> list[str]:
    """Each relative argument a process receives that does not exist in its working directory.

    A criterion that creates ``root/a`` and then runs ``[entry, "a"]`` with ``cwd=`` any directory
    other than ``root`` hands the program a path that does not exist there, so a correct program
    reports an error (DupFind_speckit ``20261204.143747``, DFS-004: ``cwd=os.path.dirname(root)``).
    """
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return []
    created = _created_under(tree)
    if not created:
        return []
    reasons: list[str] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and node.args):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name not in _SUBPROCESS_FUNCTIONS:
            continue
        cwd = next((k.value for k in node.keywords if k.arg == "cwd"), None)
        directory = _base_name(cwd) if cwd is not None else None
        if directory is None or not isinstance(node.args[0], (ast.List, ast.Tuple)):
            continue
        misplaced: list[str] = []
        bases: set[str] = set()
        for element in node.args[0].elts:
            if not (isinstance(element, ast.Constant) and isinstance(element.value, str)):
                continue
            value = element.value
            if not value or value.startswith("-") or PurePosixPath(value).is_absolute():
                continue
            under = created.get(PurePosixPath(value).parts[0], set())
            if under and directory not in under:
                misplaced.append(f"`{value}`")
                bases |= under
        if misplaced:
            where = " or ".join(f"`{b}`" for b in sorted(bases))
            reasons.append(
                f"passes relative {', '.join(misplaced)} to a process started in "
                f"`cwd={directory}`, but creates them under {where}; start the process in "
                f"{where} so the paths exist"
            )
    return reasons
