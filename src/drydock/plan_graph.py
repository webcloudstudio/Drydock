"""Deterministic planning core — the thirteen non-model jobs of ``drydock plan``.

`plan` performs seventeen distinct jobs; only four require a model. This module owns the
deterministic remainder so they never occupy the planning prompt's context window:

| Job | Owner |
|---|---|
| Relationships — ``depends``, ``provides``, ``consumes`` | Model (declared) |
| Actual topology — the story dependency graph | Model (declared) |
| High-level topology — phases | Model (declared) |
| Programmatic Acceptance | Model (authored) |
| Verification of all the above | This module |
| Block grouping | This module |
| Ordering and Manifest serialization | This module |

The division of labour is **authorship versus verification**, not semantics versus arithmetic.
The model decides everything requiring judgment and states what each story requires and provides;
this module proves the result is internally consistent and refuses it otherwise. A contradiction
becomes a deterministic defect with a precise message instead of a shape failure.

The model reviews source semantics and declares relationships. Python validates consistency and
computes the schedule; the model never assigns computed positions or groups.
"""

from __future__ import annotations

import heapq
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace

#: The Manifest is a list of stories; ``type`` is the only variation.
#:
#: ``foundational`` — foundation and scaffolding; runs early because work depends on it.
#: ``service``      — everything that does work; ordered by declared prerequisites.
#: ``feature``      — an assembly story: acceptance plus assembly and intent, no implementation
#:                    instructions; runs after its members.
#:
#: Foundation status derives from the dependency graph, not from a filename prefix: the rule is
#: *build the foundation that is needed*, not *build all foundation first*. There is no fourth
#: type — a "foundational service" is foundational to whatever depends on it, which the edges
#: already state more precisely than a label could.
STORY_TYPES = ("foundational", "service", "feature")

#: Delivery kind, emitted by Analyze in the Story Realization Map.
DELIVERY_KINDS = ("capability", "integration", "migration", "test harness")

#: A story's relationship to a stack file, not a position in build order. A builder story
#: receives the full stack file; a consumer story receives the interface (compact) view.
STACK_MODES = ("builder", "consumer")

_DEFAULT_TYPE = "service"
_DEFAULT_KIND = "capability"


@dataclass(frozen=True)
class GraphDefect:
    """One deterministic, precisely located inconsistency in a declared plan."""

    code: str
    story_id: str
    message: str
    fatal: bool = True

    def rendered(self) -> str:
        where = f"{self.story_id}: " if self.story_id else ""
        return f"{where}{self.message}"


@dataclass(frozen=True)
class PlannedStory:
    """One Manifest node. Every attribute is orthogonal and deterministic.

    | Attribute | Values |
    |---|---|
    | Type | ``foundational``, ``service``, ``feature`` |
    | Delivery kind | ``capability``, ``integration``, ``migration``, ``test harness`` |
    | Acceptance contract | Flag; the story has real acceptance to honor |
    | Stack | Stack files, each attached in ``builder`` or ``consumer`` mode |

    Type is separate from stack: a ``service`` may be a backend provider or a screen, so the
    no-cross-stack guardrail — which operates on stack — is unaffected.
    """

    story_id: str
    name: str = ""
    story_type: str = _DEFAULT_TYPE
    phase: int = 1
    delivery_kind: str = _DEFAULT_KIND
    acceptance_contract: bool = False
    implements: str = ""
    depends: tuple[str, ...] = ()
    provides: tuple[str, ...] = ()
    consumes: tuple[str, ...] = ()
    stack: tuple[str, ...] = ()
    #: Estimated single-build-pass cost in tokens; 0 when unmeasured.
    size_tokens: int = 0
    #: Whether the measured cost exceeds the single-build-pass target. A marker, never a refusal:
    #: an irreducible specification makes every story over target by construction, and those
    #: stories build.
    over_target: bool = False
    #: Assigned by :func:`assign_stack_modes`; never authored by the model.
    stack_mode: str = ""
    #: Assigned by :func:`group_blocks`; ephemeral, Manifest-only, regenerated every run.
    block: int = 0
    fields: Mapping[str, str] = field(default_factory=dict)
    #: Existing build lifecycle; initial declarations default to untouched work.
    state: str = "pending"
    #: The story has build evidence: it ran before, so a reset reopens it in its own block.
    built: bool = False

    @property
    def is_feature(self) -> bool:
        return self.story_type == "feature"

    @property
    def stack_signature(self) -> tuple[str, ...]:
        return tuple(sorted(self.stack))


