"""Select evidence for a Blueprint batch from the frozen planning inputs."""

import json
import re
from dataclasses import replace

from drydock.plan_graph import PlannedStory
from drydock.prompt_assembly import PromptAssembly, PromptPart
from drydock.source_roles import parse_source_roles, source_role_for


def _mapped_sources(analysis, sources):
    """Accept explicit realization table rows. Free-form handoffs retain every source."""
    section = re.search(r"(?ms)^### Story Realization Map\s*\n(.*?)(?=^#{1,3} |\Z)", analysis)
    if not section:
        return {}
    mapping = {}
    for line in section[1].splitlines():
        cells = line.strip().strip("|").split("|")
        if len(cells) < 3:
            continue
        story = cells[0].strip().strip("`")
        paths = sources.keys() & set(re.findall(r"`([^`]+)`", "|".join(cells[1:])))
        if paths:
            mapping.setdefault(story, set()).update(paths)
    return mapping


_EXAMPLE = re.compile(r"(?ms)^(?P<fence>`{3,}) example\s*?\n.*?^(?P=fence)[ \t]*$")


def _section_owners(guidance, path):
    """Read literal alternatives from anchored runner selectors for this staged asset."""
    ownership = {}
    for story in guidance:
        if not isinstance(story, dict) or not isinstance(story.get("id"), str):
            continue
        gate = story.get("gate") or []
        if not isinstance(gate, list) or path not in gate or "--pattern" not in gate:
            continue
        index = gate.index("--pattern") + 1
        if index >= len(gate) or not isinstance(gate[index], str):
            continue
        match = re.fullmatch(r"\^(?:\(([\w |,-]+)\)|([\w ,-]+))\$", gate[index])
        if match:
            for name in (match[1] or match[2]).casefold().split("|"):
                ownership.setdefault(name, set()).add(story["id"])
    return ownership


def _corpus(part, scope, ownership, current):
    # Preserve the staged original. Only sections with a known other gate may
    # lose their prose. Unassigned sections (including algorithms) remain.
    if not any(ids & current or name in scope for name, ids in ownership.items()):
        ownership = {}
    if not _EXAMPLE.search(part.text):
        return part
    chunks = []
    heading = ""
    include = True
    previous = 0

    def prose(text):
        nonlocal heading, include
        for line in text.splitlines(keepends=True):
            title = re.match(r"^#{1,6} (.+)", line)
            if title:
                heading = title[1].strip().casefold()
                owners = ownership.get(heading)
                include = not owners or bool(owners & current) or heading in scope
            if include or title or line.startswith(("</pblock>", "`")):
                chunks.append(line)

    # contextual_fenced_parts puts two prompt-only lines before source line one.
    line = -1 if part.text.startswith("<pblock ") else 1
    for number, example in enumerate(_EXAMPLE.finditer(part.text), 1):
        between = part.text[previous : example.start()]
        prose(between)
        line += between.count("\n")
        end_line = line + example[0].count("\n")
        if include:
            chunks.append(f"[Original example {number}; Cite: {part.label}:{line}-{end_line}]\n")
            chunks.append(example[0])
        line = end_line
        previous = example.end()
    prose(part.text[previous:])
    return replace(part, text="".join(chunks))


def batch_parts(assembly: PromptAssembly, stories: tuple[PlannedStory, ...], batch: frozenset[str]):
    stable = []
    sources = {}
    analysis = ""
    for item in assembly.parts:
        if item.role == "source file" and item.label.startswith("sources/"):
            sources[item.label] = item
        elif item.kind == "prompt-body":
            # Translation and reuse modes can carry additional authoring obligations.
            if item.role not in {None, "plan_create"}:
                stable.append(item)
        elif item.label not in {
            "MANIFEST_CONTRACT.md",
            "# Agent Task",
        }:
            stable.append(item)
            if item.label == "ANALYSIS.md":
                analysis = item.text
    guidance = []
    for item in stable:
        if item.label == "STORY_GUIDANCE.json":
            start = item.text.find("{")
            try:
                payload, _ = json.JSONDecoder().raw_decode(item.text[start:])
                entries = payload.get("stories", [])
                guidance = entries if isinstance(entries, list) else []
            except (ValueError, AttributeError):
                pass
    mapping = _mapped_sources(analysis, sources)
    owners = [s for s in stories if s.implements in batch]
    needed = {s.story_id for s in owners}
    for _ in stories:
        deps = {d for s in stories if s.story_id in needed for d in s.depends}
        if deps <= needed:
            break
        needed.update(deps)
    related = [s for s in stories if s.story_id in needed]

    def ids(story):
        return story.fields.get("covers", story.story_id).replace(",", " ").split()

    mapped = {key for s in related for key in ids(s)}
    selective = bool("DATABASE.md" not in batch and owners and mapped and mapped <= mapping.keys())
    all_mapped = set().union(*mapping.values())
    selected = set().union(*(mapping.get(key, set()) for key in mapped))
    scope = " ".join(f"{s.name} {s.implements} {s.fields}" for s in owners).casefold()
    roles = parse_source_roles(analysis)
    has_runner = any(
        r.build_disposition == "stage" and re.search(r"harness|runner", r.role)
        for r in roles.values()
    )
    evidence: list[PromptPart] = []
    for path, item in sources.items():
        role = source_role_for(path.removeprefix("sources/"), roles)
        if (
            "DATABASE.md" not in batch
            and has_runner
            and role
            and role.build_disposition == "stage"
            and re.search(r"corpus|suite", role.role)
        ):
            item = _corpus(
                item, scope, _section_owners(guidance, path), {k for s in owners for k in ids(s)}
            )
        elif selective and path in all_mapped - selected and path.casefold() not in scope:
            if (
                role
                and role.build_disposition != "stage"
                and role.plan_disposition == "context"
                and not re.search(r"shared|global|constraint|instruction", role.role)
            ):
                # Relationship evidence can identify support inputs outside the story map.
                relationships = analysis.partition("## Relationship Model")[2].split("\n## ", 1)[0]
                if path not in relationships:
                    continue
        evidence.append(item)
    return stable, evidence
