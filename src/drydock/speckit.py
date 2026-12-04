"""``drydock speckit`` — integrate a Spec Kit tree as a Target's Blueprint.

The Spec Kit tree stays in place and remains the source of truth. This module admits it, pins
every admitted file by digest, turns ``[NEEDS CLARIFICATION]`` markers into blocking Questions,
derives the Manifest through the native graph owner, authors per-node acceptance companions and
writes the adapter index and coverage report. It never writes to the Spec Kit tree.

Deterministic parsing, graph derivation and coverage are pure functions; the two model calls
(acceptance and database normalization) go through an injected ``runner``.
"""

from __future__ import annotations

import ast
import io
import json
import os
import re
import shutil
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
from pathlib import Path
from stat import S_IMODE
from tempfile import NamedTemporaryFile, TemporaryDirectory
from types import MappingProxyType
from typing import Any

from drydock.acceptance import repair_acceptance_markers
from drydock.errors import SpecificationError
from drydock.speckit_revisions import (
    BINDING_REVISION,
    SourceRevision,
    binding_revision,
    register_initial_owners,
    snapshot_id,
)

INDEX_FILENAME = "SPECKIT.json"
COVERAGE_FILENAME = "SPECKIT_COVERAGE.md"
COMPANION_DIR = "speckit"
SCHEMA_VERSION = 1
CONSTITUTION = ".specify/memory/constitution.md"
#: Principal and supporting artifacts admitted per feature directory.
FEATURE_FILES = ("spec.md", "plan.md", "tasks.md", "research.md", "data-model.md", "quickstart.md")
SUPPORTED_LANGUAGES = frozenset({"python"})
SUPPORTED_STORAGE = frozenset({"none", "sqlite"})
#: Native Blueprint documents; their presence means the Target is not Spec Kit owned.
_NATIVE_PREFIXES = ("FEATURE-", "SCREEN-")
_NATIVE_FILES = ("ARCHITECTURE.md", "DATABASE.md")

_STORY_RE = re.compile(
    r"^###\s+User Story\s+(?P<num>\d+)\s*[-–—:]\s*(?P<title>.+?)"
    r"(?:\s*\(Priority:\s*(?P<priority>P\d+)\))?\s*$",
    re.MULTILINE,
)
_SCENARIO_RE = re.compile(r"^\s*\d+\.\s+(?P<text>.*\*\*Given\*\*.*)$", re.MULTILINE)
_OBLIGATION_RE = re.compile(r"^\s*-\s+\*\*(?P<id>(?:FR|SC)-\d{3})\*\*:?\s*(?P<text>.+)$", re.M)
_CLARIFY_RE = re.compile(r"\[NEEDS CLARIFICATION:?\s*(?P<text>[^\]]*)\]")
_CONTEXT_RE = re.compile(r"^\s*\*\*(?P<key>[A-Za-z/ ]+)\*\*:\s*(?P<value>.+?)\s*$", re.MULTILINE)
_PHASE_RE = re.compile(r"^##\s+Phase\s+(?P<num>\d+)\s*:\s*(?P<title>.+?)\s*$", re.MULTILINE)
_TASK_RE = re.compile(r"^\s*-\s+\[(?P<done>[ xX])\]\s+(?P<id>T\d{3,})\b(?P<rest>.*)$", re.MULTILINE)
_TASK_ID_RE = re.compile(r"\bT\d{3,}\b", re.IGNORECASE)
_TASK_PREREQUISITES = r"(?P<ids>`?T\d{3,}\b`?(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+)\s*`?T\d{3,}\b`?)*)"
_TASK_PREREQUISITE_VERB = r"(?:depends\s+on|requires)"
_TASK_DEP_RE = re.compile(rf"\b{_TASK_PREREQUISITE_VERB}\s+{_TASK_PREREQUISITES}", re.IGNORECASE)
_TASK_DEP_LINE_RE = re.compile(
    rf"^\s*(?:[-*+]\s+|\d+\.\s+)?`?(?P<task>T\d{{3,}})\b`?\s+"
    rf"{_TASK_PREREQUISITE_VERB}\s+{_TASK_PREREQUISITES}",
    re.IGNORECASE | re.MULTILINE,
)
_TASK_STORY_RE = re.compile(r"\[US(?P<num>\d+)\]")
_PHASE_STORY_RE = re.compile(r"User Story\s+(?P<num>\d+)", re.IGNORECASE)
_STORY_DEP_RE = re.compile(
    r"(?:depends on|requires|after)\s+(?:User Story\s+|US)(?P<num>\d+)", re.IGNORECASE
)
_PREREQ_WORDS = re.compile(r"\b(?:depend\w*|prerequisite\w*|requires?)\b", re.IGNORECASE)


# ── Model ──────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Scenario:
    index: int
    text: str


@dataclass(frozen=True)
class UserStory:
    number: int
    title: str
    priority: str
    body: str
    scenarios: tuple[Scenario, ...]
    line: int


@dataclass(frozen=True)
class Obligation:
    """One source requirement (``FR-``/``SC-``) or scenario, namespaced by feature."""

    id: str
    local_id: str
    feature: str
    text: str
    source: str


@dataclass(frozen=True)
class Clarification:
    feature: str
    source: str
    line: int
    text: str
    story: int | None


@dataclass(frozen=True)
class SourceTask:
    local_id: str
    description: str
    phase: int
    phase_title: str
    story: int | None
    checked: bool
    prerequisites: tuple[str, ...] = ()


@dataclass(frozen=True)
class Feature:
    """One admitted feature directory; ``slug`` is its stable internal identity."""

    directory: str
    slug: str
    files: tuple[str, ...]
    spec_text: str
    plan_text: str
    tasks_text: str
    data_model_text: str
    contracts: tuple[str, ...]
    stories: tuple[UserStory, ...]
    obligations: tuple[Obligation, ...]
    clarifications: tuple[Clarification, ...]
    tasks: tuple[SourceTask, ...]
    technical: Mapping[str, str]
    prerequisites: tuple[str, ...]


@dataclass(frozen=True)
class SpecKitTree:
    root: Path
    constitution: str | None
    features: tuple[Feature, ...]
    digests: Mapping[str, str]
    inputs: Mapping[str, bytes]
    governing_clarifications: tuple[Clarification, ...] = ()

    def text(self, name: str, *, errors: str = "strict") -> str:
        return io.StringIO(self.inputs[name].decode("utf-8", errors=errors), newline=None).read()


@dataclass
class Node:
    """One Manifest execution node derived from a feature."""

    node_id: str
    name: str
    feature: str
    kind: str  # foundation | story | polish | integration | database
    story: int | None = None
    source_tasks: tuple[str, ...] = ()
    depends: list[str] = field(default_factory=list)
    context: tuple[str, ...] = ()
    instructions: str = ""

    @property
    def companion(self) -> str:
        return f"{COMPANION_DIR}/{self.node_id}.md"


@dataclass(frozen=True)
class SpecKitResult:
    target_dir: Path
    manifest: Path
    index: Path
    coverage: Path
    companions: tuple[Path, ...]
    questions: int
    nodes: int
    unresolved: tuple[str, ...]


RunnerFn = Callable[..., object]


# ── Admission and parsing (deterministic) ──────────────────────────────────────────


