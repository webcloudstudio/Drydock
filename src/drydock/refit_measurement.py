"""Versioned measurement envelopes and conservative per-criterion/Core radii.

Native producers share the JSONL protocol. Unknown fields survive validation and persistence;
coverage is always a lower bound. The acceptance executor, never the builder, owns measurements.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from drydock import build_git
from drydock.errors import SpecificationError
from drydock.paths import get_language_dir
from drydock.refit_records import write_json_atomic


def redact(value):
    if isinstance(value, dict):
        return {
            key: "[REDACTED]"
            if re.search(r"(password|secret|token|credential|authorization|dsn)", key, re.I)
            else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return re.sub(r"([a-zA-Z][a-zA-Z0-9+.-]*://)[^/@\s]+:[^/@\s]+@", r"\1[REDACTED]@", value)
    return value


def validate_observation(value):
    if (
        not isinstance(value, dict)
        or type(value.get("schema_version")) is not int
        or value["schema_version"] != 1
    ):
        raise SpecificationError("Unsupported measurement protocol")
    for name in ("producer", "producer_version", "process_id", "service_correlation"):
        if not isinstance(value.get(name), str):
            raise SpecificationError(f"Invalid measurement {name}")
    for name, kind in (
        ("elements", list),
        ("interactions", list),
        ("coverage", dict),
        ("errors", list),
    ):
        if not isinstance(value.get(name), kind):
            raise SpecificationError(f"Invalid measurement {name}")
    for item in value["elements"]:
        if not isinstance(item, dict):
            raise SpecificationError("Invalid measured element record")
        path = Path(item.get("path", ""))
        if (
            not item.get("path")
            or path.is_absolute()
            or ".." in path.parts
            or not isinstance(item.get("symbol"), str)
        ):
            raise SpecificationError("Invalid commit-relative measured element")
    for item in value["interactions"]:
        if not isinstance(item, dict) or not isinstance(item.get("kind"), str):
            raise SpecificationError("Invalid measurement interaction")
        for name in ("source", "target"):
            reference = item.get(name)
            if (
                not isinstance(reference, list)
                or len(reference) != 3
                or not isinstance(reference[0], str)
            ):
                raise SpecificationError("Invalid measurement interaction reference")
            path = Path(reference[0])
            if path.is_absolute() or ".." in path.parts:
                raise SpecificationError("Invalid measurement interaction path")
    return redact(value)  # Preserve extensions while redacting credential-bearing fields.


MEASUREMENT_CONTEXT = ContextVar("drydock_measurement", default=None)


@contextmanager
def measure(check, *, build_dir, target_dir, environment):
    """Install an isolated per-criterion producer without changing the parent's environment."""
    context = MEASUREMENT_CONTEXT.get()
    if context is None or str(build_dir.resolve()) != context["workspace"]:
        yield environment
        return
    run_id = str(uuid4())
    directory = target_dir / "refit/traces" / run_id
    raw = directory / "raw"
    raw.mkdir(parents=True)
    bootstrap = directory / "bootstrap"
    bootstrap.mkdir()
    shutil.copyfile(
        get_language_dir("python") / "acceptance/measurement.py",
        bootstrap / "_drydock_measurement.py",
    )
    (bootstrap / "sitecustomize.py").write_text("from _drydock_measurement import start\nstart()\n")
    env = {
        **environment,
        "DRYDOCK_MEASUREMENT_DIRECTORY": str(raw),
        "DRYDOCK_MEASUREMENT_ROOT": str(build_dir),
        "DRYDOCK_MEASUREMENT_CORRELATION": run_id,
        "DRYDOCK_MEASUREMENT_CRITERION": check.check_id,
        "DRYDOCK_MEASUREMENT_REVISION": context["criteria"]
        .get(check.check_id, {})
        .get("revision_sha256", ""),
        "DRYDOCK_MEASUREMENT_BUILD": context["build_id"],
        "DRYDOCK_MEASUREMENT_COMMIT": build_git.head(build_dir) or "",
        "PYTHONPATH": str(bootstrap) + os.pathsep + environment.get("PYTHONPATH", ""),
    }
    from drydock.refit_build import files

    before = build_git.head(build_dir)
    file_digest = sha256(json.dumps(files(build_dir), sort_keys=True).encode()).hexdigest()
    try:
        yield env
    finally:
        observations, errors = [], []
        references = []
        for path in sorted(raw.glob("*.jsonl")):
            try:
                records = [
                    validate_observation(json.loads(line)) for line in path.read_text().splitlines()
                ]
                # Raw references cite the retained, credential-redacted producer records.
                path.write_text(
                    "".join(json.dumps(record, sort_keys=True) + "\n" for record in records)
                )
                observations.extend(records)
            except (ValueError, TypeError, SpecificationError) as exc:
                errors.append(f"{path.name}: {exc}")
                path.write_text(
                    json.dumps({
                        "error": "invalid producer record",
                        "sha256": sha256(path.read_bytes()).hexdigest(),
                    })
                    + "\n"
                )
            references.append({
                "path": str(path.relative_to(target_dir)),
                "sha256": sha256(path.read_bytes()).hexdigest(),
            })
        item = context["criteria"].get(check.check_id)
        # Empty-environment pretests are not product execution measurements.
        if item is not None:
            envelope = {
                "schema_version": 1,
                "run_id": run_id,
                "execution_run_id": context.get("execution_run_id", ""),
                "phase": context.get("phase", "execution"),
                "build_id": context["build_id"],
                "criterion_id": check.check_id,
                "revision_sha256": item["revision_sha256"],
                "core_id": item["core_id"],
                "application_commit": before,
                "application_files_sha256": file_digest,
                "scope_blueprints": context["scope_blueprints"],
                "confidence": "KNOWN" if len(context["scope_blueprints"]) == 1 else "POSSIBLE",
                "observations": observations,
                "raw_references": references,
                "errors": errors,
                "coverage": "lower-bound" if observations else "unknown",
            }
            write_json_atomic(directory / "measurement.json", envelope)


