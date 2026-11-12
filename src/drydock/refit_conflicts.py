"""Deterministic conflict eligibility and bounded, text-only incompatibility review."""

from __future__ import annotations

import json
from dataclasses import asdict
from hashlib import sha256

from drydock.errors import SpecificationError
from drydock.prompts import load_prompt


def _order(registry, item):
    request = registry.request_for_ticket(item.blueprint_id)
    if request:
        return request["ordinal"]
    for row in registry.revisions.get(item.blueprint_id, ()):
        if row["revision"] != item.specification_revision:
            continue
        for reference in row["criteria"]:
            if reference["criterion_id"] == item.criterion_id:
                origin = registry.request_for_ticket(reference.get("origin_blueprint_id", ""))
                return origin["ordinal"] if origin else 0
    return 0


def _radius(trace):
    radius = set()
    for observation in trace["observations"]:
        for element in observation["elements"]:
            radius.add((element["path"], element["symbol"]))
        for edge in observation["interactions"]:
            if edge["kind"] == "file-write":
                radius.add((edge["target"][0], "<file-write>"))
    return radius


def filter_conflicts(
    registry, criteria, events, traces, *, build_id, run_id, commit, changes, baseline_commit
):
    """Positive measured overlap is required; missing coverage leaves failure unresolved.

    Only exact execution-correlated envelopes are admissible. Earlier historical passing traces
    remain usable for code deleted by this step. No model sees pairs rejected here.
    """
    current = {}
    for event in events:
        if (
            event["kind"] == "execution"
            and event["build_id"] == build_id
            and event["run_id"] == run_id
            and event["application_commit"] == commit
        ):
            current[event["criterion_id"]] = event
    by_trace = {trace["run_id"]: trace for trace in traces}

    def radius(event):
        result = set()
        for trace_id in event.get("measurement_runs", ()):
            trace = by_trace.get(trace_id)
            if (
                trace
                and all(
                    trace.get(name) == event.get(name)
                    for name in (
                        "criterion_id",
                        "revision_sha256",
                        "build_id",
                        "application_commit",
                    )
                )
                and trace.get("execution_run_id") == event.get("measured_run_id", event["run_id"])
            ):
                result.update(_radius(trace))
        return result

    changed_paths = {change["path"] for change in changes}
    changed_paths.update(change["old_path"] for change in changes if "old_path" in change)
    changed_elements = set()
    for change in changes:
        elements = change.get("elements", ())
        before = {
            item["symbol"]: item.get("semantic_sha256")
            for item in elements
            if item["side"] == "before"
        }
        after = {
            item["symbol"]: item.get("semantic_sha256")
            for item in elements
            if item["side"] == "after"
        }
        for item in elements:
            if before.get(item["symbol"]) != after.get(item["symbol"]):
                changed_elements.add((item["path"], item["symbol"]))
    pairs = []
    for earlier in criteria:
        failure = current.get(earlier.criterion_id)
        if (
            not failure
            or failure["outcome"] != "FAIL"
            or failure["revision_sha256"] != earlier.revision_sha256
        ):
            continue
        prior = [
            event
            for event in events
            if event["kind"] in {"execution", "existing_behavior"}
            and event["build_id"] == build_id
            and event["criterion_id"] == earlier.criterion_id
            and event["revision_sha256"] == earlier.revision_sha256
            and event["outcome"] == "PASS"
            and event["application_commit"] != commit
            and event["application_commit"] == baseline_commit
            and event.get("execution_environment_sha256")
            == failure.get("execution_environment_sha256")
            and event["environment_sha256"] == failure["environment_sha256"]
            and event.get("execution_environment_sha256")
        ]
        for later in criteria:
            passing = current.get(later.criterion_id)
            if (
                earlier.core_id != later.core_id
                or _order(registry, later) <= _order(registry, earlier)
                or not passing
                or passing["outcome"] != "PASS"
                or passing["revision_sha256"] != later.revision_sha256
                or passing.get("execution_environment_sha256")
                != failure.get("execution_environment_sha256")
            ):
                continue
            for previous in reversed(prior):
                overlap = (radius(previous) | radius(failure)) & radius(passing)
                overlap = sorted(
                    element
                    for element in overlap
                    if element in changed_elements
                    or (element[1] == "<file-write>" and element[0] in changed_paths)
                )
                if not overlap:
                    continue
                evidence = [previous["event_id"], failure["event_id"], passing["event_id"]]
                pair = {
                    "earlier": asdict(earlier),
                    "later": asdict(later),
                    "earlier_order": _order(registry, earlier),
                    "later_order": _order(registry, later),
                    "overlap": overlap,
                    "evidence_refs": evidence,
                    "results": [previous, failure, passing],
                }
                pair["pair_id"] = sha256(json.dumps(pair, sort_keys=True).encode()).hexdigest()
                pairs.append(pair)
                break
    return pairs