def _slug(directory: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", directory.lower()).strip("-")
    return slug or "feature"


def parse_stories(spec_text: str) -> tuple[UserStory, ...]:
    matches = list(_STORY_RE.finditer(spec_text))
    stories = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(spec_text)
        heading = re.search(r"^##\s", spec_text[match.end() : end], re.MULTILINE)
        if heading:
            end = match.end() + heading.start()
        body = spec_text[match.start() : end].strip()
        scenarios = tuple(
            Scenario(i, m.group("text").strip())
            for i, m in enumerate(_SCENARIO_RE.finditer(body), start=1)
        )
        stories.append(
            UserStory(
                number=int(match.group("num")),
                title=match.group("title").strip(),
                priority=match.group("priority") or "",
                body=body,
                scenarios=scenarios,
                line=spec_text.count("\n", 0, match.start()) + 1,
            )
        )
    return tuple(stories)


def parse_technical_context(plan_text: str) -> dict[str, str]:
    return {
        m.group("key").strip().lower(): m.group("value").strip()
        for m in _CONTEXT_RE.finditer(plan_text)
    }


def parse_tasks(tasks_text: str, *, source: str = "tasks.md") -> tuple[SourceTask, ...]:
    phases = list(_PHASE_RE.finditer(tasks_text))
    tasks: dict[str, SourceTask] = {}
    dependencies: dict[str, list[str]] = {}
    for match in _TASK_RE.finditer(tasks_text):
        task_id = match.group("id")
        if task_id in tasks:
            raise SpecificationError(f"{source}: duplicate task ID {task_id}")
        phase = next((p for p in reversed(phases) if p.start() < match.start()), None)
        phase_num = int(phase.group("num")) if phase else 0
        phase_title = phase.group("title") if phase else ""
        rest = match.group("rest")
        story_match = _TASK_STORY_RE.search(rest) or (
            _PHASE_STORY_RE.search(phase_title) if phase_title else None
        )
        description = re.sub(r"\[(?:P|US\d+)\]\s*", "", rest).strip()
        tasks[task_id] = SourceTask(
            local_id=task_id,
            description=description,
            phase=phase_num,
            phase_title=phase_title,
            story=int(story_match.group("num")) if story_match else None,
            checked=match.group("done") != " ",
        )
        dependencies[task_id] = [
            reference.upper()
            for clause in _TASK_DEP_RE.finditer(description)
            for reference in _TASK_ID_RE.findall(clause.group("ids"))
        ]
    for clause in _TASK_DEP_LINE_RE.finditer(tasks_text):
        task_id = clause.group("task").upper()
        if task_id not in tasks:
            raise SpecificationError(f"{source}: dependencies declared for unknown task {task_id}")
        dependencies[task_id].extend(
            reference.upper() for reference in _TASK_ID_RE.findall(clause.group("ids"))
        )
    for task_id, prerequisites in dependencies.items():
        for prerequisite in prerequisites:
            if prerequisite not in tasks:
                raise SpecificationError(
                    f"{source}: {task_id} depends on unknown task {prerequisite}"
                )
    try:
        TopologicalSorter(dependencies).prepare()
    except CycleError as exc:
        raise SpecificationError(
            f"{source}: task dependency cycle: {' -> '.join(exc.args[1])}"
        ) from exc
    return tuple(
        replace(task, prerequisites=tuple(dict.fromkeys(dependencies[task_id])))
        for task_id, task in tasks.items()
    )


def _clarifications(
    feature: str, source: str, text: str, stories: Sequence[UserStory] = ()
) -> list[Clarification]:
    found = []
    for match in _CLARIFY_RE.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        story = None
        for owner in stories:
            if owner.line <= line <= owner.line + owner.body.count("\n"):
                story = owner.number
                break
        found.append(Clarification(feature, source, line, match.group("text").strip(), story))
    return found


def _prerequisites(texts: Iterable[str], own: str, directories: Iterable[str]) -> tuple[str, ...]:
    others = [d for d in directories if d != own]
    found: list[str] = []
    for text in texts:
        for line in text.splitlines():
            if not _PREREQ_WORDS.search(line):
                continue
            for other in others:
                if (
                    re.search(rf"(?<![\w-]){re.escape(other)}(?![\w-])", line)
                    and other not in found
                ):
                    found.append(other)
    return tuple(found)


def _require_no_native_owners(target_dir: Path) -> None:
    from drydock.manifest import DrydockManifest, ManifestError

    blueprint_dir = target_dir / "blueprint"
    native = (
        [
            f"blueprint/{path.name}"
            for path in sorted(blueprint_dir.iterdir())
            if (path.is_file() or path.is_symlink())
            and (path.name.startswith(_NATIVE_PREFIXES) or path.name in _NATIVE_FILES)
        ]
        if blueprint_dir.is_dir()
        else []
    )
    manifest = target_dir / "MANIFEST.md"
    if manifest.is_symlink():
        native.append(manifest.name)
    elif manifest.is_file():
        try:
            DrydockManifest.load(manifest, compatibility=True)
        except ManifestError as exc:
            # A damaged Manifest with a recognized header still claims ownership. A plain
            # placeholder with no Manifest header does not.
            if all(defect.field != "header" for defect in exc.defects):
                native.append(manifest.name)
        else:
            native.append(manifest.name)
    if native:
        raise SpecificationError(
            "Target already holds native Blueprint or Manifest owners ("
            + ", ".join(native)
            + "); a Target is either Spec Kit or native. Use a fresh Target: drydock init <Target>"
        )


def admit(root: Path) -> SpecKitTree:
    """Validate the layout and read every admitted file. Raises on an unusable tree."""
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise SpecificationError(f"Spec Kit root not found: {root}")
    specs = root / "specs"
    directories = (
        sorted(p.name for p in specs.iterdir() if p.is_dir() and (p / "spec.md").is_file())
        if specs.is_dir()
        else []
    )
    if not directories:
        raise SpecificationError(
            f"{root} is not a Spec Kit tree: no specs/<feature>/spec.md found.\n"
            "  Point drydock speckit at the directory holding specs/ and .specify/."
        )
    inputs: dict[str, bytes] = {}
    constitution_path = root / CONSTITUTION
    constitution = None
    if constitution_path.is_file():
        inputs[CONSTITUTION] = constitution_path.read_bytes()
        constitution = io.StringIO(inputs[CONSTITUTION].decode("utf-8"), newline=None).read()
    slugs: dict[str, str] = {}
    raw: list[dict[str, object]] = []
    for directory in directories:
        base = specs / directory
        files = [f"specs/{directory}/{name}" for name in FEATURE_FILES if (base / name).is_file()]
        contracts = (
            sorted(
                f"specs/{directory}/contracts/{p.relative_to(base / 'contracts').as_posix()}"
                for p in (base / "contracts").rglob("*")
                if p.is_file()
            )
            if (base / "contracts").is_dir()
            else []
        )
        for rel in (*files, *contracts):
            inputs[rel] = (root / rel).read_bytes()
        slug = _slug(directory)
        if slug in slugs:
            raise SpecificationError(
                f"feature directories {slugs[slug]!r} and {directory!r} share identity {slug!r}"
            )
        slugs[slug] = directory

        def read(name: str, _directory: str = directory) -> str:
            data = inputs.get(f"specs/{_directory}/{name}", b"")
            return io.StringIO(data.decode("utf-8"), newline=None).read()

        raw.append({
            "directory": directory,
            "slug": slug,
            "files": tuple(files),
            "contracts": tuple(contracts),
            "spec": read("spec.md"),
            "plan": read("plan.md"),
            "tasks": read("tasks.md"),
            "data_model": read("data-model.md"),
        })
    # A constitution question governs every feature.
    governing = tuple(_clarifications("", CONSTITUTION, constitution or ""))
    features = []
    for item in raw:
        directory = str(item["directory"])
        slug = str(item["slug"])
        spec_text = str(item["spec"])
        plan_text = str(item["plan"])
        tasks_text = str(item["tasks"])
        stories = parse_stories(spec_text)
        obligations = tuple(
            Obligation(
                id=f"{slug}/{m.group('id')}",
                local_id=m.group("id"),
                feature=slug,
                text=m.group("text").strip(),
                source=f"specs/{directory}/spec.md",
            )
            for m in _OBLIGATION_RE.finditer(spec_text)
        ) + tuple(
            Obligation(
                id=f"{slug}/US{story.number}-S{scenario.index}",
                local_id=f"US{story.number}-S{scenario.index}",
                feature=slug,
                text=scenario.text,
                source=f"specs/{directory}/spec.md",
            )
            for story in stories
            for scenario in story.scenarios
        )
        clarifications: list[Clarification] = []
        for name in (*item["files"], *item["contracts"]):  # type: ignore[misc]
            data = inputs[name]
            if b"\0" in data:
                continue
            try:
                text = io.StringIO(data.decode("utf-8"), newline=None).read()
            except UnicodeDecodeError:
                # Binary contract assets stay pinned without contributing textual Questions.
                continue
            scope = stories if name == f"specs/{directory}/spec.md" else ()
            clarifications.extend(_clarifications(slug, name, text, scope))
        features.append(
            Feature(
                directory=directory,
                slug=slug,
                files=tuple(item["files"]),  # type: ignore[arg-type]
                spec_text=spec_text,
                plan_text=plan_text,
                tasks_text=tasks_text,
                data_model_text=str(item["data_model"]),
                contracts=tuple(item["contracts"]),  # type: ignore[arg-type]
                stories=stories,
                obligations=obligations,
                clarifications=tuple(clarifications),
                tasks=parse_tasks(tasks_text, source=f"specs/{directory}/tasks.md"),
                technical=parse_technical_context(plan_text),
                prerequisites=_prerequisites(
                    (spec_text, plan_text, tasks_text), directory, directories
                ),
            )
        )
    return SpecKitTree(
        root=root,
        constitution=constitution,
        features=tuple(features),
        digests={name: sha256(data).hexdigest() for name, data in inputs.items()},
        inputs=MappingProxyType(inputs),
        governing_clarifications=governing,
    )


def pin_drift(root: Path, pinned: Mapping[str, str]) -> tuple[str, ...]:
    """Return admitted paths whose live bytes differ from the pin, or that appeared/vanished."""
    try:
        live = admit(root).digests
    except SpecificationError as exc:
        return (str(exc).splitlines()[0],)
    changed = sorted(path for path in set(pinned) | set(live) if pinned.get(path) != live.get(path))
    return tuple(changed)


# ── Technical decisions ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Stack:
    language: str | None
    storage: str
    language_source: str


def _normalize_storage(value: str) -> str:
    lowered = value.lower()
    if not lowered or lowered.startswith(("n/a", "none", "no ")) or "file" in lowered:
        return "none"
    if "sqlite" in lowered:
        return "sqlite"
    return lowered.split()[0].strip(",.;")


def resolve_stack(tree: SpecKitTree, configured_language: str | None) -> Stack:
    """Choose language and storage from plans, then constitution, then Target configuration."""
    languages: set[str] = set()
    storages: set[str] = set()
    for feature in tree.features:
        value = feature.technical.get("language/version", "")
        if value and "NEEDS CLARIFICATION" not in value:
            languages.add(value.split()[0].lower())
        storage = feature.technical.get("storage", "")
        if storage and "NEEDS CLARIFICATION" not in storage:
            storages.add(_normalize_storage(storage))
    if len(languages) > 1:
        raise SpecificationError(
            "Spec Kit plans declare conflicting languages: " + ", ".join(sorted(languages))
        )
    if len(storages - {"none"}) > 1:
        raise SpecificationError(
            "Spec Kit plans declare conflicting storage: " + ", ".join(sorted(storages))
        )
    if languages:
        return Stack(languages.pop(), (storages - {"none"} or {"none"}).pop(), "plan.md")
    constitution = (tree.constitution or "").lower()
    if re.search(r"\bpython\b", constitution):
        return Stack("python", (storages - {"none"} or {"none"}).pop(), CONSTITUTION)
    if configured_language:
        return Stack(
            configured_language.lower(), (storages - {"none"} or {"none"}).pop(), "configuration"
        )
    return Stack(None, (storages - {"none"} or {"none"}).pop(), "")


# ── Graph derivation (deterministic) ───────────────────────────────────────────────


def _context_for(tree: SpecKitTree, feature: Feature) -> tuple[str, ...]:
    names = list(feature.files) + list(feature.contracts)
    if tree.constitution is not None:
        names.append(CONSTITUTION)
    return tuple(names)


def task_supporting_text(text: str) -> str:
    """Preserve authored task guidance after removing entries projected into node ownership."""
    text = _TASK_DEP_LINE_RE.sub("", _TASK_RE.sub("", text))
    retained = []
    for line in text.splitlines():
        subject = _PHASE_STORY_RE.search(line) or re.search(r"\bUS(?P<num>\d+)\b", line)
        if subject is None or not _STORY_DEP_RE.search(line[subject.end() :]):
            retained.append(line.rstrip())
    return "\n".join(line for line in retained if line).strip()


def derive_nodes(tree: SpecKitTree, *, database: bool) -> list[Node]:
    """Derive execution nodes. Order is computed later by the native graph owner."""
    nodes: list[Node] = []
    terminal: dict[str, list[str]] = {}
    if database:
        nodes.append(
            Node(
                node_id="database",
                name="Database",
                feature="",
                kind="database",
                instructions="Provision the generated persistence package from DATABASE.md.",
            )
        )
    for feature in tree.features:
        context = _context_for(tree, feature)
        own: list[Node] = []
        foundation: Node | None = None
        by_story: dict[int, list[SourceTask]] = {}
        setup: list[SourceTask] = []
        polish: list[SourceTask] = []
        story_numbers = [s.number for s in feature.stories]
        for task in feature.tasks:
            if task.story is not None and task.story in story_numbers:
                by_story.setdefault(task.story, []).append(task)
            elif re.search(r"setup|foundation", task.phase_title, re.IGNORECASE) or (
                not by_story and task.story is None
            ):
                setup.append(task)
            else:
                polish.append(task)
        if setup:
            foundation = Node(
                node_id=f"{feature.slug}-foundation",
                name=f"{feature.directory} foundation",
                feature=feature.slug,
                kind="foundation",
                source_tasks=tuple(t.local_id for t in setup),
                context=context,
            )
            own.append(foundation)
        if feature.stories:
            for story in feature.stories:
                node = Node(
                    node_id=f"{feature.slug}-us{story.number}",
                    name=f"{feature.directory} US{story.number}: {story.title}",
                    feature=feature.slug,
                    kind="story",
                    story=story.number,
                    source_tasks=tuple(t.local_id for t in by_story.get(story.number, ())),
                    context=context,
                )
                own.append(node)
        else:
            own.append(
                Node(
                    node_id=feature.slug,
                    name=feature.directory,
                    feature=feature.slug,
                    kind="story",
                    source_tasks=tuple(t.local_id for t in feature.tasks if t not in setup),
                    context=context,
                )
            )
        story_nodes = [n for n in own if n.kind == "story"]
        for node in story_nodes:
            if foundation is not None:
                node.depends.append(foundation.node_id)
            if database:
                node.depends.append("database")
        if foundation is not None and database:
            foundation.depends.append("database")
        # Declared story prerequisites from tasks.md (``US2 depends on US1``).
        for line in feature.tasks_text.splitlines():
            subject = _PHASE_STORY_RE.search(line) or re.search(r"\bUS(?P<num>\d+)\b", line)
            if subject is None:
                continue
            for dep in _STORY_DEP_RE.finditer(line[subject.end() :]):
                src = f"{feature.slug}-us{subject.group('num')}"
                dst = f"{feature.slug}-us{dep.group('num')}"
                node = next((n for n in story_nodes if n.node_id == src), None)
                if node is not None and dst != src and any(n.node_id == dst for n in story_nodes):
                    if dst not in node.depends:
                        node.depends.append(dst)
        if polish and feature.stories:
            polish_node = Node(
                node_id=f"{feature.slug}-polish",
                name=f"{feature.directory} polish",
                feature=feature.slug,
                kind="polish",
                source_tasks=tuple(t.local_id for t in polish),
                depends=[n.node_id for n in story_nodes],
                context=context,
            )
            own.append(polish_node)
            terminal[feature.slug] = [polish_node.node_id]
        else:
            terminal[feature.slug] = [n.node_id for n in story_nodes]
        task_owners = {task_id: node for node in own for task_id in node.source_tasks}
        for task in feature.tasks:
            owner = task_owners[task.local_id]
            for prerequisite in task.prerequisites:
                dependency = task_owners[prerequisite]
                if dependency is not owner and dependency.node_id not in owner.depends:
                    owner.depends.append(dependency.node_id)
        nodes.extend(own)
    by_directory = {f.directory: f.slug for f in tree.features}
    for feature in tree.features:
        for prerequisite in feature.prerequisites:
            upstream = terminal.get(by_directory[prerequisite], [])
            for node in nodes:
                if node.feature == feature.slug and node.kind in {"foundation", "story"}:
                    if node.kind == "story" and any(
                        n.node_id in node.depends and n.kind == "foundation" for n in nodes
                    ):
                        continue
                    node.depends.extend(d for d in upstream if d not in node.depends)
    if len(tree.features) > 1:
        nodes.append(
            Node(
                node_id="integration",
                name="Cross-feature integration",
                feature="",
                kind="integration",
                depends=[d for f in tree.features for d in terminal[f.slug]],
                context=tuple(
                    dict.fromkeys(name for f in tree.features for name in _context_for(tree, f))
                ),
            )
        )
    for node in nodes:
        node.instructions = node.instructions or _instructions(tree, node)
    return nodes


def _instructions(tree: SpecKitTree, node: Node) -> str:
    feature = next((f for f in tree.features if f.slug == node.feature), None)
    lines: list[str] = []
    if node.kind == "integration":
        lines.append(
            "Integrate the delivered features so they work together as one application. "
            "The Spec Kit sources in context are authoritative."
        )
    elif feature is not None:
        lines.append(
            f"Implement {node.name} from the Spec Kit sources for {feature.directory} in context. "
            "They are authoritative; do not edit them."
        )
        if node.story is not None:
            lines.append(f"Scope: User Story {node.story} only.")
        tasks = {t.local_id: t for t in feature.tasks}
        if node.source_tasks:
            lines.append("Source tasks (completion boxes are not evidence):")
            lines.extend(f"- {tid}: {tasks[tid].description}" for tid in node.source_tasks)
    if tree.constitution is not None:
        lines.append(f"Honor the constitution ({CONSTITUTION}) as governing constraints.")
    return "\n".join(lines)


def _phases(nodes: Sequence[Node]) -> dict[str, int]:
    by_id = {n.node_id: n for n in nodes}
    phase: dict[str, int] = {}

    def depth(node_id: str, trail: tuple[str, ...] = ()) -> int:
        if node_id in phase:
            return phase[node_id]
        if node_id in trail:
            return 1  # the graph owner reports the cycle
        node = by_id.get(node_id)
        deps = [d for d in (node.depends if node else ()) if d in by_id]
        value = 1 + max((depth(d, (*trail, node_id)) for d in deps), default=0)
        phase[node_id] = value
        return value

    for node in nodes:
        depth(node.node_id)
    return phase


def compute_manifest(
    project: str, nodes: Sequence[Node], *, historical_blocks: Mapping[str, int] | None = None
) -> str:
    """Order, verify and render nodes through the native graph owner."""
    from drydock.plan_graph import PlannedStory, compute_plan
    from drydock.plan_topology import render_manifest

    phases = _phases(nodes)
    historical_blocks = historical_blocks or {}
    stories = [
        PlannedStory(
            story_id=node.node_id,
            name=node.name,
            story_type="foundational" if node.kind in {"foundation", "database"} else "service",
            phase=phases[node.node_id],
            delivery_kind="integration" if node.kind in {"integration", "polish"} else "capability",
            acceptance_contract=True,
            implements="DATABASE.md" if node.kind == "database" else node.companion,
            depends=tuple(node.depends),
            stack=("python.md",),
            block=historical_blocks.get(node.node_id, 0),
            built=node.node_id in historical_blocks,
            fields={
                "instructions": node.instructions,
                "context": ", ".join(node.context),
            },
        )
        for node in nodes
    ]
    computation = compute_plan(stories, preserve_existing=bool(historical_blocks))
    if computation.fatal:
        raise SpecificationError(
            "Spec Kit work graph is inconsistent:\n  "
            + "\n  ".join(defect.rendered() for defect in computation.fatal)
        )
    return render_manifest(
        project,
        computation.stories,
        computation.blocks,
        updated=datetime.now(UTC).isoformat(timespec="seconds"),
        preamble={"source": "speckit"},
    )


# ── Interface ledger ───────────────────────────────────────────────────────────────

_ROUTE_RE = re.compile(r"""@\w+\.(?:get|post|put|patch|delete|route)\(\s*['"]([^'"]+)""")
_SUBCOMMAND_RE = re.compile(r"""add_parser\(\s*['"]([^'"]+)""")
_OPTION_RE = re.compile(r"""add_argument\(\s*['"](--?[\w-]+)""")
_TABLE_RE = re.compile(r"CREATE TABLE(?: IF NOT EXISTS)?\s+[\"`]?(\w+)", re.IGNORECASE)
_HTTP_RE = re.compile(r"^\s*(?:GET|POST|PUT|PATCH|DELETE)\s+/\S*", re.MULTILINE)


def code_names(code_dir: Path | None) -> dict[str, list[str]]:
    """Read interface names only (routes, CLI commands/options, tables) from existing code."""
    names: dict[str, list[str]] = {"routes": [], "commands": [], "options": [], "tables": []}
    if code_dir is None or not code_dir.is_dir():
        return names
    for path in sorted(code_dir.rglob("*")):
        if not path.is_file() or path.suffix not in {".py", ".sql"} or ".git" in path.parts:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for key, pattern in (
            ("routes", _ROUTE_RE),
            ("commands", _SUBCOMMAND_RE),
            ("options", _OPTION_RE),
            ("tables", _TABLE_RE),
        ):
            for match in pattern.finditer(text):
                if match.group(1) not in names[key]:
                    names[key].append(match.group(1))
    return names


def interface_ledger(
    tree: SpecKitTree, existing: Mapping[str, list[str]]
) -> dict[str, dict[str, object]]:
    """Per-feature ``provides``/``consumes``/``routes``/``description`` (refit catalog field set)."""
    ledger: dict[str, dict[str, object]] = {}
    for feature in tree.features:
        routes = [
            m.group(0).strip()
            for text in (
                feature.plan_text,
                *[tree.text(c, errors="replace") for c in feature.contracts],
            )
            for m in _HTTP_RE.finditer(text)
        ]
        title = feature.spec_text.splitlines()[0].lstrip("# ").strip() if feature.spec_text else ""
        ledger[feature.slug] = {
            "provides": [Path(c).name for c in feature.contracts],
            "consumes": [f.slug for f in tree.features if f.directory in feature.prerequisites],
            "routes": list(dict.fromkeys(routes)),
            "description": title,
            "existing": {k: list(v) for k, v in existing.items() if v},
            "source": "contracts/plan.md"
            if feature.contracts or routes
            else ("code" if any(existing.values()) else "unresolved"),
        }
    return ledger


# ── Questions ──────────────────────────────────────────────────────────────────────


def questions(
    tree: SpecKitTree, nodes: Sequence[Node], stack: Stack, *, database_missing: Iterable[str]
) -> list[dict[str, object]]:
    """Blocking DECISIONS records for clarification markers and missing technical decisions."""
    records: list[dict[str, object]] = []

    def add(qid: str, story: str, title: str, description: str, blueprint: str) -> None:
        records.append({
            "id": qid,
            "type": "text",
            "severity": "blocking",
            "origin": "speckit",
            "blueprint": blueprint,
            "story": story,
            "status": "open",
            "archived": False,
            "title": title,
            "description": description,
            "options": [],
            "system_choice": "",
        })

    def add_marker(item: Clarification, targets: Sequence[Node], key: str) -> None:
        for node in targets:
            add(
                f"speckit-{node.node_id}-{key}",
                node.node_id,
                item.text or "Clarification needed",
                f"[NEEDS CLARIFICATION] at {item.source}:{item.line}: {item.text}\n"
                "Answer it in the original Spec Kit source and reconcile the binding.",
                item.source,
            )

    for feature in tree.features:
        feature_nodes = [n for n in nodes if n.feature == feature.slug]
        for number, item in enumerate(feature.clarifications, start=1):
            targets = (
                [n for n in feature_nodes if n.story == item.story]
                if item.story is not None
                else feature_nodes
            )
            add_marker(item, targets, f"q{number}")
    for number, item in enumerate(tree.governing_clarifications, start=1):
        add_marker(item, nodes, f"constitution-q{number}")
    if stack.language is None:
        for node in nodes:
            add(
                f"speckit-{node.node_id}-language",
                node.node_id,
                "Implementation language",
                "No plan.md, constitution or Target configuration names the language. "
                "Declare it in plan.md (**Language/Version**) and reconcile the binding.",
                "plan.md",
            )
    for slug in database_missing:
        for node in nodes:
            if node.feature == slug or node.kind == "database":
                add(
                    f"speckit-{node.node_id}-data-model",
                    node.node_id,
                    "Data model",
                    "plan.md declares SQLite storage but the feature has no data-model.md. "
                    "Add data-model.md to the Spec Kit source and reconcile the binding.",
                    "data-model.md",
                )
    return records


def _write_questions(target_dir: Path, records: Sequence[Mapping[str, object]]) -> None:
    """Replace prior ``speckit`` Questions; keep every other record unchanged."""
    path = target_dir / "DECISIONS.json"
    prior: list[object] | None = None
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                prior = loaded
        except json.JSONDecodeError:
            pass
    kept = [r for r in prior or () if not (isinstance(r, dict) and r.get("origin") == "speckit")]
    updated = [*kept, *records]
    if updated != prior:
        path.write_text(json.dumps(updated, indent=2) + "\n", encoding="utf-8")


# ── Acceptance companions ──────────────────────────────────────────────────────────

_SCENARIO_ID_RE = re.compile(r"-us(?P<story>\d+)-s(?P<scenario>\d+)\b")


def _fenced(name: str, text: str) -> str:
    return f'<source path="{name}">\n{text.rstrip()}\n</source>'


def _rejected(name: str, text: str) -> str:
    """The candidate a retry corrects; marked apart from sources so it is never cited."""
    return f'<rejected path="{name}">\n{text.rstrip()}\n</rejected>'


def _scenarios_for(tree: SpecKitTree, node: Node) -> list[tuple[str, str]]:
    feature = next((f for f in tree.features if f.slug == node.feature), None)
    if feature is None:
        return []
    stories = [s for s in feature.stories if node.story in (None, s.number)]
    if node.kind != "story":
        return []
    return [
        (f"{node.node_id}-s{scenario.index}", scenario.text)
        for story in stories
        if node.story == story.number or (node.story is None and len(feature.stories) <= 1)
        for scenario in story.scenarios
    ]


def assemble_acceptance_prompt(
    body: str,
    tree: SpecKitTree,
    node: Node,
    *,
    ledger: Mapping[str, object],
    database_text: str | None,
    feedback: str | None,
) -> str:
    """Deterministic prompt: job block, then the original sources. Never the existing code."""
    scenarios = _scenarios_for(tree, node)
    feature = next((f for f in tree.features if f.slug == node.feature), None)
    obligations = [
        o for o in (feature.obligations if feature else ()) if o.local_id.startswith(("FR-", "SC-"))
    ]
    job = [
        "## Job",
        f"- Node: `{node.node_id}` ({node.kind}) — {node.name}",
        f"- Criterion id prefix: `{node.node_id}-`",
    ]
    if scenarios:
        job.append("- Source scenarios (one criterion each, with exactly this id):")
        job.extend(f"  - `{cid}`: {text}" for cid, text in scenarios)
    if obligations and node.kind in {"story", "polish"}:
        job.append(
            "- Feature obligations (cite the id in the Intent of a criterion that covers it):"
        )
        job.extend(f"  - `{o.local_id}`: {o.text}" for o in obligations)
    if node.source_tasks and feature is not None:
        tasks = {t.local_id: t for t in feature.tasks}
        job.append("- Source tasks bound to this node:")
        job.extend(f"  - `{t}`: {tasks[t].description}" for t in node.source_tasks)
    job.append("- Interface ledger (take every name from here; never guess one):")
    job.append("```json\n" + json.dumps(ledger, indent=2) + "\n```")
    if feedback:
        job.append("- Previous attempt was rejected. Correct exactly this:")
        job.append(feedback)
    sources: list[str] = []
    for name in node.context:
        if name in tree.inputs:
            sources.append(_fenced(name, tree.text(name, errors="replace")))
    if database_text:
        sources.append(_fenced("DATABASE.md", database_text))
    return "\n\n".join([body.rstrip(), "\n".join(job), "## Sources", *sources]) + "\n"


def _companion_header(tree: SpecKitTree, node: Node) -> str:
    lines = [
        f"# ACCEPTANCE: {node.name}",
        "",
        "<!-- Drydock-managed acceptance companion. Edit the original Spec Kit source. -->",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Node | `{node.node_id}` |",
        f"| Kind | {node.kind} |",
    ]
    if node.feature:
        lines.append(f"| Feature | `{node.feature}` |")
    if node.source_tasks:
        lines.append("| Source tasks | " + ", ".join(f"`{t}`" for t in node.source_tasks) + " |")
    lines.append("")
    lines.append("## Sources")
    lines.append("")
    lines.extend(f"- `{name}` sha256 `{tree.digests.get(name, '')[:16]}`" for name in node.context)
    scenarios = _scenarios_for(tree, node)
    if scenarios:
        lines += ["", "## Source Scenarios", ""]
        lines.extend(f"- `{cid}` — {text}" for cid, text in scenarios)
    return "\n".join(lines) + "\n"


def close_final_fence(text: str) -> tuple[str, list[str]]:
    """Close a code fence the reply left open at its end; the end is its only possible boundary."""
    open_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            open_fence = not open_fence
    if not open_fence:
        return text, []
    return text.rstrip("\n") + "\n```\n", ["closed an unterminated final code fence"]


def _extract_acceptance(text: str) -> str:
    """Keep the model's ``## Programmatic Acceptance`` (and ``## Database Interface``) sections."""
    keep: list[str] = []
    for heading in ("## Database Interface", "## Programmatic Acceptance"):
        start = text.find(heading)
        if start < 0:
            continue
        rest = text[start + len(heading) :]
        nxt = re.search(r"^##\s(?!#)", rest, re.MULTILINE)
        keep.append(heading + (rest[: nxt.start()] if nxt else rest).rstrip() + "\n")
    return "\n".join(keep)


class _ProofShape(ast.NodeTransformer):
    """Remove non-measuring padding when comparing executable acceptance."""

    def visit_Assert(self, node: ast.Assert) -> ast.Assert | None:
        from drydock.proof_integrity import _vacuous_assert_reason

        if isinstance(node.test, ast.Constant) or _vacuous_assert_reason(node):
            return None
        node.msg = None
        return self.generic_visit(node)

    def visit_Pass(self, node: ast.Pass) -> None:
        return None

    def visit_Expr(self, node: ast.Expr) -> ast.Expr | None:
        if isinstance(node.value, ast.Constant):
            return None
        return self.generic_visit(node)


def _proof_signature(syntax: ast.Module) -> str:
    """Identify a copied Python check independently of its prose, layout or inert padding."""
    return ast.dump(_ProofShape().visit(syntax), include_attributes=False)


def acceptance_defects(tree: SpecKitTree, node: Node, companion_text: str, path: Path) -> list[str]:
    from drydock.acceptance import (
        acceptance_checks_from_text,
        syntax_defect,
        uncalled_function_defect,
    )
    from drydock.database_contract import parse_database_interface
    from drydock.proof_integrity import analyze_proof

    defects: list[str] = []
    # The build reads this section from the committed companion; prose under it halts the
    # build, so it is rejected here while one correction call can still repair it.
    try:
        parse_database_interface(companion_text, source=path.name)
    except SpecificationError as exc:
        defects.append(str(exc))
    checks = acceptance_checks_from_text(companion_text, source=path.name, defects=defects)
    if not checks:
        defects.append("no runnable `## Programmatic Acceptance` criteria were written")
        return defects
    scenario_ids = {cid for cid, _ in _scenarios_for(tree, node)}
    ids = {check.check_id for check in checks}
    if missing := sorted(scenario_ids - ids):
        defects.append("missing criteria for source scenarios: " + ", ".join(missing))
    foreign = sorted(cid for cid in ids if not cid.startswith(f"{node.node_id}-"))
    if foreign:
        defects.append(f"criterion ids must start with `{node.node_id}-`: " + ", ".join(foreign))

    scenarios: set[str] = set()
    supplements: dict[str, str] = {}
    for check in checks:
        is_scenario = check.check_id in scenario_ids
        if reason := syntax_defect(check.code):
            defects.append(f"`{check.check_id}`: {reason}")
            continue
        # The rule `drydock plan verify` applies: a helper nothing calls is a defect here too.
        if reason := uncalled_function_defect(check.code):
            defects.append(f"`{check.check_id}`: {reason}")
            continue
        syntax = ast.parse(check.code)
        proof = check.code
        if scenario_ids and not is_scenario:
            # Imports alone can prove a package exists, but cannot supplement a source
            # scenario with an independently observable boundary or interaction.
            for statement in ast.walk(syntax):
                if isinstance(statement, ast.Assert) and isinstance(statement.test, ast.Constant):
                    statement.test = ast.Constant(value=True)
            excluded = (ast.Import, ast.ImportFrom)
            proof = ast.unparse(
                ast.Module(
                    body=[stmt for stmt in syntax.body if not isinstance(stmt, excluded)],
                    type_ignores=[],
                )
            )
        integrity = analyze_proof(proof)
        if not integrity.ok:
            defects.append(
                f"`{check.check_id}` has no effective proof: " + ", ".join(integrity.reasons)
            )
            continue
        signature = _proof_signature(syntax)
        if is_scenario:
            scenarios.add(signature)
        elif check.check_id.startswith(f"{node.node_id}-") and not re.search(
            r"-s\d+$", check.check_id
        ):
            supplements[check.check_id] = signature

    for check_id, signature in supplements.items():
        if signature in scenarios:
            defects.append(f"`{check_id}` duplicates a source scenario criterion")
    if not any(signature not in scenarios for signature in supplements.values()):
        defects.append(
            "missing distinct supplemental Drydock proof: add a runnable criterion for a "
            "source-supported boundary, error or interaction using a non-scenario id"
        )
    return defects


def author_acceptance(
    target: str,
    tree: SpecKitTree,
    node: Node,
    blueprint_dir: Path,
    *,
    ledger: Mapping[str, object],
    database_text: str | None,
    runner: RunnerFn,
    llm_provider: str | None,
    model: str | None,
    log_dir: Path | None,
    on_text: Callable[[str], None] | None,
    feedback: str | None = None,
) -> tuple[Path, list[str]]:
    """Write one companion. One retry carries the defects; residual defects are returned.

    ``feedback`` starts the first call as a correction of an existing companion."""
    from drydock.prompts import load_prompt

    prompt = load_prompt("speckit_accept")
    path = blueprint_dir / node.companion
    path.parent.mkdir(parents=True, exist_ok=True)
    header = _companion_header(tree, node)
    defects: list[str] = []
    for _attempt in range(2):
        text = assemble_acceptance_prompt(
            prompt.body, tree, node, ledger=ledger, database_text=database_text, feedback=feedback
        )
        if on_text is not None:
            on_text(f"speckit: authoring acceptance for {node.node_id}")
        result = runner(
            text,
            blueprint_dir,
            llm=llm_provider,
            model=model or prompt.model,
            command_name="speckit",
            parameters={"node": node.node_id},
            log_dir=log_dir,
            target=target,
        )
        output = str(getattr(result, "text", "") or "")
        if not getattr(result, "ok", True):
            defects = [f"acceptance authoring failed for {node.node_id}"]
            feedback = "The previous call failed. Return only the required sections."
            continue
        output, repaired = repair_acceptance_markers(output)
        output, closed = close_final_fence(output)
        repaired = [*repaired, *closed]
        if on_text is not None:
            for message in repaired:
                on_text(f"speckit: {node.node_id} {message}")
        companion = header + "\n" + _extract_acceptance(output)
        defects = acceptance_defects(tree, node, companion, path)
        path.write_text(companion, encoding="utf-8", newline="\n")
        if not defects:
            return path, []
        # The retry edits the rejected candidate: a fresh reply can regress what was correct.
        feedback = (
            "\n".join(f"  - {d}" for d in defects)
            + "\n- Return the rejected acceptance below with only those defects corrected; keep "
            "every other criterion unchanged.\n\n"
            + _rejected(node.companion, _extract_acceptance(output))
        )
    return path, defects


# ── Database normalization ─────────────────────────────────────────────────────────


def database_defects(text: str) -> tuple[str, ...]:
    from drydock.database_contract import database_contract_defects, validate_sqlite_schema

    defects = list(database_contract_defects(text))
    schema = text.split("## Access Patterns", 1)[0]
    # A stated constraint is an expression (`CHECK (...)`, `CHECK: ...`); a sentence denying
    # one ("declares no CHECK constraint") is the very wording the guard asks for.
    stated = r"^\|\s*([a-z_][a-z0-9_]*)\s*\|.*\bCHECK\s*[(:]"
    if checks := sorted({m.group(1) for m in re.finditer(stated, schema, re.M)}):
        defects.append(
            "DATABASE.md declares no CHECK constraints, but a Notes cell states one for "
            + ", ".join(f"`{name}`" for name in checks)
            + "; a column declares only its type, NOT NULL, PK, UNIQUE, REFERENCES and DEFAULT. "
            "Remove the CHECK text and any criterion asserting the store rejects a value; the "
            "calling story enforces value rules"
        )
    if not defects:
        try:
            if not validate_sqlite_schema(text):
                defects.append("DATABASE.md declares no SQLite tables")
        except SpecificationError as exc:
            defects.append(str(exc))
    return tuple(defects)


def _sqlite_repository_calls(code: str) -> tuple[str, ...]:
    """Return live repository calls through the generated SQLite fixture."""
    from drydock.proof_integrity import _live_block, analyze_proof

    tree = ast.parse(code)
    assertions = ast.Module(
        body=[stmt for stmt in tree.body if not isinstance(stmt, (ast.Import, ast.ImportFrom))],
        type_ignores=[],
    )
    if not analyze_proof(ast.unparse(assertions)).ok:
        return ()
    deferred = {
        node
        for definition in ast.walk(tree)
        if isinstance(definition, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda))
        for node in ast.walk(definition)
    }
    live = set(_live_block(tree.body, [])) - deferred
    fixtures = {"persistence.testing.db_session"}
    for node in live:
        if isinstance(node, ast.ImportFrom) and node.module == "persistence.testing":
            fixtures.update(
                alias.asname or alias.name for alias in node.names if alias.name == "db_session"
            )
        elif isinstance(node, ast.ImportFrom) and node.module == "persistence":
            fixtures.update(
                f"{alias.asname or alias.name}.db_session"
                for alias in node.names
                if alias.name == "testing"
            )
        elif isinstance(node, ast.Import):
            fixtures.update(
                f"{alias.asname}.db_session"
                for alias in node.names
                if alias.name == "persistence.testing" and alias.asname
            )

    calls = []
    for node in live:
        if not isinstance(node, ast.With):
            continue
        stores = {
            item.optional_vars.id
            for item in node.items
            if isinstance(item.optional_vars, ast.Name)
            and isinstance(item.context_expr, ast.Call)
            and ast.unparse(item.context_expr.func) in fixtures
        }
        if not stores:
            continue
        for statement in node.body:
            for use in ast.walk(statement):
                if (
                    isinstance(use, ast.Call)
                    and use in live
                    and isinstance(use.func, ast.Attribute)
                    and isinstance(use.func.value, ast.Attribute)
                    and isinstance(use.func.value.value, ast.Name)
                    and use.func.value.value.id in stores
                ):
                    calls.append(f"db.{use.func.value.attr}.{use.func.attr}(")
    return tuple(calls)