# ── Verification ────────────────────────────────────────────────────────────────────


def _index(stories: Sequence[PlannedStory]) -> dict[str, PlannedStory]:
    return {story.story_id: story for story in stories}


def find_cycle(stories: Sequence[PlannedStory]) -> tuple[str, ...]:
    """Return one dependency cycle as an ordered id tuple, or ``()`` when acyclic."""
    known = _index(stories)
    WHITE, GRAY, BLACK = 0, 1, 2
    color = dict.fromkeys(known, WHITE)
    stack: list[str] = []

    def visit(node: str) -> tuple[str, ...]:
        color[node] = GRAY
        stack.append(node)
        for nxt in known[node].depends:
            if nxt not in color:
                continue
            if color[nxt] == GRAY:
                return tuple(stack[stack.index(nxt) :]) + (nxt,)
            if color[nxt] == WHITE:
                found = visit(nxt)
                if found:
                    return found
        color[node] = BLACK
        stack.pop()
        return ()

    for node in known:
        if color[node] == WHITE:
            found = visit(node)
            if found:
                return found
    return ()


def specification_names(implements: str) -> tuple[str, ...]:
    """Every file an ``implements:`` value names; more than one is a declaration defect.

    The value is split, not trusted as one filename: a comma list read whole names a file that
    can never be authored, and Stage 2 then rejects every batch that reaches it.
    """
    return tuple(part for part in re.split(r"[,\s]+", implements.strip()) if part)


_TICKET_NAME_RE = re.compile(r"^changes/TICKET-\d{3,}-(.+)\.md$")


def folded_database_split(names: Sequence[str]) -> bool:
    """True for a Refit story folding AC-less ``DATABASE.md`` split tickets into one sibling.

    Refit splits a schema-plus-behavior request into ``TICKET-NNN-<slug>-DATABASE.md`` and one
    behavior ticket ``TICKET-MMM-<slug>-<Owner>.md``; the AC-less DATABASE ticket cannot close
    its own story, so one story implements both (``refit._fold_database_split_stories``).
    """
    stems = [match.group(1) for name in names if (match := _TICKET_NAME_RE.match(name))]
    if len(names) < 2 or len(stems) != len(names):
        return False
    database = [stem for stem in stems if stem.endswith("-DATABASE")]
    behavior = [stem for stem in stems if not stem.endswith("-DATABASE")]
    if len(behavior) != 1:
        return False
    slugs = {stem[: -len("-DATABASE")] for stem in database}
    return len(slugs) == 1 and behavior[0].startswith(next(iter(slugs)) + "-")


