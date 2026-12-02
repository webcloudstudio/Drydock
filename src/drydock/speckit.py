"""``drydock speckit`` — integrate a Spec Kit tree as a Target's Blueprint.

The Spec Kit tree stays in place and remains the source of truth. This module admits it, pins
every admitted file by digest, turns ``[NEEDS CLARIFICATION]`` markers into blocking Questions,
derives the Manifest through the native graph owner, authors per-node acceptance companions and
writes the adapter index and coverage report. It never writes to the Spec Kit tree.

Deterministic parsing, graph derivation and coverage are pure functions; the two model calls
(acceptance and database normalization) go through an injected ``runner``.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from drydock.errors import SpecificationError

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
_NATIVE_FILES = ("ARCHITECTURE.md",)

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


def _digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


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


def parse_tasks(tasks_text: str) -> tuple[SourceTask, ...]:
    phases = list(_PHASE_RE.finditer(tasks_text))
    tasks: list[SourceTask] = []
    for match in _TASK_RE.finditer(tasks_text):
        phase = next((p for p in reversed(phases) if p.start() < match.start()), None)
        phase_num = int(phase.group("num")) if phase else 0
        phase_title = phase.group("title") if phase else ""
        rest = match.group("rest")
        story_match = _TASK_STORY_RE.search(rest) or (
            _PHASE_STORY_RE.search(phase_title) if phase_title else None
        )
        description = re.sub(r"\[(?:P|US\d+)\]\s*", "", rest).strip()
        tasks.append(
            SourceTask(
                local_id=match.group("id"),
                description=description,
                phase=phase_num,
                phase_title=phase_title,
                story=int(story_match.group("num")) if story_match else None,
                checked=match.group("done") != " ",
            )
        )
    return tuple(tasks)


def _clarifications(
    feature: str, source: str, text: str, stories: Sequence[UserStory]
) -> list[Clarification]:
    found = []
    for match in _CLARIFY_RE.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        story = None
        if source.endswith("spec.md"):
            owner = [s for s in stories if s.line <= line]
            if owner:
                end_line = owner[-1].line + owner[-1].body.count("\n")
                if line <= end_line:
                    story = owner[-1].number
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


def _native_documents(blueprint_dir: Path) -> list[str]:
    if not blueprint_dir.is_dir():
        return []
    return sorted(
        path.name
        for path in blueprint_dir.iterdir()
        if path.is_file() and (path.name.startswith(_NATIVE_PREFIXES) or path.name in _NATIVE_FILES)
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
    digests: dict[str, str] = {}
    constitution_path = root / CONSTITUTION
    constitution = None
    if constitution_path.is_file():
        constitution = constitution_path.read_text(encoding="utf-8")
        digests[CONSTITUTION] = _digest(constitution_path)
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
            digests[rel] = _digest(root / rel)
        slug = _slug(directory)
        if slug in slugs:
            raise SpecificationError(
                f"feature directories {slugs[slug]!r} and {directory!r} share identity {slug!r}"
            )
        slugs[slug] = directory

        def read(name: str, _base: Path = base) -> str:
            path = _base / name
            return path.read_text(encoding="utf-8") if path.is_file() else ""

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
    governing = _clarifications("", CONSTITUTION, constitution or "", ())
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
        for name, text in (
            ("spec.md", spec_text),
            ("plan.md", plan_text),
            ("tasks.md", tasks_text),
            ("data-model.md", str(item["data_model"])),
        ):
            clarifications.extend(_clarifications(slug, f"specs/{directory}/{name}", text, stories))
        clarifications.extend(
            Clarification(slug, g.source, g.line, g.text, None) for g in governing
        )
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
                tasks=parse_tasks(tasks_text),
                technical=parse_technical_context(plan_text),
                prerequisites=_prerequisites(
                    (spec_text, plan_text, tasks_text), directory, directories
                ),
            )
        )
    return SpecKitTree(
        root=root, constitution=constitution, features=tuple(features), digests=digests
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
        if polish:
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


def compute_manifest(project: str, nodes: Sequence[Node]) -> str:
    """Order, verify and render nodes through the native graph owner."""
    from drydock.plan_graph import PlannedStory, compute_plan
    from drydock.plan_topology import render_manifest

    phases = _phases(nodes)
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
            fields={
                "instructions": node.instructions,
                "context": ", ".join(node.context),
            },
        )
        for node in nodes
    ]
    computation = compute_plan(stories)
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
                *[
                    (tree.root / c).read_text(encoding="utf-8", errors="replace")
                    for c in feature.contracts
                ],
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

    for feature in tree.features:
        feature_nodes = [n for n in nodes if n.feature == feature.slug]
        for number, item in enumerate(feature.clarifications, start=1):
            if item.story is not None:
                targets = [n for n in feature_nodes if n.story == item.story]
            else:
                targets = feature_nodes
            for node in targets:
                add(
                    f"speckit-{node.node_id}-q{number}",
                    node.node_id,
                    item.text or "Clarification needed",
                    f"[NEEDS CLARIFICATION] at {item.source}:{item.line}: {item.text}\n"
                    "Answer it in the Spec Kit source, then re-run drydock speckit.",
                    item.source,
                )
    if stack.language is None:
        for node in nodes:
            add(
                f"speckit-{node.node_id}-language",
                node.node_id,
                "Implementation language",
                "No plan.md, constitution or Target configuration names the language. "
                "Declare it in plan.md (**Language/Version**), then re-run drydock speckit.",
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
                    "Add data-model.md, then re-run drydock speckit.",
                    "data-model.md",
                )
    return records


def _write_questions(target_dir: Path, records: Sequence[Mapping[str, object]]) -> None:
    """Replace prior ``speckit`` Questions; keep every other record unchanged."""
    path = target_dir / "DECISIONS.json"
    prior: list[object] = []
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            prior = loaded if isinstance(loaded, list) else []
        except json.JSONDecodeError:
            prior = []
    kept = [r for r in prior if not (isinstance(r, dict) and r.get("origin") == "speckit")]
    path.write_text(json.dumps([*kept, *records], indent=2) + "\n", encoding="utf-8")


# ── Acceptance companions ──────────────────────────────────────────────────────────

_SCENARIO_ID_RE = re.compile(r"-us(?P<story>\d+)-s(?P<scenario>\d+)\b")


def _fenced(name: str, text: str) -> str:
    return f'<source path="{name}">\n{text.rstrip()}\n</source>'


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
        path = tree.root / name
        if path.is_file():
            sources.append(_fenced(name, path.read_text(encoding="utf-8", errors="replace")))
    if database_text:
        sources.append(_fenced("DATABASE.md", database_text))
    return "\n\n".join([body.rstrip(), "\n".join(job), "## Sources", *sources]) + "\n"


def _companion_header(tree: SpecKitTree, node: Node) -> str:
    lines = [
        f"# ACCEPTANCE: {node.name}",
        "",
        "<!-- Machine-owned by drydock speckit. Regenerated on every run; do not edit. -->",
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


def acceptance_defects(tree: SpecKitTree, node: Node, companion_text: str, path: Path) -> list[str]:
    from drydock.acceptance import acceptance_checks_from_text

    defects: list[str] = []
    checks = acceptance_checks_from_text(companion_text, source=path.name, defects=defects)
    if not checks:
        defects.append("no runnable `## Programmatic Acceptance` criteria were written")
        return defects
    ids = {check.check_id for check in checks}
    missing = [cid for cid, _ in _scenarios_for(tree, node) if cid not in ids]
    if missing:
        defects.append("missing criteria for source scenarios: " + ", ".join(missing))
    foreign = [cid for cid in ids if not cid.startswith(f"{node.node_id}-")]
    if foreign:
        defects.append(f"criterion ids must start with `{node.node_id}-`: " + ", ".join(foreign))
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
) -> tuple[Path, list[str]]:
    """Write one companion. One retry carries the defects; residual defects are returned."""
    from drydock.prompts import load_prompt

    prompt = load_prompt("speckit_accept")
    path = blueprint_dir / node.companion
    path.parent.mkdir(parents=True, exist_ok=True)
    header = _companion_header(tree, node)
    feedback: str | None = None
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
        companion = header + "\n" + _extract_acceptance(output)
        defects = acceptance_defects(tree, node, companion, path)
        path.write_text(companion, encoding="utf-8", newline="\n")
        if not defects:
            return path, []
        feedback = "\n".join(f"  - {d}" for d in defects)
    return path, defects


# ── Database normalization ─────────────────────────────────────────────────────────


def database_defects(text: str) -> tuple[str, ...]:
    from drydock.database_contract import database_contract_defects, validate_sqlite_schema

    defects = list(database_contract_defects(text))
    if not defects:
        try:
            validate_sqlite_schema(text)
        except SpecificationError as exc:
            defects.append(str(exc))
    return tuple(defects)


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
    """Write ``DATABASE.md`` from the data models; refuse when it fails the database owner."""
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
            sources.append(
                _fenced(
                    contract, (tree.root / contract).read_text(encoding="utf-8", errors="replace")
                )
            )
    feedback = ""
    defects: tuple[str, ...] = ()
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
        defects = database_defects(candidate)
        if not defects:
            path = blueprint_dir / "DATABASE.md"
            path.write_text(candidate, encoding="utf-8", newline="\n")
            return path
        feedback = (
            "## Previous attempt rejected\n\nThe database owner rejected the last DATABASE.md. "
            "Correct exactly these defects:\n" + "\n".join(f"- {d}" for d in defects) + "\n\n"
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
                    elif not scenario and re.search(
                        rf"\b{re.escape(obligation.local_id)}\b", intent
                    ):
                        realized.append(f"{node.node_id}#{check_id}")
            open_questions = [q for n in feature_nodes for q in blocked.get(n.node_id, [])]
            disposition = "automated" if realized else "unresolved"
            rows.append({
                "obligation": obligation.id,
                "source": obligation.source,
                "text": obligation.text,
                "disposition": disposition,
                "criteria": realized,
                "nodes": [n.node_id for n in feature_nodes],
                "questions": open_questions if disposition != "automated" else [],
            })
    return rows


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


class SpecKitDrift(SpecificationError):
    """The external tree or its binding changed during a pinned operation."""


@dataclass(frozen=True)
class BuildPins:
    target_dir: Path
    root: Path
    digests: tuple[tuple[str, str], ...]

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
                + "\n  Restore the pinned input files before retrying the build."
            )


def build_pins(target_dir: Path) -> BuildPins | None:
    """Capture the binding once so an active Build cannot adopt replacement pins."""
    index = load_index(target_dir)
    if index is None:
        return None
    root, digests = index.get("root"), index.get("digests")
    if not isinstance(root, str) or not isinstance(digests, dict):
        raise SpecificationError(f"Invalid Spec Kit binding: {target_dir / INDEX_FILENAME}")
    return BuildPins(target_dir, Path(root), tuple(sorted(digests.items())))


def check_pins(target_dir: Path) -> None:
    """Refuse Build when the live Spec Kit tree differs from the pinned digests."""
    pins = build_pins(target_dir)
    if pins is not None:
        pins.verify()


def _seed_build_tree(code_dir: Path, build_dir: Path) -> None:
    if build_dir.exists() and any(build_dir.iterdir()):
        if build_dir.resolve() == code_dir.resolve():
            return
        raise SpecificationError(
            f"build directory {build_dir} already holds an application; "
            "--code seeds only an empty build directory"
        )
    shutil.copytree(
        code_dir,
        build_dir,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns(".git", "__pycache__", ".venv", "node_modules"),
    )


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
    """Configure, pin, ask, plan, accept and report. Never writes to ``root``."""
    from drydock.llm import run_prompt
    from drydock.technology_stack import StackEntry, declared_language, write

    run = runner if runner is not None else run_prompt
    blueprint_dir = target_dir / "blueprint"
    native = _native_documents(blueprint_dir)
    if native:
        raise SpecificationError(
            "Target already holds native Blueprint documents ("
            + ", ".join(native)
            + "); a Target is either Spec Kit or native. Use a fresh Target: drydock init <Target>"
        )
    if code_dir is not None and not code_dir.is_dir():
        raise SpecificationError(f"--code directory not found: {code_dir}")
    tree = admit(root)
    stack = resolve_stack(tree, declared_language(target_dir))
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
    companion_root = blueprint_dir / COMPANION_DIR
    if companion_root.is_dir():
        shutil.rmtree(companion_root)
    if stack.language is not None:
        entries = [StackEntry("Python", "python.md")]
        if database:
            entries.append(StackEntry("SQLite", "sqlite.md"))
        write(target_dir, entries, approved=datetime.now(UTC).date().isoformat())
    if code_dir is not None and build_dir is not None:
        _seed_build_tree(code_dir, build_dir)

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

    ledger = interface_ledger(tree, code_names(code_dir))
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

    rows = coverage(tree, nodes, blueprint_dir, blocked)
    unresolved = tuple(str(r["obligation"]) for r in rows if r["disposition"] != "automated")
    # Required unresolved obligations block readiness of the nodes that own them.
    for row in rows:
        if row["disposition"] == "automated" or row["questions"]:
            continue
        for node_id in row["nodes"]:  # type: ignore[union-attr]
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
                    "Clarify it in the Spec Kit source, then re-run drydock speckit."
                ),
                "options": [],
                "system_choice": "",
            })
            break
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
            "description": "; ".join(defects) + "\nRe-run drydock speckit.",
            "options": [],
            "system_choice": "",
        })

    manifest_path = target_dir / "MANIFEST.md"
    manifest_path.write_text(manifest_text, encoding="utf-8", newline="\n")
    _write_questions(target_dir, records)
    from drydock.question_gates import synchronize_manifest_question_gates

    synchronize_manifest_question_gates(manifest_path, blueprint_dir)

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
        "ledger": ledger,
        "obligations": rows,
        "questions": [str(r["id"]) for r in records],
    }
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