def _database_acceptance_defects(target: str, path: Path) -> tuple[str, ...]:
    """Reuse native readiness rules, then check scoped calls in the SQLite proof."""
    from drydock.acceptance import parse_programmatic_acceptance
    from drydock.plan_verify import (
        criteria_missing_reason,
        untested_operation_reason,
        untested_operations,
        verify,
    )

    try:
        checks = parse_programmatic_acceptance(path)
    except ValueError as exc:
        return (str(exc),)
    if not checks:
        return (criteria_missing_reason("database", path.name),)
    readiness = verify(target, path.parent.parent)
    if readiness.defects:
        return tuple(defect.rendered for defect in readiness.defects)
    calls = (call for check in checks for call in _sqlite_repository_calls(check.code))
    return tuple(
        untested_operation_reason(operation)
        for operation in untested_operations(path.read_text(encoding="utf-8"), calls)
    )


def normalize_database(
    target: str,
    tree: SpecKitTree,
    blueprint_dir: Path,
    *,
    runner: RunnerFn,
    llm_provider: str | None,
    model: str | None,
    log_dir: Path | None,
    on_text: Callable[[str], None] | None,
) -> Path:
    """Prepare ``DATABASE.md`` privately and require the database owner's readiness checks."""
    from drydock.prompts import load_prompt

    prompt = load_prompt("speckit_database")
    sources = []
    if tree.constitution is not None:
        sources.append(_fenced(CONSTITUTION, tree.constitution))
    for feature in tree.features:
        if feature.data_model_text:
            sources.append(
                _fenced(f"specs/{feature.directory}/data-model.md", feature.data_model_text)
            )
        for contract in feature.contracts:
            sources.append(_fenced(contract, tree.text(contract, errors="replace")))
    feedback = ""
    defects: tuple[str, ...] = ()
    path = blueprint_dir / "DATABASE.md"
    for _attempt in range(2):
        text = (
            prompt.body.rstrip()
            + "\n\n"
            + feedback
            + "## Sources\n\n"
            + "\n\n".join(sources)
            + "\n"
        )
        if on_text is not None:
            on_text("speckit: normalizing data models into DATABASE.md")
        result = runner(
            text,
            blueprint_dir,
            llm=llm_provider,
            model=model or prompt.model,
            command_name="speckit",
            parameters={"node": "database"},
            log_dir=log_dir,
            target=target,
        )
        output = str(getattr(result, "text", "") or "").strip()
        start = output.find("# DATABASE")
        candidate = (output[start:] if start >= 0 else output) + "\n"
        # Unambiguous delimiter defects are repaired, not spent on the single retry.
        candidate, repaired = repair_acceptance_markers(candidate)
        if on_text is not None:
            for message in repaired:
                on_text(f"speckit: DATABASE.md {message}")
        defects = (
            database_defects(candidate)
            if getattr(result, "ok", True)
            else ("database normalization agent failed",)
        )
        if not defects:
            path.write_text(candidate, encoding="utf-8", newline="\n")
            defects = _database_acceptance_defects(target, path)
            if not defects:
                return path
            path.unlink()
        # The retry edits the rejected candidate: a fresh reply can regress what was correct.
        feedback = (
            "## Previous attempt rejected\n\nThe database owner rejected the last DATABASE.md. "
            "Correct exactly these defects:\n"
            + "\n".join(f"- {d}" for d in defects)
            + "\n\n"
            + (
                "Return the rejected DATABASE.md below with only those defects corrected. "
                "Keep every other table, operation and acceptance block unchanged.\n\n"
                + _rejected("DATABASE.md", candidate)
                + "\n\n"
                if candidate.strip()
                else ""
            )
        )
    raise SpecificationError(
        "Spec Kit data models could not be normalized into DATABASE.md:\n  " + "\n  ".join(defects)
    )