def verify_graph(stories: Sequence[PlannedStory]) -> tuple[GraphDefect, ...]:
    """Prove a declared plan is internally consistent.

    Checks, in order: unique ids, resolvable edges, no self-edge, acyclicity, exactly one
    governed specification per story and one owning story per specification, a non-empty
    runnable frontier, feature assembly membership, and the two-topology agreement between
    the declared phases and the declared dependency graph.
    """
    defects: list[GraphDefect] = []
    known = _index(stories)

    seen: set[str] = set()
    for story in stories:
        if not story.story_id:
            defects.append(GraphDefect("missing-id", "", "story declares no id"))
        elif story.story_id in seen:
            defects.append(
                GraphDefect("duplicate-id", story.story_id, "duplicate story id in the plan")
            )
        seen.add(story.story_id)
        if story.story_type not in STORY_TYPES:
            defects.append(
                GraphDefect(
                    "unknown-type",
                    story.story_id,
                    f"unknown story type {story.story_type!r}; "
                    f"expected one of {', '.join(STORY_TYPES)}",
                )
            )
        if story.delivery_kind and story.delivery_kind not in DELIVERY_KINDS:
            defects.append(
                GraphDefect(
                    "unknown-kind",
                    story.story_id,
                    f"unknown delivery kind {story.delivery_kind!r}; "
                    f"expected one of {', '.join(DELIVERY_KINDS)}",
                )
            )

    for story in stories:
        for dep in story.depends:
            if dep == story.story_id:
                defects.append(GraphDefect("self-edge", story.story_id, "story depends on itself"))
            elif dep not in known:
                defects.append(
                    GraphDefect("unknown-edge", story.story_id, f"depends on unknown id {dep!r}")
                )

    cycle = find_cycle(stories)
    if cycle:
        defects.append(GraphDefect("cycle", "", "dependency cycle: " + " -> ".join(cycle)))

    owners: dict[str, list[str]] = {}
    for story in stories:
        names = specification_names(story.implements)
        if not names:
            defects.append(
                GraphDefect(
                    "no-specification",
                    story.story_id,
                    "story implements no governed specification; "
                    "exactly one specification per story",
                )
            )
            continue
        if len(names) > 1 and not folded_database_split(names):
            defects.append(
                GraphDefect(
                    "multi-specification",
                    story.story_id,
                    f"implements lists {len(names)} specifications ({', '.join(names)}); "
                    "exactly one specification per story",
                )
            )
        for name in names:
            owners.setdefault(name, []).append(story.story_id)
    for spec, claimants in sorted(owners.items()):
        if len(claimants) > 1:
            defects.append(
                GraphDefect(
                    "shared-specification",
                    "",
                    f"{spec} is implemented by {len(claimants)} stories "
                    f"({', '.join(claimants)}); exactly one owning story per specification",
                )
            )

    if stories and not any(not story.depends for story in stories):
        defects.append(
            GraphDefect(
                "empty-frontier",
                "",
                "no story has an empty depends: — the initial runnable frontier is empty "
                "and the build cannot start",
            )
        )

    for story in stories:
        if story.is_feature and not story.depends:
            defects.append(
                GraphDefect(
                    "feature-without-members",
                    story.story_id,
                    "a feature is an assembly story: it depends on its member stories and "
                    "runs after them",
                )
            )

    defects.extend(verify_two_topologies(stories))
    defects.extend(interface_dependency_defects(stories))
    return tuple(defects)


def interface_dependency_defects(stories: Sequence[PlannedStory]) -> tuple[GraphDefect, ...]:
    """A declared product interface must be delivered through a prerequisite path.

    Compare exact interface names only. External inputs without a declared provider remain
    legal; no prose, filename or domain heuristic invents edges. A story may use its own
    interface, and any reachable provider satisfies an interface with several providers.
    """
    known = _index(stories)
    providers: dict[str, set[str]] = {}
    for story in stories:
        for interface in story.provides:
            providers.setdefault(interface, set()).add(story.story_id)
    defects = []
    for story in stories:
        reachable = {story.story_id}
        pending = list(story.depends)
        while pending:
            dependency = pending.pop()
            if dependency in reachable or dependency not in known:
                continue
            reachable.add(dependency)
            pending.extend(known[dependency].depends)
        for interface in dict.fromkeys(story.consumes):
            owners = providers.get(interface, set())
            if owners and not owners & reachable:
                defects.append(
                    GraphDefect(
                        "interface-dependency",
                        story.story_id,
                        f"consumes {interface!r}, provided by {', '.join(sorted(owners))}, "
                        "without a depends path to a provider; declare the prerequisite before "
                        "grouping or correct the interface ownership",
                    )
                )
    return tuple(defects)


