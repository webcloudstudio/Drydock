"""Phase-aware Commander's Chair builder.

``refresh_commanders_chair(target_dir)`` regenerates ``commanders_chair.html``
to reflect the target's current lifecycle phase (analyzed → planned → building).
Each phase shows the KPIs and story detail that are meaningful at that stage.

Called as a best-effort side-effect at the end of ``analyze``, ``plan create``,
and ``build``.  Any exception is swallowed so callers never abort on a display failure.
"""

from __future__ import annotations

import json
import re
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from html import escape
from pathlib import Path

from drydock.metadata import get_build_state
from drydock.paths import get_quarterdeck_template_dir

# ---------------------------------------------------------------------------
# Constants shared with analyze.py (duplicated to avoid circular imports)
# ---------------------------------------------------------------------------

_QUESTIONNAIRE_DONE_STATES = {"done", "answered", "approved", "complete", "verified", "promoted"}

_QUALITY_META: dict[str, tuple[str, str, str]] = {
    "Ready": ("ready", "✓", "All blockers resolved. Ready for planning."),
    "Questions": ("questions", "⚠", "Open questions remain. Planning can proceed."),
    "Blocked": ("blocked", "✗", "Unresolved blockers. Review before continuing."),
}

_STORY_SECTION_RE = re.compile(
    r"^###\s+(?:(?:Feature Area|Feature)\s+\d+\s+—\s+|Feature:\s*)?(.+?)\s*$",
    re.MULTILINE,
)
_STORY_ROW_RE = re.compile(r"^\|\s*([A-Z][A-Z0-9-]+)\s*\|", re.MULTILINE)

# ---------------------------------------------------------------------------
# Badge CSS classes for story states (used in plan/build phases)
# ---------------------------------------------------------------------------

#: Every block state the Manifest vocabulary defines. A state missing from this table falls
#: through to a pending badge carrying its own raw name, which is how a fully built plan came
#: to read as 35 pending blocks: ``closed/implemented`` — a block that built and closed without
#: a governed acceptance command to verify it — had no entry.
_STATE_BADGE: dict[str, tuple[str, str]] = {
    "pending": ("badge-pending", "pending"),
    "blocked/questions": ("badge-pending", "blocked"),
    "implemented": ("badge-review", "review"),
    "closed/implemented": ("badge-review", "built"),
    "closed/verified": ("badge-verified", "done"),
    "closed/failed": ("badge-failed", "failed"),
}

# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def refresh_commanders_chair(
    target_dir: Path,
    *,
    running_command: str | None = None,
    started_at: str | None = None,
) -> Path | None:
    """Regenerate commanders_chair.html for ``target_dir``'s current lifecycle phase.

    Returns the written path, or ``None`` if the template is missing or any
    error occurs.  Never raises.
    """
    try:
        template_path = get_quarterdeck_template_dir() / "commanders_chair.html"
        if not template_path.is_file():
            return None
        template = template_path.read_text(encoding="utf-8")
        today = date.today().isoformat()
        # Status owns the target projection; the Chair only renders it.
        from drydock.status import target_status

        projection = target_status(target_dir)
        phase = get_build_state(target_dir)

        if phase in ("init", "analyzed"):
            html = _chair_for_analyzed(target_dir, template, today)
        elif phase == "planned":
            html = _chair_for_planned(target_dir, template, today)
        else:
            html = _chair_for_building(target_dir, template, today)

        if html is None:
            return None

        # The workflow ladder is applied first so it sits closest to the tabs: a recovery
        # signal or a running command is the more urgent read and belongs above it.
        html = _with_state_panel(html, target_dir)
        if projection.active_error is not None:
            html = _with_error_panel(html, projection.active_error)
        if running_command is not None:
            html = _with_running_panel(
                html,
                running_command=running_command,
                started_at=started_at or datetime.now(UTC).isoformat(timespec="seconds"),
            )
        chair_path = target_dir / "QuarterDeck" / "commanders_chair.html"
        chair_path.parent.mkdir(parents=True, exist_ok=True)
        chair_path.write_text(html, encoding="utf-8", newline="\n")
        return chair_path
    except Exception:
        return None


