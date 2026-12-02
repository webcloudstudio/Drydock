"""Observe pre-step deliverables separately from authorized verification tooling."""

import os
import venv
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from drydock.acceptance import AcceptanceObservation, observe_programmatic_acceptance
from drydock.acceptance_requirements import requirement_available
from drydock.acceptance_status import observe_empty_baseline
from drydock.target_environment import TargetEnvironment, resolve_target_environment


def observe_build_baselines(
    checks,
    *,
    missing,
    build_dir,
    target_dir,
    blueprint_dir,
    staged=(),
    needs_verification=lambda check: True,
    observer=observe_programmatic_acceptance,
    empty_observer=observe_empty_baseline,
    known=None,
):
    """Run actual baselines even when this step must provision authorized dependencies.

    Missing authorized packages are Build deliverables at this boundary. Their declarations
    remain intact in the Blueprint and post-build execution. Only baseline error attribution
    treats their missing imports as missing product rather than unavailable test tooling.
    A new Target uses a stdlib-only temporary interpreter, outside the product tree, so the
    host's packages cannot satisfy a foundation's imports or create its `.venv` prematurely.
    ``known`` maps check ids to results already recorded for this exact code and criterion
    revision; those checks are not run again.
    """
    if not checks:
        return (), {}
    packages = {(check.check_id, req) for check, req, _ in missing if req.kind == "python-package"}
    blocked = {
        check.check_id
        for check, req, _ in missing
        if req.kind == "executable" and req.name not in {"python", "python3"}
    }
    selected = resolve_target_environment(build_dir)
    bootstrap = (
        bool(packages)
        and selected.interpreter is not None
        and selected.detail != "Target .venv selected"
    )
    with (
        TemporaryDirectory(prefix="drydock-baseline-tools-")
        if bootstrap
        else nullcontext(None) as directory
    ):
        environment = selected if selected.interpreter is None else None
        if directory is not None:
            venv.EnvBuilder(with_pip=False).create(directory)
            # The tool environment is outside build_dir; it supplies no product files.
            interpreter = Path(directory) / (
                "Scripts/python.exe" if os.name == "nt" else "bin/python"
            )
            environment = TargetEnvironment(interpreter, "isolated baseline Python")
        baseline_checks = tuple(
            replace(
                check,
                requirements=tuple(
                    req
                    for req in check.requirements
                    if (check.check_id, req) not in packages
                    and not (
                        bootstrap
                        and req.kind == "python-package"
                        and requirement_available(req, build_dir)
                    )
                ),
            )
            for check in checks
            if check.check_id not in blocked
        )
        kwargs = dict(target_dir=target_dir, blueprint_dir=blueprint_dir)
        if environment is not None:
            kwargs["environment"] = environment
        known = dict(known or {})
        to_run = tuple(check for check in baseline_checks if check.check_id not in known)
        observations = (
            observer(to_run, build_dir=build_dir, strict_target=True, **kwargs) if to_run else ()
        )
        by_id = {**known, **{obs.check_id: obs for obs in observations}}
        current = tuple(
            by_id[check.check_id]
            if check.check_id in by_id
            else AcceptanceObservation(
                check.check_id,
                check.source,
                check.intent,
                False,
                None,
                "",
                "",
                error="baseline unavailable: authorized executable is not provisioned",
                skipped=True,
            )
            for check in checks
        )
        empty = empty_observer(
            tuple(check for check in baseline_checks if needs_verification(check)),
            staged=staged,
            **kwargs,
        )
        return current, {obs.check_id: obs for obs in empty}