def verify_two_topologies(stories: Sequence[PlannedStory]) -> tuple[GraphDefect, ...]:
    """Require the high-level topology (phases) and the actual topology (edges) to agree.

    A story in phase 2 cannot depend on a story in phase 3. This is a real, silent, common
    failure, free to detect here and impossible for a model to reliably self-audit across a
    hundred stories. It is available only because both topologies are authored explicitly.
    """
    known = _index(stories)
    defects: list[GraphDefect] = []
    for story in stories:
        for dep in story.depends:
            upstream = known.get(dep)
            if upstream is None:
                continue
            if upstream.phase > story.phase:
                defects.append(
                    GraphDefect(
                        "phase-inversion",
                        story.story_id,
                        f"is phase {story.phase} but depends on {dep!r} in phase "
                        f"{upstream.phase}; the high-level topology (phases) and the actual "
                        "topology (edges) must agree",
                    )
                )
    return tuple(defects)


# ── Ordering ────────────────────────────────────────────────────────────────────────


def order_stories(stories: Sequence[PlannedStory]) -> tuple[PlannedStory, ...]:
    """Return the stories in deterministic build order.

    A stable topological sort keyed by ``(phase, declaration index)``: the declared high-level
    topology sequences the work, the declared edges constrain it, and the authored order breaks
    every remaining tie. Ordering is computed here, never authored — the model has not computed
    the order and must not reason about a position within it.

    Requires an acyclic graph with resolvable edges; call :func:`verify_graph` first.
    """
    position = {story.story_id: index for index, story in enumerate(stories)}
    known = _index(stories)
    indegree = {
        story.story_id: sum(1 for dep in story.depends if dep in known) for story in stories
    }
    dependents: dict[str, list[str]] = {story.story_id: [] for story in stories}
    for story in stories:
        for dep in story.depends:
            if dep in known:
                dependents[dep].append(story.story_id)

    ready: list[tuple[int, int, str]] = [
        (known[sid].phase, position[sid], sid) for sid, degree in indegree.items() if degree == 0
    ]
    heapq.heapify(ready)
    ordered: list[PlannedStory] = []
    while ready:
        _, _, story_id = heapq.heappop(ready)
        ordered.append(known[story_id])
        for nxt in dependents[story_id]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                heapq.heappush(ready, (known[nxt].phase, position[nxt], nxt))
    if len(ordered) != len(stories):
        remaining = sorted(set(known) - {story.story_id for story in ordered})
        raise ValueError(f"plan graph is not orderable; unresolved: {', '.join(remaining)}")
    return tuple(ordered)


# ── Builder and consumer mode ───────────────────────────────────────────────────────


def assign_stack_modes(
    ordered: Sequence[PlannedStory],
    *,
    guidance_stacks: frozenset[str] = frozenset(),
) -> tuple[tuple[PlannedStory, ...], tuple[GraphDefect, ...]]:
    """Assign each story's stack mode from first use in the computed order.

    The model authors the foundational story that stands a stack up — recognizing that
    something must establish the web server, and making it a node, is judgment. Python assigns
    the flag: by definition the first story using a stack is its builder and later ones are
    consumers. Ordering is build-order-global, as compact substitution already is — not
    per-block, not phase-based.

    Disagreement is a defect signal, not a tie to break. A story requiring a stack to be stood
    up carries that edge, so topology puts the founding story first and the first user *is* the
    builder. The two answers diverge only when an edge or a foundational story is missing; if
    the first user of a stack is not a ``foundational`` story, that is reported. The cost of
    being wrong is asymmetric — consumer-when-it-should-be-builder starves the build agent,
    while builder-when-it-should-be-consumer merely costs tokens — so ambiguity defaults to
    builder.
    """
    seen: set[str] = set()
    defects: list[GraphDefect] = []
    assigned: list[PlannedStory] = []
    for story in ordered:
        builds = [name for name in story.stack if name not in seen and name not in guidance_stacks]
        for name in builds:
            seen.add(name)
            if story.story_type != "foundational":
                defects.append(
                    GraphDefect(
                        "unfounded-stack",
                        story.story_id,
                        f"is the first user of stack file {name!r} but is a "
                        f"{story.story_type} story; the story that stands a stack up is "
                        "foundational, or an edge to the founding story is missing",
                        fatal=False,
                    )
                )
        mode = "builder" if (builds or not story.stack) else "consumer"
        assigned.append(replace(story, stack_mode=mode))
    return tuple(assigned), tuple(defects)