# ── Coverage and report ────────────────────────────────────────────────────────────


def coverage(
    tree: SpecKitTree, nodes: Sequence[Node], blueprint_dir: Path, blocked: Mapping[str, list[str]]
) -> list[dict[str, object]]:
    """Disposition of every source obligation: automated, unresolved or unsupported."""
    from drydock.acceptance import acceptance_checks_from_file

    checks_by_node: dict[str, list[tuple[str, str]]] = {}
    for node in nodes:
        path = blueprint_dir / ("DATABASE.md" if node.kind == "database" else node.companion)
        if path.is_file():
            checks_by_node[node.node_id] = [
                (c.check_id, c.intent) for c in acceptance_checks_from_file(path, defects=None)
            ]
    rows: list[dict[str, object]] = []
    for feature in tree.features:
        feature_nodes = [n for n in nodes if n.feature == feature.slug]
        # A scenario criterion <node>-sN also realizes every FR-/SC- id its source scenario cites.
        scenario_text = {
            (story.number, scenario.index): scenario.text
            for story in feature.stories
            for scenario in story.scenarios
        }

        def cited_by_scenario(node: Node, check_id: str, local_id: str) -> bool:
            match = re.fullmatch(rf"{re.escape(node.node_id)}-s(\d+)", check_id)
            if not match or node.kind != "story":
                return False
            story = node.story
            if story is None and len(feature.stories) == 1:
                story = feature.stories[0].number
            text = scenario_text.get((story, int(match.group(1))), "")
            return bool(re.search(rf"\b{re.escape(local_id)}\b", text))

        for obligation in feature.obligations:
            realized: list[str] = []
            scenario = re.match(r"US(\d+)-S(\d+)$", obligation.local_id)
            for node in feature_nodes:
                for check_id, intent in checks_by_node.get(node.node_id, []):
                    if (
                        scenario
                        and check_id == f"{node.node_id}-s{scenario.group(2)}"
                        and (node.story == int(scenario.group(1)))
                    ):
                        realized.append(f"{node.node_id}#{check_id}")
                    elif not scenario and (
                        re.search(rf"\b{re.escape(obligation.local_id)}\b", intent)
                        or cited_by_scenario(node, check_id, obligation.local_id)
                    ):
                        realized.append(f"{node.node_id}#{check_id}")
            owners = obligation_owners(feature, feature_nodes, obligation)
            open_questions = [q for n in owners for q in blocked.get(n.node_id, [])]
            disposition = "automated" if realized else "unresolved"
            rows.append({
                "obligation": obligation.id,
                "source": obligation.source,
                "text": obligation.text,
                "disposition": disposition,
                "criteria": realized,
                "nodes": [n.node_id for n in owners],
                "questions": open_questions if disposition != "automated" else [],
            })
    return rows