def validate_review(text, pairs):
    """An incomplete, duplicated, invented or ungrounded answer cannot retire anything."""
    try:
        payload = json.loads(text)
        if type(payload.get("schema_version")) is not int or payload["schema_version"] != 1:
            raise ValueError("unsupported review schema")
        decisions = payload["decisions"]
        if not isinstance(decisions, list) or len(decisions) != len(pairs):
            raise ValueError("one decision per supplied pair is required")
        supplied = {pair["pair_id"]: pair for pair in pairs}
        seen = set()
        for decision in decisions:
            pair = supplied[decision["pair_id"]]
            if decision["pair_id"] in seen:
                raise ValueError("duplicate pair")
            seen.add(decision["pair_id"])
            for name in ("earlier", "later"):
                if decision[name] != {
                    key: pair[name][key] for key in ("criterion_id", "revision_sha256")
                }:
                    raise ValueError("criterion revision differs from supplied pair")
            if decision["verdict"] not in {"incompatible", "unresolved"}:
                raise ValueError("invalid verdict")
            if not isinstance(decision["rationale"], str) or not decision["rationale"].strip():
                raise ValueError("missing rationale")
            refs = decision["evidence_refs"]
            if not isinstance(refs, list) or set(refs) != set(pair["evidence_refs"]):
                raise ValueError("review must reference supplied prior/current results")
        return decisions
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise SpecificationError(f"Unresolved Refit conflict review: {exc}") from exc


def review_conflicts(pairs, checks, *, target, runner=None, model=None, llm=None, on_text=None):
    """At most two replies, using the ordinary configured CLI adapter and no tool access."""
    if not pairs:
        return []
    from drydock.llm import run_prompt

    prompt = load_prompt("refit_conflict_review")
    job = []
    for pair in pairs:
        job.append({
            **pair,
            "criteria": {
                name: {
                    "code": checks[pair[name]["criterion_id"]].code,
                    "intent": checks[pair[name]["criterion_id"]].intent_lines,
                }
                for name in ("earlier", "later")
            },
        })
    assembled = prompt.body + "\n\nREVIEW_INPUT_JSON\n" + json.dumps(job, sort_keys=True)
    invoke = runner or run_prompt
    for attempt in range(2):
        result = invoke(
            assembled,
            working_directory=target,
            model=model or prompt.model,
            llm=llm,
            command_name="refit conflict review",
            allow_tools=False,
            log_dir=target / "logs",
            on_text=on_text,
            output_format="json",
        )
        if not result.ok:
            return []
        try:
            return validate_review(result.text, pairs)
        except SpecificationError as exc:
            if attempt:
                return []
            assembled += "\n\nCorrect the response structure: " + str(exc)
    return []


def retired_criteria(events, versions):
    """Adoption is monotonic: a revised replacement never resurrects its retired predecessor."""
    return {
        event["criterion_id"]
        for event in events
        if event["kind"] == "supersession"
        and versions.get(event["replacement_blueprint_id"], 0)
        >= event["replacement_specification_revision"]
    }


def published_supersessions(target):
    """Read effective events only from committed publication evidence, never provisional files."""
    from drydock import build_git, target_git
    from drydock.criterion_history import reduce_criteria

    if (
        not target_git.full_head(target)
        or not build_git.git(target, "ls-tree", "HEAD", "--", "refit/criteria.jsonl").strip()
    ):
        return []
    data = target_git.committed_bytes(target, "HEAD", "refit/criteria.jsonl")
    return reduce_criteria(
        json.loads(line) for line in data.splitlines() if line.strip()
    ).supersessions