# ── Blocks ──────────────────────────────────────────────────────────────────────────

#: The single-build-pass **target**: roughly what one build agent implements and verifies in one
#: pass — its specification plus stack files in, a working diff and passing assertions out.
#: Measurable in tokens before anything runs, which is why it replaces an effort threshold.
#:
#: **This is a target, not a gate.** Nothing here refuses, splits away, or downgrades work for
#: exceeding it. Some specifications are irreducible: a language definition that is 50,000 tokens
#: of normative text is one indivisible input, and every story implementing against it exceeds the
#: target by construction and still builds. The target exists so the Commander can *see* cost
#: before spending it — over-target work is marked, reported, and built.
#:
#: This constant is a standalone fallback so the module stays free of Drydock imports. Callers
#: pass the configured target — ``plan_stack.story_budget_tokens()``, resolving
#: the model's ``prompt_target_tokens`` — so this value matters only to a direct caller that
#: supplies nothing. It mirrors ``build.PROMPT_TARGET_TOKENS``.
DEFAULT_BLOCK_TARGET_TOKENS = 70_000

#: Retained spelling of the same value. The old name implied a budget that could be exceeded only
#: by overspending; it is a target.
DEFAULT_BLOCK_BUDGET_TOKENS = DEFAULT_BLOCK_TARGET_TOKENS
DEFAULT_BLOCK_LIMIT_TOKENS = 120_000
#: Least shared context, in tokens, that justifies merging a story into a block. Ranking merges by
#: savings alone makes any overlap above zero worth taking, so two stories sharing nothing but a
#: compacted language file merge for a few hundred tokens — a saving nobody can spend, bought by
#: widening the context one model call must hold. Below the floor the packer declines and each
#: story is built alone.
#:
#: A standalone fallback, like the budgets above: callers pass the configured value, resolving
#: ``config.DEFAULT_BLOCK_MIN_SAVINGS``, and this matters only to a caller that supplies nothing.
DEFAULT_BLOCK_MIN_SAVINGS = 1_000


@dataclass(frozen=True)
class Block:
    """A set of stories optimized for context.

    Blocks are an optimization output, not a taxonomy: ephemeral, Manifest-only, regenerated
    every run, and computed here. UI stories group together whether or not they belong to the
    same Agile feature. Context economy comes from blocks, not from feature grouping.

    - **Hard:** one topology type, phase, and screen/non-screen work kind per block; dependency
      correctness; the configured absolute assembled-cost limit
    - **Soft:** aim to amortize stack-file cost across the stories that fit one build pass

    The preferred target is advisory only for an irreducible single story. Compatible stories
    share the union of their stack and context files, each counted once.
    """

    number: int
    story_type: str
    phase: int
    stack: tuple[str, ...]
    story_ids: tuple[str, ...]
    size_tokens: int = 0
    #: Whether an irreducible single-story block exceeds the preferred target.
    over_target: bool = False


def _work_kind(story: PlannedStory) -> str:
    return "screen" if story.implements.startswith("SCREEN-") else "non-screen"


def _partition_key(story: PlannedStory) -> tuple[int, str, str]:
    # Language initialization must finish before deterministic persistence emission.
    if story.fields.get("initializes_language") == "yes":
        return (story.phase, story.story_type, story.story_id)
    return (story.phase, story.story_type, _work_kind(story))