def obligation_owners(
    feature: Feature, feature_nodes: Sequence[Node], obligation: Obligation
) -> list[Node]:
    """Nodes that must carry an obligation: its scenario story, its citing stories or tasks,
    otherwise every node of the feature."""
    work = [n for n in feature_nodes if n.kind != "database"] or list(feature_nodes)
    if scenario := re.match(r"US(\d+)-S\d+$", obligation.local_id):
        cited = [n for n in work if n.story == int(scenario.group(1))]
        return cited or work
    pattern = re.compile(rf"\b{re.escape(obligation.local_id)}\b")
    stories = {s.number for s in feature.stories if pattern.search(s.body)}
    tasks = {t.local_id for t in feature.tasks if pattern.search(t.description)}
    cited = [
        n
        for n in work
        if (n.story is not None and n.story in stories) or tasks.intersection(n.source_tasks)
    ]
    return cited or work


def ungated_owners(row: Mapping[str, object], blocked: Mapping[str, list[str]]) -> list[str]:
    """Owners of an unresolved obligation that no open Question blocks."""
    if row["disposition"] == "automated":
        return []
    return [n for n in row["nodes"] if not blocked.get(n)]  # type: ignore[union-attr]


def render_coverage(
    rows: Sequence[Mapping[str, object]],
    nodes: Sequence[Node],
    records: Sequence[Mapping[str, object]],
    defects: Mapping[str, list[str]],
) -> str:
    lines = ["# SPECKIT COVERAGE", "", "## Obligations", ""]
    lines.append("| Obligation | Disposition | Criteria |")
    lines.append("|---|---|---|")
    for row in rows:
        criteria = ", ".join(f"`{c}`" for c in row["criteria"]) or "—"  # type: ignore[union-attr]
        lines.append(f"| `{row['obligation']}` | {row['disposition']} | {criteria} |")
    lines += ["", "## Nodes", ""]
    for node in nodes:
        lines.append(f"- `{node.node_id}` ({node.kind}) — {node.name}")
        for defect in defects.get(node.node_id, []):
            lines.append(f"  - acceptance defect: {defect}")
    lines += ["", "## Open Questions", ""]
    if not records:
        lines.append("- None.")
    for record in records:
        lines.append(f"- `{record['id']}` ({record['story']}): {record['title']}")
    return "\n".join(lines) + "\n"