def read_measurements(target):
    result = []
    for path in sorted((target / "refit/traces").glob("*/measurement.json")):
        value = json.loads(path.read_text())
        if value.get("schema_version") != 1:
            raise SpecificationError(f"Unsupported measurement envelope: {path}")
        result.append(value)
    return result


def radii(target):
    """Historical union retains deleted/unreachable elements; absence never proves non-impact."""
    criteria, cores = {}, {}
    for row in read_measurements(target):
        key = (row["criterion_id"], row["revision_sha256"])
        radius = criteria.setdefault(key, set())
        for observation in row["observations"]:
            for item in observation["elements"]:
                element = (item["path"], item["symbol"], item.get("line", 0))
                radius.add(element)
                cores.setdefault(row["core_id"], set()).add(element)
            for interaction in observation["interactions"]:
                if interaction.get("kind") == "file-write":
                    target_element = tuple(interaction["target"])
                    radius.add(target_element)
                    cores.setdefault(row["core_id"], set()).add(target_element)
    return criteria, cores


def element_deltas(root, before, after):
    """Git supplies rename evidence; deleted element identities retain their prior commit."""
    import ast

    result = []
    for change in build_git.changes(root, before, after):
        row = {**change, "before_commit": before, "after_commit": after, "elements": []}
        for commit, name, side in (
            (before, change.get("old_path", change["path"]), "before"),
            (after, change["path"], "after"),
        ):
            if not commit or not name.endswith(".py"):
                continue
            try:
                text = build_git.git(root, "show", f"{commit}:{name}")
                tree = ast.parse(text)
            except (SpecificationError, SyntaxError):
                continue

            def walk(node, prefix=""):
                for child in ast.iter_child_nodes(node):
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        symbol = prefix + child.name
                        row["elements"].append({
                            "path": name,
                            "symbol": symbol,
                            "line": child.lineno,
                            "side": side,
                            "semantic_sha256": sha256(ast.dump(child).encode()).hexdigest(),
                        })
                        walk(child, symbol + ".")
                    else:
                        walk(child, prefix)

            walk(tree)
            module = ast.Module(
                body=[
                    node
                    for node in tree.body
                    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                ],
                type_ignores=[],
            )
            row["elements"].append({
                "path": name,
                "symbol": "<module>",
                "line": 1,
                "side": side,
                "semantic_sha256": sha256(ast.dump(module).encode()).hexdigest(),
            })
        result.append(row)
    return result


def core_rollups(target, active):
    """Union only explicitly active criterion revisions; historical envelopes stay immutable."""
    criteria, _ = radii(target)
    result = {}
    for item in active:
        result.setdefault(item.core_id, set()).update(
            criteria.get((item.criterion_id, item.revision_sha256), set())
        )
    return result