def _ticket_core(story: PlannedStory) -> str | None:
    match = re.match(r"^(.+)_refit_\d{3}\.md$", story.implements or "")
    return match.group(1) if match else None


def group_blocks(
    ordered: Sequence[PlannedStory],
    *,
    target_tokens: int = DEFAULT_BLOCK_TARGET_TOKENS,
    limit_tokens: int = DEFAULT_BLOCK_LIMIT_TOKENS,
    min_savings: int = DEFAULT_BLOCK_MIN_SAVINGS,
    block_size_fn: Callable[[Sequence[PlannedStory]], int] | None = None,
    preserve_existing: bool = False,
) -> tuple[tuple[PlannedStory, ...], tuple[Block, ...]]:
    """Optimize blocks from the dependency frontier using deduplicated assembled cost.

    Phase, topology type, and screen/non-screen work kind are hard boundaries. Stack sets are
    deliberately not: a block receives their union and pays for shared files once. Selection is
    deterministic by shared-context savings, incremental cost, then declaration order.

    Only stories ready before this block starts may merge. A dependency is a delivery gate,
    not work to assume finished inside the same agent call. A merge that does not pay is declined
    on its arithmetic, which is why ``min_savings`` exists: a merge saving less than that buys
    nothing and widens the context one model call must hold, so it is no merge at all.

    Assembled token cost bounds independent ready work. The number of acceptance criteria
    a block owes is not a reason to split it.

    ``preserve_existing`` retains every block containing non-pending or previously built work
    as an indivisible dependency barrier: a reopened story keeps its block. Only blocks of
    never-built pending stories are regrouped; new numbers follow the retained numbers already
    scheduled and fill any unused numbers before them. The graph remains whole so prerequisites
    still constrain grouping.
    """
    if block_size_fn is None:

        def sum_story_sizes(stories: Sequence[PlannedStory]) -> int:
            return sum(story.size_tokens for story in stories)

        block_size_fn = sum_story_sizes

    declaration = {story.story_id: index for index, story in enumerate(ordered)}
    known = _index(ordered)
    remaining = set(known)
    completed: set[str] = set()
    blocks: list[Block] = []
    stamped: list[PlannedStory] = []
    # A started block is an execution/evidence unit. Freeze the entire group, including any
    # still-pending members, rather than moving work out from under a resumable build.
    # A reopened story is the same graph node with a new status: it keeps its block too, so a
    # wholly reopened block never moves and leaves a gap. Only never-built stories are regrouped.
    frozen_numbers = {
        story.block
        for story in ordered
        if preserve_existing and (story.state != "pending" or story.built)
    } - {0}
    frozen = {story.story_id: story.block for story in ordered if story.block in frozen_numbers}
    next_number = 1

    def ready_to_schedule(sid: str) -> bool:
        members = (
            [item for item in ordered if item.block == frozen[sid]]
            if sid in frozen
            else [known[sid]]
        )
        internal = {item.story_id for item in members}
        return all(
            dep in completed or dep in internal or dep not in known
            for item in members
            for dep in item.depends
        )

    while remaining:
        ready = [known[sid] for sid in remaining if ready_to_schedule(sid)]
        if not ready:
            raise ValueError("plan graph has no ready dependency frontier")
        seed = min(ready, key=lambda story: (story.phase, declaration[story.story_id]))
        if seed.story_id in frozen:
            members = tuple(story for story in ordered if story.block == seed.block)
            member_ids = tuple(story.story_id for story in members)
            blocks.append(
                Block(
                    number=seed.block,
                    story_type=seed.story_type,
                    phase=seed.phase,
                    stack=tuple(dict.fromkeys(name for story in members for name in story.stack)),
                    story_ids=member_ids,
                    size_tokens=max(0, block_size_fn(members)),
                )
            )
            stamped.extend(members)
            remaining.difference_update(member_ids)
            completed.update(member_ids)
            next_number = max(next_number, seed.block + 1)
            continue
        current = [seed]
        current_ids = {seed.story_id}
        key = _partition_key(seed)
        current_size = max(0, block_size_fn(current))
        if limit_tokens and current_size > limit_tokens:
            raise ValueError(
                f"{seed.story_id}: irreducible build block costs about {current_size:,} tokens "
                f"against the {limit_tokens:,}-token absolute limit"
            )

        while True:
            candidates = [
                known[sid]
                for sid in remaining - current_ids
                if sid not in frozen
                and _partition_key(known[sid]) == key
                and all(dep in completed or dep not in known for dep in known[sid].depends)
            ]
            # Queued REFIT tickets on one Core build in one step regardless of savings: their
            # AC are judged together, so contradictory ones cannot supersede each other.
            cores = {_ticket_core(story) for story in current} - {None}
            forced = sorted(
                (c for c in candidates if _ticket_core(c) in cores),
                key=lambda story: declaration[story.story_id],
            )
            if forced:
                candidate = forced[0]
                combined = max(0, block_size_fn((*current, candidate)))
                if limit_tokens and combined > limit_tokens:
                    raise ValueError(
                        f"{candidate.story_id}: tickets queued on one Blueprint cost about "
                        f"{combined:,} tokens against the {limit_tokens:,}-token absolute limit"
                    )
                current.append(candidate)
                current_ids.add(candidate.story_id)
                current_size = combined
                continue
            ranked: list[tuple[int, int, int, PlannedStory, int]] = []
            for candidate in candidates:
                combined = max(0, block_size_fn((*current, candidate)))
                if limit_tokens and combined > limit_tokens:
                    continue
                alone = max(0, block_size_fn((candidate,)))
                incremental = combined - current_size
                savings = current_size + alone - combined
                # A merge that shares almost nothing is not an optimization. Declining it here
                # rather than ranking it last keeps a cheap near-zero overlap from beating a
                # genuinely shared candidate on the savings key.
                if savings < min_savings:
                    continue
                ranked.append((
                    -savings,
                    incremental,
                    declaration[candidate.story_id],
                    candidate,
                    combined,
                ))
            if not ranked:
                break
            _, _, _, candidate, combined = min(ranked, key=lambda item: item[:3])
            # A multi-story block remains at the preferred target. An irreducible seed between
            # target and limit is valid but cannot absorb additional stories.
            if target_tokens and combined > target_tokens:
                break
            current.append(candidate)
            current_ids.add(candidate.story_id)
            current_size = combined

        # Frozen blocks keep their numbers, and work scheduled after one follows it. Work ready
        # before any frozen block fills the low numbers, so a reset first block leaves no gap.
        while next_number in frozen_numbers:
            next_number += 1
        number = next_number
        next_number += 1
        union_stack = tuple(dict.fromkeys(name for story in current for name in story.stack))
        blocks.append(
            Block(
                number=number,
                story_type=current[0].story_type,
                phase=current[0].phase,
                stack=union_stack,
                story_ids=tuple(story.story_id for story in current),
                size_tokens=current_size,
                over_target=bool(target_tokens) and current_size > target_tokens,
            )
        )
        stamped.extend(replace(story, block=number) for story in current)
        remaining.difference_update(current_ids)
        completed.update(current_ids)
    return tuple(stamped), tuple(blocks)