# ── Entry point ────────────────────────────────────────────────────────────────────


def load_index(target_dir: Path) -> dict[str, object] | None:
    path = target_dir / INDEX_FILENAME
    if not path.is_file():
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SpecificationError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(loaded, dict):
        raise SpecificationError(f"Invalid Spec Kit binding: {path}")
    return loaded


def speckit_root(target_dir: Path) -> Path | None:
    index = load_index(target_dir)
    return Path(str(index["root"])) if index and index.get("root") else None


def release_trials(target_dir: Path):
    """Return the bound tree's release exam, or ``None`` for a Target with no binding.

    A Spec Kit Target never runs ``analyze``, so no ``SEA_TRIALS.md`` exists. Its project-level
    obligations are the ``FR-`` and ``SC-`` items of every bound ``spec.md``: each becomes one
    required, blocking trial graded against the finished tree. The pinned tree is re-read so a
    Refit-accepted edit is graded, and a drifted tree is refused rather than graded.
    """
    from drydock.sea_trials import SeaTrial, SeaTrialsDocument

    root = speckit_root(target_dir)
    if root is None:
        return None
    check_pins(target_dir)
    tree = admit(root)
    trials = tuple(
        SeaTrial(
            criterion_id=obligation.id,
            title=f"{obligation.local_id} ({obligation.source})",
            trial_type="outcome" if obligation.local_id.startswith("SC-") else "behavioral",
            required=True,
            criterion=obligation.text,
            verification="evidence",
            testability="judgeable",
            consequence="blocks",
        )
        for feature in tree.features
        for obligation in feature.obligations
        if obligation.local_id.startswith(("FR-", "SC-"))
    )
    if not trials:
        raise SpecificationError(f"Spec Kit binding has no FR- or SC- obligations to grade: {root}")
    return SeaTrialsDocument(project=target_dir.name, trials=trials, questions=())


class SpecKitDrift(SpecificationError):
    """The external tree or its binding changed during a pinned operation."""


@dataclass(frozen=True)
class BuildPins:
    target_dir: Path
    root: Path
    digests: tuple[tuple[str, str], ...]
    revision: SourceRevision | None = None

    def verify(self) -> None:
        try:
            current = build_pins(self.target_dir)
        except (SpecificationError, OSError, UnicodeError):
            current = None
        try:
            drift = pin_drift(self.root, dict(self.digests))
        except (OSError, UnicodeError) as exc:
            drift = (str(exc),)
        if current != self:
            drift = (*drift, INDEX_FILENAME)
        if drift:
            raise SpecKitDrift(
                "Spec Kit sources changed since they were pinned:\n  "
                + "\n  ".join(drift[:20])
                + (
                    f"\n  Run: drydock refit {self.target_dir.name}"
                    if self.revision is not None
                    else "\n  Restore the pinned input files before retrying the build."
                )
            )


def build_pins(target_dir: Path) -> BuildPins | None:
    """Capture the binding once so an active Build cannot adopt replacement pins."""
    index = load_index(target_dir)
    if index is None:
        return None
    root, digests = index.get("root"), index.get("digests")
    if not isinstance(root, str) or not isinstance(digests, dict):
        raise SpecificationError(f"Invalid Spec Kit binding: {target_dir / INDEX_FILENAME}")
    revision = binding_revision(index.get(BINDING_REVISION))
    if revision is not None and (revision.raw_id or revision.source_id) != snapshot_id(digests):
        raise SpecificationError("Spec Kit revision does not match its pinned source inventory")
    return BuildPins(target_dir, Path(root), tuple(sorted(digests.items())), revision)


def check_pins(target_dir: Path) -> None:
    """Refuse Build when the live Spec Kit tree differs from the pinned digests."""
    pins = build_pins(target_dir)
    if pins is not None:
        pins.verify()


def binding_inventory(tree: SpecKitTree, nodes: Sequence[Node]) -> dict[str, object]:
    """Project non-executable feature, task and owner provenance into the binding."""
    return {
        "features": [
            {
                "id": f.slug,
                "directory": f.directory,
                "files": list(f.files) + list(f.contracts),
                "stories": [
                    {"number": s.number, "title": s.title, "priority": s.priority}
                    for s in f.stories
                ],
                "tasks": [
                    {
                        "id": f"{f.slug}/{t.local_id}",
                        "local_id": t.local_id,
                        "node": next(
                            (
                                n.node_id
                                for n in nodes
                                if t.local_id in n.source_tasks and n.feature == f.slug
                            ),
                            None,
                        ),
                        "upstream_checked": t.checked,
                        "description": t.description,
                        "depends": [f"{f.slug}/{task_id}" for task_id in t.prerequisites],
                    }
                    for t in f.tasks
                ],
                "prerequisites": list(f.prerequisites),
            }
            for f in tree.features
        ],
        "nodes": [
            {
                "id": n.node_id,
                "kind": n.kind,
                "feature": n.feature or None,
                "story": n.story,
                "implements": "DATABASE.md" if n.kind == "database" else n.companion,
                "context": list(n.context),
                "source_tasks": list(n.source_tasks),
                "depends": list(n.depends),
            }
            for n in nodes
        ],
    }