@contextmanager
def commanders_chair_command(target_dir: Path, command: str) -> Generator[None, None, None]:
    """Publish a running notice, then write the terminal Chair state on every exit path."""
    refresh_commanders_chair(
        target_dir,
        running_command=command,
        started_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    try:
        yield
    finally:
        refresh_commanders_chair(target_dir)


def _with_running_panel(html: str, *, running_command: str, started_at: str) -> str:
    panel = (
        '<section class="running-panel" role="status">'
        '<strong><span class="running-pulse" aria-hidden="true"></span>RUNNING</strong>'
        f"<span>{escape(running_command)}</span>"
        f"<span>Started: {escape(started_at)}</span>"
        "</section>"
    )
    marker = '<nav class="chair-tabs"'
    return html.replace(marker, panel + "\n" + marker, 1)


def _with_state_panel(html: str, target_dir: Path) -> str:
    """Render the workflow state machine as the Chair's lifecycle strip.

    The phase label above it is a four-way projection of the Target's artifacts (init,
    analyzed, planned, building). This is the recorded ladder instead: the eleven states
    ``PROJECT_STATUS.jsonl`` holds, with the one the project is in called out. A state the
    machine does not hold was never reached or was voided by a later one, so it renders as
    pending rather than as a claim either way. The state called out is where the workflow
    stands — the blocking rung if one failed, otherwise the furthest reached — not the last
    row written, which may sit above a failure that has to be cleared first.
    """
    from drydock.project_status import LABEL_LADDER, latest_per_label, read_status, standing_state

    entries = read_status(target_dir)
    standing = latest_per_label(entries)
    current = standing_state(entries)
    if current is None:
        return html
    verdict = "pass" if current.passed else "fail"
    attempts = f" · attempt {current.attempts}" if current.attempts > 1 else ""
    detail = f"<span>{escape(current.detail)}</span>" if current.detail else ""

    steps = []
    for label in LABEL_LADDER:
        entry = standing.get(label)
        if entry is None:
            css = "state-step"
        elif label == current.label:
            css = f"state-step state-current state-{verdict}"
        else:
            css = "state-step state-held" if entry.passed else "state-step state-fail"
        steps.append(f'<li class="{css}">{escape(label)}</li>')

    return html.replace(
        '<nav class="chair-tabs"',
        '<section class="state-panel">'
        f"<strong>STATE: {escape(current.label)}"
        f'<span class="state-verdict state-{verdict}">{verdict.upper()}</span></strong>'
        f"{detail}"
        f'<span class="state-when">{escape(_local_stamp(current.at))}{escape(attempts)}</span>'
        f'<ol class="state-ladder">{"".join(steps)}</ol>'
        "</section>\n"
        '<nav class="chair-tabs"',
        1,
    )


def _local_stamp(at: str) -> str:
    """Render a recorded instant for a reader, or pass it through when it will not parse."""
    try:
        return datetime.fromisoformat(at).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return at


_OVERVIEW_RE = re.compile(r'<main id="chair-overview"[^>]*>.*?</main>', re.DOTALL)


def with_stop_view(html: str, target_dir: Path) -> str:
    """Replace the Chair overview with the Target's ``BLOCKERS.md`` when one is recorded.

    Applied when the Chair is served, never baked into ``commanders_chair.html``: the file is
    regenerated only by commands, so a baked view would outlive a cleared block. The view carries
    what a refused command prints — the banner, the file verbatim, and how to remove it.
    """
    from drydock.blockers import blockers_path, read_blockers

    blockers = read_blockers(target_dir)
    if blockers is None:
        return html
    path = blockers_path(target_dir)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        text = f"(unreadable: {exc})"
    heading = f"BLOCKED: {target_dir.name} · {blockers.owner or 'no owner'}"
    if blockers.declared:
        heading += f" · {blockers.declared}"
    items = "".join(
        f"<li><b>{escape(item.blocker_id)}: {escape(item.title)}</b> "
        f"({escape(item.blocker_class or item.kind)})"
        + (f"<br>Resolution: {escape(item.resolution)}" if item.resolution else "")
        + "</li>"
        for item in blockers.blockers
    )
    rerun = f"<h3>Owner rerun</h3><pre>{escape(blockers.source)}</pre>" if blockers.source else ""
    view = (
        '<main id="chair-overview" class="chair-pane stop-view">'
        '<section class="stop-panel" role="alert">'
        f"<strong>{escape(heading)}</strong>"
        f"<span>{escape(blockers.summary)}</span>"
        f"<ul>{items}</ul>"
        f"{rerun}"
        "<span>Every Drydock command on this Target except <code>status</code>, "
        "<code>run</code>, and <code>uat</code> refuses to run while this file exists.</span>"
        "</section>"
        '<section class="detail-section">'
        f"<h2>Contents of {escape(str(path))}</h2>"
        f'<pre class="stop-file">{escape(text)}</pre>'
        "<h2>To continue</h2>"
        "<p>Answer each Commander Resolution and rerun the owner, or remove the file:</p>"
        f"<pre class=\"stop-file\">rm '{escape(str(path))}'</pre>"
        "</section>"
        "</main>"
    )
    return _OVERVIEW_RE.sub(lambda _match: view, html, count=1)


def _with_error_panel(html: str, error) -> str:
    """Place the current deterministic recovery signal directly below the Chair title."""
    diagnosis = getattr(error, "diagnosis", "")
    diagnosis_html = f"<span>{escape(diagnosis)}</span>" if diagnosis else ""
    panel = (
        '<section class="big-error-panel">'
        f"<strong>{escape(error.state)}: {escape(error.classification)}</strong>"
        f"{diagnosis_html}"
        f"<span>Command: {escape(error.command)}. Open <b>BIG ERRORS</b> for recovery.</span>"
        "</section>"
    )
    marker = '<nav class="chair-tabs"'
    return html.replace(marker, panel + "\n" + marker, 1)


# ---------------------------------------------------------------------------
# Phase builders
# ---------------------------------------------------------------------------


def _chair_for_analyzed(target_dir: Path, template: str, today: str) -> str | None:
    """Build the Chair HTML for the ``analyzed`` phase."""
    analysis_path = target_dir / "ANALYSIS.md"
    blockers_path = target_dir / "BLOCKERS.md"
    questionnaires_dir = target_dir / "QuarterDeck" / "questionnaires"

    analysis_text = analysis_path.read_text(encoding="utf-8") if analysis_path.is_file() else ""
    blockers_text = blockers_path.read_text(encoding="utf-8") if blockers_path.is_file() else None

    story_items = _story_items(analysis_text)
    question_items = _question_items(questionnaires_dir)
    blocker_items = _blocker_items(blockers_text)
    feature_items = _feature_items(analysis_text)

    story_count = len(story_items)
    question_count = len(question_items)
    blocker_count = 1 if blockers_text and blockers_text.strip() else 0
    feature_count = len(feature_items)

    quality = "Blocked" if blocker_count else ("Questions" if question_count else "Ready")
    target_name = target_dir.name

    stats_html = _stat_cards([
        (None, str(feature_count), "Features"),
        ("#stories", str(story_count), "Stories"),
        (None, str(question_count), "Questionnaires"),
        (None, str(blocker_count), "Blockers"),
    ])

    return _fill_chair(
        template,
        project_name=target_name,
        phase_label="Analyzed",
        generated_date=today,
        quality=quality,
        stats_html=stats_html,
        next_step=_analyzed_next_step(quality, target_name),
        question_count=question_count,
        stories_html=_list_html(story_items, empty="No stories found."),
        questions_html=_list_html(question_items, empty="No open questionnaires."),
        blockers_html=_list_html(blocker_items, empty="No blockers."),
        screens_html=_list_html(feature_items, empty="No features found."),
    )


def _chair_for_planned(target_dir: Path, template: str, today: str) -> str | None:
    """Build the Chair HTML for the ``planned`` phase."""
    from drydock.build_plan import parse_build_plan

    manifest_path = target_dir / "MANIFEST.md"
    if not manifest_path.is_file():
        return _chair_for_analyzed(target_dir, template, today)

    plan = parse_build_plan(manifest_path)
    target_name = target_dir.name

    stories = [b for b in plan.blocks if b.block_type in ("story", "spike")]
    features = [b for b in plan.blocks if b.block_type == "feature"]
    spikes = [b for b in plan.blocks if b.block_type == "spike"]

    stats_html = _stat_cards([
        (None, str(len(stories)), "Stories"),
        (None, str(len(features)), "Features"),
        (None, str(len(spikes)), "Spikes"),
        (None, plan.state.capitalize(), "Plan State"),
    ])

    if plan.state == "draft":
        next_step = f"Approve the manifest, then run: drydock build {target_name}"
    else:
        next_step = f"drydock build {target_name}"

    stories_html = _manifest_story_list(plan)

    return _fill_chair(
        template,
        project_name=target_name,
        phase_label="Planned",
        generated_date=today,
        quality="Ready",
        stats_html=stats_html,
        next_step=next_step,
        question_count=0,
        stories_html=stories_html,
        questions_html="",
        blockers_html="",
        screens_html="",
    )


def _chair_for_building(target_dir: Path, template: str, today: str) -> str | None:
    """Build the Chair HTML for the ``building`` / ``built`` phase."""
    from drydock.build_plan import parse_build_plan
    from drydock.build_status import build_status

    manifest_path = target_dir / "MANIFEST.md"
    if not manifest_path.is_file():
        return _chair_for_analyzed(target_dir, template, today)

    plan = parse_build_plan(manifest_path)
    status = build_status(plan)
    target_name = target_dir.name

    pct = status.percent_complete()
    stats_html = _stat_cards([
        (None, f"{pct}%", "Complete"),
        (None, str(status.steps_verified), "Verified"),
        (None, str(status.steps_implemented), "In Review"),
        (None, str(status.steps_failed), "Failed"),
    ])

    next_step = _build_next_step(status, plan, target_name)
    stories_html = _build_story_list(status)

    return _fill_chair(
        template,
        project_name=target_name,
        phase_label="Building",
        generated_date=today,
        quality="Ready",
        stats_html=stats_html,
        next_step=next_step,
        question_count=0,
        stories_html=stories_html,
        questions_html="",
        blockers_html="",
        screens_html="",
        scorecard_html=_scorecard_html(target_dir),
    )


# ---------------------------------------------------------------------------
# HTML builders
# ---------------------------------------------------------------------------


def _stat_cards(cards: list[tuple[str | None, str, str]]) -> str:
    """Render a row of stat cards.  Each card is (optional_href, value, label)."""
    parts: list[str] = []
    for href, value, label in cards:
        if href:
            parts.append(
                f'<a class="stat" href="{href}">'
                f'<div class="stat-value">{escape(value)}</div>'
                f'<div class="stat-label">{escape(label)}</div>'
                f"</a>"
            )
        else:
            parts.append(
                f'<div class="stat">'
                f'<div class="stat-value">{escape(value)}</div>'
                f'<div class="stat-label">{escape(label)}</div>'
                f"</div>"
            )
    return "\n".join(parts)


def _list_html(items: list[str], *, empty: str) -> str:
    if not items:
        return f'<p class="empty">{escape(empty)}</p>'
    rows = "\n".join(f"  <li>{escape(item)}</li>" for item in items)
    return f"<ul>\n{rows}\n</ul>"


def _manifest_story_list(plan) -> str:
    """Render manifest stories grouped by feature with [pending] badges."""
    if plan.uses_computed_blocks:
        parts: list[str] = ['<div class="story-list">']
        for number, stories in plan.computed_groups():
            story_type = stories[0].story_type.title()
            parts.append(
                f'<div class="story-feature">{escape(f"Block {number} · {story_type}")}</div>'
            )
            for story in stories:
                css, label = _STATE_BADGE.get(story.state, ("badge-pending", story.state))
                parts.append(
                    f'<div class="story-row">'
                    f'<span class="story-name">{escape(story.name)}</span>'
                    f' <span class="badge {css}">{escape(label)}</span>'
                    f"</div>"
                )
        parts.append("</div>")
        return "\n".join(parts)

    by_feature: dict[str | None, list] = {}
    feature_names: dict[str, str] = {}
    for block in plan.blocks:
        if block.block_type == "feature":
            feature_names[block.block_id] = block.name
        if block.block_type in ("story", "spike"):
            by_feature.setdefault(block.parent, []).append(block)

    parts: list[str] = ['<div class="story-list">']
    for parent_id, stories in by_feature.items():
        if parent_id and parent_id in feature_names:
            parts.append(f'<div class="story-feature">{escape(feature_names[parent_id])}</div>')
        for s in stories:
            css, label = _STATE_BADGE.get(s.state, ("badge-pending", s.state))
            parts.append(
                f'<div class="story-row">'
                f'<span class="story-name">{escape(s.name)}</span>'
                f' <span class="badge {css}">{escape(label)}</span>'
                f"</div>"
            )
    parts.append("</div>")
    return "\n".join(parts)


def _build_story_list(status) -> str:
    """Render build-phase stories grouped by feature with colour-coded state badges."""
    parts: list[str] = ['<div class="story-list">']
    for group in status.groups:
        if group.name != "Ungrouped":
            parts.append(f'<div class="story-feature">{escape(group.name)}</div>')
        for step in group.steps:
            css, label = _STATE_BADGE.get(step.block.state, ("badge-pending", step.block.state))
            parts.append(
                f'<div class="story-row">'
                f'<span class="story-name">{escape(step.block.name)}</span>'
                f' <span class="badge {css}">{escape(label)}</span>'
                f"</div>"
            )
    parts.append("</div>")
    return "\n".join(parts)


def _scorecard_field(text: str, label: str) -> str:
    match = re.search(rf"^- {re.escape(label)}:\s*(.+?)\s*$", text, re.MULTILINE)
    return match.group(1).strip() if match else ""


#: Verdict tokens that mean the criterion holds. ``MET`` is what ``score.py`` writes today
#: (:data:`drydock.gate_policy.MET`); the rest are the vocabularies earlier scorecards used.
_SCORECARD_HELD = frozenset({"MET", "PASS", "PASSED", "HELD"})


def _scorecard_columns(cells: list[str]) -> tuple[int, int] | None:
    """Locate the criterion and verdict columns in a header row, or ``None``.

    The columns are found by name, never by position. The acceptance table has been written
    with two different column sets — the current ``ID | Type | Criterion | Verdict | Observed``
    and an earlier six-column form — and a renderer pinned to fixed indices silently produced
    an empty board the moment the writer changed.
    """
    labels = [cell.strip().lower() for cell in cells]
    if not labels or labels[0] != "id" or "verdict" not in labels:
        return None
    criterion = labels.index("criterion") if "criterion" in labels else 1
    return criterion, labels.index("verdict")


def _scorecard_acceptance_rows(text: str) -> list[tuple[str, str, str]]:
    """Return (criterion_id, criterion, verdict) rows from the Project acceptance table."""
    section = text.split("## Project acceptance", 1)
    if len(section) != 2:
        return []
    body = section[1]
    next_section = re.search(r"^##\s+", body, re.MULTILINE)
    if next_section:
        body = body[: next_section.start()]
    columns: tuple[int, int] | None = None
    rows: list[tuple[str, str, str]] = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or set(stripped.replace("|", "").strip()) <= {"-"}:
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if columns is None:
            columns = _scorecard_columns(cells)
            continue
        criterion, verdict = columns
        if max(criterion, verdict) >= len(cells):
            continue
        rows.append((cells[0], cells[criterion], cells[verdict]))
    return rows


def _scorecard_html(target_dir: Path) -> str:
    """Render SCORECARD.md as a compact verdict board, or empty when the file is absent."""
    path = target_dir / "SCORECARD.md"
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8")
    parts: list[str] = []
    gate = _scorecard_field(text, "Completion gate") or _scorecard_field(text, "Verdict")
    if gate:
        parts.append(f'<div class="question-status">{escape(gate)}</div>')
    rows = _scorecard_acceptance_rows(text)
    if rows:
        parts.append('<div class="story-list">')
        for criterion_id, criterion, verdict in rows:
            held = verdict.upper() in _SCORECARD_HELD
            css = "badge-verified" if held else "badge-failed"
            glyph = "✓" if held else "✗"
            name = f"{criterion_id} — {criterion}" if criterion else criterion_id
            parts.append(
                f'<div class="story-row">'
                f'<span class="story-name">{escape(name)}</span>'
                f' <span class="badge {css}">{escape(f"{glyph} {verdict}")}</span>'
                f"</div>"
            )
        parts.append("</div>")
    return "\n".join(parts)


def _fill_chair(
    template: str,
    *,
    project_name: str,
    phase_label: str,
    generated_date: str,
    quality: str,
    stats_html: str,
    next_step: str,
    question_count: int,
    stories_html: str,
    questions_html: str,
    blockers_html: str,
    screens_html: str,
    scorecard_html: str = "",
) -> str:
    css_class, icon, desc = _QUALITY_META.get(quality, ("ready", "✓", quality))
    question_status = "Open questionnaires remain" if question_count else "No open questionnaires"
    if question_count:
        question_lead_html = (
            f'<h2>Questionnaires</h2><div class="question-status">{escape(question_status)}</div>'
        )
    else:
        question_lead_html = (
            '<div class="question-status question-status-inline">'
            f"<strong>Questionnaires:</strong> {escape(question_status)}</div>"
        )

    replacements = {
        "{{PROJECT_NAME}}": project_name,
        "{{PHASE_LABEL}}": phase_label,
        "{{GENERATED_DATE}}": generated_date,
        "{{QUALITY}}": quality,
        "{{QUALITY_CSS}}": css_class,
        "{{QUALITY_ICON}}": icon,
        "{{QUALITY_DESC}}": desc,
        "{{STATS_HTML}}": stats_html,
        "{{NEXT_STEP}}": next_step,
        "{{QUESTION_STATUS}}": question_status,
        "{{QUESTION_LEAD_HTML}}": question_lead_html,
        "{{STORIES_HTML}}": stories_html,
        "{{QUESTIONS_HTML}}": questions_html,
        "{{BLOCKERS_HTML}}": blockers_html,
        "{{SCREENS_HTML}}": screens_html,
        "{{SCORECARD_HTML}}": scorecard_html
        or '<p class="empty">Not yet scored. Run drydock score release.</p>',
    }
    for key, value in replacements.items():
        template = template.replace(key, value)
    return template


# ---------------------------------------------------------------------------
# Analyzed-phase helpers (parse ANALYSIS.md, BLOCKERS.md, questionnaires)
# ---------------------------------------------------------------------------


def _story_breakdown(analysis_text: str) -> list[tuple[str, int]]:
    body = _story_list_body(analysis_text)
    if not body:
        return []
    sections = list(_STORY_SECTION_RE.finditer(body))
    breakdown: list[tuple[str, int]] = []
    for index, match in enumerate(sections):
        start = match.end()
        end = sections[index + 1].start() if index + 1 < len(sections) else len(body)
        section_text = body[start:end]
        count = sum(1 for row in _STORY_ROW_RE.finditer(section_text) if row.group(1) not in {"ID"})
        if count:
            breakdown.append((match.group(1).strip(), count))
    return breakdown


def _render_story_breakdown_html(analysis_text: str) -> str:
    breakdown = _story_breakdown(analysis_text)
    if not breakdown:
        return ""
    items = "\n".join([
        '  <div class="story-breakdown-row">'
        f'<span class="story-breakdown-name">{escape(name)}</span>'
        f'<span class="story-breakdown-count">{count}</span>'
        "</div>"
        for name, count in breakdown
    ])
    return "\n".join([
        '<div class="story-breakdown">',
        '  <div class="story-breakdown-label">Story Shape</div>',
        items,
        "</div>",
    ])


def _story_items(analysis_text: str) -> list[str]:
    body = _story_list_body(analysis_text)
    if not body:
        return []
    items: list[str] = []
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("- "):
            items.append(stripped[2:].strip())
            continue
        if not stripped.startswith("|") or set(stripped.replace("|", "").strip()) <= {"-"}:
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if not cells or cells[0].lower() in {"id", "area", "#"}:
            continue
        if len(cells) >= 2 and cells[1].lower() in {"story", "stories"}:
            continue
        if len(cells) >= 2 and re.match(r"^[A-Z][A-Z0-9-]+$", cells[0]):
            items.append(f"{cells[0]} - {cells[1]}")
        elif len(cells) >= 2:
            items.append(f"{cells[0]} - {cells[1]}")
    return items


def _story_list_body(analysis_text: str) -> str:
    story_list = analysis_text.split("## Story List", 1)
    if len(story_list) != 2:
        return ""
    body = story_list[1]
    next_section = re.search(r"^##\s+", body, re.MULTILINE)
    if next_section:
        body = body[: next_section.start()]
    return body


def analysis_story_ids(analysis_text: str) -> tuple[str, ...]:
    """Story IDs declared by ``ANALYSIS.md ## Story List``, in document order.

    The planning integrity check reads these to prove the Manifest covers every
    analyzed story. Table header cells are not IDs. Returns an empty tuple when
    the analysis carries no Story List, which leaves the coverage gate inactive.
    """
    body = _story_list_body(analysis_text)
    if not body:
        return ()
    seen: dict[str, None] = {}
    for row in _STORY_ROW_RE.finditer(body):
        story_id = row.group(1)
        if story_id != "ID":
            seen.setdefault(story_id, None)
    return tuple(seen)


def _feature_items(analysis_text: str) -> list[str]:
    return [name for name, _count in _story_breakdown(analysis_text)]


def _screen_items(analysis_text: str) -> list[str]:
    screens: list[str] = []
    body = _story_list_body(analysis_text)
    for heading in _STORY_SECTION_RE.findall(body):
        if "screen" in heading.lower():
            screens.append(heading.strip())
    for item in _story_items(analysis_text):
        if "screen" in item.lower() and item not in screens:
            screens.append(item)
    return screens


def _question_items(questionnaires_dir: Path) -> list[str]:
    if not questionnaires_dir.is_dir():
        return []
    items: list[str] = []
    for path in sorted(questionnaires_dir.glob("discovery-*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            items.append(f"See questionnaire {path.name}")
            continue
        state = str(data.get("state", "open")).lower()
        if state in _QUESTIONNAIRE_DONE_STATES:
            continue
        label = str(data.get("title") or data.get("id") or path.stem)
        items.append(f"See questionnaire {label}")
    return items


def _blocker_items(blockers_text: str | None) -> list[str]:
    if not blockers_text:
        return []
    items = [
        match.group(1).strip()
        for match in re.finditer(r"^##\s+(.+?)\s*$", blockers_text, re.MULTILINE)
    ]
    return items or ["Review BLOCKERS.md"]


# ---------------------------------------------------------------------------
# Next-step logic
# ---------------------------------------------------------------------------


def _analyzed_next_step(quality: str, target: str) -> str:
    if quality == "Blocked":
        return f"Resolve blockers, then re-run: drydock analyze {target}"
    if quality == "Questions":
        return f"Review QuarterDeck action items, then run: drydock plan {target}"
    return f"drydock plan {target}"


def _build_next_step(status, plan, target: str) -> str:
    if status.steps_total == 0:
        return f"drydock build {target}"
    if status.steps_verified == status.steps_total:
        return f"drydock score release {target}"
    remaining = status.steps_pending + status.steps_questions + status.steps_built
    return f"drydock build {target}  ({remaining} step{'s' if remaining != 1 else ''} remaining)"