# ── Pipeline ────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PlanComputation:
    """The complete deterministic result of Zone C over one declared plan."""

    stories: tuple[PlannedStory, ...]
    blocks: tuple[Block, ...]
    defects: tuple[GraphDefect, ...]

    @property
    def fatal(self) -> tuple[GraphDefect, ...]:
        return tuple(defect for defect in self.defects if defect.fatal)

    @property
    def warnings(self) -> tuple[GraphDefect, ...]:
        return tuple(defect for defect in self.defects if not defect.fatal)


def compute_plan(
    stories: Iterable[PlannedStory],
    *,
    target_tokens: int = DEFAULT_BLOCK_TARGET_TOKENS,
    limit_tokens: int = DEFAULT_BLOCK_LIMIT_TOKENS,
    min_savings: int = DEFAULT_BLOCK_MIN_SAVINGS,
    size_fn: Callable[[PlannedStory], int] | None = None,
    block_size_fn: Callable[[Sequence[PlannedStory]], int] | None = None,
    preserve_existing: bool = False,
    guidance_stacks: frozenset[str] = frozenset(),
) -> PlanComputation:
    """Verify, order, assign stack modes, size, and block a declared plan.

    Verification runs first and short-circuits: an inconsistent graph is not orderable, and a
    precise defect is more useful than a derived artifact built on a contradiction.

    ``size_fn`` measures one story after its stack mode is known, because a consumer story costs
    the compact stack view and a builder story costs the full file. Sizing produces markers and
    non-fatal warnings only; nothing is refused for exceeding the target.
    """
    declared = tuple(stories)
    defects = verify_graph(declared)
    if any(defect.fatal for defect in defects):
        return PlanComputation(stories=declared, blocks=(), defects=defects)
    ordered = order_stories(declared)
    ordered, mode_defects = assign_stack_modes(ordered, guidance_stacks=guidance_stacks)
    size_defects: tuple[GraphDefect, ...] = ()
    if size_fn is not None:
        ordered, size_defects = measure_stories(ordered, size_fn, target_tokens=target_tokens)
    try:
        stamped, blocks = group_blocks(
            ordered,
            target_tokens=target_tokens,
            limit_tokens=limit_tokens,
            min_savings=min_savings,
            block_size_fn=block_size_fn,
            preserve_existing=preserve_existing,
        )
    except ValueError as exc:
        return PlanComputation(
            stories=ordered,
            blocks=(),
            defects=defects
            + mode_defects
            + size_defects
            + (GraphDefect("block-limit", "", str(exc)),),
        )
    return PlanComputation(
        stories=stamped,
        blocks=blocks,
        defects=defects + mode_defects + size_defects + _block_size_defects(blocks, target_tokens),
    )