def _cover_obligations(
    target: str,
    tree: SpecKitTree,
    nodes: Sequence[Node],
    blueprint_dir: Path,
    rows: Sequence[Mapping[str, object]],
    blocked: Mapping[str, list[str]],
    acceptance_issues: Mapping[str, list[str]],
    **authoring: Any,
) -> bool:
    """Ask each owner once for criteria citing its uncovered obligations before any Question.

    A correction that introduces a defect is discarded; the prior companion and the coverage
    Question stand. Returns whether any companion changed."""
    missing: dict[str, list[Mapping[str, object]]] = {}
    for row in rows:
        for node_id in ungated_owners(row, blocked):
            missing.setdefault(node_id, []).append(row)
    changed = False
    for node in nodes:
        if node.node_id not in missing or node.node_id in acceptance_issues:
            continue
        path = blueprint_dir / node.companion
        if not path.is_file():
            continue
        prior = path.read_bytes()
        cited = "\n".join(
            f"  - `{str(row['obligation']).split('/')[-1]}`: {row['text']}"
            for row in missing[node.node_id]
        )
        feedback = (
            "  - These feature obligations have no criterion that cites them:\n"
            + cited
            + "\n- Add one runnable criterion for each, citing its id in the Intent. Return the "
            "acceptance below with those criteria added; keep every other criterion unchanged.\n\n"
            + _rejected(node.companion, _extract_acceptance(prior.decode("utf-8")))
        )
        _path, defects = author_acceptance(
            target, tree, node, blueprint_dir, feedback=feedback, **authoring
        )
        if defects:
            path.write_bytes(prior)
            continue
        changed = True
    return changed


def _verify_companions(
    target: str,
    target_dir: Path,
    tree: SpecKitTree,
    nodes: Sequence[Node],
    blueprint_dir: Path,
    acceptance_issues: dict[str, list[str]],
    **authoring: Any,
) -> None:
    """Hold every companion to ``drydock plan verify``; one correction call per defective owner.

    The correction edits the rejected companion. A correction that still fails verification, or
    that introduces an authoring defect, restores the prior companion and records the verify
    defects in ``acceptance_issues``, which become a blocking Question."""
    from drydock.plan_verify import verify

    def companion_defects() -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for defect in verify(target, target_dir).defects:
            found.setdefault(defect.filename, []).append(defect.rendered)
        return found

    found = companion_defects()
    for node in nodes:
        if node.kind == "database" or node.node_id in acceptance_issues:
            continue
        defects = found.get(node.companion)
        path = blueprint_dir / node.companion
        if not defects or not path.is_file():
            continue
        prior = path.read_bytes()
        feedback = (
            "\n".join(f"  - {d}" for d in defects)
            + "\n- `drydock plan verify` rejected these criteria. Return the acceptance below with "
            "only those defects corrected; keep every other criterion unchanged.\n\n"
            + _rejected(node.companion, _extract_acceptance(prior.decode("utf-8")))
        )
        _path, authoring_defects = author_acceptance(
            target, tree, node, blueprint_dir, feedback=feedback, **authoring
        )
        residual = authoring_defects or companion_defects().get(node.companion, [])
        if residual:
            path.write_bytes(prior)
            acceptance_issues[node.node_id] = defects


def prepare_integration(
    target: str,
    target_dir: Path,
    tree: SpecKitTree,
    *,
    configured_language: str | None,
    code_dir: Path | None,
    existing_names: Mapping[str, list[str]],
    runner: RunnerFn | None = None,
    llm_provider: str | None = None,
    model: str | None = None,
    log_dir: Path | None = None,
    on_text: Callable[[str], None] | None = None,
) -> SpecKitResult:
    """Derive initial artifacts in a caller-owned private Target staging directory."""
    from drydock.llm import run_prompt
    from drydock.technology_stack import StackEntry, write

    run = runner if runner is not None else run_prompt
    blueprint_dir = target_dir / "blueprint"
    stack = resolve_stack(tree, configured_language)
    if stack.language is not None and stack.language not in SUPPORTED_LANGUAGES:
        raise SpecificationError(
            f"unsupported: language {stack.language!r}; drydock speckit supports Python"
        )
    if stack.storage not in SUPPORTED_STORAGE:
        raise SpecificationError(
            f"unsupported: storage {stack.storage!r}; drydock speckit supports none or SQLite"
        )
    database = stack.storage == "sqlite"
    if database and code_dir is not None:
        raise SpecificationError(
            "unsupported: an existing application with a database schema; "
            "--code is supported only without SQLite storage"
        )
    database_missing = [
        f.slug
        for f in tree.features
        if database
        and _normalize_storage(f.technical.get("storage", "")) == "sqlite"
        and not f.data_model_text
    ]

    nodes = derive_nodes(tree, database=database)
    # Verify the graph before any model call: an inconsistent graph spends nothing.
    manifest_text = compute_manifest(target, nodes)
    records = questions(tree, nodes, stack, database_missing=database_missing)
    blocked: dict[str, list[str]] = {}
    for record in records:
        blocked.setdefault(str(record["story"]), []).append(str(record["id"]))

    blueprint_dir.mkdir(parents=True, exist_ok=True)
    if stack.language is not None:
        entries = [StackEntry("Python", "python.md")]
        if database:
            entries.append(StackEntry("SQLite", "sqlite.md"))
        write(target_dir, entries, approved=datetime.now(UTC).date().isoformat())
    database_text: str | None = None
    if database and not database_missing:
        database_text = normalize_database(
            target,
            tree,
            blueprint_dir,
            runner=run,
            llm_provider=llm_provider,
            model=model,
            log_dir=log_dir,
            on_text=on_text,
        ).read_text(encoding="utf-8")

    ledger = interface_ledger(tree, existing_names)
    companions: list[Path] = []
    acceptance_issues: dict[str, list[str]] = {}
    for node in nodes:
        if node.kind == "database":
            continue
        node_ledger = ledger.get(node.feature) if node.feature else ledger
        path, defects = author_acceptance(
            target,
            tree,
            node,
            blueprint_dir,
            ledger=node_ledger or {},
            database_text=database_text,
            runner=run,
            llm_provider=llm_provider,
            model=model,
            log_dir=log_dir,
            on_text=on_text,
        )
        companions.append(path)
        if defects:
            acceptance_issues[node.node_id] = defects

    # Verification reads the Manifest's stories and the Technology Stack written above.
    (target_dir / "MANIFEST.md").write_text(manifest_text, encoding="utf-8", newline="\n")
    _verify_companions(
        target,
        target_dir,
        tree,
        nodes,
        blueprint_dir,
        acceptance_issues,
        ledger=ledger,
        database_text=database_text,
        runner=run,
        llm_provider=llm_provider,
        model=model,
        log_dir=log_dir,
        on_text=on_text,
    )
    rows = coverage(tree, nodes, blueprint_dir, blocked)
    if _cover_obligations(
        target,
        tree,
        nodes,
        blueprint_dir,
        rows,
        blocked,
        acceptance_issues,
        ledger=ledger,
        database_text=database_text,
        runner=run,
        llm_provider=llm_provider,
        model=model,
        log_dir=log_dir,
        on_text=on_text,
    ):
        rows = coverage(tree, nodes, blueprint_dir, blocked)
    unresolved = tuple(str(r["obligation"]) for r in rows if r["disposition"] != "automated")
    # Required unresolved obligations block readiness of the nodes that own them.
    for row in rows:
        for node_id in ungated_owners(row, blocked):
            qid = f"speckit-{node_id}-uncovered-{str(row['obligation']).split('/')[-1].lower()}"
            records.append({
                "id": qid,
                "type": "text",
                "severity": "blocking",
                "origin": "speckit",
                "blueprint": str(row["source"]),
                "story": node_id,
                "status": "open",
                "archived": False,
                "title": f"Uncovered obligation {row['obligation']}",
                "description": (
                    f"{row['obligation']} has no runnable criterion: {row['text']}\n"
                    "Clarify it in the original Spec Kit source and reconcile the binding."
                ),
                "options": [],
                "system_choice": "",
            })
            row["questions"].append(qid)  # type: ignore[union-attr]
    for node_id, defects in acceptance_issues.items():
        records.append({
            "id": f"speckit-{node_id}-acceptance",
            "type": "text",
            "severity": "blocking",
            "origin": "speckit",
            "blueprint": f"{COMPANION_DIR}/{node_id}.md",
            "story": node_id,
            "status": "open",
            "archived": False,
            "title": "Acceptance could not be authored",
            "description": "; ".join(defects)
            + "\nResolve the acceptance defect and reconcile the binding.",
            "options": [],
            "system_choice": "",
        })

    manifest_path = target_dir / "MANIFEST.md"
    manifest_path.write_text(manifest_text, encoding="utf-8", newline="\n")
    _write_questions(target_dir, records)
    from drydock.question_gates import synchronize_manifest_question_gates

    synchronize_manifest_question_gates(manifest_path, blueprint_dir, retire_tooling=False)

    index = {
        "schema_version": SCHEMA_VERSION,
        "format": "spec-kit",
        "root": str(tree.root),
        "code": str(code_dir.resolve()) if code_dir is not None else None,
        "pinned_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "digests": dict(sorted(tree.digests.items())),
        "stack": {
            "language": stack.language,
            "storage": stack.storage,
            "source": stack.language_source,
        },
        **binding_inventory(tree, nodes),
        "ledger": ledger,
        "obligations": rows,
        "questions": [str(r["id"]) for r in records],
    }
    if (
        stack.language == "python"
        and (not database or (blueprint_dir / "DATABASE.md").is_file())
        and all(path.is_file() for path in companions)
    ):
        index[BINDING_REVISION] = register_initial_owners(target_dir, tree, nodes).payload()
    index_path = target_dir / INDEX_FILENAME
    index_path.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    coverage_path = target_dir / COVERAGE_FILENAME
    coverage_path.write_text(
        render_coverage(rows, nodes, records, acceptance_issues), encoding="utf-8"
    )
    return SpecKitResult(
        target_dir=target_dir,
        manifest=manifest_path,
        index=index_path,
        coverage=coverage_path,
        companions=tuple(companions),
        questions=len(records),
        nodes=len(nodes),
        unresolved=unresolved,
    )


def project_description(tree: SpecKitTree) -> str:
    """One-line project description from the features' ``spec.md`` titles."""
    titles: list[str] = []
    for feature in tree.features:
        for line in feature.spec_text.splitlines():
            if line.startswith("# "):
                title = re.sub(r"^Feature Specification:\s*", "", line[2:].strip(), flags=re.I)
                if title:
                    titles.append(title)
                break
    return "; ".join(titles)