def measure_stories(
    ordered: Sequence[PlannedStory],
    size_fn: Callable[[PlannedStory], int],
    *,
    target_tokens: int = DEFAULT_BLOCK_TARGET_TOKENS,
) -> tuple[tuple[PlannedStory, ...], tuple[GraphDefect, ...]]:
    """Measure each story's single-build-pass cost and mark the ones over target.

    Over-target is a marker, never a refusal. An irreducible specification — a language
    definition that is normative text rather than instructions, for instance — makes every story
    implementing against it over target by construction, and those stories build. The Commander
    sees the marker in the Manifest and decides.
    """
    measured: list[PlannedStory] = []
    defects: list[GraphDefect] = []
    for story in ordered:
        tokens = max(0, size_fn(story))
        over = bool(target_tokens) and tokens > target_tokens
        measured.append(replace(story, size_tokens=tokens, over_target=over))
        if over:
            defects.append(
                GraphDefect(
                    "over-target-story",
                    story.story_id,
                    f"one build pass costs about {tokens:,} tokens against a "
                    f"{target_tokens:,}-token target; marked over target and planned as-is",
                    fatal=False,
                )
            )
    return tuple(measured), tuple(defects)


def _block_size_defects(blocks: Sequence[Block], target_tokens: int) -> tuple[GraphDefect, ...]:
    return tuple(
        GraphDefect(
            "over-target-block",
            f"block {block.number}",
            f"packs {len(block.story_ids)} story(s) costing about {block.size_tokens:,} tokens "
            f"against a {target_tokens:,}-token target; marked over target and built as-is",
            fatal=False,
        )
        for block in blocks
        if block.over_target
    )