def _require_unbound(target: str, target_dir: Path) -> None:
    index = target_dir / INDEX_FILENAME
    if index.exists() or index.is_symlink():
        raise SpecificationError(
            f"Target {target} already has a Spec Kit binding in {INDEX_FILENAME}. "
            "Use the bound sources to reconcile existing work."
        )


def _seed_destination(code_dir: Path | None, build_dir: Path | None) -> Path | None:
    if code_dir is None or build_dir is None:
        return None
    if build_dir.is_symlink():
        raise SpecificationError(f"--code build directory is a symbolic link: {build_dir}")
    if build_dir.resolve() == code_dir.resolve():
        return None
    if build_dir.exists() and (not build_dir.is_dir() or any(build_dir.iterdir())):
        raise SpecificationError(
            f"build directory {build_dir} already holds an application; "
            "--code seeds only an empty build directory"
        )
    for parent in build_dir.absolute().parents:
        if parent.exists():
            if not parent.is_dir():
                raise SpecificationError(
                    f"--code build directory has a non-directory parent: {parent}"
                )
            break
    return build_dir


def _file_image(path: Path) -> tuple[bytes, int] | None:
    if path.is_symlink():
        raise SpecificationError(f"Spec Kit output cannot replace a symbolic link: {path}")
    try:
        return path.read_bytes(), S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise SpecificationError(f"Cannot read Spec Kit output preimage {path}: {exc}") from exc


def _write_image(path: Path, image: tuple[bytes, int]) -> None:
    data, permissions = image
    stream = NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.chmod(permissions)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _make_output_directory(directory: Path, created: list[Path]) -> None:
    if directory.is_symlink():
        raise SpecificationError(f"Spec Kit output directory is a symbolic link: {directory}")
    if directory.is_dir():
        return
    _make_output_directory(directory.parent, created)
    directory.mkdir()
    created.append(directory)


def verify_source_inventory(root: Path, digests: Mapping[str, str], *, operation: str) -> None:
    try:
        drift = pin_drift(root, digests)
    except (OSError, UnicodeError) as exc:
        drift = (str(exc),)
    if drift:
        raise SpecKitDrift(
            f"Spec Kit sources changed during {operation}:\n  " + "\n  ".join(drift[:20])
        )


def _verify_intake_sources(tree: SpecKitTree) -> None:
    verify_source_inventory(tree.root, tree.digests, operation="initial intake")


def _publish_initial_integration(
    target_dir: Path,
    prepared: Path,
    tree: SpecKitTree,
    previous: Mapping[Path, tuple[bytes, int] | None],
    paths: Sequence[Path],
    seed: Path | None,
    destination: Path | None,
) -> tuple[Path, ...]:
    """Publish the executable Manifest last. Reverse all owned writes on failure."""
    for path in paths:
        if _file_image(target_dir / path) != previous.get(path):
            raise SpecificationError(f"Spec Kit output changed during preparation: {path}")
    _verify_intake_sources(tree)

    created: list[Path] = []
    installed: list[tuple[Path, tuple[bytes, int]]] = []
    seed_installed = False
    destination_mode = (
        S_IMODE(destination.stat().st_mode)
        if destination is not None and destination.exists()
        else None
    )
    try:
        if seed is not None and destination is not None:
            _make_output_directory(destination.parent, created)
            with TemporaryDirectory(prefix=".drydock-speckit-", dir=destination.parent) as staging:
                sibling_seed = Path(staging) / "application"
                shutil.copytree(seed, sibling_seed, symlinks=True)
                if destination_mode is not None:
                    sibling_seed.chmod(destination_mode)
                sibling_seed.rename(destination)
                seed_installed = True
        for path in paths:
            if path == Path("MANIFEST.md"):
                _verify_intake_sources(tree)
            live = target_dir / path
            _make_output_directory(live.parent, created)
            before = previous.get(path)
            if _file_image(live) != before:
                raise SpecificationError(f"Spec Kit output changed during publication: {path}")
            image = _file_image(prepared / path)
            assert image is not None
            if before is not None:
                image = (image[0], before[1])
            if image == before:
                continue
            _write_image(live, image)
            installed.append((path, image))
    except BaseException:
        from contextlib import suppress

        for path, after in reversed(installed):
            live = target_dir / path
            before = previous.get(path)
            if live.is_symlink() or _file_image(live) != after:
                continue
            if before is None:
                live.unlink()
            else:
                _write_image(live, before)
        if seed_installed and destination is not None:
            shutil.rmtree(destination)
            if destination_mode is not None:
                destination.mkdir(mode=destination_mode)
                destination.chmod(destination_mode)
        for directory in reversed(created):
            with suppress(OSError):
                directory.rmdir()
        raise
    return tuple(path for path, _ in installed)


def _validate_intake_paths(target_dir: Path, tree: SpecKitTree, destination: Path | None) -> None:
    target_root = target_dir.resolve()
    for output in (target_dir, target_dir / "blueprint", target_dir / "blueprint" / COMPANION_DIR):
        resolved = output.resolve()
        if (
            resolved.is_relative_to(tree.root)
            or not resolved.is_relative_to(target_root)
            or output.is_symlink()
        ):
            raise SpecificationError(f"Spec Kit output directory overlaps another owner: {output}")
    if destination is not None and (
        destination.resolve().is_relative_to(tree.root)
        or tree.root.is_relative_to(destination.resolve())
        or target_root.is_relative_to(destination.resolve())
        or destination.resolve().is_relative_to(target_root)
    ):
        raise SpecificationError("--code build directory overlaps the Spec Kit tree or the Target")

    output_roots = (target_root,) if destination is None else (target_root, destination.resolve())
    if any(
        (tree.root / name).resolve().is_relative_to(output)
        for name in tree.inputs
        for output in output_roots
    ):
        raise SpecificationError("An admitted Spec Kit source resolves inside an intake output")


def integrate(
    target: str,
    target_dir: Path,
    root: Path,
    *,
    code_dir: Path | None = None,
    build_dir: Path | None = None,
    runner: RunnerFn | None = None,
    llm_provider: str | None = None,
    model: str | None = None,
    log_dir: Path | None = None,
    on_text: Callable[[str], None] | None = None,
) -> SpecKitResult:
    """Capture inputs, prepare privately, and activate one initial Target binding."""
    from contextlib import suppress

    from drydock.refit_transaction import target_lock
    from drydock.target_git import commit_evidence_paths, is_repo
    from drydock.technology_stack import declared_language, path_for

    _require_unbound(target, target_dir)
    if code_dir is not None and not code_dir.is_dir():
        raise SpecificationError(f"--code directory not found: {code_dir}")
    destination = _seed_destination(code_dir, build_dir)
    _require_no_native_owners(target_dir)
    try:
        tree = admit(root)
    except (OSError, UnicodeError) as exc:
        raise SpecificationError(f"Cannot capture Spec Kit source files: {exc}") from exc
    _validate_intake_paths(target_dir, tree, destination)

    owned = {
        Path(name)
        for name in (
            "MANIFEST.md",
            INDEX_FILENAME,
            COVERAGE_FILENAME,
            "DECISIONS.json",
            "METADATA.md",
            "blueprint/DATABASE.md",
            path_for(target_dir).name,
        )
    }
    companion_directory = target_dir / "blueprint" / COMPANION_DIR
    owned.update(path.relative_to(target_dir) for path in companion_directory.glob("*.md"))
    previous = {path: _file_image(target_dir / path) for path in owned}
    with TemporaryDirectory(prefix="drydock-speckit-") as directory:
        temporary = Path(directory)
        private_target = temporary / "target"
        private_target.mkdir()
        decisions = Path("DECISIONS.json")
        if (before := previous[decisions]) is not None:
            (private_target / decisions).write_bytes(before[0])
        metadata = Path("METADATA.md")
        if (before := previous[metadata]) is not None:
            (private_target / metadata).write_bytes(before[0])
        seed = None
        if destination is not None and code_dir is not None:
            seed = temporary / "application"
            shutil.copytree(
                code_dir,
                seed,
                ignore=shutil.ignore_patterns(".git", "__pycache__", ".venv", "node_modules"),
            )
        result = prepare_integration(
            target,
            private_target,
            tree,
            configured_language=declared_language(target_dir),
            code_dir=code_dir,
            existing_names=code_names(seed or code_dir),
            runner=runner,
            llm_provider=llm_provider,
            model=model,
            log_dir=log_dir,
            on_text=on_text,
        )
        if (description := project_description(tree)) and (private_target / metadata).is_file():
            from drydock.metadata import set_field

            set_field(private_target / metadata, "short_description", description)
        paths = [
            path.relative_to(private_target)
            for path in (
                result.coverage,
                private_target / decisions,
                private_target / metadata,
                path_for(private_target),
                private_target / "blueprint/DATABASE.md",
                *result.companions,
            )
            if path.is_file()
        ]
        paths.extend((Path(INDEX_FILENAME), Path("MANIFEST.md")))
        refit_directory = target_dir / "refit"
        remove_empty_lock_directory = (
            not refit_directory.exists() and not (target_dir / ".git").is_dir()
        )
        try:
            _validate_intake_paths(target_dir, tree, destination)
            with target_lock(target_dir):
                _require_unbound(target, target_dir)
                _seed_destination(code_dir, build_dir)
                _require_no_native_owners(target_dir)
                published = _publish_initial_integration(
                    target_dir, private_target, tree, previous, paths, seed, destination
                )
                if is_repo(target_dir):
                    commit_evidence_paths(
                        target_dir,
                        [path.as_posix() for path in published],
                        "Integrate Spec Kit inputs",
                    )
        except OSError as exc:
            raise SpecificationError(f"Spec Kit initial publication failed: {exc}") from exc
        finally:
            if remove_empty_lock_directory:
                with suppress(OSError):
                    refit_directory.rmdir()
        return replace(
            result,
            target_dir=target_dir,
            manifest=target_dir / result.manifest.relative_to(private_target),
            index=target_dir / result.index.relative_to(private_target),
            coverage=target_dir / result.coverage.relative_to(private_target),
            companions=tuple(
                target_dir / path.relative_to(private_target) for path in result.companions
            ),
        )
