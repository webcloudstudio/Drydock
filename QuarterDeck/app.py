"""QuarterDeck — a YAML-driven viewer for LLM-assisted development.

The QuarterDeck is deliberately dumb. It owns no project state and makes no build
decisions. It reads one `console.yaml` — a sections list and a flat list of **items**
(things) — and renders each item by its `type`. A framework (and the user) append and
update the items; the QuarterDeck only navigates and renders them.

Each item carries navigation properties (`label`, `section`) and type properties
(`type` + type-specific fields). Sections are defined in the `sections:` block of
`console.yaml` (id / label / dot / collapsed / pinned); items reference a section id.

Canonical target sections: Analyze · Plan · Build.

Page types (one Python renderer each, in TYPES):
  - markdown      render a markdown file as HTML
  - document      render md/html/pdf variants as tabs (path_md / path_html / path_pdf)
  - jsonl         render append-only JSON records as a read-only table
  - kanban        render MANIFEST.md as a board (read-only work tracking)
  - decisions     render DECISIONS.json — Plan/Build significant-decision disclosures; Commander
                  reviews, selects a direction, or archives
  - questionnaire render a questionnaire JSON as a form; persist answers
  - link          a hyperlink (external URL or a local file served raw)
  - command_status derive acceptance readiness and consistency from configured Core Docs
  - compass       the Build Compass: the live MANIFEST.md work graph — grouped, costed,
                  state-badged, and editable (reorder/regroup/rename/split)

console.yaml also accepts:
  sources:   list of {glob, section, type, ...} rules that auto-discover files as items.
             Items in the explicit `items:` list (matched by ID or by path) take priority.
  overrides: list of {match: <path-relative-to-project-root>, <field overrides>} applied
             to source-generated items before they are added.

The Kanban board is derived from MANIFEST.md; the QuarterDeck renders it read-only.
Contract: QuarterDeck/README.md
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import re
import shlex
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import markdown
import yaml
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

try:
    from drydock import __copyright__ as DRYDOCK_COPYRIGHT
except Exception:  # pragma: no cover - QuarterDeck can run outside the package tree.
    DRYDOCK_COPYRIGHT = "Copyright (c) 2026 Web Cloud Studio. All rights reserved."

_LOG = logging.getLogger("quarterdeck")
if not _LOG.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s [QuarterDeck] %(message)s", "%H:%M:%S"))
    _LOG.addHandler(_h)
    _LOG.setLevel(logging.INFO)
    _LOG.propagate = False
#: Requests at or above this many milliseconds are tagged SLOW in the log.
SLOW_REQUEST_MS = float(os.environ.get("QUARTERDECK_SLOW_MS", "500"))

# The console runtime may live in the package while its state lives in a Target
# tree. ``QUARTERDECK_DIR`` overrides the state directory (holding console.yaml,
# data/, and item paths); ``QUARTERDECK_PROJECT_ROOT`` overrides the project root
# used by source globbing. Both default to a runtime that sits inside the Target.
_RUNTIME_DIR = Path(__file__).resolve().parent
BASE_DIR = (
    Path(os.environ["QUARTERDECK_DIR"]).resolve()
    if os.environ.get("QUARTERDECK_DIR")
    else _RUNTIME_DIR
)
PROJECT_ROOT = (
    Path(os.environ["QUARTERDECK_PROJECT_ROOT"]).resolve()
    if os.environ.get("QUARTERDECK_PROJECT_ROOT")
    else BASE_DIR.parent  # the project that contains QuarterDeck/
)
CONFIG_PATH = BASE_DIR / "console.yaml"
WORKSPACE_ROOT = PROJECT_ROOT.parent.parent  # $DRYDOCK_WORKSPACE/targets/<Target> → workspace root
ACTIVE_TARGET_COOKIE = "quarterdeck_target"
BUILD_FAILURE_HINT = (
    "rerun drydock build to continue this step (repairs in place); "
    "add --reset to discard its work and rebuild from scratch"
)
TARGET_BUTTON_PALETTE = (
    ("#0f766e", "#5eead4"),
    ("#b45309", "#fbbf24"),
    ("#1d4ed8", "#93c5fd"),
    ("#be123c", "#fda4af"),
    ("#4c1d95", "#c4b5fd"),
    ("#166534", "#86efac"),
)

_DONE_STATES = {"done", "answered", "approved", "complete", "verified", "promoted"}
_DEFAULT_DOT = "#94a3b8"

# International Code of Signals letter flags, drawn to a 16x12 viewBox. Flags are
# always deterministic: a section flies the flag assigned to it below, and a target
# button flies the flag of the target's initial. Hovering a flag shows its signal
# meaning, so the nautical dressing stays honest.
_W, _R, _B, _Y, _K = "#f8fafc", "#dc2626", "#1d4ed8", "#eab308", "#111827"

_ICS_SHAPES: dict[str, str] = {
    "A": f'<rect width="16" height="12" fill="{_W}"/><polygon points="8,0 16,0 12,6 16,12 8,12" fill="{_B}"/>',
    "B": f'<rect width="16" height="12" fill="{_W}"/><polygon points="0,0 16,0 12,6 16,12 0,12" fill="{_R}"/>',
    "C": f'<rect width="16" height="12" fill="{_W}"/><rect width="16" height="2.4" fill="{_B}"/><rect y="4.8" width="16" height="2.4" fill="{_R}"/><rect y="9.6" width="16" height="2.4" fill="{_B}"/>',
    "D": f'<rect width="16" height="12" fill="{_Y}"/><rect y="3" width="16" height="6" fill="{_B}"/>',
    "E": f'<rect width="16" height="6" fill="{_B}"/><rect y="6" width="16" height="6" fill="{_R}"/>',
    "F": f'<rect width="16" height="12" fill="{_W}"/><polygon points="8,0 16,6 8,12 0,6" fill="{_R}"/>',
    "G": f'<rect width="16" height="12" fill="{_Y}"/><rect x="2.67" width="2.67" height="12" fill="{_B}"/><rect x="8" width="2.67" height="12" fill="{_B}"/><rect x="13.33" width="2.67" height="12" fill="{_B}"/>',
    "H": f'<rect width="8" height="12" fill="{_W}"/><rect x="8" width="8" height="12" fill="{_R}"/>',
    "I": f'<rect width="16" height="12" fill="{_Y}"/><circle cx="8" cy="6" r="3" fill="{_K}"/>',
    "J": f'<rect width="16" height="12" fill="{_B}"/><rect y="4" width="16" height="4" fill="{_W}"/>',
    "K": f'<rect width="8" height="12" fill="{_Y}"/><rect x="8" width="8" height="12" fill="{_B}"/>',
    "L": f'<rect width="16" height="12" fill="{_Y}"/><rect x="8" width="8" height="6" fill="{_K}"/><rect y="6" width="8" height="6" fill="{_K}"/>',
    "M": f'<rect width="16" height="12" fill="{_B}"/><path d="M0 0 L16 12 M16 0 L0 12" stroke="{_W}" stroke-width="2.4"/>',
    "N": f'<rect width="16" height="12" fill="{_W}"/><rect width="4" height="3" fill="{_B}"/><rect x="8" width="4" height="3" fill="{_B}"/><rect x="4" y="3" width="4" height="3" fill="{_B}"/><rect x="12" y="3" width="4" height="3" fill="{_B}"/><rect y="6" width="4" height="3" fill="{_B}"/><rect x="8" y="6" width="4" height="3" fill="{_B}"/><rect x="4" y="9" width="4" height="3" fill="{_B}"/><rect x="12" y="9" width="4" height="3" fill="{_B}"/>',
    "O": f'<rect width="16" height="12" fill="{_Y}"/><polygon points="0,0 16,0 0,12" fill="{_R}"/>',
    "P": f'<rect width="16" height="12" fill="{_B}"/><rect x="4" y="3" width="8" height="6" fill="{_W}"/>',
    "Q": f'<rect width="16" height="12" fill="{_Y}"/>',
    "R": f'<rect width="16" height="12" fill="{_R}"/><rect y="4.5" width="16" height="3" fill="{_Y}"/><rect x="6.5" width="3" height="12" fill="{_Y}"/>',
    "S": f'<rect width="16" height="12" fill="{_W}"/><rect x="4" y="3" width="8" height="6" fill="{_B}"/>',
    "T": f'<rect width="5.33" height="12" fill="{_R}"/><rect x="5.33" width="5.33" height="12" fill="{_W}"/><rect x="10.67" width="5.33" height="12" fill="{_B}"/>',
    "U": f'<rect width="16" height="12" fill="{_W}"/><rect width="8" height="6" fill="{_R}"/><rect x="8" y="6" width="8" height="6" fill="{_R}"/>',
    "V": f'<rect width="16" height="12" fill="{_W}"/><path d="M0 0 L16 12 M16 0 L0 12" stroke="{_R}" stroke-width="2.4"/>',
    "W": f'<rect width="16" height="12" fill="{_B}"/><rect x="2.5" y="2" width="11" height="8" fill="{_W}"/><rect x="5" y="4" width="6" height="4" fill="{_R}"/>',
    "X": f'<rect width="16" height="12" fill="{_W}"/><rect y="4.5" width="16" height="3" fill="{_B}"/><rect x="6.5" width="3" height="12" fill="{_B}"/>',
    "Y": f'<rect width="16" height="12" fill="{_Y}"/><path d="M0 5 L7 0 M0 11 L15 0 M6 12 L16 4.5 M14 12 L16 10.5" stroke="{_R}" stroke-width="2"/>',
    "Z": f'<polygon points="0,0 16,0 8,6" fill="{_Y}"/><polygon points="0,0 8,6 0,12" fill="{_K}"/><polygon points="16,0 16,12 8,6" fill="{_R}"/><polygon points="0,12 16,12 8,6" fill="{_B}"/>',
}

_ICS_MEANINGS: dict[str, str] = {
    "A": "diver down; keep well clear",
    "B": "taking in dangerous cargo",
    "C": "affirmative",
    "D": "keep clear; maneuvering with difficulty",
    "E": "altering course to starboard",
    "F": "disabled; communicate with me",
    "G": "I require a pilot",
    "H": "pilot on board",
    "I": "altering course to port",
    "J": "on fire; keep well clear",
    "K": "I wish to communicate with you",
    "L": "stop your vessel instantly",
    "M": "my vessel is stopped",
    "N": "negative",
    "O": "man overboard",
    "P": "about to proceed to sea",
    "Q": "vessel is healthy; request free pratique",
    "R": "received",
    "S": "engines going astern",
    "T": "keep clear of me",
    "U": "you are running into danger",
    "V": "I require assistance",
    "W": "I require medical assistance",
    "X": "stop your intentions and watch for my signals",
    "Y": "I am dragging my anchor",
    "Z": "I require a tug",
}


def _ics_flag(letter: str, css_class: str = "sec-flag", size: int = 14) -> str:
    """One ICS letter flag as inline SVG with its signal meaning as tooltip."""
    letter = (letter or "").strip()[:1].upper()
    shape = _ICS_SHAPES.get(letter)
    if not shape:
        return ""
    meaning = _ICS_MEANINGS.get(letter, "")
    height = round(size * 12 / 16)
    return (
        f'<svg class="{css_class}" width="{size}" height="{height}" viewBox="0 0 16 12" '
        f'role="img"><title>Signal flag {letter} — {meaning}</title>{shape}</svg>'
    )


# Each section flies one fixed signal flag. The canonical target sections spell
# the SAIL methodology down the sidebar: Setup · Analyze · Implement · refit(L).
_SECTION_FLAG_LETTERS: dict[str, str] = {
    "blockers": "U",  # you are running into danger
    "setup": "S",
    "analyze": "A",
    "implement": "I",
    "refit": "L",
    "plan": "P",  # legacy configs — the Blue Peter
    "build": "B",  # legacy configs
    "core": "C",
    "actions": "V",  # I require assistance
    "docs": "D",
    "project_pages": "D",
}
_SECTION_FLAGS: dict[str, str] = {
    sid: _ics_flag(letter) for sid, letter in _SECTION_FLAG_LETTERS.items()
}

_ITEM_FLAGS: dict[str, str] = {
    "build_compass": _ics_flag("C", "item-flag"),
}

# Kanban status columns. A ticket's `status` selects its column (default backlog).
STATUSES = [
    ("backlog", "Backlog"),
    ("in_progress", "In Progress"),
    ("review", "Review"),
    ("done", "Done"),
]
_STATUS_LABEL = dict(STATUSES)


class ConsoleConfigError(RuntimeError):
    """Raised when the Console configuration is missing or invalid."""


@dataclass(frozen=True)
class ConsoleTarget:
    target: str
    project_root: Path
    base_dir: Path
    config_path: Path
    accent: str
    accent_soft: str


@dataclass(frozen=True)
class ConsoleContext:
    active_target: str
    base_dir: Path
    project_root: Path
    config_path: Path
    workspace_root: Path
    config: dict[str, Any]
    config_error: str | None
    switchable_targets: tuple[ConsoleTarget, ...]


_REQUEST_CONTEXT: ContextVar[ConsoleContext | None] = ContextVar(
    "quarterdeck_request_context", default=None
)


def _active_context() -> ConsoleContext | None:
    return _REQUEST_CONTEXT.get()


def _current_base_dir() -> Path:
    ctx = _active_context()
    return ctx.base_dir if ctx else BASE_DIR


def _current_project_root() -> Path:
    ctx = _active_context()
    return ctx.project_root if ctx else PROJECT_ROOT


def _current_config_path() -> Path:
    ctx = _active_context()
    return ctx.config_path if ctx else CONFIG_PATH


def _current_workspace_root() -> Path:
    ctx = _active_context()
    return ctx.workspace_root if ctx else WORKSPACE_ROOT


def _current_active_target() -> str:
    ctx = _active_context()
    return ctx.active_target if ctx else PROJECT_ROOT.name


def _current_switchable_targets() -> tuple[ConsoleTarget, ...]:
    ctx = _active_context()
    return ctx.switchable_targets if ctx else ()


def load_config(
    *,
    base_dir: Path | None = None,
    project_root: Path | None = None,
    config_path: Path | None = None,
) -> tuple[dict[str, Any], str | None]:
    base_dir = base_dir or BASE_DIR
    project_root = project_root or PROJECT_ROOT
    config_path = config_path or (base_dir / "console.yaml")
    if not config_path.exists():
        return {}, (
            f"QuarterDeck config not found at {config_path}. "
            "Create QuarterDeck/console.yaml for this project before starting the QuarterDeck."
        )
    try:
        config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        _add_drydock_runtime_items(config, project_root=project_root)
        _expand_sources(config, base_dir=base_dir, project_root=project_root)
        return config, None
    except yaml.YAMLError as exc:
        return {}, f"QuarterDeck config at {config_path} is invalid YAML: {exc}"


def _add_drydock_runtime_items(config: dict[str, Any], *, project_root: Path) -> None:
    """Supply standard items to legacy Drydock consoles without changing console.yaml.

    Navigation is file-existence driven, so the injected Blockers item becomes
    visible on a browser refresh when Analyze writes ``BLOCKERS.md`` and hides
    again when the file is removed.
    """
    if not (project_root / "METADATA.md").is_file():
        return
    section_ids = {str(section.get("id", "")) for section in config.get("sections", [])}
    items = config.setdefault("items", [])
    if "setup" in section_ids and not any(item.get("id") == "blockers_doc" for item in items):
        items.append({
            "id": "blockers_doc",
            "label": "⛔ Blockers",
            "section": "setup",
            "type": "editable_markdown",
            "path": "../BLOCKERS.md",
            "order": 1,
            "help_text": "Resolve these planning gates, then re-run drydock analyze.",
        })
    if "analyze" in section_ids and not any(item.get("id") == "technology_stack" for item in items):
        items.append({
            "id": "technology_stack",
            "label": "Technology Stack",
            "section": "analyze",
            "type": "technology_stack",
            "path": "../TECHNOLOGY_STACK.md",
            "order": 3,
            "help_text": "Technologies this target uses and the Rigging file governing each.",
        })
    if "analyze" in section_ids and not any(
        item.get("id") == "specification_scorecard" for item in items
    ):
        items.append({
            "id": "specification_scorecard",
            "label": "Specification Scorecard",
            "section": "analyze",
            "type": "markdown",
            "path": "../SPECIFICATION_SCORECARD.md",
            "order": 6,
            "help_text": (
                "Specification quality and coverage report. Run "
                f"`drydock score specification {project_root.name}` to refresh this artifact."
            ),
        })
    build_section = next(
        (sid for sid in ("implement", "build", "plan") if sid in section_ids), None
    )
    if build_section:
        for directory, item_id, label in (
            ("evidence", "evidence_directory", "Evidence"),
            ("blueprint", "blueprint_directory", "Blueprints"),
        ):
            if (project_root / directory).is_dir() and not any(
                item.get("id") == item_id for item in items
            ):
                items.append({
                    "id": item_id,
                    "label": label,
                    "section": build_section,
                    "type": "markdown_directory",
                    "path": f"../{directory}",
                    "order": 9999,
                })


def _expand_sources(
    config: dict[str, Any],
    *,
    base_dir: Path | None = None,
    project_root: Path | None = None,
) -> None:
    """Expand sources: rules into items. Explicit items (by ID or by path) take priority."""
    base_dir = base_dir or BASE_DIR
    project_root = project_root or PROJECT_ROOT
    sources = config.get("sources", [])
    if not sources:
        return
    explicit_items = config.get("items", [])
    explicit_ids: set[str] = {item["id"] for item in explicit_items}

    # Paths already covered by explicit items — prevent generating duplicate content.
    explicit_paths: set[str] = set()
    for item in explicit_items:
        for key in ("path", "path_md", "path_html", "path_pdf", "href"):
            val = item.get(key)
            if val:
                try:
                    explicit_paths.add(str((base_dir / val).resolve()))
                except Exception:
                    pass

    override_map: dict[str, dict[str, Any]] = {}
    for ov in config.get("overrides", []):
        match = ov.get("match")
        if match:
            override_map[match] = {k: v for k, v in ov.items() if k != "match"}

    generated: list[dict[str, Any]] = []
    seen_ids: set[str] = set(explicit_ids)

    for rule in sources:
        glob_pattern = rule.get("glob", "")
        rule_defaults = {k: v for k, v in rule.items() if k != "glob"}
        rule_defaults.setdefault("section", "project_pages")
        rule_defaults.setdefault("type", "markdown")

        for path in sorted(project_root.glob(glob_pattern)):
            if not path.is_file():
                continue
            if str(path.resolve()) in explicit_paths:
                continue
            rel_from_root = path.relative_to(project_root)
            rel_from_base = f"../{rel_from_root}"
            stem = path.stem
            auto_id = re.sub(r"[^a-z0-9]+", "_", stem.lower()).strip("_")
            auto_label = stem.replace("_", " ").replace("-", " ").title()

            item: dict[str, Any] = {
                **rule_defaults,
                "id": auto_id,
                "label": auto_label,
                "path": rel_from_base,
            }
            ov = override_map.get(str(rel_from_root), {})
            if ov:
                item.update(ov)
            if isinstance(item.get("view_path"), str):
                item["view_path"] = item["view_path"].replace("{stem}", stem)
            if item.get("type") == "document" and "path" in item:
                item["path_md"] = item.pop("path")

            final_id = item["id"]
            if final_id in seen_ids:
                continue
            seen_ids.add(final_id)
            generated.append(item)

    config.setdefault("items", []).extend(generated)


CONFIG, CONFIG_ERROR = load_config()
app = FastAPI(title=CONFIG.get("console", {}).get("name", "Project Console"))

# Every content URL (``/``, ``/api/...``, ``/raw/<item>``) is target-agnostic: the
# active Target comes from a cookie, not the path. Without an explicit directive a
# browser may reuse a cached response after a target switch — showing one Target's
# Commanders Chair, and its BIG ERRORS banner, under another Target's name.
_NO_STORE_HEADERS = {"Cache-Control": "no-store, must-revalidate", "Vary": "Cookie"}


@app.middleware("http")
async def _log_request_timing(request: Request, call_next):
    """Log each /api request duration and expose it as a Server-Timing header."""
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - started) * 1000
    response.headers["Server-Timing"] = f"app;dur={elapsed_ms:.1f}"
    if request.url.path.startswith("/api/"):
        flag = " SLOW" if elapsed_ms >= SLOW_REQUEST_MS else ""
        _LOG.info("%s %s?%s %d %.0fms%s", request.method, request.url.path,
                  request.url.query, response.status_code, elapsed_ms, flag)
    return response


@app.middleware("http")
async def _no_store_target_scoped_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path not in {"/logo.png", "/favicon.ico", "/favicon.svg"}:
        response.headers.update(_NO_STORE_HEADERS)
    return response


def _target_palette(index: int) -> tuple[str, str]:
    return TARGET_BUTTON_PALETTE[index % len(TARGET_BUTTON_PALETTE)]


def _discover_switchable_targets(workspace_root: Path) -> tuple[ConsoleTarget, ...]:
    targets_root = workspace_root / "targets"
    if not targets_root.is_dir():
        return ()

    discovered: list[ConsoleTarget] = []
    for index, target_dir in enumerate(sorted(p for p in targets_root.iterdir() if p.is_dir())):
        base_dir = target_dir / "QuarterDeck"
        config_path = base_dir / "console.yaml"
        if not config_path.is_file():
            continue
        accent, accent_soft = _target_palette(index)
        discovered.append(
            ConsoleTarget(
                target=target_dir.name,
                project_root=target_dir,
                base_dir=base_dir,
                config_path=config_path,
                accent=accent,
                accent_soft=accent_soft,
            )
        )
    return tuple(discovered)


def _resolve_request_context(request: Request | None = None) -> ConsoleContext:
    switchable_targets = _discover_switchable_targets(WORKSPACE_ROOT)
    target_map = {target.target: target for target in switchable_targets}
    # An explicit ``?target=`` wins over the cookie: iframe and asset URLs carry it
    # so a subresource can never resolve against a different Target than the page
    # that embedded it.
    selected_target = request.query_params.get("target") if request else None
    if not selected_target:
        selected_target = request.cookies.get(ACTIVE_TARGET_COOKIE) if request else None
    selected = target_map.get(selected_target or "")
    if selected is None and PROJECT_ROOT.parent.name == "targets":
        selected = target_map.get(PROJECT_ROOT.name)

    if selected is None:
        base_dir = BASE_DIR
        project_root = PROJECT_ROOT
        config_path = CONFIG_PATH
        active_target = PROJECT_ROOT.name
    else:
        base_dir = selected.base_dir
        project_root = selected.project_root
        config_path = selected.config_path
        active_target = selected.target

    config, config_error = load_config(
        base_dir=base_dir, project_root=project_root, config_path=config_path
    )
    return ConsoleContext(
        active_target=active_target,
        base_dir=base_dir,
        project_root=project_root,
        config_path=config_path,
        workspace_root=WORKSPACE_ROOT,
        config=config,
        config_error=config_error,
        switchable_targets=switchable_targets,
    )


@contextmanager
def _request_context(request: Request | None):
    token = _REQUEST_CONTEXT.set(_resolve_request_context(request) if request else None)
    try:
        yield
    finally:
        _REQUEST_CONTEXT.reset(token)


# ── Config access ──────────────────────────────────────────────────────────────


def require_config() -> dict[str, Any]:
    ctx = _active_context()
    if ctx:
        if ctx.config_error:
            raise ConsoleConfigError(ctx.config_error)
        return ctx.config
    if CONFIG_ERROR:
        raise ConsoleConfigError(CONFIG_ERROR)
    return CONFIG


def config_error_payload() -> dict[str, Any]:
    ctx = _active_context()
    detail = ctx.config_error if ctx else CONFIG_ERROR
    config_path = ctx.config_path if ctx else CONFIG_PATH
    return {
        "detail": detail,
        "config_path": str(config_path),
        "next_step": "Add QuarterDeck/console.yaml, then restart the QuarterDeck.",
    }


def items() -> list[dict[str, Any]]:
    return require_config().get("items", [])


def _current_project_name() -> str:
    return _current_active_target() or "Project"


def _current_copyright() -> str:
    project = require_config().get("project", {})
    return str(project.get("copyright") or DRYDOCK_COPYRIGHT)


# Item types that have no backing file — always visible regardless of file existence.
_UNTRACKED_TYPES = frozenset({"link"})


def _item_file_exists(item: dict[str, Any]) -> bool:
    """Return False when the item has a backing file path that does not exist."""
    base_dir = _current_base_dir()
    item_type = item.get("type", "")
    if item_type in _UNTRACKED_TYPES:
        return True
    if item_type == "refit":
        return (_current_project_root() / "MANIFEST.md").is_file()
    if item_type == "compass":
        # Always visible: the renderer offers to seed when the file is absent.
        return True
    if item_type == "document":
        for key in ("path_html", "path_md", "path_pdf"):
            path_val = item.get(key)
            if path_val:
                try:
                    if (base_dir / path_val).resolve().exists():
                        return True
                except Exception:
                    pass
        return not any(item.get(k) for k in ("path_html", "path_md", "path_pdf"))
    path_val = item.get("path")
    if not path_val:
        return True
    try:
        return (base_dir / path_val).resolve().exists()
    except Exception:
        return True


def find_item(item_id: str) -> dict[str, Any]:
    for item in items():
        if item.get("id") == item_id:
            return item
    raise HTTPException(status_code=404, detail=f"No item {item_id!r}")


def with_view(item: dict[str, Any], view_id: str | None) -> dict[str, Any]:
    """Apply one of the item's ``views`` (a toggle such as Beats | Manuscript | Both).

    Each view is ``{id, label, ...}``; its other keys (``path``, ``view_path``, ``style``,
    ``tabs``) override the item's. An unknown or missing ``view_id`` selects the first view."""
    views = [v for v in item.get("views") or [] if isinstance(v, dict) and v.get("id")]
    if not views:
        return item
    view = next((v for v in views if str(v["id"]) == str(view_id or "")), views[0])
    overrides = {k: v for k, v in view.items() if k not in ("id", "label")}
    return {**item, **overrides, "active_view": str(view["id"])}


def _item_label(item: dict[str, Any]) -> str:
    """Return the displayed item label, including compatibility overrides."""
    if item.get("id") == "build_compass":
        return "MANIFEST"
    return str(item.get("label", item.get("id", "")))


def _story_tags() -> dict[str, dict[str, str]]:
    """Return console.yaml ``stories``: code -> {label, color, icon}, for story badges."""
    try:
        stories = require_config().get("stories") or {}
    except HTTPException:
        return {}
    return {str(code): dict(cfg) for code, cfg in stories.items() if isinstance(cfg, dict)}


def _story_badge(tag: dict[str, str], *, label: bool = False) -> str:
    """Render one story's color/icon badge; with ``label``, a chip that also names the story."""
    color = html.escape(str(tag.get("color") or _DEFAULT_DOT), quote=True)
    icon = html.escape(str(tag.get("icon") or ""))
    name = html.escape(str(tag.get("label") or ""))
    if label:
        return (f"<span class='story-chip' style='--story:{color}'>"
                f"<span class='story-icon'>{icon}</span>{name}</span>")
    return (f"<span class='story-badge' style='--story:{color}' title='{name}' aria-hidden='true'>"
            f"{icon}</span>")


#: A card's story line in a generated reading view: ``<p><em>1771 · Frooth · Team Red</em></p>``,
#: optionally followed by a ``<span class="people">`` of cast and character icons.
_STORY_LINE_RE = re.compile(r'<p><em>([^<]*)</em>\s*(<span class="people">.*?)?</p>', re.S)


def _decorate_story_lines(rendered: str) -> str:
    """Replace configured story names in card story lines with their color/icon chips; the card's
    cast and character icons stay on the same line, right-aligned."""
    by_label = {str(t.get("label")): t for t in _story_tags().values() if t.get("label")}
    if not by_label:
        return rendered

    def chips(match: re.Match[str]) -> str:
        parts = match.group(1).split(" · ")
        if not any(html.unescape(part) in by_label for part in parts):
            return match.group(0)
        shown = [_story_badge(by_label[html.unescape(part)], label=True)
                 if html.unescape(part) in by_label else f"<span>{part}</span>" for part in parts]
        return f"<p class='story-line'>{''.join(shown)}{match.group(2) or ''}</p>"

    return _STORY_LINE_RE.sub(chips, rendered)


def nav_model() -> list[dict[str, Any]]:
    """Group items into sidebar sections, config order first.

    Items whose backing file does not exist are hidden from the sidebar; they
    reappear automatically once the file is created — no console.yaml rewrite needed.

    """
    config_sections = require_config().get("sections", [])
    config_map = {s["id"]: s for s in config_sections}

    by_section: dict[str, list[dict[str, Any]]] = {}
    order: list[str] = []
    for item in items():
        if not _item_file_exists(item):
            continue
        sid = item.get("section", "project_pages")
        # Compatibility for target-local consoles created before Plan Compass moved
        # into Analysis. ANALYSIS.md is the lifecycle authority for the move.
        if item.get("id") == "plan_compass" and (PROJECT_ROOT / "ANALYSIS.md").is_file():
            sid = "analyze"
        if sid not in by_section:
            by_section[sid] = []
            order.append(sid)
        by_section[sid].append(item)

    config_ids = [s["id"] for s in config_sections]
    always_visible = {"setup", "analyze", "implement", "refit", "plan"}
    ordered_ids = [sid for sid in config_ids if sid in by_section or sid in always_visible]
    ordered_ids += [sid for sid in order if sid not in config_ids]

    sections = []
    for sid in ordered_ids:
        docs = sorted(by_section.get(sid, []), key=lambda d: d.get("order", 0))
        sec_cfg = config_map.get(sid, {})
        label = sec_cfg.get("label", sid.replace("_", " ").title())
        if sid in {"implement", "plan"} and str(label).casefold() == "implement":
            label = "Build"
        if sid == "core" and label != "":
            label = _current_project_name()
        sections.append({
            "id": sid,
            "label": label,
            "dot": sec_cfg.get("dot", _DEFAULT_DOT),
            "collapsed": sec_cfg.get("collapsed", False),
            "pinned": sec_cfg.get("pinned", False),
            "expandable": sec_cfg.get("expandable", False),
            "groups": sec_cfg.get("groups", []),
            "items": docs,
        })
    return sections


# ── File resolution ─────────────────────────────────────────────────────────────


def resolve_path(path_value: str) -> Path:
    """Resolve a config path relative to Console/, confined to the project root
    (the directory containing Console/) so siblings like ../evidence are reachable."""
    base_dir = _current_base_dir()
    project_root = _current_project_root()
    path = (base_dir / path_value).resolve()
    if project_root not in path.parents and path != project_root:
        raise HTTPException(status_code=400, detail=f"Path escapes the project: {path_value}")
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Missing file: {path_value}")
    return path


def resolve_write_path(path_value: str) -> Path:
    """Resolve for write: confined within the project root; creates parent dirs; file need not exist."""
    base_dir = _current_base_dir()
    project_root = _current_project_root()
    path = (base_dir / path_value).resolve()
    if project_root not in path.parents and path != project_root:
        raise HTTPException(status_code=400, detail=f"Path escapes the project: {path_value}")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _md(text: str) -> str:
    return markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])


def _inline_md(text: str) -> str:
    rendered = _md(text).strip()
    if rendered.startswith("<p>") and rendered.endswith("</p>"):
        rendered = rendered[3:-4]
    return rendered


def _strip_frontmatter(text: str) -> str:
    """Remove YAML frontmatter (--- block) if present at the top of the text."""
    if text.startswith("---\n") or text.startswith("---\r\n"):
        end = text.find("\n---", 4)
        if end != -1:
            return text[end + 4 :].lstrip("\n")
    return text


def _split_frontmatter(text: str) -> tuple[dict[str, Any] | None, str]:
    """Return (parsed YAML frontmatter or None, body). Unparseable frontmatter yields None."""
    if text.startswith("---\n") or text.startswith("---\r\n"):
        end = text.find("\n---", 4)
        if end != -1:
            try:
                meta = yaml.safe_load(text[4:end])
            except yaml.YAMLError:
                meta = None
            return (meta if isinstance(meta, dict) else None), text[end + 4 :].lstrip("\n")
    return None, text


STATUS_SHORT = {"accepted": "A", "draft": "D", "revised": "V", "final": "F", "parked": "P",
                "rejected": "X", "inbox": "I", "triaged": "T"}


def _status_badge(value: Any, compact: bool) -> str:
    """Status badge; ``compact`` shows a one-letter code with the full state as tooltip."""
    v = html.escape(str(value))
    text = STATUS_SHORT.get(str(value), v[:1].upper()) if compact else v
    return f"<span class='fm-badge fm-status fm-v-{v}' title='{v}'>{html.escape(text)}</span>"


#: Parsed-record cache: path -> (mtime_ns, size, meta, body). Re-parsed only when the file changes.
_RECORD_CACHE: dict[str, tuple[int, int, dict[str, Any] | None, str]] = {}


def _record_suffix(item: dict[str, Any]) -> str:
    return ".json" if item.get("record_format") == "json" else ".md"


def _json_card(raw: str, path: Path) -> dict[str, Any]:
    try:
        card = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid JSON card: {path.name}") from exc
    if not isinstance(card, dict) or not isinstance(card.get("body"), str):
        raise HTTPException(status_code=422, detail=f"Expected a Markdown body in {path.name}")
    return card


def _read_record(path: Path) -> tuple[dict[str, Any] | None, str]:
    """Return (frontmatter, body) for ``path``, cached on (mtime_ns, size)."""
    st = path.stat()
    key = str(path)
    hit = _RECORD_CACHE.get(key)
    if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return hit[2], hit[3]
    raw = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        meta = _json_card(raw, path)
        body = meta.pop("body")
    else:
        meta, body = _split_frontmatter(raw)
    _RECORD_CACHE[key] = (st.st_mtime_ns, st.st_size, meta, body)
    return meta, body


def _backlink_index(item: dict[str, Any]) -> dict[str, list[tuple[str, str]]]:
    """Return {target_id: [(source_type, source_id), ...]} over ``item['backlinks']`` dirs."""
    index: dict[str, list[tuple[str, str]]] = {}
    for rel in item.get("backlinks") or []:
        try:
            directory = resolve_path(rel)
        except HTTPException:
            continue
        for path in sorted(directory.rglob("*" + _record_suffix(item))):
            meta, _ = _read_record(path)
            links = (meta or {}).get("links")
            if not isinstance(links, dict):
                continue
            stype = str(meta.get("type") or directory.name)
            sid = str(meta.get("id") or path.stem)
            targets: set[str] = set()
            for t in links.values():
                targets.update(str(x) for x in (t if isinstance(t, list) else [t]) if x not in (None, ""))
            for target in targets:
                index.setdefault(target, []).append((stype, sid))
    return index


def _record_backlinks(
    item: dict[str, Any],
    record_id: str,
    self_type: str = "",
    index: dict[str, list[tuple[str, str]]] | None = None,
) -> dict[str, list[str]]:
    """Return {source_type: [ids]} of records in ``item['backlinks']`` dirs that link to record_id."""
    index = _backlink_index(item) if index is None else index
    found: dict[str, list[str]] = {}
    for stype, sid in index.get(record_id, []):
        if sid == record_id and stype == self_type:
            continue
        found.setdefault(stype, []).append(sid)
    return found


#: Record keys shown in the card header or footer rather than as fields.
_FM_HEAD_KEYS = ("id", "title", "type", "status", "links", "source", "updated")


def _fm_label(key: str) -> str:
    """Humanise a record key: ``good_trait_1`` -> ``Good trait 1``, ``links.timeline`` -> ``Links › timeline``."""
    text = " \u203a ".join(part.replace("_", " ").strip() for part in str(key).split("."))
    return text[:1].upper() + text[1:]


def _fm_value(value: Any) -> str:
    """Render one field value; ``(proposed)`` values are flagged for review."""
    if isinstance(value, (list, tuple)):
        value = ", ".join(map(str, value))
    text = str(value)
    cls = " class='fm-proposed'" if text.startswith("(proposed)") or text.startswith("[SUGGESTED]") else ""
    return f"<dd{cls}>{html.escape(text)}</dd>"


def _entity_item_map(item: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Map a record type to the markdown_directory item holding it.

    Uses the item's ``entity_items`` when configured; otherwise a directory named ``<type>`` or
    ``<type>s`` holds records of that type.
    """
    configured = (item or {}).get("entity_items") or {}
    out: dict[str, dict[str, Any]] = {}
    try:
        all_items = items()
    except Exception:  # noqa: BLE001 - card rendering must not fail on config lookup
        return out
    by_id = {str(i.get("id")): i for i in all_items}
    for etype, target_id in configured.items():
        if str(target_id) in by_id:
            out[str(etype)] = by_id[str(target_id)]
    for candidate in all_items:
        if candidate.get("type") != "markdown_directory" or not candidate.get("path"):
            continue
        name = Path(str(candidate["path"])).name
        for etype in (name, name[:-1] if name.endswith("s") else name):
            out.setdefault(etype, candidate)
    return out


def _fm_chip(etype: str, rid: str, entities: dict[str, dict[str, Any]]) -> str:
    """Link chip showing the target record's title; plain ID chip when the record is unknown."""
    target = entities.get(etype)
    if target:
        try:
            path = resolve_path(target["path"]) / (rid + _record_suffix(target))
            if path.is_file():
                meta, _ = _read_record(path)
                title = str((meta or {}).get("title") or rid)
                href = f"/?item={quote(str(target['id']))}&file={quote(rid + _record_suffix(target))}"
                return (f"<a class='fm-chip' href='{html.escape(href, quote=True)}' "
                        f"title='{html.escape(f'{etype}: {rid}', quote=True)}'>{html.escape(title)}</a>")
        except HTTPException:
            pass
    return f"<span class='fm-chip fm-chip-missing' title='{html.escape(etype, quote=True)}'>{html.escape(rid)}</span>"


def _fm_group(heading: str, fields: list[str]) -> str:
    if not fields:
        return ""
    return (f"<section class='fm-group'><h4>{html.escape(heading)}</h4>"
            f"<dl class='fm-grid'>{''.join(fields)}</dl></section>")


def _render_frontmatter_card(
    meta: dict[str, Any],
    backlinks: dict[str, list[str]] | None = None,
    item: dict[str, Any] | None = None,
) -> str:
    """Render record frontmatter as a card: title, badges and ID, grouped fields, link chips, provenance."""
    esc = lambda v: html.escape(str(v))  # noqa: E731
    empty = (None, "", [], {})
    badges = ""
    if meta.get("type") not in empty:
        badges += f"<span class='fm-badge fm-type fm-v-{esc(meta['type'])}'>{esc(meta['type'])}</span>"
    if meta.get("status") not in empty:
        badges += _status_badge(meta["status"], False)
    if meta.get("id") not in empty:
        badges += f"<code class='fm-id'>{esc(meta['id'])}</code>"
    field = lambda k, v: f"<div class='fm-field'><dt>{esc(_fm_label(k))}</dt>{_fm_value(v)}</div>"  # noqa: E731
    details: list[str] = []
    groups: list[str] = []
    for key, value in meta.items():
        if key in _FM_HEAD_KEYS or value in empty:
            continue
        if isinstance(value, dict):
            groups.append(_fm_group(_fm_label(key), [field(k, v) for k, v in value.items() if v not in empty]))
        else:
            details.append(field(key, value))
    entities = _entity_item_map(item) if (meta.get("links") or backlinks) else {}
    link_fields: list[str] = []
    links = meta.get("links") if isinstance(meta.get("links"), dict) else {}
    for ltype, targets in links.items():
        targets = targets if isinstance(targets, list) else [targets]
        chips = "".join(_fm_chip(str(ltype), str(t), entities) for t in targets if t not in empty)
        if chips:
            link_fields.append(f"<div class='fm-field fm-wide'><dt>{esc(_fm_label(ltype))}</dt><dd>{chips}</dd></div>")
    back_fields = [
        f"<div class='fm-field fm-wide'><dt>{esc(_fm_label(stype))}</dt>"
        f"<dd>{''.join(_fm_chip(stype, i, entities) for i in ids)}</dd></div>"
        for stype, ids in (backlinks or {}).items()
    ]
    foot = []
    if meta.get("source") not in empty:
        foot.append(f"Source <span>{esc(meta['source'])}</span>")
    if meta.get("updated") not in empty:
        foot.append(f"Updated <span>{esc(meta['updated'])}</span>")
    title = f"<h2 class='fm-title'>{esc(meta['title'])}</h2>" if meta.get("title") else ""
    return (
        f"<div class='fm-card'><div class='fm-head'>{title}<div class='fm-badges'>{badges}</div></div>"
        f"{_fm_group('Details', details)}{''.join(groups)}"
        f"{_fm_group('Links', link_fields)}{_fm_group('Linked from', back_fields)}"
        + (f"<div class='fm-foot'>{' &middot; '.join(foot)}</div>" if foot else "")
        + "</div>"
    )


def _render_md_document(item: dict[str, Any], raw: str) -> str:
    """Render markdown source honouring the item's ``frontmatter`` option (``strip`` default, ``card``)."""
    return _render_record(item, *_split_frontmatter(raw))


def _render_record(item: dict[str, Any], meta: dict[str, Any] | None, body: str) -> str:
    body = _strip_leading_h1(body)
    card = ""
    if meta and item.get("frontmatter") == "card":
        back = _record_backlinks(item, str(meta.get("id")), str(meta.get("type") or "")) if item.get("backlinks") and meta.get("id") else None
        card = _render_frontmatter_card(meta, back, item)
    rendered = _render_markdown_tabbed(item, body) if item.get("tabs") else _md(body)
    return card + rendered


def _strip_leading_h1(text: str) -> str:
    """Suppress a file's leading H1 when QuarterDeck already supplies the document title."""
    return re.sub(r"\A[ \t]*# [^\n]*(?:\n+|$)", "", text, count=1)


def _split_h2_sections(text: str) -> list[tuple[str, str]]:
    """Split markdown at ## headings. Returns (tab_label, content) pairs."""
    parts = re.split(r"^## (.+)$", text, flags=re.MULTILINE)
    result: list[tuple[str, str]] = []
    intro = parts[0].strip()
    if intro:
        body = re.sub(r"^# [^\n]*(?:\n|$)", "", intro, count=1).strip()
        if body:
            result.append(("Overview", body))
    for i in range(1, len(parts) - 1, 2):
        label = parts[i].strip()
        content = parts[i + 1].strip() if i + 1 < len(parts) else ""
        if label or content:
            result.append((label, content))
    return result


def _render_markdown_tabbed(item: dict[str, Any], text: str) -> str:
    """Render markdown with ## sections as switchable tabs."""
    sections = _split_h2_sections(text)
    if not sections:
        return _md(text)
    tab_btns = "".join(
        f"<button class='md-tab-btn{' active' if i == 0 else ''}' onclick='mdTab(this,{i})'>"
        f"{html.escape(t)}</button>"
        for i, (t, _) in enumerate(sections)
    )
    tab_panes = "".join(
        f"<div class='md-tab-pane{' active' if i == 0 else ''}' data-tab='{i}'>{_md(c)}</div>"
        for i, (_, c) in enumerate(sections)
    )
    return (
        f"<div class='md-tabs'><div class='md-tab-bar'>{tab_btns}</div>"
        f"<div class='md-tab-body'>{tab_panes}</div></div>"
    )


def _render_help_note(item: dict[str, Any]) -> str:
    help_text = str(item.get("help_text", "")).strip()
    if not help_text:
        return ""
    return f"<div class='page-note'>{html.escape(help_text)}</div>"


# ── Renderers (one per type; each takes the item dict) ──────────────────────────


#: An h3 block and its prose, up to the next heading. Drydock embeds reader documentation in
#: SEA_TRIALS.md this way; each block renders as a standout note.
_DOC_BLOCK_RE = re.compile(r"(?ms)^### .+?(?=^\#{1,3} |\Z)")


def _render_sea_trials(text: str) -> str:
    """Render Sea Trials, boxing each embedded documentation block."""
    parts: list[str] = []
    position = 0
    for match in _DOC_BLOCK_RE.finditer(text):
        if match.start() > position:
            parts.append(_md(text[position : match.start()]))
        parts.append(f"<div class='doc-note'>{_md(match.group(0))}</div>")
        position = match.end()
    if position < len(text):
        parts.append(_md(text[position:]))
    return "".join(parts)


def render_markdown_item(item: dict[str, Any]) -> str:
    raw = resolve_path(item["path"]).read_text(encoding="utf-8")
    text = _strip_leading_h1(_strip_frontmatter(raw))
    helper = _render_help_note(item)
    if item.get("frontmatter") == "card":
        return helper + _render_md_document(item, raw)
    if item.get("id") == "analysis":
        text = re.sub(r"(?m)^\|\s*ID\s*\|\s*Story\s*\|", "| Story ID | Story |", text)
        rendered = _render_markdown_tabbed(item, text) if item.get("tabs") else _md(text)
        return helper + f"<div class='analysis-doc'>{rendered}</div>"
    if item.get("id") == "sea_trials":
        return helper + f"<div class='sea-trials-doc'>{_render_sea_trials(text)}</div>"
    rendered = _render_markdown_tabbed(item, text) if item.get("tabs") else _md(text)
    return helper + _styled(item, rendered)


def _styled(item: dict[str, Any], rendered: str) -> str:
    """Wrap rendered markdown in the item's optional ``style`` (``reader``: prose with quoted asides)."""
    rendered = _decorate_story_lines(rendered)
    style = str(item.get("style") or "").strip()
    if not style:
        return rendered
    return f"<div class='{html.escape(style, quote=True)}-doc'>{rendered}</div>"


def _render_view_path(item: dict[str, Any], source: Path) -> str | None:
    """Render ``view_path``, a generated reading view of an editable source, or None when absent."""
    try:
        view = resolve_path(str(item["view_path"]))
    except HTTPException:
        return None
    rendered = _md(_strip_leading_h1(_strip_frontmatter(view.read_text(encoding="utf-8"))))
    note = ""
    if source.exists() and source.stat().st_mtime > view.stat().st_mtime:
        regen = str(item.get("regen") or "").strip()
        hint = f" Run <code>{html.escape(regen)}</code> to refresh it." if regen else ""
        note = f"<div class='page-note'>The source was edited after this view was generated.{hint}</div>"
    return note + rendered


#: ``- [ ] Ed: text`` / ``- [x] Prompt: `text` `` / ``- [ ] Run: `cmd` `` with optional trailing ``(ID)``.
_TASK_RE = re.compile(r"^(\s*[-*] \[)([ xX])(\] )(?:(Ed|Prompt|Run):\s*)?(.*?)\s*$")
_TASK_REF_RE = re.compile(r"\s+\(([A-Z][A-Z0-9]*-\d+)\)$")


def _checklist_section(raw: str, heading: str) -> tuple[int, int] | None:
    """Return [start, end) line indexes of the body under ``heading`` (exact line), or None."""
    lines = raw.split("\n")
    level = len(heading) - len(heading.lstrip("#"))
    for i, line in enumerate(lines):
        if line.strip() == heading.strip():
            end = len(lines)
            for j in range(i + 1, len(lines)):
                m = re.match(r"^(#{1,6}) ", lines[j])
                if m and len(m.group(1)) <= level:
                    end = j
                    break
            return i + 1, end
    return None


def _render_task_row(item_id: str, index: int, line: str) -> str:
    m = _TASK_RE.match(line)
    checked = m.group(2).lower() == "x"
    kind = (m.group(4) or "Ed").lower()
    text = m.group(5)
    ref = ""
    rm = _TASK_REF_RE.search(text)
    if rm:
        ref, text = rm.group(1), text[: rm.start()]
    copy_text = text.strip().strip("`") if kind in ("prompt", "run") else ""
    body = _inline_md(text) if text else ""
    copy_btn = (
        f"<button class='ck-copy' data-copy='{html.escape(copy_text, quote=True)}' "
        "onclick=\"qdCopy(this)\">copy</button>" if copy_text else ""
    )
    return (
        f"<li class='ck-row ck-{kind}{' ck-done' if checked else ''}'>"
        f"<input type='checkbox' class='ck-box'{' checked' if checked else ''} "
        f"data-line='{index}' data-text='{html.escape(line, quote=True)}' "
        f"onchange=\"toggleTask('{item_id}', this)\">"
        f"<span class='ck-kind'>{kind.upper()}</span>"
        f"<span class='ck-text'>{body}</span>{copy_btn}"
        f"<span class='ck-ref'>{html.escape(ref)}</span></li>"
    )


def _render_checklist_document(item: dict[str, Any], raw: str) -> str | None:
    """Render ``raw`` with the configured ``checklist`` section as interactive task rows."""
    heading = str(item.get("checklist") or "").strip()
    span = _checklist_section(raw, heading) if heading else None
    if not span:
        return None
    lines = raw.split("\n")
    start, end = span
    rows, extra = [], []
    for idx in range(start, end):
        if _TASK_RE.match(lines[idx]):
            rows.append(_render_task_row(html.escape(item["id"]), idx, lines[idx]))
        elif lines[idx].strip():
            extra.append(lines[idx])
    pre = "\n".join(lines[: start - 1])
    post = "\n".join(lines[end:])
    title = html.escape(heading.lstrip("#").strip())
    return (
        _render_md_document(item, pre)
        + f"<h2>{title}</h2><ul class='checklist'>{''.join(rows)}</ul>"
        + (_md("\n".join(extra)) if extra else "")
        + _md(post)
    )


def toggle_task_line(raw: str, line: int, expected: str, checked: bool) -> str:
    """Flip one task checkbox. Refuses if the line moved or is not a task."""
    lines = raw.split("\n")
    if not 0 <= line < len(lines) or lines[line] != expected or not _TASK_RE.match(expected):
        raise HTTPException(status_code=409, detail="Checklist changed on disk; reload and retry")
    m = _TASK_RE.match(expected)
    lines[line] = m.group(1) + ("x" if checked else " ") + expected[m.end(2):]
    return "\n".join(lines)


def render_editable_markdown(item: dict[str, Any]) -> str:
    """Markdown that the human can edit in place. Renders the doc plus an Edit
    toggle; Save POSTs the raw source back to the file (creates the file if absent)."""
    item_id = html.escape(item["id"])
    try:
        source = resolve_path(item["path"])
        raw = source.read_text(encoding="utf-8")
        rendered = (item.get("view_path") and _render_view_path(item, source)) or _render_checklist_document(
            item, raw
        ) or _render_md_document({**item, "tabs": False}, raw)
        rendered = _styled(item, rendered)
    except HTTPException:
        raw = ""
        rendered = "<p><em>File not yet created — edit and save to create it.</em></p>"
    helper = _render_help_note(item)
    view = html.escape(str(item.get("active_view") or ""), quote=True)
    return (
        f"<div class='editable' data-item='{item_id}' data-view='{view}'>"
        f"{helper}"
        f"<div class='doc-view'>{rendered}</div>"
        f"<div class='doc-edit' style='display:none'>"
        f"<textarea class='doc-source' spellcheck='false'>{html.escape(raw)}</textarea>"
        f"<div class='doc-edit-actions'>"
        f"<button class='save-btn' onclick=\"saveDoc('{item_id}')\">Save</button>"
        f"<button class='cancel-btn' onclick=\"cancelDoc('{item_id}')\">Cancel</button></div>"
        f"</div></div>"
    )


def render_markdown_directory(item: dict[str, Any]) -> str:
    """Render a directory of Markdown files with an initially empty selector."""
    directory = resolve_path(item["path"])
    if not directory.is_dir():
        raise HTTPException(status_code=404, detail=f"Missing directory: {item['path']}")
    files = sorted(
        path.relative_to(directory).as_posix() for path in directory.rglob("*" + _record_suffix(item)) if path.is_file()
    )
    item_id = html.escape(item["id"], quote=True)
    options = ["<option value=''>Select a filename…</option>"] + [
        f"<option value='{html.escape(name, quote=True)}'>{html.escape(name)}</option>"
        for name in files
    ]
    selected = str(item.get("selected_file", ""))
    if selected.endswith(".md") and _record_suffix(item) == ".json":
        # Existing bookmarks carry the previous filename.
        selected = selected[:-3] + ".json"
    if item.get("table"):
        return _render_directory_table(item, directory, files, selected)
    body = "<p class='empty'>Select a filename to view it.</p>"
    if selected:
        candidate = (directory / selected).resolve()
        if directory not in candidate.parents or candidate.suffix.lower() != _record_suffix(item):
            raise HTTPException(status_code=400, detail="Invalid Markdown filename")
        if not candidate.is_file():
            raise HTTPException(status_code=404, detail=f"Missing file: {selected}")
        body = _render_record(item, *_read_record(candidate))
    return (
        f"<h1>{html.escape(item.get('label', 'Documents'))}</h1>"
        f"<label class='directory-selector' for='directory-file-{item_id}'>Filename</label>"
        f"<select id='directory-file-{item_id}' onchange=\"loadDirectory('{item_id}', this.value)\">"
        f"{''.join(options)}</select><div class='directory-document'>{body}</div>"
    )


def _directory_cell(meta: dict[str, Any], body: str, column: str, stem: str) -> str:
    """Return one table cell value: frontmatter key, ``id`` (falls back to stem), or ``text`` (body)."""
    if column == "text":
        flat = " ".join(body.split())
        return flat if len(flat) <= 160 else flat[:157] + "..."
    if column == "id":
        return str(meta.get("id") or stem)
    value: Any = meta
    for part in column.split("."):
        value = value.get(part, "") if isinstance(value, dict) else ""
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return "" if value is None else str(value)


def _render_directory_table(
    item: dict[str, Any], directory: Path, files: list[str], selected: str
) -> str:
    """Render a markdown_directory as a sortable record table (``table:`` config).

    Config: ``table: {columns: [id, date, text], sort: date}``. Columns are frontmatter keys;
    ``text`` is the body. Rows open the record; a selected record shows with a back link.
    """
    item_id = html.escape(item["id"], quote=True)
    label = html.escape(item.get("label", "Documents"))
    if selected:
        candidate = (directory / selected).resolve()
        if directory not in candidate.parents or candidate.suffix.lower() != _record_suffix(item):
            raise HTTPException(status_code=400, detail="Invalid Markdown filename")
        if not candidate.is_file():
            raise HTTPException(status_code=404, detail=f"Missing file: {selected}")
        back = f"<p><a href='#' onclick=\"loadDirectory('{item_id}', '');return false;\">&larr; {label}</a></p>"
        return back + _render_record(item, *_read_record(candidate))
    config = item["table"] if isinstance(item["table"], dict) else {}
    columns = [str(c) for c in config.get("columns") or ["id", "title", "status"]]
    sort_key = str(config.get("sort") or columns[0])
    filter_key = str(config.get("filter") or "")
    filter_cols = [str(c) for c in config.get("filters") or ["story", "status"] if str(c) in columns]
    index = _backlink_index(item) if any(c.startswith("backlinks.") for c in columns) else None
    rows = []
    for name in files:
        meta, body = _read_record(directory / name)
        meta = meta or {}
        stem = Path(name).stem
        if index is not None:
            meta = {**meta, "backlinks": _record_backlinks(item, str(meta.get("id") or stem), str(meta.get("type") or ""), index)}
        cells = [_directory_cell(meta, body, col, stem) for col in columns]
        group = _directory_cell(meta, body, filter_key, stem) if filter_key else ""
        rows.append((_directory_cell(meta, body, sort_key, stem), cells, name, group))

    def _sort_key(row: tuple[str, list[str], str, str]) -> tuple[bool, int, float, str, str]:
        value = row[0]
        try:
            return (value == "", 0, float(value), "", row[2])
        except ValueError:
            return (value == "", 1, 0.0, value, row[2])

    rows.sort(key=_sort_key)
    head = "".join(
        f"<th class='dir-sort' data-col='{i}' title='Sort by {html.escape(c)}' "
        "onclick=\"qdSortTable(this)\">"
        f"{html.escape(c.split('.')[-1])}<span class='dir-arrow'></span></th>"
        for i, c in enumerate(columns)
    )
    col_index = {c: i for i, c in enumerate(columns)}
    trs = "".join(
        f"<tr class='dir-row' data-group='{html.escape(group, quote=True)}'"
        + "".join(
            f" data-f-{html.escape(fc.replace('.', '-'), quote=True)}='{html.escape(cells[col_index[fc]], quote=True)}'"
            for fc in filter_cols
        )
        + f" onclick=\"loadDirectory('{item_id}', '{html.escape(name, quote=True)}')\">"
        + "".join(
            f"<td data-v='{html.escape(c, quote=True)}'>{_status_badge(c, True)}</td>"
            if col == "status" and item.get("compact_status") and c
            else f"<td>{html.escape(c)}</td>"
            for col, c in zip(columns, cells)
        )
        + "</tr>"
        for _, cells, name, group in rows
    )
    selects = []
    for key in ([filter_key] if filter_key else []) + filter_cols:
        attr = "group" if key == filter_key else "f-" + key.replace(".", "-")
        if key == filter_key:
            values = sorted({row[3] for row in rows if row[3]})
        else:
            values = sorted({row[1][col_index[key]] for row in rows if row[1][col_index[key]]})
        if len(values) < 2:
            continue
        opts = "<option value=''>All</option>" + "".join(
            f"<option value='{html.escape(v, quote=True)}'>{html.escape(v)}</option>" for v in values
        )
        selects.append(
            f"<label class='directory-selector'>{html.escape(key.split('.')[-1])} "
            f"<select data-attr='{html.escape(attr, quote=True)}' onchange='qdFilterTable(this)'>{opts}</select></label>"
        )
    toolbar = (
        "<div class='dir-toolbar'>"
        "<input type='search' class='dir-search' placeholder='Filter text…' oninput='qdFilterTable(this)'>"
        f"{''.join(selects)}<span class='dir-count'>{len(rows)} of {len(rows)}</span></div>"
    )
    return (
        f"<h1>{label}</h1>{_render_help_note(item)}<div class='dir-wrap'>{toolbar}"
        f"<table class='dir-table'><thead><tr>{head}</tr></thead><tbody>{trs}</tbody></table></div>"
    )


def render_link_item(item: dict[str, Any]) -> str:
    href = item.get("href", "")
    target = href if re.match(r"^https?://", href) else f"/raw/{item['id']}"
    return (
        f"<h1>{html.escape(item.get('label', 'Link'))}</h1>"
        f"<p><a href='{html.escape(target)}' target='_blank' rel='noopener'>{html.escape(href)}</a></p>"
    )


def _raw_url(item_id: str, variant: str, path: Path) -> str:
    """Build a raw-document URL that is unique per Target and per file revision.

    ``/raw/<item>`` is otherwise identical for every Target, so a browser cache
    keyed on URL alone can serve one Target's document inside another Target's
    page. The Target name and the file's mtime make the cache key exact.
    """
    try:
        revision = int(path.stat().st_mtime)
    except OSError:
        revision = 0
    target = _current_active_target()
    return f"/raw/{item_id}?variant={variant}&target={quote(target, safe='')}&v={revision}"


def render_command_document(item: dict[str, Any]) -> str:
    iid = quote(item["id"], safe="")
    target = quote(_current_active_target(), safe="")
    view = quote(item.get("active_view", ""), safe="")
    return (f"<iframe class='doc-frame' title='{html.escape(_item_label(item))}' "
            f"src='/command-document/{iid}?target={target}&amp;view={view}'></iframe>")


@app.api_route("/command-document/{item_id}", methods=["GET", "POST"], response_class=HTMLResponse)
async def command_document(item_id: str, request: Request):
    from starlette.concurrency import run_in_threadpool

    with _request_context(request):
        item = with_view(find_item(item_id), request.query_params.get("view"))
        if item.get("type") != "command_document":
            raise HTTPException(status_code=404, detail="Unknown command document")
        mode = item.get("active_view", "")
        form = ""
        if request.method == "POST":
            if not item.get("allow_save") or request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
                raise HTTPException(status_code=403, detail="Save unavailable")
            form = (await request.body()).decode("utf-8")
        result = await run_in_threadpool(
            subprocess.run, [*shlex.split(item["command"]), mode, request.method],
            cwd=resolve_path(item.get("cwd", "..")),
            input=json.dumps({"query": dict(request.query_params), "form": form}),
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode:
            raise HTTPException(status_code=400, detail=result.stderr.strip()[-800:])
        return HTMLResponse(result.stdout, headers={"Cache-Control": "no-store"})


def render_document_item(item: dict[str, Any]) -> str:
    """Render a document using priority: html > pdf > md (single format, no tabs)."""
    label = item.get("label", "Document")
    iid = item["id"]
    helper = _render_help_note(item)

    if item.get("path_html"):
        try:
            url = _raw_url(iid, "html", resolve_path(item["path_html"]))
            # HTML documents own the full pane; do not add QuarterDeck title/help chrome above them.
            return f"<iframe class='doc-frame' src='{url}' title='{html.escape(label)}'></iframe>"
        except HTTPException:
            pass

    if item.get("path_pdf"):
        try:
            url = _raw_url(iid, "pdf", resolve_path(item["path_pdf"]))
            return (
                helper
                + f"<p><a href='{url}' target='_blank' rel='noopener' class='pdf-open-btn'>Open PDF ↗</a></p>"
            )
        except HTTPException:
            pass

    if item.get("path_md"):
        try:
            text = _strip_leading_h1(
                _strip_frontmatter(resolve_path(item["path_md"]).read_text(encoding="utf-8"))
            )
            return helper + _md(text)
        except HTTPException:
            pass

    return helper + "<p class='subtle'>No files found for this document.</p>"


def _format_tokens(value: int) -> str:
    """Return a compact token count: 51.5M, 249.8K, or the exact number below 1,000."""
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"{value / 1_000:.1f}K"
    return f"{value:,}"


def _format_duration(seconds: float) -> str:
    """Return a duration as ``1h 23m``, ``5m 22s``, or ``48s``."""
    total = int(round(seconds))
    if total >= 3600:
        return f"{total // 3600}h {(total % 3600) // 60}m"
    if total >= 60:
        return f"{total // 60}m {total % 60}s"
    return f"{total}s"


def _llm_run_status(run: Any) -> tuple[str, str]:
    if run.succeeded:
        return "run-status-success", "Success"
    if run.timed_out:
        return "run-status-failed", "Timed out"
    if run.returncode == 130:
        return "run-status-recorded", "Interrupted"
    if isinstance(run.returncode, int):
        return "run-status-failed", f"Failed · {run.returncode}"
    return "run-status-recorded", "Recorded"


def _llm_stat_card(value: str, label: str) -> str:
    return (
        "<div class='stat'>"
        f"<div class='stat-value'>{html.escape(value)}</div>"
        f"<div class='stat-label'>{html.escape(label)}</div>"
        "</div>"
    )


def _llm_group_table(caption: str, groups: Any, key_header: str) -> str:
    if not groups:
        return ""
    rows = "".join(
        "<tr>"
        f"<td>{html.escape(group.key or '—')}</td>"
        f"<td class='num'>{group.runs}</td>"
        f"<td class='num'>{group.total_input_tokens:,}</td>"
        f"<td class='num'>{group.fresh_input_tokens:,}</td>"
        f"<td class='num'>{group.output_tokens:,}</td>"
        f"<td class='num'>{group.tool_calls:,}</td>"
        f"<td class='num'>{html.escape(_format_duration(group.seconds))}</td>"
        f"<td class='num'>{group.failures or ''}</td>"
        "</tr>"
        for group in groups
    )
    return (
        f"<h3 class='llm-heading'>{html.escape(caption)}</h3>"
        "<div class='run-history-scroll'><table class='run-history-table llm-table'>"
        f"<thead><tr><th>{html.escape(key_header)}</th><th class='num'>Runs</th>"
        "<th class='num'>Input</th><th class='num'>Fresh</th><th class='num'>Output</th>"
        "<th class='num'>Steps</th><th class='num'>Time</th><th class='num'>Failed</th>"
        f"</tr></thead><tbody>{rows}</tbody></table></div>"
    )


_LLM_ESTIMATE_NOTE = (
    "<div class='llm-note'><strong>Reading these numbers.</strong> "
    "<em>Est. prompt</em> is Drydock's own count of the Markdown it assembled and sent "
    "(<code>bytes / 4</code>) — it covers the assembled prompt text only. <em>Input</em> is what "
    "the provider metered, which additionally includes the provider system prompt, tool "
    "definitions, and every file the agent read back during its own loop, re-sent on each turn "
    "of the agentic loop. Agentic commands such as <code>build</code> therefore meter far more "
    "input than the prompt estimate; the two are not comparable totals. "
    "<em>Cached</em> is the cache-read share of input, normalized across providers "
    "(Codex reports input inclusive of cache reads, Claude reports it exclusive). "
    "<em>Steps</em> counts completed tool calls and shell executions in the agent loop.</div>"
)


def render_chair_llm_usage() -> str:
    """Render this target's LLM usage report, rereading llm.jsonl on every call."""
    from drydock.llm_usage import usage_report

    logs_dir = _current_workspace_root() / "logs"
    target = _current_active_target()
    if not (logs_dir / "llm.jsonl").is_file():
        return "<p class='empty'>No LLM execution evidence found.</p>"

    report = usage_report(logs_dir, target)
    if not report.runs:
        return (
            f"<p class='empty'>No LLM executions recorded for {html.escape(target)}.</p>"
            f"{_LLM_ESTIMATE_NOTE}"
        )

    cards = "".join([
        _llm_stat_card(str(report.run_count), "Executions"),
        _llm_stat_card(_format_tokens(report.total_tokens), "Total tokens"),
        _llm_stat_card(_format_tokens(report.fresh_input_tokens), "Fresh input"),
        _llm_stat_card(_format_tokens(report.output_tokens), "Output"),
        _llm_stat_card(f"{report.cache_hit_rate * 100:.1f}%", "Cache hit rate"),
        _llm_stat_card(_format_duration(report.seconds), "Model time"),
        _llm_stat_card(f"{report.tool_calls:,}", "Agent steps"),
        _llm_stat_card(str(len(report.failures)), "Failed runs"),
    ])

    rows: list[str] = []
    for run in report.runs:
        status_class, status = _llm_run_status(run)
        provider = " · ".join(part for part in (run.provider, run.model) if part) or "—"
        detail = run.detail if run.detail != run.command else ""
        detail_html = f"<div class='llm-detail'>{html.escape(detail)}</div>" if detail else ""
        rows.append(
            "<tr>"
            f"<td class='run-time'>{html.escape(run.started_at[:19].replace('T', ' '))}</td>"
            f"<td><span class='run-phase'>{html.escape(run.command or '—')}</span>"
            f"{detail_html}</td>"
            f"<td class='llm-provider'>{html.escape(provider)}</td>"
            f"<td><span class='run-status {status_class}'>{html.escape(status)}</span></td>"
            f"<td class='num'>{run.total_input_tokens:,}</td>"
            f"<td class='num llm-muted'>{run.cached_input_tokens:,}</td>"
            f"<td class='num'>{run.fresh_input_tokens:,}</td>"
            f"<td class='num'>{run.output_tokens:,}</td>"
            f"<td class='num llm-muted'>{run.prompt_tokens_estimate:,}</td>"
            f"<td class='num'>{run.activity.tool_calls or ''}</td>"
            f"<td class='num'>{run.activity.file_changes or ''}</td>"
            f"<td class='num'>{html.escape(_format_duration(run.seconds))}</td>"
            "</tr>"
        )

    failures = ""
    if report.failures:
        items_html = "".join(
            "<li>"
            f"<code>{html.escape(run.command)}</code> "
            f"{html.escape(run.started_at[:19].replace('T', ' '))} "
            f"({html.escape(' · '.join(part for part in (run.provider, run.model) if part))}) — "
            f"{html.escape(run.error or _llm_run_status(run)[1])}"
            "</li>"
            for run in report.failures
        )
        failures = (
            f"<h3 class='llm-heading'>Failures</h3><ul class='llm-failures'>{items_html}</ul>"
        )

    rate_limit = ""
    peak = report.peak_rate_limit_utilization
    if peak is not None:
        rate_limit = (
            f"<p class='llm-rate-limit'>Peak provider rate-limit utilization observed: "
            f"{peak * 100:.0f}%.</p>"
        )

    invalid_note = (
        f" {report.invalid_records} invalid record(s) skipped." if report.invalid_records else ""
    )
    return (
        f"<p class='run-history-summary'>{report.run_count} LLM execution(s) for "
        f"{html.escape(target)}, newest first.{invalid_note} This report is read live from "
        "logs/llm.jsonl.</p>"
        f"<div class='stats llm-stats'>{cards}</div>"
        f"{_LLM_ESTIMATE_NOTE}"
        f"{rate_limit}"
        "<h3 class='llm-heading'>Executions</h3>"
        "<div class='run-history-scroll'><table class='run-history-table llm-table'>"
        "<thead><tr><th>Started (UTC)</th><th>Command</th><th>Provider · Model</th><th>Status</th>"
        "<th class='num'>Input</th><th class='num'>Cached</th><th class='num'>Fresh</th>"
        "<th class='num'>Output</th><th class='num'>Est. prompt</th><th class='num'>Steps</th>"
        "<th class='num'>Files</th><th class='num'>Time</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
        f"{_llm_group_table('By command', report.by_command, 'Command')}"
        f"{_llm_group_table('By provider', report.by_provider, 'Provider · Model')}"
        f"{failures}"
    )


def _build_score_rate(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f}%"


def render_chair_build_report() -> str:
    """Render the post-build report, rereading evidence and llm.jsonl on every call.

    Deliberately withheld while a build is running. A partial report invites conclusions from
    blocks that have not been graded yet, and the evidence files it reads are exactly what a
    running build is still rewriting.
    """
    from drydock.build_report import build_score_report
    from drydock.metadata import get_build_state, get_sub_state

    project_root = _current_project_root()
    target = _current_active_target()
    state = get_build_state(project_root)
    sub_state = get_sub_state(project_root)

    if state != "built" or sub_state != "complete":
        phase = " · ".join(part for part in (state, sub_state) if part) or "unknown"
        return (
            "<p class='empty'>Build report is available once the build completes. "
            f"Current state: {html.escape(phase)}.</p>"
        )

    report = build_score_report(
        target, project_root, records_path=_current_workspace_root() / "logs" / "llm.jsonl"
    )
    if not report.blocks:
        return f"<p class='empty'>No build evidence recorded for {html.escape(target)}.</p>"

    verified = sum(1 for block in report.blocks if block.verified)
    cards = "".join([
        _llm_stat_card(f"{verified}/{len(report.blocks)}", "Blocks verified"),
        _llm_stat_card(f"{report.passed_checks}/{report.total_checks}", "Acceptance criteria"),
        _llm_stat_card(str(report.calls), "LLM calls"),
        _llm_stat_card(str(report.first_call_blocks), "Built first call"),
        _llm_stat_card(str(len(report.repaired_blocks)), "Repaired"),
        _llm_stat_card(_format_tokens(report.total_input), "Total input"),
        _llm_stat_card(_build_score_rate(report.cache_hit_rate), "Cache hit rate"),
        _llm_stat_card(_format_duration(report.elapsed_ms / 1000), "Model time"),
    ])

    rows: list[str] = []
    for block in report.blocks:
        status_class = "run-status-success" if block.verified else "run-status-failed"
        status = "Verified" if block.verified else (block.state or "Failed")
        rows.append(
            "<tr>"
            f"<td><span class='run-phase'>{html.escape(block.name)}</span>"
            f"<div class='llm-detail'>{html.escape(block.block_id)}</div></td>"
            f"<td><span class='run-status {status_class}'>{html.escape(status)}</span></td>"
            f"<td class='num'>{block.passed_checks}/{block.total_checks}</td>"
            f"<td class='num'>{block.calls}</td>"
            f"<td class='num'>{block.total_input:,}</td>"
            f"<td class='num llm-muted'>{block.cached_input:,}</td>"
            f"<td class='num'>{block.fresh_input:,}</td>"
            f"<td class='num'>{block.output:,}</td>"
            f"<td class='num'>{html.escape(_build_score_rate(block.cache_hit_rate))}</td>"
            f"<td class='num'>{html.escape(_format_duration(block.elapsed_ms / 1000))}</td>"
            "</tr>"
        )

    # Every pass of any block that needed more than one, so a repair is legible here rather
    # than only in the evidence file.
    repairs = ""
    if report.repaired_blocks:
        entries: list[str] = []
        for block in report.repaired_blocks:
            passes = "".join(
                "<li>"
                f"<strong>{html.escape(attempt.label)}</strong> — {html.escape(attempt.status)}"
                + (
                    f" · {attempt.passed_checks}/{attempt.total_checks} AC"
                    if attempt.total_checks
                    else ""
                )
                + (
                    f" · {attempt.passed_cases}/{attempt.total_cases} cases"
                    if attempt.passed_cases is not None and attempt.total_cases is not None
                    else ""
                )
                + f" · {attempt.total_input:,} input"
                + f" · {html.escape(_build_score_rate(attempt.cache_hit_rate))} cached"
                + f" · {html.escape(_format_duration(attempt.elapsed_ms / 1000))}"
                + (
                    f"<div class='llm-detail'>stopped: {html.escape(attempt.stop_reason)}</div>"
                    if attempt.stop_reason
                    else ""
                )
                + "</li>"
                for attempt in block.attempts
            )
            entries.append(
                f"<li><code>{html.escape(block.name)}</code>"
                f"<ul class='llm-failures'>{passes}</ul></li>"
            )
        repairs = (
            f"<h3 class='llm-heading'>Repairs</h3><ul class='llm-failures'>{''.join(entries)}</ul>"
        )

    unverified = ""
    if report.failed_blocks:
        items_html = "".join(
            "<li>"
            f"<code>{html.escape(block.name)}</code> — "
            f"{html.escape(block.state or 'not verified')}"
            + (
                f" · failing AC: {html.escape(', '.join(block.failed_check_ids))}"
                if block.failed_check_ids
                else ""
            )
            + (
                f"<div class='llm-detail'>stopped: {html.escape(block.stop_reason)}</div>"
                if block.stop_reason
                else ""
            )
            + "</li>"
            for block in report.failed_blocks
        )
        unverified = (
            f"<h3 class='llm-heading'>Not verified</h3><ul class='llm-failures'>{items_html}</ul>"
        )

    missing = ""
    if report.missing_usage:
        missing = (
            f"<p class='llm-rate-limit'>{len(report.missing_usage)} execution(s) have no usage "
            "record; their tokens read as zero.</p>"
        )

    models = ", ".join(report.models) or "—"
    return (
        f"<p class='run-history-summary'>{len(report.blocks)} block(s) for "
        f"{html.escape(target)} · model {html.escape(models)}. Read live from the target's "
        "evidence files and logs/llm.jsonl.</p>"
        f"<div class='stats llm-stats'>{cards}</div>"
        f"{missing}"
        "<h3 class='llm-heading'>Blocks</h3>"
        "<div class='run-history-scroll'><table class='run-history-table llm-table'>"
        "<thead><tr><th>Block</th><th>Status</th><th class='num'>AC</th><th class='num'>Calls</th>"
        "<th class='num'>Input</th><th class='num'>Cached</th><th class='num'>Fresh</th>"
        "<th class='num'>Output</th><th class='num'>Hit</th><th class='num'>Time</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
        f"{repairs}"
        f"{unverified}"
    )


def render_chair_history() -> str:
    """Render this target's command history, rereading history.jsonl on every call."""
    history_path = _current_workspace_root() / "logs" / "history.jsonl"
    target = _current_active_target()
    if not history_path.is_file():
        return "<p class='empty'>No run history found.</p>"

    records: list[tuple[int, dict[str, Any]]] = []
    invalid = 0
    try:
        lines = history_path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return f"<p class='empty'>Unable to read run history: {html.escape(str(exc))}</p>"
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except (json.JSONDecodeError, TypeError):
            invalid += 1
            continue
        if record.get("target") == target:
            records.append((index, record))
    records.sort(key=lambda entry: (str(entry[1].get("time", "")), entry[0]), reverse=True)
    if not records:
        return f"<p class='empty'>No run history found for {html.escape(target)}.</p>"

    rows: list[str] = []
    for _index, record in records:
        return_code = record.get("return_code")
        if return_code == 0:
            status_class, status = "run-status-success", "Success"
        elif isinstance(return_code, int):
            status_class, status = "run-status-failed", f"Failed · {return_code}"
        else:
            status_class, status = "run-status-recorded", "Recorded"
        command = str(record.get("command", ""))
        phase = _history_phase(command)
        rows.append(
            "<tr>"
            f"<td class='run-time'>{html.escape(str(record.get('time', '')))}</td>"
            f"<td><span class='run-status {status_class}'>{html.escape(status)}</span></td>"
            f"<td><span class='run-phase'>{html.escape(phase)}</span></td>"
            f"<td>{_render_history_command(command)}</td>"
            "</tr>"
        )
    invalid_note = f" {invalid} invalid record(s) skipped." if invalid else ""
    return (
        f"<p class='run-history-summary'>{len(records)} run(s) for {html.escape(target)}, newest first."
        f"{invalid_note} This report is read live from logs/history.jsonl.</p>"
        "<div class='run-history-scroll'><table class='run-history-table'>"
        "<thead><tr><th>Date / Time</th><th>Status</th><th>Phase</th>"
        "<th>Full Command</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


_PHASE_SUBCOMMANDS = {
    "build": {"score", "status"},
    "config": {"set", "show"},
    "document": {"assemble", "generate"},
    "rigging": {"compact", "update", "verify"},
    "run": {"quarterdeck"},
    "score": {"ac", "release"},
}
_GLOBAL_FLAGS_WITH_VALUE = {"--llm-provider", "--model"}


def _history_phase(command: str) -> str:
    """Return the action portion of a recorded Drydock command for the Chair."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    if tokens and tokens[0] == "drydock":
        tokens = tokens[1:]
    while tokens and tokens[0].startswith("-"):
        flag = tokens.pop(0)
        if flag in _GLOBAL_FLAGS_WITH_VALUE and tokens:
            tokens.pop(0)
    if not tokens:
        return "drydock"
    phase = tokens[0]
    if len(tokens) > 1 and tokens[1] in _PHASE_SUBCOMMANDS.get(phase, set()):
        phase = f"{phase} {tokens[1]}"
    return phase


def _render_history_command(command: str) -> str:
    """Render the complete command with its Drydock executable visually distinguished."""
    escaped = html.escape(command)
    if command.startswith("drydock") and (len(command) == 7 or command[7].isspace()):
        suffix = html.escape(command[7:])
        return (
            "<code class='run-command'><span class='run-command-tool'>drydock</span>"
            f"{suffix}</code>"
        )
    return f"<code class='run-command'>{escaped}</code>"


# ── Compass (MANIFEST.md step order/grouping + live prompt-stack cost) ────────────

# The compass is a live, read-only view of the Manifest work graph: feature
# groups → executable steps (story/spike) → folded acceptance post-actions. Each
# step's story-point cost is its full assembled build prompt (COMPASS.md +
# implements/context specs + stack + rules + instructions), derived on demand by
# build.assemble_step and never written back.


def _step_roots():
    """Resolve the per-role file roots the assembler reads, for this Target."""
    from drydock.build import StepRoots
    from drydock.paths import get_rigging_root, get_stack_dir

    project_root = _current_project_root()

    return StepRoots(
        target_dir=project_root,
        blueprint_dir=project_root / "blueprint",
        stack_dir=get_stack_dir(),
        rigging_dir=get_rigging_root(),
    )


def _render_compass_empty() -> str:
    return (
        "<p class='subtle'>No build steps yet. Run <code>drydock plan</code> to "
        "generate <code>MANIFEST.md</code>.</p>"
    )


def _render_step_files(step, duplicate_flags: tuple[bool, ...] | None = None) -> str:
    """Collapsible per-file cost breakdown for one step, grouped by role.

    ``duplicate_flags`` marks files already carried by an earlier story in the
    same build block: the row keeps its full SP but is badged (duplicate) since
    it adds nothing to the grouped prompt. Compact-substituted files are badged
    (compact) and show the compact SP — the cost that actually ships.
    """
    rows = []
    for index, fc in enumerate(step.files):
        miss = " <span class='cmp-miss'>missing</span>" if fc.missing else ""
        badges = ""
        if getattr(fc, "compact_substituted", False):
            badges += "<span class='cmp-badge cmp-badge-compact'>compact</span>"
        if duplicate_flags is not None and duplicate_flags[index]:
            badges += "<span class='cmp-badge cmp-badge-dup'>duplicate</span>"
        rows.append(
            "<li class='cmp-file'>"
            f"<span class='cmp-role'>{html.escape(fc.role)}</span>"
            f"<span class='cmp-fname'>{html.escape(fc.name)}</span>"
            f"{badges}"
            f"<span class='cmp-fsp'>SP {fc.story_points:,}</span>{miss}"
            "</li>"
        )
    if step.instructions_story_points:
        rows.append(
            "<li class='cmp-file'>"
            "<span class='cmp-role'>instructions</span>"
            "<span class='cmp-fname'>(task text)</span>"
            f"<span class='cmp-fsp'>SP {step.instructions_story_points:,}</span>"
            "</li>"
        )
    return (
        "<details class='cmp-detail'><summary>stack breakdown</summary>"
        f"<ul class='cmp-files'>{''.join(rows)}</ul></details>"
    )


def _blueprint_section(text: str, heading: str) -> str:
    """Return one level-two Blueprint section without interpreting its Markdown."""
    match = re.search(
        rf"^##\s+{re.escape(heading)}\s*$\n(?P<body>.*?)(?=^##\s+|\Z)",
        text,
        re.MULTILINE | re.DOTALL,
    )
    return match.group("body").strip() if match else ""


def _substantive_section(body: str) -> bool:
    """Whether an authored review section contains more than the canonical None marker."""
    normalized = " ".join(body.split()).rstrip(".").lower()
    return bool(normalized and normalized not in {"- none", "none"})


def _implemented_blueprints(
    step, document_cache: dict[Path, str]
) -> tuple[tuple[str, Path, str], ...]:
    """Read the Markdown Blueprint files implemented by a rendered story."""
    documents = []
    for file_cost in step.files:
        source = file_cost.source
        if file_cost.role != "implements" or source is None or source.suffix.lower() != ".md":
            continue
        if source not in document_cache:
            try:
                document_cache[source] = source.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
        text = document_cache[source]
        documents.append((file_cost.name, source, text))
    return tuple(documents)


def _render_definition_of_done(
    documents: tuple[tuple[str, Path, str], ...],
    legacy_acs: list,
    state: str,
) -> str:
    """Render Blueprint acceptance plus legacy Manifest gates for one story."""
    from drydock.acceptance import parse_programmatic_acceptance
    from drydock.errors import SpecificationError

    checks = []
    for name, source, _text in documents:
        try:
            checks.extend((name, check) for check in parse_programmatic_acceptance(source))
        except (OSError, UnicodeError, SpecificationError):
            continue

    rows = []
    for source_name, check in checks:
        if state == "closed/verified":
            status = "<span class='cmp-acstatus cmp-ac-pass'>PASS</span>"
        elif state == "closed/failed":
            status = "<span class='cmp-acstatus cmp-ac-failed'>STORY FAILED</span>"
        else:
            status = "<span class='cmp-acstatus cmp-ac-unverified'>UNVERIFIED</span>"
        suite = "<span class='cmp-ackind'>suite</span>" if check.full_suite else ""
        intent = (
            f"<div class='cmp-acintent'>{html.escape(check.intent)}</div>"
            if check.intent and check.intent != check.check_id
            else ""
        )
        rows.append(
            "<li class='cmp-ac cmp-ac-blueprint'>"
            "<div class='cmp-acline'>"
            f"<span class='cmp-acname'>{html.escape(check.check_id)}</span>"
            f"{suite}{status}"
            f"<span class='cmp-acsource'>{html.escape(source_name)}</span>"
            "</div>"
            f"{intent}"
            "<details class='cmp-ac-code'><summary>executable assertion</summary>"
            f"<pre><code>{html.escape(check.code)}</code></pre></details>"
            "</li>"
        )

    for ac in legacy_acs:
        rows.append(
            "<li class='cmp-ac cmp-ac-legacy'>"
            "<div class='cmp-acline'>"
            "<span class='cmp-ackind'>orchestration gate</span>"
            f"<span class='cmp-acname'>{html.escape(ac.name)}</span>"
            + (
                f"<code class='cmp-accheck'>{html.escape(str(ac.fields['check']))}</code>"
                if ac.fields.get("check")
                else ""
            )
            + "</div></li>"
        )

    if not rows:
        return ""
    count = len(checks)
    check_label = "check" if count == 1 else "checks"
    legacy_label = (
        f" · {len(legacy_acs)} orchestration gate{'' if len(legacy_acs) == 1 else 's'}"
        if legacy_acs
        else ""
    )
    opened = " open" if state == "closed/failed" else ""
    return (
        f"<details class='cmp-detail cmp-dod'{opened}>"
        f"<summary>definition of done — {count} programmatic {check_label}{legacy_label}</summary>"
        f"<ul class='cmp-acs'>{''.join(rows)}</ul></details>"
    )


def _render_blueprint_review(
    documents: tuple[tuple[str, Path, str], ...],
) -> tuple[str, str]:
    """Render authored User Acceptance and Guardrails read-only."""
    user_sections = []
    guardrail_sections = []
    for name, _source, text in documents:
        for heading, destination in (
            ("User Acceptance", user_sections),
            ("Guardrails", guardrail_sections),
        ):
            body = _blueprint_section(text, heading)
            if _substantive_section(body):
                destination.append((name, body))

    def render_sections(sections: list[tuple[str, str]]) -> str:
        return "".join(
            "<div class='cmp-review-section'>"
            f"<div class='cmp-review-source'>{html.escape(name)}</div>"
            f"{_md(body)}"
            "</div>"
            for name, body in sections
        )

    user_html = (
        "<details class='cmp-detail cmp-review'>"
        "<summary>user acceptance</summary>"
        f"{render_sections(user_sections)}</details>"
        if user_sections
        else ""
    )
    secondary = [
        ("Guardrails", guardrail_sections),
    ]
    secondary_html = "".join(
        f"<div class='cmp-plan-section'><strong>{label}</strong>{render_sections(sections)}</div>"
        for label, sections in secondary
        if sections
    )
    return user_html, secondary_html


def _render_plan_traceability(block, by_id: dict[str, Any], blueprint_review: str) -> str:
    """Render the human-facing Manifest fields omitted by the compact story header."""

    def field_value(key: str) -> str:
        value = block.fields.get(key, "")
        if isinstance(value, tuple):
            return ", ".join(str(item) for item in value)
        return str(value or "")

    dependencies = []
    for dependency_id in block.depends:
        dependency = by_id.get(dependency_id)
        if dependency is None:
            dependencies.append(dependency_id)
        else:
            dependencies.append(f"{dependency.name} ({dependency.block_id}: {dependency.state})")

    rows = [
        (f"{block.block_type.title()} ID", block.block_id),
        ("Summary", field_value("summary")),
        ("Instructions", field_value("instructions")),
        ("Question", field_value("question")),
        ("Finding", field_value("finding")),
        ("Implements", field_value("implements")),
        ("Covers", field_value("covers")),
        ("Sea Trials", field_value("accepts")),
        ("Scope", field_value("scope")),
        ("Depends on", ", ".join(dependencies)),
        ("Evidence", field_value("evidence")),
        ("Copy", field_value("copy")),
    ]
    table_rows = "".join(
        f"<tr><th>{html.escape(label)}</th><td>{html.escape(value)}</td></tr>"
        for label, value in rows
        if value
    )
    return (
        "<details class='cmp-detail cmp-plan'>"
        "<summary>plan and traceability</summary>"
        f"<table class='cmp-plan-table'><tbody>{table_rows}</tbody></table>"
        f"{blueprint_review}"
        "</details>"
    )


def _stack_tag(step) -> str:
    """Classify a story by what its stack carries: a FEATURE- blueprint makes it
    Feature/Service, a SCREEN- blueprint makes it Screen, and a full (non-compact)
    DATABASE, ARCHITECTURE, or UI_GENERAL document makes it Foundation. First
    match wins, in that priority order.
    """
    has_screen = has_foundation = False
    for fc in step.files:
        name = fc.name.upper()
        if "FEATURE-" in name:
            return "<span class='cmp-stack-tag cmp-stack-feature'>Feature/Service</span>"
        if "SCREEN-" in name:
            has_screen = True
        elif (
            (
                "DATABASE" in name
                or "ARCHITECTURE" in name
                or "UI_GENERAL" in name
                or "UI-GENERAL" in name
            )
            and not getattr(fc, "compact_substituted", False)
            and "_COMPACT" not in name
        ):
            has_foundation = True
    if has_screen:
        return "<span class='cmp-stack-tag cmp-stack-screen'>Screen</span>"
    if has_foundation:
        return "<span class='cmp-stack-tag cmp-stack-foundation'>Foundation</span>"
    return ""


def _feature_options(plan, selected: str | None) -> str:
    """Build the regroup <option> list: every feature plus an Ungrouped choice."""
    opts = ['<option value="">Ungrouped</option>']
    for block in plan.blocks:
        if block.block_type != "feature":
            continue
        sel = " selected" if block.block_id == selected else ""
        opts.append(
            f'<option value="{html.escape(block.block_id)}"{sel}>{html.escape(block.name)}</option>'
        )
    return "".join(opts)


def _fmt_sp(tokens: int) -> str:
    """Render a story-point (token) count compactly: 50000 -> ``50K``."""
    if tokens >= 1000 and tokens % 1000 == 0:
        return f"{tokens // 1000}K"
    if tokens >= 1000:
        return f"{tokens / 1000:.1f}K".replace(".0K", "K")
    return str(tokens)


# Story lifecycle kinds and their shared presentation. ``built`` is the best
# state; ``failed`` the worst. A group takes the color and label of its worst
# story (highest severity).
_KIND_CHIP = {
    "ready": "<span class='cmp-buildable'>Ready To Build</span>",
    "built": "<span class='bp-state bp-done'>Built</span>",
    "failed": "<span class='bp-state bp-failed'>Failed</span>",
    "blocked": "<span class='bp-state bp-blocked'>Blocked</span>",
    "questions": "<span class='bp-state bp-blocked'>Blocked Questions</span>",
}
_KIND_STEP_CLS = {
    "built": " bp-step-done",
    "ready": " cmp-step-buildable",
    "blocked": " cmp-step-blocked",
    "questions": " cmp-step-blocked",
    "failed": " cmp-step-failed",
}
_KIND_GROUP_CLS = {
    "built": " cmp-group-done",
    "ready": " cmp-group-buildable",
    "blocked": " cmp-group-blocked",
    "questions": " cmp-group-blocked",
    "failed": " cmp-group-failed",
}
_KIND_SEVERITY = {"built": 0, "ready": 1, "blocked": 2, "questions": 2, "failed": 3}


def _traffic_light_kind(kinds: list[str]) -> str:
    """Return the block-header traffic-light state for its stories."""
    if "failed" in kinds or "blocked" in kinds:
        return "red"
    if "questions" in kinds:
        return "yellow"
    return "green"


def _traffic_light(kind: str) -> str:
    """Render a compact, accessible red/yellow/green block status icon."""
    labels = {
        "red": "Build Block blocked",
        "yellow": "Build Block has unanswered questions",
        "green": "Build Block ready to build or built",
    }
    lamps = "".join(
        f"<span class='cmp-traffic-lamp cmp-traffic-{color}'></span>"
        for color in ("red", "yellow", "green")
    )
    label = html.escape(labels[kind], quote=True)
    return (
        f"<span class='cmp-traffic-light cmp-traffic-light-{kind}' role='img' "
        f"aria-label='{label}' title='{label}'>{lamps}</span>"
    )


def _render_blueprint_editors(
    documents: tuple[tuple[str, Path, str], ...],
) -> str:
    """Render a collapsed source editor for each authoritative Blueprint artifact."""
    groups = []
    for name, source, text in documents:
        relative = source.relative_to(_current_project_root()).as_posix()
        path_arg = html.escape(json.dumps(relative), quote=True)
        editor_id = "blueprint-" + hashlib.sha256(relative.encode()).hexdigest()[:12]
        editor_id_arg = html.escape(json.dumps(editor_id), quote=True)
        groups.append(
            "<div class='cmp-plan-section'>"
            f"<details class='cmp-detail'><summary>Edit Blueprint — {html.escape(name)}</summary>"
            f"<textarea id='{editor_id}' rows='24'>{html.escape(text)}</textarea>"
            f'<button onclick="saveBlueprintSource({path_arg},{editor_id_arg})">'
            "Save Blueprint</button></details></div>"
        )
    return "".join(groups)


def render_compass(item: dict[str, Any]) -> str:
    """Render MANIFEST.md as the build compass: grouped, costed, editable steps.

    Feature groups carry a story-point rollup; each story/spike step shows its
    assembled prompt cost with a collapsible per-file breakdown and its acceptance
    checks folded beneath as post-actions. Steps whose stack exceeds the context
    warn ceiling are flagged. Constrained reorder/regroup controls move steps and
    features; a move that would break the build topology is rejected.
    """
    from drydock.build import assemble_steps, group_steps
    from drydock.build_plan import parse_build_plan
    from drydock.build_status import build_status
    from drydock.errors import SpecificationError

    project_root = _current_project_root()

    try:
        from drydock.question_gates import synchronize_manifest_question_gates

        synchronize_manifest_question_gates(
            project_root / "MANIFEST.md", project_root / "blueprint"
        )
        plan = parse_build_plan(project_root / "MANIFEST.md")
    except SpecificationError:
        return _render_compass_empty()

    steps = assemble_steps(plan, _step_roots())
    if not steps:
        return _render_compass_empty()
    groups = group_steps(plan, steps)
    status = build_status(plan)
    by_id = plan.by_id()
    # Ready/blocked comes from build_status: depends between stories in the
    # same group are internal sequencing and never block; only unverified
    # dependencies outside the group do. The first group is never blocked.
    buildable = {
        step.block.block_id
        for group_status in status.groups
        for step in group_status.steps
        if step.buildable
    }

    item_id = html.escape(item.get("id", ""))
    acs_by_parent: dict[str, list] = {}
    blueprint_document_cache: dict[Path, str] = {}
    for block in plan.blocks:
        if block.block_type == "ac" and block.parent:
            acs_by_parent.setdefault(block.parent, []).append(block)

    def _story_kind(block_id: str) -> str:
        """Lifecycle kind for one story: ``built`` / ``ready`` / ``failed`` / ``blocked``.

        A story is Built once it has been executed (checksum + commit); the DoD
        outcome then splits Built (passed) from Failed. Every unbuilt story is
        either Ready To Build (all ``depends:`` outside its group verified) or
        Blocked (an external dependency story is not yet built). There is no
        idle pending state and no separate review stage.
        """
        state = by_id[block_id].state if block_id in by_id else "pending"
        # A failed step is resumable (part of the buildable frontier), but it keeps its
        # Failed chip and failure reason so the operator sees why it stopped; resume is the
        # default rerun. Failed therefore takes precedence over the buildable/ready label.
        if state == "closed/failed":
            return "failed"
        if state == "blocked/questions":
            return "questions"
        if block_id in buildable:
            return "ready"
        if state in ("closed/verified", "closed/implemented"):
            return "built"
        return "blocked"

    def _blockers(block_id: str) -> list:
        """The unbuilt external ``depends:`` stories keeping this story Blocked.

        Dependencies on stories in the same group are internal sequencing and
        are never reported as blockers.
        """
        block = by_id.get(block_id)
        if not block:
            return []
        internal: set[str] = set()
        if block.parent and block.parent in by_id:
            internal = {child.block_id for child in plan.children(block.parent)}
        return [
            by_id[dep]
            for dep in block.depends
            if dep in by_id
            and dep not in internal
            and by_id[dep].state not in ("closed/verified", "closed/implemented")
        ]

    def step_controls(step, group_step_count: int) -> str:
        if plan.uses_computed_blocks:
            return ""
        # Story order within a group is irrelevant (the group is built as a unit),
        # so a story exposes change-group controls plus a rename button.
        bid = html.escape(step.block_id)
        name_js = html.escape(step.name, quote=True)
        split_step_btn = (
            f"<button class='cmp-mbtn cmp-split-step' title='Split into its own group' "
            f"onclick=\"compassSplitStep('{item_id}','{bid}')\">⑃ split</button>"
            if group_step_count > 1 and step.parent
            else ""
        )
        return (
            "<span class='cmp-move'>"
            f"<select class='cmp-regroup' title='Move story to another group' "
            f"onchange=\"compassRegroup('{item_id}','{bid}',this.value)\">"
            f"{_feature_options(plan, step.parent)}</select>"
            f"{split_step_btn}"
            f"<button class='cmp-mbtn' title='Rename story' "
            f"onclick=\"compassRename('{item_id}','{bid}','{name_js}')\">✎</button>"
            "</span>"
        )

    def feature_controls(feature_id: str | None, step_count: int = 0) -> str:
        if plan.uses_computed_blocks:
            return ""
        if not feature_id:
            return ""
        fid = html.escape(feature_id)
        fname = html.escape(by_id[feature_id].name if feature_id in by_id else "", quote=True)
        split_btn = (
            f"<button class='cmp-mbtn' title='Split into one group per story' "
            f"onclick=\"compassSplit('{item_id}','{fid}')\">⑃ split</button>"
            if step_count > 1
            else ""
        )
        return (
            "<span class='cmp-move'>"
            f"<button class='cmp-mbtn' title='Move group up' "
            f"onclick=\"compassMove('{item_id}','move_feature','{fid}','up')\">▲</button>"
            f"<button class='cmp-mbtn' title='Move group down' "
            f"onclick=\"compassMove('{item_id}','move_feature','{fid}','down')\">▼</button>"
            f"<button class='cmp-mbtn' title='Rename group' "
            f"onclick=\"compassRename('{item_id}','{fid}','{fname}')\">✎</button>"
            f"{split_btn}"
            "</span>"
        )

    def count_label(count: int, singular: str, plural: str) -> str:
        label = singular if count == 1 else plural
        return f"{count} {label}"

    blueprint_sp = sum(s.own_story_points for s in steps)
    context_sp = sum(s.overhead_story_points for s in steps)
    used_sp = sum(group.total_story_points for group in groups)
    story_n = sum(1 for block in plan.blocks if block.block_type == "story")
    spike_n = sum(1 for block in plan.blocks if block.block_type == "spike")
    spike_html = (
        f"<span class='cmp-count'>{count_label(spike_n, 'spike', 'spikes')}</span>"
        if spike_n
        else ""
    )
    warn_n = sum(1 for s in steps if s.over_warn)
    warn_html = (
        f" <span class='cmp-warn'>{warn_n} story block(s) over {_fmt_sp(steps[0].warn_tokens)} SP</span>"
        if warn_n
        else ""
    )

    if status.buildable_ids:
        buildable_txt = ", ".join(status.buildable_ids)
    elif status.steps_failed:
        failed_ids = ", ".join(b.block_id for b in plan.blocks if b.state == "closed/failed")
        buildable_txt = (
            f"(none — blocked by {status.steps_failed} failed story block(s): {failed_ids})"
        )
    else:
        buildable_txt = "(none)"

    ready_n = len(buildable)
    pending_n = status.steps_pending + status.steps_questions - ready_n
    header = (
        "<div class='cmp-hdr'>"
        "<div class='cmp-hdr-counts'>"
        f"<span class='cmp-count'>{count_label(len(groups), 'Build Block', 'Build Blocks')}</span>"
        f"<span class='cmp-count'>{count_label(story_n, 'story', 'stories')}</span>"
        f"{spike_html}"
        f"<span class='cmp-count cmp-count-built'>"
        f"{status.steps_verified + status.steps_implemented} built</span>"
        f"<span class='cmp-count cmp-count-ready'>{ready_n} ready to build</span>"
        f"<span class='cmp-count cmp-count-blocked'>{pending_n} blocked</span>"
        f"<span class='cmp-count cmp-count-failed'>{status.steps_failed} failed</span>"
        f"<span class='cmp-count cmp-count-sp'>Blueprint SP {blueprint_sp:,} · "
        f"Context SP {context_sp:,} · Used SP {used_sp:,}</span></div>"
        f"<div class='cmp-hdr-buildable'>Buildable now: <strong>{html.escape(buildable_txt)}</strong>"
        f"</div></div>"
    )

    new_group_control = (
        ""
        if plan.uses_computed_blocks
        else f"<button class='cmp-newgroup' onclick=\"compassAddFeature('{item_id}')\">"
        "<span class='cmp-btn-ico'>+</span> New group</button>"
    )
    parts = [
        header,
        "<div class='cmp-toolbar'>"
        f"<span class='cmp-total'>{warn_html}</span>"
        f"<button class='cmp-normalize' title='Run the deterministic build-block optimizer' "
        f"onclick=\"compassNormalize('{item_id}')\">"
        "<span class='cmp-btn-ico'>⇅</span> Optimize build blocks</button>"
        f"{new_group_control}</div>",
    ]

    from drydock.build import group_duplicate_flags, step_incremental_story_points

    for group in groups:
        step_cards = []
        group_flags = group_duplicate_flags(group.steps)
        group_total = len(group.steps)
        group_verified = sum(
            1
            for s in group.steps
            if by_id.get(s.block_id) and by_id[s.block_id].state == "closed/verified"
        )
        for step_index, step in enumerate(group.steps):
            step_flags = group_flags[step_index]
            incremental_sp = step_incremental_story_points(step, step_flags)
            kind = _story_kind(step.block_id)
            state = by_id[step.block_id].state if step.block_id in by_id else "pending"
            block = by_id[step.block_id]
            step_cls = _KIND_STEP_CLS.get(kind, "")
            warn = (
                f" <span class='cmp-warn'>over {_fmt_sp(step.warn_tokens)} SP</span>"
                if step.over_warn
                else ""
            )
            blueprint_documents = _implemented_blueprints(step, blueprint_document_cache)
            dod_html = _render_definition_of_done(
                blueprint_documents,
                acs_by_parent.get(step.block_id, []),
                state,
            )
            user_html, blueprint_review = _render_blueprint_review(blueprint_documents)
            blueprint_editor_html = _render_blueprint_editors(blueprint_documents)
            plan_html = _render_plan_traceability(block, by_id, blueprint_review)
            summary = str(block.fields.get("summary") or "")
            instructions = str(block.fields.get("instructions") or "")
            direction_label = "Direction"
            if block.block_type == "spike" and not instructions:
                instructions = str(block.fields.get("question") or "")
                direction_label = "Question"
            brief_html = (
                f"<div class='cmp-story-summary'>{html.escape(summary)}</div>" if summary else ""
            )
            direction_html = (
                f"<div class='cmp-story-direction'><strong>{direction_label}:</strong> "
                f"{html.escape(instructions)}</div>"
                if instructions and instructions != summary
                else ""
            )
            dependency_names = []
            for dependency in block.depends:
                dependency_block = by_id.get(dependency)
                if dependency_block is None:
                    dependency_names.append(dependency)
                    continue
                dependency_names.append(f"{dependency_block.name} ({dependency_block.state})")
            dependency_html = (
                "<div class='cmp-story-deps'><strong>Depends on:</strong> "
                + ", ".join(html.escape(name) for name in dependency_names)
                + "</div>"
                if dependency_names
                else ""
            )
            finding = (
                str(by_id[step.block_id].fields.get("finding") or "")
                if step.block_id in by_id
                else ""
            )
            fail_html = (
                f"<div class='cmp-fail-reason' title='{html.escape(finding, quote=True)}'>"
                f"⚠ {html.escape(finding)}</div>"
                f"<div class='cmp-fail-action'>{html.escape(BUILD_FAILURE_HINT)}</div>"
                if state == "closed/failed" and finding
                else ""
            )
            blockers = _blockers(step.block_id) if kind == "blocked" else []
            blocked_html = (
                "<div class='cmp-blocked-by'>Blocked by story "
                + ", ".join(f"<strong>{html.escape(b.name)}</strong>" for b in blockers)
                + "</div>"
                if blockers
                else ""
            )
            if kind == "questions":
                blocked_html = (
                    "<div class='cmp-blocked-by'><strong>Unanswered blocking decision exists.</strong> "
                    "Answer the affected DECISIONS.json record in the Decisions panel.</div>"
                )
            done_check = (
                "<span class='bp-check' title='Built'>&#10003;</span>" if kind == "built" else ""
            )
            step_type_tag = (
                f"<span class='cmp-stype cmp-stype-{html.escape(step.block_type)}'>"
                f"{html.escape(step.block_type.upper())}</span>"
            )
            if incremental_sp != step.total_story_points:
                sp_label = (
                    f"<span class='cmp-gsp'>Story Points = {incremental_sp:,} "
                    f"(full {step.total_story_points:,}, "
                    f"overhead {step.overhead_story_points:,})</span>"
                )
            else:
                sp_label = (
                    f"<span class='cmp-gsp'>Story Points = {step.total_story_points:,} "
                    f"(overhead {step.overhead_story_points:,})</span>"
                )
            step_cards.append(
                f"<div class='cmp-step{step_cls}'>"
                "<div class='cmp-shead'>"
                f"{done_check}"
                f"{_KIND_CHIP[kind]}"
                f"{step_type_tag}"
                f"{_stack_tag(step)}"
                f"<span class='cmp-sname'>{html.escape(step.name)}</span>"
                f"{sp_label}{warn}"
                f"{step_controls(step, group_total)}"
                "</div>"
                f"{fail_html}"
                f"{blocked_html}"
                f"{brief_html}{direction_html}{dependency_html}"
                f"{dod_html}"
                f"{user_html}"
                f"{blueprint_editor_html}"
                f"{plan_html}"
                f"{_render_step_files(step, step_flags)}"
                "</div>"
            )
        gname = group.name
        if group.feature_id and group.feature_id in by_id:
            gname = by_id[group.feature_id].name
        # A group is colored and labeled by its worst (highest-severity) story.
        kinds = [_story_kind(s.block_id) for s in group.steps]
        worst = max(kinds, key=lambda k: _KIND_SEVERITY[k]) if kinds else "built"
        gdone_cls = _KIND_GROUP_CLS.get(worst, "")
        gtraffic = _traffic_light(_traffic_light_kind(kinds))
        if group.feature_id:
            fid = html.escape(group.feature_id)
            fname = html.escape(gname, quote=True)
            title_html = (
                f"<span class='cmp-gname cmp-gname-edit' title='Click to rename group' "
                f"onclick=\"compassRename('{item_id}','{fid}','{fname}')\">{html.escape(gname)}</span>"
            )
        else:
            title_html = f"<span class='cmp-gname'>{html.escape(gname)}</span>"
        block_tag = "<span class='cmp-stype cmp-stype-block'>BUILD BLOCK</span>"
        group_summary = (
            str(by_id[group.feature_id].fields.get("summary") or "")
            if group.feature_id and group.feature_id in by_id
            else ""
        )
        group_summary_html = (
            f"<div class='cmp-group-summary'>{html.escape(group_summary)}</div>"
            if group_summary
            else ""
        )
        parts.append(
            f"<div class='cmp-group{gdone_cls}'>"
            "<div class='cmp-ghead'>"
            f"{gtraffic}{block_tag}{title_html}"
            f"<span class='cmp-gsp'>Combined Story Points = {group.total_story_points:,}</span>"
            f"<span class='cmp-gsp'>Story Point Savings = {group.story_point_savings:,}</span>"
            f"<span class='cmp-gsp'>{group_verified}/{group_total} verified</span>"
            f"{feature_controls(group.feature_id, len(group.steps))}"
            "</div>"
            f"{group_summary_html}"
            f"{''.join(step_cards)}"
            "</div>"
        )
    return "".join(parts)


# ── Refit watch (blueprints changed or added since they were applied) ──────────

_APPLIED_SPEC_RE = re.compile(r"^\s*(\S+)\s+sha256=([0-9a-f]{64})", re.MULTILINE)


def _applied_spec_hashes(manifest_path: Path) -> dict[str, str]:
    """Blueprint name → sha256 recorded in the MANIFEST ``applied_specs`` block."""
    text = manifest_path.read_text(encoding="utf-8")
    match = re.search(r"^applied_specs:\s*\|\n((?:[ \t]+\S.*\n?)+)", text, re.MULTILINE)
    if not match:
        return {}
    return {name: digest for name, digest in _APPLIED_SPEC_RE.findall(match.group(1))}


def render_refit(item: dict[str, Any]) -> str:
    """Show only what ``drydock refit`` acts on: blueprints that drifted since
    their content was applied to the Manifest, plus waiting change tickets. A
    blueprint that has never been applied is a build item, not a refit item —
    it enters through ``drydock plan``/``drydock build``, so it is not reported
    here. The QuarterDeck only reports; ``drydock refit`` does the work."""
    import hashlib

    project_root = _current_project_root()
    manifest_path = project_root / "MANIFEST.md"
    blueprint_dir = project_root / "blueprint"
    helper = _render_help_note(item)

    if not manifest_path.is_file():
        return helper + (
            "<p class='subtle'>No <code>MANIFEST.md</code> yet — the refit watch starts "
            "once <code>drydock plan</code> has built one.</p>"
        )
    if not blueprint_dir.is_dir():
        return helper + "<p class='subtle'>No <code>blueprint/</code> directory yet.</p>"

    applied = _applied_spec_hashes(manifest_path)
    changed_files: list[str] = []
    for path in sorted(blueprint_dir.glob("*.md")):
        if path.name not in applied:
            continue  # never applied — a build item, not a refit item
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if applied[path.name] != digest:
            changed_files.append(path.name)

    changes_dir = blueprint_dir / "changes"
    tickets = (
        [p.name for p in sorted(changes_dir.glob("*.md")) if p.is_file()]
        if changes_dir.is_dir()
        else []
    )

    if not changed_files and not tickets:
        return helper + (
            "<div class='refit-clear'>&#9875; Every applied blueprint matches the Manifest and "
            "no change tickets are waiting. Nothing to refit — steady as she goes.</div>"
        )

    def _file_rows(names: list[str], badge: str, badge_cls: str, prefix: str = "blueprint") -> str:
        return "".join(
            f"<li class='refit-file'><span class='refit-badge {badge_cls}'>{badge}</span>"
            f"<code>{prefix}/{html.escape(name)}</code></li>"
            for name in names
        )

    rows = _file_rows(changed_files, "changed", "refit-changed") + _file_rows(
        tickets, "ticket", "refit-ticket", prefix="blueprint/changes"
    )
    count = len(changed_files) + len(tickets)
    noun = "item" if count == 1 else "items"
    return helper + (
        f"<div class='refit-callout'>&#9888; {count} {noun} adrift from the Manifest. "
        "Run <code>drydock refit</code> to include these files in your Manifest!</div>"
        f"<ul class='refit-files'>{rows}</ul>"
    )


COMMAND_STATES = ("DONE", "IMPLEMENTED", "STUBBED", "NOT STARTED")


def _split_markdown_row(line: str) -> list[str]:
    """Split a Markdown table row without treating escaped pipes as separators."""
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    return [cell.strip().replace(r"\|", "|") for cell in re.split(r"(?<!\\)\|", text)]


def _markdown_tables(text: str) -> list[tuple[str, list[str], list[list[str]]]]:
    """Return heading, headers, and rows for structurally valid Markdown tables."""
    lines = text.splitlines()
    heading = ""
    tables: list[tuple[str, list[str], list[list[str]]]] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        heading_match = re.match(r"^#{1,6}\s+(.+?)\s*$", line)
        if heading_match:
            heading = heading_match.group(1).strip()
            index += 1
            continue
        if index + 1 >= len(lines) or "|" not in line:
            index += 1
            continue
        headers = _split_markdown_row(line)
        separator = _split_markdown_row(lines[index + 1])
        if len(headers) != len(separator) or not all(
            re.fullmatch(r":?-{3,}:?", cell) for cell in separator
        ):
            index += 1
            continue
        rows: list[list[str]] = []
        index += 2
        while index < len(lines) and "|" in lines[index]:
            row = _split_markdown_row(lines[index])
            if len(row) != len(headers):
                break
            rows.append(row)
            index += 1
        tables.append((heading, headers, rows))
    return tables


def _core_markdown_sources() -> list[tuple[dict[str, Any], str]]:
    """Read only configured Markdown Core Docs through QuarterDeck path resolution."""
    sources = []
    for core_item in items():
        if core_item.get("section") != "core":
            continue
        t = core_item.get("type")
        if t in {"markdown", "editable_markdown"}:
            sources.append((core_item, resolve_path(core_item["path"]).read_text(encoding="utf-8")))
        elif t == "document" and core_item.get("path_md"):
            try:
                sources.append((
                    core_item,
                    resolve_path(core_item["path_md"]).read_text(encoding="utf-8"),
                ))
            except HTTPException:
                pass
    return sources


def _render_acceptance_table(rows: list[dict[str, str]]) -> str:
    rendered = []
    for row in rows:
        rendered.append(
            "<tr>"
            f"<td>{_inline_md(row['ID'])}</td>"
            f"<td>{_inline_md(row['Acceptance Criterion'])}</td>"
            f"<td>{_inline_md(row['Evidence'])}</td>"
            "</tr>"
        )
    return (
        "<table><thead><tr><th>ID</th><th>Acceptance Criterion</th>"
        f"<th>Evidence</th></tr></thead><tbody>{''.join(rendered)}</tbody></table>"
    )


def render_command_status(item: dict[str, Any]) -> str:
    """Derive acceptance readiness and structured consistency from configured Core Docs."""
    sources = _core_markdown_sources()
    candidates = []
    for source_item, text in sources:
        for heading, headers, rows in _markdown_tables(text):
            if heading == "Soundings" and headers == [
                "ID",
                "Acceptance Criterion",
                "State",
                "Evidence",
            ]:
                candidates.append((source_item, text, headers, rows))

    title = f"<h1>{html.escape(item.get('label', 'Acceptance Status'))}</h1>"
    if len(candidates) != 1:
        return (
            title
            + "<div class='item-error'>"
            + html.escape(
                f"Expected exactly one Core Doc Soundings table; found {len(candidates)}."
            )
            + "</div>"
        )

    source_item, _source_text, headers, raw_rows = candidates[0]
    rows = [dict(zip(headers, row, strict=True)) for row in raw_rows]
    findings: list[str] = []
    counts = {state: 0 for state in COMMAND_STATES}
    seen_ids: set[str] = set()
    for row in rows:
        criterion_id = row["ID"]
        state = row["State"]
        if criterion_id in seen_ids:
            findings.append(f"Duplicate acceptance ID: {criterion_id}")
        seen_ids.add(criterion_id)
        if state not in counts:
            findings.append(f"Unknown state {state!r}: {criterion_id}")
        else:
            counts[state] += 1
        if state == "DONE" and not row["Evidence"].strip():
            findings.append(f"DONE row has no evidence: {criterion_id}")

    cards = "".join(
        f"<td><strong>{html.escape(state)}</strong><br>{counts[state]}</td>"
        for state in COMMAND_STATES
    )
    output = (
        title
        + f"<p class='subtle'>Derived from Core Doc: {html.escape(source_item.get('label', source_item.get('id', 'unknown')))}</p>"
        + f"<table><tbody><tr><td><strong>Total criteria</strong><br>{len(rows)}</td>{cards}</tr></tbody></table>"
    )
    if findings:
        output += (
            "<div class='item-error'><strong>Consistency findings</strong><ul>"
            + "".join(f"<li>{html.escape(finding)}</li>" for finding in findings)
            + "</ul></div>"
        )
    else:
        output += "<p><strong>Consistency:</strong> no structured findings.</p>"

    for state in COMMAND_STATES:
        state_rows = [row for row in rows if row["State"] == state]
        output += f"<h2>{html.escape(state)} ({len(state_rows)})</h2>"
        output += (
            _render_acceptance_table(state_rows) if state_rows else "<p class='subtle'>None.</p>"
        )
    return output


def _jsonl_value(record: dict[str, Any], field: str) -> Any:
    value: Any = record
    for part in field.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def render_jsonl_item(item: dict[str, Any]) -> str:
    """Render a JSONL artifact as a read-only, configured table."""
    try:
        path = resolve_path(item["path"])
    except HTTPException as exc:
        if exc.status_code == 404:
            return (
                f"<h1>{html.escape(item.get('label', 'JSONL'))}</h1>"
                "<p class='subtle'>No records yet.</p>"
            )
        raise

    records: list[dict[str, Any]] = []
    errors: list[str] = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        try:
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError("record is not an object")
            records.append(value)
        except (json.JSONDecodeError, ValueError) as exc:
            errors.append(f"line {line_number}: {exc}")

    for field, expected in item.get("filters", {}).items():
        records = [record for record in records if _jsonl_value(record, field) == expected]
    sort_field = item.get("sort", "recorded_at")
    records.sort(
        key=lambda record: str(_jsonl_value(record, sort_field) or ""),
        reverse=item.get("sort_direction", "desc") == "desc",
    )
    fields = item.get("fields") or ["recorded_at", "event_type", "title", "summary"]
    date_fields = set(item.get("date_fields", []))
    badge_field = item.get("badge_field")
    badge_colors: dict[str, str] = item.get("badge_colors") or {}

    badge_hdr = "<th></th>" if badge_field else ""
    headings = badge_hdr + "".join(f"<th>{html.escape(str(f))}</th>" for f in fields)
    rows = []
    for record in records:
        cells = []
        if badge_field:
            bval = _jsonl_value(record, badge_field)
            bcolor = badge_colors.get(str(bval) if bval is not None else "", "#94a3b8")
            cells.append(
                f"<td><span class='j-badge' style='background:{html.escape(bcolor)}'>"
                f"{html.escape(str(bval or ''))}</span></td>"
            )
        for field in fields:
            value = _jsonl_value(record, field)
            if isinstance(value, dict | list):
                value = json.dumps(value, sort_keys=True)
            if field in date_fields and value is not None:
                value = str(value)[:10]
            cells.append(f"<td>{html.escape(str(value if value is not None else ''))}</td>")
        rows.append(f"<tr>{''.join(cells)}</tr>")

    output = (
        f"<h1>{html.escape(item.get('label', 'JSONL'))}</h1>"
        f"<p class='subtle'>{len(records)} record(s)</p>"
        f"<table><thead><tr>{headings}</tr></thead><tbody>{''.join(rows)}</tbody></table>"
    )
    if errors:
        output += (
            "<div class='item-error'>"
            + "<br>".join(html.escape(error) for error in errors)
            + "</div>"
        )
    return output


def _render_question_controls(data: dict[str, Any]) -> list[str]:
    rows = []
    for question in data.get("questions", []):
        qid = html.escape(question["id"])
        options = question.get("options", [])
        input_type = question.get("input", "text")
        saved = question.get("answer", "")
        saved_vals = saved.split(", ") if isinstance(saved, str) and saved else []

        # A choice input without options renders as an unanswerable empty control —
        # degrade to a textarea so the Commander can still answer in free text.
        if (
            input_type in {"select", "multiselect", "checkbox_grid"}
            and not options
            and not question.get("groups")
        ):
            input_type = "textarea"

        if input_type in {"select", "multiselect"}:
            multiple = " multiple" if input_type == "multiselect" else ""
            opts = "".join(
                f"<option{' selected' if str(o) in saved_vals else ''}>{html.escape(str(o))}</option>"
                for o in options
            )
            control = f"<select name='{qid}'{multiple}>{opts}</select>"
        elif input_type == "checkbox_grid":
            saved_set = set(saved_vals)

            def _checkboxes(opts: list[Any]) -> str:
                return "".join(
                    f"<label class='cb-grid-item'>"
                    f"<input type='checkbox' name='{qid}' value='{html.escape(str(o))}'"
                    f"{' checked' if str(o) in saved_set else ''}>"
                    f" {html.escape(str(o))}</label>"
                    for o in opts
                )

            groups = question.get("groups") or []
            if groups:
                parts = []
                for group in groups:
                    label = str(group.get("label", ""))
                    heading = (
                        f"<h4 class='cb-group-label'>{html.escape(label)}</h4>" if label else ""
                    )
                    parts.append(
                        f"<div class='cb-group'>{heading}"
                        f"<div class='cb-grid'>{_checkboxes(group.get('options', []))}</div></div>"
                    )
                control = "".join(parts)
            else:
                control = f"<div class='cb-grid'>{_checkboxes(options)}</div>"
        elif input_type == "textarea":
            control = f"<textarea name='{qid}' rows='4'>{html.escape(saved)}</textarea>"
        elif input_type == "number":
            val = f" value='{html.escape(saved)}'" if saved else ""
            control = f"<input name='{qid}' type='number'{val}>"
        elif input_type == "slider":
            val = f" value='{html.escape(saved)}'" if saved else ""
            control = (
                f"<input name='{qid}' type='range' "
                f"min='{question.get('min', 0)}' max='{question.get('max', 10)}'{val}>"
            )
        else:
            val = f" value='{html.escape(saved)}'" if saved else ""
            control = f"<input name='{qid}' type='text'{val}>"

        status = " ✓" if saved else ""
        rows.append(
            f"<section class='question'>"
            f"<h3>{html.escape(question.get('label', question['id']))}{status}</h3>"
            f"<p>{html.escape(question.get('prompt', ''))}</p>{control}</section>"
        )
    return rows


_DECISION_SEVERITY_STYLE: dict[str, tuple[str, str]] = {
    "blocking": ("🔴", "#dc2626"),
    "material": ("🟠", "#d97706"),
    "low": ("⚪", "#94a3b8"),
}
_DECISION_SEVERITY_ORDER = {"blocking": 0, "material": 1, "low": 2}


def render_decisions(item: dict[str, Any]) -> str:
    """Render DECISIONS.json — Plan/Build significant-decision disclosures.

    Domain-blind at the console-index level; all Decisions intelligence lives in this one
    purpose-built renderer, per the generic-index-plus-purpose-built-renderer pattern already
    used for ``compass`` and ``kanban``.
    """
    from drydock.decisions import load_decisions

    path_value = item["path"]
    try:
        path = resolve_path(path_value)
        decisions = load_decisions(path)
    except HTTPException as exc:
        if exc.status_code == 404:
            decisions = ()
        else:
            raise

    item_id = html.escape(item["id"])
    active = sorted(
        (d for d in decisions if not d.archived),
        key=lambda d: (_DECISION_SEVERITY_ORDER.get(d.severity, 9), d.title),
    )
    archived = [d for d in decisions if d.archived]

    def _card(d) -> str:
        icon, color = _DECISION_SEVERITY_STYLE.get(d.severity, ("⚪", "#94a3b8"))
        did = html.escape(d.id)
        answered = bool(d.commander_direction or d.override_text)
        status_mark = " ✓" if answered else ""
        header = (
            f"<h3><span style='color:{color}'>{icon}</span> {html.escape(d.title)}{status_mark}"
            f"<code class='dec-blueprint'>{html.escape(d.blueprint)}</code></h3>"
        )
        body = f"<p>{html.escape(d.description)}</p>"
        if d.type == "choice":
            selected = d.commander_direction or d.system_choice
            options = "".join(
                f"<label class='dec-option'><input type='radio' name='dec-{did}' "
                f"value='{html.escape(o.value)}'{' checked' if o.value == selected else ''}> "
                f"{html.escape(o.label)}"
                f"{' <em>(system pick)</em>' if o.value == d.system_choice else ''}</label>"
                for o in d.options
            )
            control = f"<div class='dec-options' id='dec-input-{did}'>{options}</div>"
        else:
            value = html.escape(d.override_text or d.system_choice)
            control = f"<textarea id='dec-input-{did}' rows='3'>{value}</textarea>"
        archive_label = "Unarchive" if d.archived else "Archive"
        actions = (
            f"<div class='dec-actions'>"
            f"<button onclick=\"saveDecision('{item_id}','{did}','{d.type}')\">Save direction</button>"
            f"<button onclick=\"archiveDecision('{item_id}','{did}',{str(not d.archived).lower()})\">"
            f"{archive_label}</button></div>"
        )
        return f"<section class='dec-card' data-severity='{d.severity}'>{header}{body}{control}{actions}</section>"

    filters = "".join(
        f"<button class='dec-filter' data-severity='{sev}' onclick=\"filterDecisions('{item_id}','{sev}')\">"
        f"{_DECISION_SEVERITY_STYLE[sev][0]} {sev}</button>"
        for sev in ("blocking", "material", "low")
    )
    filters += f"<button class='dec-filter' data-severity='' onclick=\"filterDecisions('{item_id}','')\">all</button>"

    body = (
        f"<h1>{html.escape(item.get('label', 'Decisions'))}</h1>"
        f"<p class='subtle'>{len(active)} open, {len(archived)} archived</p>"
        f"<div class='dec-filters' id='dec-filters-{item_id}'>{filters}</div>"
        f"<div id='dec-list-{item_id}'>"
        + ("".join(_card(d) for d in active) or "<p class='subtle'>No decisions disclosed.</p>")
        + "</div>"
    )
    if archived:
        body += (
            f"<details class='dec-archived'><summary>{len(archived)} archived</summary>"
            + "".join(_card(d) for d in archived)
            + "</details>"
        )
    return body


def render_questionnaire(item: dict[str, Any]) -> str:
    data = json.loads(resolve_path(item["path"]).read_text(encoding="utf-8"))
    is_discovery = item.get("template") == "discovery"
    done = str(data.get("state", "open")) in _DONE_STATES
    q_id = html.escape(data["id"])
    additional_notes = html.escape(str(data.get("additional_notes") or ""))

    prefix = "<span class='q-done-mark'>✓</span> " if done else ""
    title_html = f"<h1>{prefix}{html.escape(data.get('title', data['id']))}</h1>"
    purpose_html = f"<p class='subtle'>{html.escape(data.get('purpose', ''))}</p>"

    rows = _render_question_controls(data)
    template_attr = " data-template='discovery'" if is_discovery else ""
    notes_html = (
        "<section class='question q-additional-notes'>"
        "<h3>Additional Notes</h3>"
        "<p>Add context or clarify anything the questions did not capture.</p>"
        f"<textarea name='__additional_notes' data-optional rows='5'>{additional_notes}</textarea>"
        "</section>"
    )
    body = (
        title_html
        + purpose_html
        + "<p class='q-autosave-hint'>Answers save automatically when you leave a field. "
        "Leave a question blank to skip it — only answered questions and additional notes "
        "feed later steps.</p>"
        + f"<form data-questionnaire='{q_id}'{template_attr} autocomplete='off'>"
        + "".join(rows)
        + notes_html
        + "<span class='q-save-status' aria-live='polite'></span></form>"
    )
    return body


# ── Technology Stack (row editor) ───────────────────────────────────────────────


def _tech_rigging_select(selected: str | None) -> str:
    """Render the Rigging selector: the grouped catalog plus an explicit "none"."""
    from drydock import technology_stack

    chosen = selected or ""
    none_selected = " selected" if not chosen else ""
    options = [
        f"<option value=''{none_selected}>{html.escape(technology_stack.NONE_CELL)}</option>"
    ]
    known = set()
    exclusive = {
        name for group in technology_stack.foundation_groups() for name in group["options"]
    }
    for group in technology_stack.rigging_groups():
        label = html.escape(str(group.get("label", "")))
        opts = []
        for name in group.get("options", []):
            if name in exclusive:
                continue
            known.add(name)
            mark = " selected" if name == chosen else ""
            opts.append(f"<option value='{html.escape(name)}'{mark}>{html.escape(name)}</option>")
        if opts:
            options.append(f"<optgroup label='{label}'>{''.join(opts)}</optgroup>")
    # A hand-entered Rigging file that is not in the catalog must survive a save
    # rather than being silently reset to "none".
    if chosen and chosen not in known:
        options.append(
            f"<option value='{html.escape(chosen)}' selected>{html.escape(chosen)}</option>"
        )
    return "<select class='ts-rigging'>" + "".join(options) + "</select>"


def _foundation_fieldset(group: dict[str, Any]) -> str:
    """One radio group for a count-limited selection type."""
    kind = str(group["kind"])
    name = f"ts-foundation-{kind}"
    selected = group.get("selected") or []
    if isinstance(selected, str):
        selected = [selected]
    control = "checkbox" if group.get("multiple") else "radio"
    options = [
        f"<label class='ts-choice'><input type='{control}' name='{html.escape(name)}' "
        f"value='{html.escape(option)}'{' checked' if option in selected else ''}>"
        f"<span>{html.escape(option.removesuffix('.md'))}</span></label>"
        for option in group.get("options", [])
    ]
    if not group.get("multiple") and not group.get("required"):
        options.append(
            f"<label class='ts-choice ts-choice-none'><input type='radio' "
            f"name='{html.escape(name)}' value=''{'' if selected else ' checked'}>"
            "<span>None</span></label>"
        )
    return (
        f"<fieldset class='ts-foundation' data-kind='{html.escape(kind)}'>"
        f"<legend>{html.escape(str(group['label']))} "
        f"<span class='ts-tier'>Tier {group['tier_label']} · "
        f"{html.escape(str(group['tier']))}</span></legend>" + "".join(options) + "</fieldset>"
    )


def _tech_row(technology: str = "", rigging: str | None = None, notes: str = "") -> str:
    return (
        "<tr class='ts-row'>"
        f"<td><input class='ts-technology' type='text' value='{html.escape(technology)}'></td>"
        f"<td>{_tech_rigging_select(rigging)}</td>"
        f"<td><input class='ts-notes' type='text' value='{html.escape(notes)}'></td>"
        "<td><button type='button' class='ts-remove' onclick='tsRemoveRow(this)' "
        "title='Remove this technology'>✕</button></td>"
        "</tr>"
    )


#: What each tier builds, in the order it is built, as ``(number, name, what it builds)``. Tiers 1
#: and 2 are the exclusive foundation choices above; 3 to 5 are chosen in the table below, and
#: Drydock orders them from the ``**Tier:**`` header each Rigging file carries. Tier 6 is
#: everything the Blueprints describe and is shown so the page accounts for all the work, not only
#: the part with a radio group.
_TIER_SUMMARY = (
    ("1", "language", "the tree, the environment, the test runner"),
    ("2.1", "database", "the one database"),
    ("2.2", "web server", "the one web server"),
    ("2.3", "cli", "the one command-line entry point"),
    ("3", "branding", "the palette, the typography, the voice"),
    ("4", "interface", "the shared UI shell, built with that palette"),
    ("5", "screen foundation", "the screen idiom, built on that shell"),
    ("6", "application", "every service and screen — no internal order"),
)


def _tier_legend() -> str:
    """The whole build chain, so the page shows where a non-foundation file lands.

    bootstrap5.md and BRANDING_MAIN.md are not exclusive choices and so have no radio group, but
    they do carry a tier. Without this the page shows two of six tiers and implies there are two.
    """
    rows = "".join(
        f"<li><span class='ts-tier'>Tier {number} · {html.escape(name)}</span> "
        f"{html.escape(what)}</li>"
        for number, name, what in _TIER_SUMMARY
    )
    return (
        "<details class='ts-tiers'><summary>Build order — six tiers</summary>"
        f"<ul class='ts-tier-list'>{rows}</ul>"
        "<p>A service declares no tier: it may be built either side of the interface tier. "
        "Tiers repeat inside every phase; a tier is not a phase and not a block.</p></details>"
    )


def render_technology_stack(item: dict[str, Any]) -> str:
    """Row editor for TECHNOLOGY_STACK.md: technology name plus its Rigging file.

    The technology is free text so the Commander can name anything the product uses,
    including technologies Rigging has no guidance for. The Rigging cell is a
    selector over the catalog, seeded by name similarity when a row is added.
    """
    from drydock import technology_stack

    try:
        source_path = resolve_path(item["path"])
        entries = technology_stack.parse(source_path.read_text(encoding="utf-8"))
    except HTTPException:
        source_path = None
        entries = []
    groups = technology_stack.foundation_groups(entries)
    remaining = technology_stack.split_foundations(entries)[1] if entries else []
    rows = "".join(_tech_row(e.technology, e.rigging, e.notes) for e in remaining)
    foundations = (
        "<div class='ts-foundations'>"
        + "".join(_foundation_fieldset(group) for group in groups)
        + "</div>"
    )
    helper = _render_help_note(item)
    catalog = json.dumps({
        name.removesuffix(".md").lower().replace("-", "").replace("_", ""): name
        for name in technology_stack.rigging_names()
    })
    defects = technology_stack.foundation_defects(entries)
    required_note = "".join(
        "<p class='item-warning'>" + html.escape(error) + "</p>" for error in defects
    )
    return (
        helper
        + "<h1>Technology Stack</h1>"
        + "<p class='q-autosave-hint'>Rows save automatically when you leave a field. "
        f"Set Rigging to {html.escape(technology_stack.NONE_CELL)} when no Rigging guidance "
        "exists — the builder then applies general best practice.</p>"
        + required_note
        + f"<div class='ts-editor' data-item='{html.escape(item['id'])}' "
        f"data-catalog='{html.escape(catalog)}'>"
        + "<h2>Foundations</h2>"
        + "<p class='q-autosave-hint'>One per row, in build order: the language is built first "
        "and every other foundation is built into it. Each choice publishes the package name, "
        "entry point, and test fixture that every acceptance criterion is written against.</p>"
        + foundations
        + _tier_legend()
        + "<h2>Other technologies</h2>"
        + "<table class='ts-table'><thead><tr>"
        + "<th>Technology Label</th><th>Rigging File</th><th>Notes</th><th></th>"
        + f"</tr></thead><tbody>{rows}</tbody></table>"
        + "<button type='button' class='ts-add' onclick='tsAddRow(this)'>+ Add technology</button>"
        + "<span class='q-save-status' aria-live='polite'></span></div>"
    )


# ── Kanban (MANIFEST-backed, read-only) ─────────────────────────────────────────


def load_tickets(item: dict[str, Any]) -> list[dict[str, Any]]:
    from drydock.build_plan import parse_build_plan

    project_root = _current_project_root()
    manifest_path = project_root / "MANIFEST.md"
    if not manifest_path.is_file() and item.get("path"):
        manifest_path = resolve_path(item["path"])
    plan = parse_build_plan(manifest_path)
    ac_by_parent: dict[str, list[str]] = {}
    for block in plan.blocks:
        if block.block_type == "ac" and block.parent:
            ac_by_parent.setdefault(block.parent, []).append(block.name)
    tickets = []
    for block in plan.blocks:
        if block.block_type == "ac":
            continue
        ticket = {
            "id": block.block_id,
            "title": block.name,
            "kind": block.block_type,
            "status": _ticket_status(block.state),
            "body": str(block.fields.get("summary", "")),
        }
        if block.parent:
            ticket["parent"] = block.parent
        if ac_by_parent.get(block.block_id):
            ticket["ac"] = ac_by_parent[block.block_id]
        tickets.append(ticket)
    return tickets


def _ticket_status(state: str) -> str:
    return {
        "pending": "backlog",
        "implemented": "review",
        "closed/verified": "done",
        "closed/failed": "review",
    }.get(state, "backlog")


def _ticket_badges(t: dict[str, Any]) -> str:
    out = []
    if t.get("priority"):
        out.append("<span class='badge badge-priority'>PRIORITY</span>")
    if t.get("urgency"):
        out.append("<span class='badge badge-urgent'>URGENT</span>")
    if t.get("blocked"):
        out.append(
            f"<span class='badge badge-blocked' title='{html.escape(t.get('blocked_reason', ''))}'>BLOCKED</span>"
        )
    return "".join(out)


_KIND_LABEL: dict[str, tuple[str, str]] = {
    "feature": ("feature", "tk-kind-feature"),
    "story": ("story", "tk-kind-story"),
    "spike": ("spike", "tk-kind-spike"),
    "task": ("task", "tk-kind-task"),
    "bug": ("bug", "tk-kind-bug"),
}


def _kind_chip(kind: str | None) -> str:
    if not kind:
        return ""
    label, css = _KIND_LABEL.get(kind, (kind, "tk-kind-other"))
    return f"<span class='tk-kind {css}'>{html.escape(label)}</span>"


def _ticket_card(item_id: str, t: dict[str, Any]) -> str:
    tid = html.escape(t["id"])
    parent = t.get("parent")
    chip = f"<span class='parent-chip'>↳ {html.escape(parent)}</span>" if parent else ""
    blocked_cls = " blocked" if t.get("blocked") else ""
    badges = _ticket_badges(t)
    kind_html = _kind_chip(t.get("kind"))
    return (
        f"<div class='ticket-card{blocked_cls}' onclick=\"loadTicket('{html.escape(item_id)}','{tid}')\">"
        f"<strong>{html.escape(t['title'])}</strong>"
        f"<div class='ticket-meta'>{kind_html}<code>{tid}</code>{chip}</div>"
        f"{f'<div class=ticket-badges>{badges}</div>' if badges else ''}</div>"
    )


def render_kanban(item: dict[str, Any]) -> str:
    tickets = load_tickets(item)
    valid = [t for t in tickets if t.get("id") and t.get("title")]
    skipped = len(tickets) - len(valid)
    item_id = item["id"]

    cols = []
    for key, label in STATUSES:
        cards = "".join(
            _ticket_card(item_id, t) for t in valid if t.get("status", "backlog") == key
        )
        if not cards:
            cards = "<em class='kanban-empty'>empty</em>"
        cols.append(
            f"<section class='kanban-column'><h3>{html.escape(label)}</h3>{cards}</section>"
        )

    board = (
        f"<h1>{html.escape(item.get('label', 'Board'))}</h1>"
        f"<div class='kanban'>{''.join(cols)}</div>"
    )
    if skipped:
        board += f"<div class='item-error'>{skipped} ticket(s) skipped — each needs an id and title.</div>"
    board += "<div id='ticket-detail' class='ticket-detail'></div>"
    return board


def render_ticket_detail(item: dict[str, Any], ticket_id: str) -> str:
    tickets = load_tickets(item)
    t = next((x for x in tickets if x.get("id") == ticket_id), None)
    if t is None:
        return f"<div class='item-error'>No ticket {html.escape(ticket_id)}.</div>"
    item_id = html.escape(item["id"])
    parts = [
        f"<h2>{html.escape(t.get('title', ticket_id))} <code>{html.escape(ticket_id)}</code></h2>",
    ]
    status = t.get("status", "backlog")
    kind = t.get("kind")
    kind_html = f"&nbsp;&nbsp;{_kind_chip(kind)}" if kind else ""
    parts.append(
        f"<p class='subtle'>status: <strong>{html.escape(_STATUS_LABEL.get(status, status))}</strong>"
        f"{kind_html}&nbsp;&nbsp;{_ticket_badges(t)}</p>"
    )
    if t.get("blocked") and t.get("blocked_reason"):
        parts.append(
            f"<div class='blocked-note'><strong>Blocked:</strong> {html.escape(t['blocked_reason'])}</div>"
        )

    parent = t.get("parent")
    if parent:
        parts.append(
            f"<p>Parent: <button class='link-btn' onclick=\"loadTicket('{item_id}','{html.escape(parent)}')\">"
            f"{html.escape(parent)}</button></p>"
        )
    children = [x for x in tickets if x.get("parent") == ticket_id]
    if children:
        lis = "".join(
            f"<li><button class='link-btn' onclick=\"loadTicket('{item_id}','{html.escape(c['id'])}')\">"
            f"{html.escape(c['id'])} — {html.escape(c.get('title', ''))}</button></li>"
            for c in children
        )
        parts.append(f"<div><strong>Children</strong><ul class='link-list'>{lis}</ul></div>")

    links = t.get("links") or []
    if links:
        lis = ""
        for lid in links:
            it = next((i for i in items() if i.get("id") == lid), None)
            if it:
                lis += (
                    f"<li><button class='link-btn' onclick=\"loadDoc('{html.escape(lid)}')\">"
                    f"{html.escape(it.get('label', lid))}</button></li>"
                )
            else:
                lis += f"<li class='subtle'>{html.escape(lid)} (missing)</li>"
        parts.append(f"<div><strong>Related</strong><ul class='link-list'>{lis}</ul></div>")

    if t.get("body"):
        parts.append("<hr>" + _md(t["body"]))
    return f"<div class='ticket-detail-inner'>{''.join(parts)}</div>"


# ── Type registry ───────────────────────────────────────────────────────────────


# ── Story thread (tabbed: Story / Intent / Questions / Beats / Reports) ─────────────────

_ST_TAG_COLORS = ("character", "cast", "location", "timeline", "lore", "lines")


def _st_fmt(item: dict[str, Any], key: str) -> str:
    """Config value with ``{story}`` substituted from the item's ``story`` field."""
    return str(item.get(key) or "").replace("{story}", str(item.get("story", "")))


def _st_sections(body: str) -> list[tuple[str, str]]:
    """Split a story page body into (heading, content); the preamble has heading ''."""
    parts = re.split(r"(?m)^## (.+?)\s*$", body)
    out = [("", parts[0])]
    out += [(parts[i].strip(), parts[i + 1]) for i in range(1, len(parts), 2)]
    return out


def _st_scene_body(body: str) -> tuple[str, str]:
    """Split a scene body into (description, tail). The description is the preamble before the
    first ``## `` heading, so beat edits never touch ``## Text``, ``## Notes``, or other sections."""
    m = re.search(r"(?m)^## ", body)
    return (body[: m.start()].strip(), body[m.start():]) if m else (body.strip(), "")


#: Headings that end a scene's ``## Text`` section. Text may contain its own ``#``/``##`` headings.
_ST_TEXT_STOP = ("Notes", "Revision Notes", "Editorial placement", "Purpose")


def _st_scene_text(body: str, heading: str = "Text", stops: tuple[str, ...] = _ST_TEXT_STOP) -> str | None:
    """Return the manuscript text under ``## <heading>`` up to the next stop heading, or None."""
    m = re.search(rf"(?m)^## {re.escape(heading)}\s*$", body)
    if not m:
        return None
    rest = body[m.end():]
    stop = re.search(r"(?m)^## (" + "|".join(re.escape(h) for h in stops) + r")\b.*$", rest)
    return (rest[: stop.start()] if stop else rest).strip()


def _st_written(body: str, heading: str = "Text") -> tuple[str | None, int]:
    """Return (text, word count) for a scene's ``## Text``; text is None when absent or NA."""
    text = _st_scene_text(body, heading)
    if not text or text.upper() == "NA" or text.upper().startswith("NA "):
        return None, 0
    return text, len(re.findall(r"[A-Za-z0-9']+", text))


def _st_workflow(item: dict[str, Any]) -> list[tuple[str, str]]:
    """Ordered (status, label) pairs from ``workflow:`` config; empty when not configured."""
    out = []
    for w in item.get("workflow") or []:
        if isinstance(w, dict) and w.get("status"):
            out.append((str(w["status"]), str(w.get("label") or w["status"])))
    return out


def _st_status_select(item_id: str, sid: str, current: str, workflow: list[tuple[str, str]]) -> str:
    """Status picker for one scene; posts the new state through the configured ``status_cmd``."""
    opts = [(st, lb) for st, lb in workflow]
    if current not in {st for st, _ in opts}:
        opts.insert(0, (current, current or "(none)"))
    options = "".join(f"<option value='{html.escape(st, quote=True)}'{' selected' if st == current else ''}>"
                      f"{html.escape(lb)}</option>" for st, lb in opts)
    return (f"<select class='st-status-sel' onchange=\"stSetStatus('{item_id}', "
            f"'{html.escape(sid, quote=True)}', this)\">{options}</select>")


def _st_text_tab(item: dict[str, Any], scenes: list[tuple[Path, dict[str, Any], str]], scene_item: str) -> str:
    """Manuscript view: a scene picker on the left, one formatted page at a time on the right."""
    heading = str(item.get("text_section", "Text"))
    picks, pages = [], []
    for i, (path, m, b) in enumerate(scenes):
        text, words = _st_written(b, heading)
        sid = str(m.get("id", ""))
        title = html.escape(str(m.get("title", sid)))
        status = _status_badge(m.get("status", ""), compact=True)
        workflow = _st_workflow(item)
        labels = dict(workflow)
        cur = str(m.get("status", ""))
        bar_status = (_st_status_select(html.escape(item["id"]), sid, cur, workflow)
                      if workflow and _st_fmt(item, "status_cmd") else html.escape(labels.get(cur, cur)))
        link = (f"<a href='/?item={quote(scene_item)}&file={quote(path.name)}' target='_blank' rel='noopener'>open record</a>"
                if scene_item else "")
        if text:
            body = f"<div class='st-ms-body'>{_md(text)}</div>"
        else:
            desc, _ = _st_scene_body(b)
            body = f"<p class='empty'>Not written. {html.escape(re.sub(chr(10) + '+', ' ', desc)[:300])}</p>"
        active = " active" if i == 0 else ""
        picks.append(f"<button class='st-pick{active}{'' if text else ' st-pick-empty'}' data-id='{html.escape(sid, quote=True)}' onclick='stPage(this,{i})'>"
                     f"{status} <span>{title}</span><small>{words}w</small></button>")
        pages.append(f"<section class='st-ms-page{active}' data-page='{i}'>"
                     f"<div class='st-ms-bar'><b>{title}</b><span>{bar_status}</span><span>{words} words</span>"
                     f"<span>{link}</span></div><div class='st-ms'>{body}</div></section>")
    if not scenes:
        return "<p class='empty'>No scenes.</p>"
    return (f"<div class='st-text'><nav class='st-picks'>{''.join(picks)}</nav>"
            f"<div class='st-pages'>{''.join(pages)}</div></div>")


def _st_header(scenes: list[tuple[Path, dict[str, Any], str]], heading: str, filename: str, edited: bool,
               labels: dict[str, str] | None = None) -> str:
    """Standard thread header: N Scenes · W written · E empty · words [· filename] [EDITED]."""
    counts = [_st_written(b, heading)[1] for _, _, b in scenes]
    written = sum(1 for _, _, b in scenes if _st_written(b, heading)[0])
    statuses: dict[str, int] = {}
    for _, m, _ in scenes:
        statuses[str(m.get("status", ""))] = statuses.get(str(m.get("status", "")), 0) + 1
    total = max(len(scenes), 1)
    bar = "".join(f"<span class='st-bar-seg st-bar-{html.escape(k)}' style='width:{v * 100 / total:.1f}%' "
                  f"title='{html.escape(k)}: {v}'>{html.escape((labels or {}).get(k, k))} {v}</span>" for k, v in statuses.items())
    tag = " <span class='st-edited'>EDITED</span>" if edited else ""
    fn = f" · <code>{html.escape(filename)}</code>" if filename else ""
    return (f"<div class='st-header'><div class='st-counts'>{len(scenes)} Scenes · {written} written · "
            f"{len(scenes) - written} empty · {sum(counts)} words{fn}{tag}</div>"
            f"<div class='st-bar'>{bar}</div></div>")


def _st_scenes(item: dict[str, Any]) -> list[tuple[Path, dict[str, Any], str]]:
    directory = resolve_path(_st_fmt(item, "scenes_dir"))
    story = str(item.get("story", ""))
    out = []
    for path in directory.glob("*" + _record_suffix(item)):
        meta, body = _read_record(path)
        if not meta or story in (meta.get("excluded_stories") or []):
            continue
        extra = meta.get("additional_stories") or {}
        if str(meta.get("story")) != story and story not in extra:
            continue
        meta = dict(meta)
        fragment = (meta.get("story_fragments") or {}).get(story) or {}
        meta["order"] = fragment.get("order", (meta.get("story_orders") or {}).get(
            story, meta.get("order") if meta.get("story") == story else extra[story]))
        out.append((path, meta, body))
    return sorted(out, key=lambda t: (int(t[1].get("order") or 0), str(t[1].get("id") or "")))


_ST_ENTITY_RE = re.compile(r'<a href="([a-z_]+):([A-Za-z0-9_]+)">(.*?)</a>')


def _st_entity_links(item: dict[str, Any], rendered: str) -> str:
    """Turn ``[text](type:ID)`` links into coloured entity links opening the record in a new tab.

    ``entity_items`` maps a link type to the markdown_directory item that holds its records.
    Unknown types or missing records render as plain highlighted text.
    """
    mapping = item.get("entity_items") or {}
    titles: dict[tuple[str, str], str] = {}

    def title_of(etype: str, rid: str, target: dict[str, Any] | None) -> str | None:
        key = (etype, rid)
        if key not in titles:
            titles[key] = ""
            if target and target.get("path"):
                try:
                    f = resolve_path(target["path"]) / (rid + _record_suffix(target))
                    if f.is_file():
                        meta, _ = _read_record(f)
                        titles[key] = str((meta or {}).get("title") or rid)
                except HTTPException:
                    pass
        return titles[key] or None

    def sub(m: re.Match) -> str:
        etype, rid, text = m.group(1), m.group(2), m.group(3)
        cls = f"st-ent st-ent-{etype if etype in _ST_TAG_COLORS + ('scene',) else 'other'}"
        target_id = mapping.get(etype)
        target = None
        if target_id:
            try:
                target = find_item(target_id)
            except HTTPException:
                target = None
        title = title_of(etype, rid, target)
        if not title:
            return f"<span class='{cls} st-ent-missing' title='{etype}: {rid} (no record)'>{text}</span>"
        href = f"/?item={quote(target_id)}&file={quote(rid)}{_record_suffix(target)}"
        tip = html.escape(f"{etype}: {title}", quote=True)
        return f"<a class='{cls}' href='{href}' target='_blank' rel='noopener' title='{tip}'>{text}</a>"

    return _ST_ENTITY_RE.sub(sub, rendered)


def _st_cmd_strip(item_id: str, label: str, cmd: str) -> str:
    if not cmd:
        return ""
    c = html.escape(cmd, quote=True)
    return (
        f"<div class='regen-strip'><span class='regen-label'>{html.escape(label)}</span>"
        f"<code class='regen-cmd'>{html.escape(cmd)}</code>"
        f"<button class='ck-copy' data-copy='{c}' onclick=\"qdCopy(this)\">copy</button>"
        f"<button class='ck-copy' onclick=\"stRun('{item_id}', this.dataset.cmd)\" data-cmd='{c}'>run</button></div>"
    )


def _st_section_editor(item_id: str, heading: str, content: str, checklist: bool) -> str:
    text = content.strip()
    view = _md(text) if text else "<p class='empty'>(empty)</p>"
    if checklist:
        view = re.sub(r"<li>\[ \]", "<li class='st-q'>☐", view)
        view = re.sub(r"<li>\[[xX]\]", "<li class='st-q st-q-done'>☑", view)
    h = html.escape(heading, quote=True)
    return (
        f"<div class='st-section' data-heading='{h}'>"
        f"<div class='st-view'>{view}</div>"
        f"<div class='st-edit' style='display:none'><textarea class='doc-source st-src'>{html.escape(text)}</textarea>"
        f"<div class='doc-edit-actions'><button class='save-btn' onclick=\"stSaveSection('{item_id}', this)\">Save</button>"
        f"<button class='cancel-btn' onclick=\"stToggle(this, false)\">Cancel</button></div></div>"
        f"<button class='ph-btn ph-edit st-edit-btn' onclick=\"stToggle(this, true)\">Edit</button></div>"
    )


def _st_beat_row(item_id: str, meta: dict[str, Any], body: str, scene_item: str = "",
                 story: str = "", card_mode: bool = False,
                 story_options: list[tuple[str, str]] | None = None, suffix: str = ".md") -> str:
    """Aligned grid row: Year | Status | Tags | Location | Summary. Click to expand the editor."""
    sid = html.escape(str(meta.get("id", "")), quote=True)
    desc, _ = _st_scene_body(body)
    flat = re.sub(r"\s+", " ", desc).strip()
    tags, locs = [], []
    for ltype, targets in (meta.get("links") or {}).items():
        cls = ltype if ltype in _ST_TAG_COLORS else "other"
        for t in targets if isinstance(targets, list) else [targets]:
            chip = f"<span class='st-tag st-tag-{cls}' title='{html.escape(ltype)}'>{html.escape(str(t))}</span>"
            (locs if ltype == "location" else tags).append(chip)
    order = html.escape(str(meta.get("order", "")))
    link = (f"<a href='/?item={quote(scene_item)}&file={quote(str(meta.get('id', '')))}{suffix}' target='_blank' "
            f"rel='noopener'>Link</a>") if scene_item else ""
    fragment = (meta.get("story_fragments") or {}).get(story) or {}
    if fragment and not card_mode:
        flat = re.sub(r"\s+", " ", str(fragment.get("text", ""))).strip()
        return (f"<div class='st-beat' data-id='{sid}'><div class='st-line'>"
                f"<span class='st-yr'>{html.escape(str(meta.get('year') or ''))}</span>"
                f"<span>{_status_badge(meta.get('status', ''), compact=True)}</span>"
                f"<span class='st-cell-tags'>{''.join(tags)}</span><span class='st-cell-tags'>{''.join(locs)}</span>"
                f"<span class='st-sum'><span class='st-ttl'>{html.escape(str(meta.get('title', sid)))}</span> "
                f"<span class='st-dsc'>{html.escape(flat)}</span> "
                "<small>Story text saved; import this story to edit and regenerate it.</small></span></div></div>")
    story_fields = ""
    if card_mode:
        fragment_text = str(fragment.get("text", ""))
        flat = re.sub(r"\s+", " ", fragment_text).strip()
        text = html.escape(fragment_text)
        after = str(fragment.get("after", ""))
        choices = [("\n\n", "Paragraph break"), ("\n", "New line"), (" ", "Space"), ("", "None")]
        if after not in {value for value, _ in choices}:
            choices.append((after, "Existing separator"))
        options = "".join(f"<option value='{html.escape(json.dumps(value), quote=True)}'"
                          f"{' selected' if value == after else ''}>{label}</option>" for value, label in choices)
        memberships = {str(meta.get("story", "")), *(meta.get("additional_stories") or {}).keys()}
        memberships.difference_update(meta.get("excluded_stories") or [])
        membership_text = html.escape(", ".join(sorted(m for m in memberships if m)))
        links = meta.get("links") or {}
        char_links, cast_links = links.get("character") or [], links.get("cast") or []
        characters = html.escape(", ".join(char_links if isinstance(char_links, list) else [str(char_links)]), quote=True)
        casts = html.escape(", ".join(cast_links if isinstance(cast_links, list) else [str(cast_links)]), quote=True)
        if story_options:
            choices = "".join(f"<option value='{html.escape(code, quote=True)}'>{html.escape(label)}</option>"
                              for code, label in story_options if code != story)
            destination = f"<select class='st-share-story'><option value=''>Select story</option>{choices}</select>"
        else:
            destination = "<input class='st-share-story' placeholder='TEAMRED'>"
        share_label = "Place in story" if story == "UNPLACED" else "Add to story"
        unshare = ("" if story == "UNPLACED" else
                   f"<button onclick=\"stUnshareBeat('{item_id}', this)\">Remove from that story</button>")
        story_fields = (f"<p>Stories: {membership_text}</p>"
                        f"<label>Characters (IDs, comma-separated) <input class='st-characters' value='{characters}'></label>"
                        f"<label>Cast (IDs, comma-separated) <input class='st-casts' value='{casts}'></label>"
                        f"<label>Story text<textarea class='st-frag' rows='4'>{text}</textarea></label>"
                        f"<label>After this beat <select class='st-after'>{options}</select></label>"
                        f"<div><label>Destination story {destination}</label> "
                        f"<label>Order there <input class='st-share-order' type='number' min='0' max='9999'></label> "
                        f"<button onclick=\"stShareBeat('{item_id}', this)\">{share_label}</button> {unshare}</div>")
    remove = (f"<button class='cancel-btn' onclick=\"stRemoveBeat('{item_id}', this)\">"
              "Remove from story</button>" if card_mode else "")
    return (
        f"<div class='st-beat' data-id='{sid}'>"
        f"<div class='st-line' onclick=\"stBeatOpen(this)\">"
        f"<span class='st-yr'>{html.escape(str(meta.get('year') or ''))}</span>"
        f"<span>{_status_badge(meta.get('status', ''), compact=True)}</span>"
        f"<span class='st-cell-tags'>{''.join(tags)}</span>"
        f"<span class='st-cell-tags'>{''.join(locs)}</span>"
        f"<span class='st-sum'><span class='st-ttl'>{html.escape(str(meta.get('title', '')))}</span> "
        f"<span class='st-dsc'>{html.escape(flat)}</span></span></div>"
        f"<div class='st-beat-edit' style='display:none'>"
        f"<div class='st-beat-head'><input class='st-order' type='number' step='1' value='{order}' title='order'>"
        f"<code class='st-id'>[{sid}]</code>{link}</div>"
        f"{story_fields}<label>Background / description<textarea class='st-desc' rows='4'>{html.escape(desc)}</textarea></label>"
        f"<div class='st-beat-foot'><span>{remove}</span><span>"
        f"<button class='save-btn' onclick=\"stSaveBeat('{item_id}', this)\">Save</button>"
        f"<button class='cancel-btn' onclick=\"stBeatOpen(this)\">Cancel</button></span></div></div></div>"
    )


def render_story_thread(item: dict[str, Any]) -> str:
    item_id = html.escape(item["id"])
    meta, body = _read_record(resolve_path(item["path"]))
    sections = dict(_st_sections(body))
    intent_h = str(item.get("intent_section", "Ed's Direction"))
    questions_h = str(item.get("questions_section", "Open Questions"))
    role = _md(sections.get("", "").strip())

    intent = f"<div class='st-role'>{role}</div><h3>{html.escape(intent_h)}</h3>" + _st_section_editor(
        item_id, intent_h, sections.get(intent_h, ""), False)
    questions = _st_section_editor(item_id, questions_h, sections.get(questions_h, ""), True)

    scenes = _st_scenes(item)
    scene_item = str((item.get("entity_items") or {}).get("scene", ""))
    card_mode = bool(_st_fmt(item, "story_cards_cmd"))
    story_options = [(str(entry.get("story")), str(entry.get("label") or entry.get("story")))
                     for entry in items() if entry.get("type") == "story_thread" and entry.get("story") != "UNPLACED"] if card_mode else []
    beats_parts, band = [], None
    for path, m, b in scenes:
        bnd = int(m.get("order") or 0) // 1000
        if bnd != band:
            band = bnd
            beats_parts.append(f"<h3 class='st-band'>{ {0: 'Prologue / Unplaced', 9: 'Conclusion'}.get(bnd, f'Act {bnd}') }</h3>")
        beats_parts.append(_st_beat_row(item_id, m, b, scene_item, str(item.get("story", "")), card_mode, story_options, path.suffix))
    add_card = (f"<details><summary>Add a beat</summary><div class='st-add'>"
                "<label>Title <input class='st-add-title'></label> "
                "<label>Existing card ID (optional) <input class='st-add-id'></label> "
                "<label>Order <input class='st-add-order' type='number' min='0' max='9999'></label>"
                "<label>Characters (IDs, comma-separated) <input class='st-add-characters'></label>"
                "<label>Cast (IDs, comma-separated) <input class='st-add-casts'></label>"
                "<label>Story text<textarea class='st-add-text' rows='3'></textarea></label>"
                f"<button class='save-btn' onclick=\"stAddBeat('{item_id}', this)\">Add beat</button></div></details>"
                if card_mode else "")
    guidance = (("Click a card to edit it or place it in another story. Removed cards remain in the corpus."
                 if item.get("story") == "UNPLACED" else
                 "Click a card to edit its story text, background, separator, or order. "
                 "Removing a beat parks its text in Unplaced while preserving other story memberships.") if card_mode else
                "Click a line to edit order or description; order changes re-key the scene.")
    beats = (
        f"<p class='subtle'>{len(scenes)} beats. {guidance}</p>{add_card}<div class='st-beats'><div class='st-line st-head'><span>Year</span><span title='Status'>St</span><span>Tags</span><span>Location</span><span>Summary</span></div>"
        + ("".join(beats_parts) or "<p class='empty'>No scenes.</p>") + "</div>"
    )

    prompt = _st_fmt(item, "assemble_prompt")
    story_html = (
        f"<div class='regen-strip'><span class='regen-label'>⟳ Prompt</span><code class='regen-cmd'>"
        f"{html.escape(prompt)}</code><button class='ck-copy' data-copy='{html.escape(prompt, quote=True)}' "
        "onclick=\"qdCopy(this)\">copy</button></div>" if prompt else ""
    )
    edited_raw, edited_note = None, ""
    if _st_fmt(item, "assembled_edited"):
        try:
            edited_raw = resolve_path(_st_fmt(item, "assembled_edited")).read_text(encoding="utf-8")
        except HTTPException:
            edited_raw = None
    try:
        apath = resolve_path(_st_fmt(item, "assembled"))
        text = edited_raw if edited_raw is not None else apath.read_text(encoding="utf-8")
        if edited_raw is not None:
            sync = _st_fmt(item, "sync_cmd")
            edited_note = ("<p class='st-stale'><span class='st-edited'>EDITED</span> Your edited version supersedes the "
                           "generated summary. Click <b>Discard edits</b> to see the regenerated summary, or Apply to Beats. "
                           + (f"<button class='save-btn' onclick=\"stRun('{item_id}', "
                              f"'{html.escape(sync, quote=True)}', this)\">Apply to Beats</button> " if sync else "")
                           + f"<button class='cancel-btn' onclick=\"stDiscardStory('{item_id}', this)\">Discard edits</button></p>")
        stamp = datetime.fromtimestamp(apath.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        m = re.search(r"(?m)^\*Assembled [^\n]*\*\s*$", text)
        info = html.escape(m.group(0).strip("* ")) if m else f"Assembled {stamp}"
        newest = max((p.stat().st_mtime for p, _, _ in scenes), default=0)
        stale = " <span class='st-stale'>scenes changed since; re-assemble</span>" if newest > apath.stat().st_mtime else ""
        body_md = re.sub(r"(?m)^(# .*|\*Assembled [^\n]*\*)\s*$", "", text)
        legend = ("<div class='st-legend'><span class='st-ent st-ent-scene'>scene</span>"
                  "<span class='st-ent st-ent-character'>character</span><span class='st-ent st-ent-cast'>cast</span>"
                  "<span class='st-ent st-ent-location'>location</span><span class='st-ent st-ent-timeline'>event</span></div>")
        build = _st_fmt(item, "build_cmd")
        tools = ("<div class='st-story-tools'>"
                 "<button class='st-edit-btn' onclick='stStoryEdit(this, true)'>Edit</button>"
                 + (f" <button class='st-edit-btn' onclick=\"stRun('{item_id}', '{html.escape(build, quote=True)}', this)\">"
                    "Regenerate from beats</button>" if build else "") + "</div>"
                 if _st_fmt(item, "assembled_edited") else "")
        editor = (f"<div class='st-story-edit' style='display:none'><textarea class='st-story-src' rows='30' "
                  f"style='width:100%;font-family:ui-monospace,Consolas,monospace;font-size:13px'>{html.escape(text)}</textarea>"
                  f"<div><button class='save-btn' onclick=\"stSaveStory('{item_id}', this)\">Save</button>"
                  "<button class='cancel-btn' onclick='stStoryEdit(this, false)'>Cancel</button></div></div>")
        story_html += (f"<p class='subtle'>{info}{stale}</p>{edited_note}{tools}{legend}<div class='st-story-view'><div class='st-sheet'>"
                       + _st_entity_links(item, _md(body_md)) + f"</div></div>{editor}")
    except HTTPException:
        story_html += "<p class='empty'>Not assembled yet. Paste the prompt above into Claude Code.</p>"

    rep_parts = []
    root = _current_base_dir()
    for pattern in item.get("reports") or []:
        pat = Path(pattern.replace("{story}", str(item.get("story", ""))))
        rdir = (root / pat.parent).resolve()
        if _current_project_root() not in rdir.parents and rdir != _current_project_root():
            continue
        for rp in sorted(rdir.glob(pat.name)) if rdir.is_dir() else []:
            stamp = datetime.fromtimestamp(rp.stat().st_mtime).strftime("%Y-%m-%d")
            rep_parts.append(
                f"<details class='st-report'><summary>{html.escape(rp.name)} <span class='subtle'>{stamp}</span></summary>"
                f"{_md(_strip_frontmatter(rp.read_text(encoding='utf-8')))}</details>")
    analyze = _st_fmt(item, "analyze_prompt")
    reports = (
        (f"<div class='regen-strip'><span class='regen-label'>⟳ Prompt</span><code class='regen-cmd'>"
         f"{html.escape(analyze)}</code><button class='ck-copy' data-copy='{html.escape(analyze, quote=True)}' "
         "onclick=\"qdCopy(this)\">copy</button></div>" if analyze else "")
        + ("".join(rep_parts) or "<p class='empty'>No reports for this thread yet.</p>")
    )

    text_tab = _st_text_tab(item, scenes, scene_item)
    sum_file = _st_fmt(item, "assembled_edited") if edited_raw is not None else _st_fmt(item, "assembled")
    header = _st_header(scenes, str(item.get("text_section", "Text")), Path(sum_file).name if sum_file else "",
                        edited_raw is not None, dict(_st_workflow(item)))
    tabs = [("Summary", story_html), ("Text", text_tab), ("Intent", intent), ("Questions", questions),
            ("Beats", beats), ("Reports", reports)]
    btns = "".join(f"<button class='md-tab-btn{' active' if i == 0 else ''}' onclick='mdTab(this,{i})'>{t}</button>"
                   for i, (t, _) in enumerate(tabs))
    panes = "".join(f"<div class='md-tab-pane{' active' if i == 0 else ''}' data-tab='{i}'>{c}</div>"
                    for i, (_, c) in enumerate(tabs))
    return (f"{_render_help_note(item)}{header}<div class='story-thread md-tabs' data-item='{item_id}'>"
            f"<div class='md-tab-bar'>{btns}</div><div class='md-tab-body'>{panes}</div></div>")


def st_replace_section(raw: str, heading: str, content: str) -> str:
    pattern = re.compile(rf"(?ms)^(## {re.escape(heading)}[ \t]*\n)(.*?)(?=^## |\Z)")
    if not pattern.search(raw):
        raise HTTPException(status_code=404, detail=f"No '## {heading}' section")
    return pattern.sub(lambda m: m.group(1) + "\n" + content.strip() + "\n\n", raw, count=1)


def st_replace_scene_body(raw: str, description: str, today_str: str) -> str:
    end = raw.find("\n---", 4)
    if not raw.startswith("---") or end == -1:
        raise HTTPException(status_code=400, detail="Scene has no frontmatter")
    head, body = raw[: end + 4], raw[end + 4 :]
    _, notes = _st_scene_body(body)
    head = re.sub(r"(?m)^updated:.*$", f"updated: '{today_str}'", head, count=1)
    return head + "\n\n" + description.strip() + "\n" + ("\n" + notes if notes else "")


def _st_run(item: dict[str, Any], cmd: str) -> str:
    import subprocess

    allowed = {_st_fmt(item, k) for k in ("refresh_cmd", "build_cmd", "sync_cmd")} - {""}
    prefixes = [_st_fmt(item, k).split("{")[0] for k in ("reorder_cmd", "status_cmd") if _st_fmt(item, k)]
    if cmd not in allowed and not any(cmd.startswith(p) for p in prefixes):
        raise HTTPException(status_code=400, detail="Command not configured for this item")
    cwd = resolve_path(str(item.get("cwd", "..")))
    long_run = cmd in {_st_fmt(item, "build_cmd"), _st_fmt(item, "sync_cmd")}
    r = subprocess.run(shlex.split(cmd), cwd=cwd, capture_output=True, text=True, timeout=1800 if long_run else 120,
                       input="" if _st_fmt(item, "story_cards_cmd") and long_run else None)
    if r.returncode:
        raise HTTPException(status_code=500, detail=(r.stderr or r.stdout).strip()[-800:])
    if _st_fmt(item, "story_cards_cmd") and cmd in {_st_fmt(item, "build_cmd"), _st_fmt(item, "sync_cmd")}:
        _st_saved_paths(r.stdout)
    return r.stdout.strip()


@dataclass(frozen=True)
class TypeDef:
    required: tuple[str, ...]
    render: Callable[[dict[str, Any]], str]


TYPES: dict[str, TypeDef] = {
    "markdown": TypeDef(("path",), render_markdown_item),
    "command_document": TypeDef(("command",), render_command_document),
    "document": TypeDef((), render_document_item),
    "editable_markdown": TypeDef(("path",), render_editable_markdown),
    "story_thread": TypeDef(("path", "story", "scenes_dir"), render_story_thread),
    "jsonl": TypeDef(("path",), render_jsonl_item),
    "kanban": TypeDef(("path",), render_kanban),
    "decisions": TypeDef(("path",), render_decisions),
    "questionnaire": TypeDef(("path",), render_questionnaire),
    "link": TypeDef(("href",), render_link_item),
    "command_status": TypeDef((), render_command_status),
    "compass": TypeDef(("path",), render_compass),
    "refit": TypeDef((), render_refit),
    "technology_stack": TypeDef(("path",), render_technology_stack),
    "markdown_directory": TypeDef(("path",), render_markdown_directory),
}


def validate_item(item: dict[str, Any]) -> str | None:
    t = item.get("type")
    if t not in TYPES:
        return f"unknown type {t!r}"
    for field in TYPES[t].required:
        if not item.get(field):
            return f"{field!r} is required for type {t!r}"
    return None


def render_item(item: dict[str, Any]) -> str:
    from drydock.errors import SpecificationError

    err = validate_item(item)
    if err:
        return f"<div class='item-error'>{html.escape(err)}</div>"
    try:
        out = TYPES[item["type"]].render(item)
    except HTTPException as exc:
        return f"<div class='item-error'>{html.escape(str(exc.detail))}</div>"
    except (OSError, json.JSONDecodeError, KeyError, SpecificationError) as exc:
        return f"<div class='item-error'>{html.escape(str(exc))}</div>"
    return _wrap_page(item, out)


# ── State store (questionnaire answers) ─────────────────────────────────────────


def _q_path_for(item_id: str) -> Path | None:
    """Return the resolved path of a questionnaire JSON file, or None."""
    item = next(
        (i for i in items() if i.get("id") == item_id and i.get("type") == "questionnaire"), None
    )
    if not item or "path" not in item:
        return None
    p = (_current_base_dir() / item["path"]).resolve()
    return p if p.exists() else None


def item_pending(item: dict[str, Any]) -> bool:
    """Return True when this item has an outstanding action requiring user input."""
    t = item.get("type", "")
    if t in _UNTRACKED_TYPES or t in ("command_status", "compass"):
        return False
    if t == "questionnaire":
        path = item.get("path")
        if not path:
            return False
        try:
            p = (_current_base_dir() / path).resolve()
            if not p.exists():
                return True
            data = json.loads(p.read_text(encoding="utf-8"))
            return str(data.get("state", "open")) not in _DONE_STATES
        except Exception:
            return True
    if t == "technology_stack":
        from drydock import technology_stack

        path = item.get("path")
        if not path:
            return True
        try:
            text = (_current_base_dir() / path).resolve().read_text(encoding="utf-8")
        except OSError:
            return True
        return technology_stack.parse_approved(text) is None
    if item.get("id") == "blockers_doc":
        path = item.get("path")
        if not path:
            return True
        try:
            text = (_current_base_dir() / path).resolve().read_text(encoding="utf-8")
        except OSError:
            return True
        resolutions = re.findall(
            r"^### Commander Resolution\s*$\n(?P<value>.*?)(?=^## |\Z)",
            text,
            re.MULTILINE | re.DOTALL,
        )
        return not resolutions or any(not value.strip() or "<!--" in value for value in resolutions)
    return False


#: Item types the Commander can accept as they stand, without editing them.
_APPROVABLE_TYPES = frozenset({"questionnaire", "technology_stack"})


# ── Page header (title row + action buttons + divider) ──────────────────────────

_H1_RE = re.compile(r"^\s*<h1[^>]*>.*?</h1>\s*", re.DOTALL | re.IGNORECASE)


def _wrap_page(item: dict[str, Any], body: str) -> str:
    """Wrap rendered body with the standard page header: title, filename, action buttons."""
    regen = str(item.get("regen") or "").strip()
    regen_html = ""
    if regen:
        kind = str(item.get("regen_kind") or "run").lower()
        regen_html = (
            f"<div class='regen-strip'><span class='regen-label'>"
            f"{'⟳ Prompt' if kind == 'prompt' else '⟳ Regenerate'}</span>"
            f"<code class='regen-cmd'>{html.escape(regen)}</code>"
            f"<button class='ck-copy' data-copy='{html.escape(regen, quote=True)}' "
            "onclick=\"qdCopy(this)\">copy</button></div>"
        )
    if item.get("id") == "commanders_chair":
        return regen_html + body

    label = html.escape(_item_label(item))
    iid = html.escape(item["id"])
    t = item.get("type", "")

    fname = ""
    for key in ("path", "path_md", "path_html", "path_pdf", "href"):
        v = item.get(key)
        if v:
            fname = Path(v).name
            break
    fname_html = f"<span class='ph-filename'>{html.escape(fname)}</span>" if fname else ""

    btns: list[str] = []
    views = [v for v in item.get("views") or [] if isinstance(v, dict) and v.get("id")]
    if views:
        active = str(item.get("active_view") or views[0]["id"])
        btns.append("<div class='ph-views' role='group'>" + "".join(
            f"<button class='ph-view{' active' if str(v['id']) == active else ''}' "
            f"onclick=\"setView('{iid}', '{html.escape(str(v['id']), quote=True)}')\">"
            f"{html.escape(str(v.get('label') or v['id']))}</button>" for v in views) + "</div>")
    if t == "editable_markdown":
        btns.append(f"<button class='ph-btn ph-edit' onclick=\"editDoc('{iid}')\">Edit</button>")
    # Approvable items clear their own action icon. Editing them is one way to say
    # "this is settled"; approving as proposed is the other, and neither is implied
    # by the other — an unchanged Technology Stack still needs an explicit answer.
    if t in _APPROVABLE_TYPES:
        if item_pending(item):
            btns.append(
                f"<button class='ph-btn ph-approve' onclick=\"approveItem('{iid}')\">"
                "Approve</button>"
            )
        else:
            btns.append("<span class='ph-approved'>Approved ✓</span>")

    acts_html = f"<div class='ph-actions'>{''.join(btns)}</div>" if btns else ""
    body = _H1_RE.sub("", body, count=1)
    return (
        f"<div class='page-header'>"
        f"<div class='ph-title-row'><h1 class='ph-title'>{label}</h1>{fname_html}</div>"
        f"{acts_html}{regen_html}"
        f"<hr class='ph-divider'>"
        f"</div>" + body
    )


def _find_q_path_by_id(q_id: str) -> Path | None:
    """Return the resolved path of the questionnaire JSON whose 'id' field matches q_id.

    Config item IDs are auto-generated from filenames (hyphens → underscores), so they
    differ from the questionnaire's own 'id' field. Scan by file content instead.
    """
    for item in items():
        if item.get("type") != "questionnaire" or "path" not in item:
            continue
        p = (_current_base_dir() / item["path"]).resolve()
        if not p.exists():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if data.get("id") == q_id:
                return p
        except (OSError, json.JSONDecodeError):
            continue
    return None


#: A select fires ``change`` and ``blur`` in quick succession, so the console can issue two
#: saves for one edit. Uvicorn runs sync endpoints on a threadpool, so those saves would
#: read-modify-write the same questionnaire concurrently and leave a truncated write's tail
#: appended to a longer one ("Extra data" on the next read). Serialize the whole cycle and
#: replace the file atomically.
_STORY_RECORD_LOCK = threading.Lock()
_Q_WRITE_LOCK = threading.Lock()
_TS_WRITE_LOCK = threading.Lock()


_GIT_SAVE_LOCK = threading.Lock()


def _git_save(path: Path) -> None:
    """Commit a configured project file without including other staged changes."""
    if not require_config().get("project", {}).get("git_autosave", False):
        return
    path = path.resolve()
    with _GIT_SAVE_LOCK:
        def git(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run(["git", "-C", str(path.parent), *args],
                                  text=True, capture_output=True, check=True)
        try:
            root = Path(git("rev-parse", "--show-toplevel").stdout.strip()).resolve()
            rel = str(path.relative_to(root))
            # Ignored runtime data is deliberately outside version control.
            ignored = subprocess.run(["git", "-C", str(root), "check-ignore", "-q", "--", rel])
            tracked = subprocess.run(["git", "-C", str(root), "ls-files", "--error-unmatch", "--", rel],
                                     capture_output=True)
            if ignored.returncode == 0 and tracked.returncode != 0:
                return
            if not git("status", "--porcelain", "--", rel).stdout:
                return
            git("add", "-A", "--", rel)
            git("commit", "--only", "-m", f"Save QuarterDeck edit: {rel}", "--", rel)
        except (subprocess.CalledProcessError, ValueError, OSError) as exc:
            raise HTTPException(status_code=500, detail=f"File saved but Git save failed: {exc}") from exc


def _atomic_write_text(path: Path, text: str, *, preserve_mode: bool = False) -> None:
    """Write ``text`` to ``path`` via a same-directory temp file and ``os.replace``."""
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        if preserve_mode:
            tmp.chmod(path.stat().st_mode & 0o777)
        os.replace(tmp, path)
        _git_save(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _writeback_questionnaire(key: str, state: str, payload: dict[str, Any]) -> None:
    """Write answers back into the questionnaire JSON so questions and answers
    live together as a plain input file the next build step can read."""
    with _Q_WRITE_LOCK:
        _writeback_questionnaire_locked(key, state, payload)


def _writeback_questionnaire_locked(key: str, state: str, payload: dict[str, Any]) -> None:
    if not key.startswith("questionnaire."):
        return
    q_id = key[len("questionnaire.") :]
    q_path = _find_q_path_by_id(q_id)
    if not q_path:
        return
    try:
        data = json.loads(q_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if "resolution" in payload:
        data["resolution"] = payload["resolution"]
    if "__additional_notes" in payload:
        data["additional_notes"] = payload["__additional_notes"]
    identity_answers: dict[str, str] = {}
    for question in data.get("questions", []):
        if question["id"] in payload:
            ans = payload[question["id"]]
            question["answer"] = ", ".join(ans) if isinstance(ans, list) else ans
            if q_id == "discovery-identity" and question["id"] in {
                "display_name",
                "short_description",
            }:
                identity_answers[question["id"]] = str(question["answer"]).strip()
    if q_id == "discovery-identity":
        from drydock.metadata import parse_metadata, set_fields

        metadata_path = _current_base_dir().parent / "METADATA.md"
        set_fields(metadata_path, identity_answers, overwrite=True)
        metadata = parse_metadata(metadata_path)
        for question in data.get("questions", []):
            question_id = question.get("id")
            if question_id in {"display_name", "short_description"}:
                question["answer"] = metadata.get(question_id, "")
    if state in ("answered", "open"):
        questions = data.get("questions", [])
        all_answered = bool(questions) and all(str(q.get("answer", "")).strip() for q in questions)
        # An explicit approval outranks the answered-everything heuristic: refining an
        # answer afterwards must not reopen a questionnaire the Commander closed.
        if str(data.get("state", "")) == "approved":
            data["state"] = "approved"
        else:
            data["state"] = "answered" if all_answered else "open"
    else:
        data["state"] = state
    data["answered_at"] = datetime.now(timezone.utc).isoformat()  # noqa: UP017 - Python 3.10 support
    _atomic_write_text(q_path, json.dumps(data, indent=2) + "\n")


class StateUpdate(BaseModel):
    document_id: str
    state: str
    payload: dict[str, Any] = {}


class SourceUpdate(BaseModel):
    content: str
    view: str | None = None


class TechnologyStackUpdate(BaseModel):
    rows: list[dict[str, Any]] = []


class CompassMove(BaseModel):
    kind: str
    block_id: str
    direction: str = ""
    feature: str = ""


class CompassEdit(BaseModel):
    kind: str  # rename | add_feature | split_group
    block_id: str = ""
    name: str = ""


class BlueprintSourceUpdate(BaseModel):
    path: str
    content: str


class DecisionDirection(BaseModel):
    item_id: str
    decision_id: str
    commander_direction: str = ""
    override_text: str = ""
    archived: bool | None = None


# ── API ─────────────────────────────────────────────────────────────────────────


@app.get("/api/config")
def api_config(request: Request = None) -> dict[str, Any]:
    with _request_context(request):
        return require_config()


@app.get("/api/items")
def api_items(request: Request = None) -> list[dict[str, Any]]:
    with _request_context(request):
        return items()


@app.get("/api/nav")
def api_nav(request: Request = None) -> dict[str, str]:
    with _request_context(request):
        return {"html": render_nav()}


@app.get("/api/document/{item_id}")
def api_document(item_id: str, request: Request = None) -> dict[str, Any]:
    with _request_context(request):
        item = find_item(item_id)
        if item.get("type") == "markdown_directory":
            item = {**item, "selected_file": request.query_params.get("file", "")}
        item = with_view(item, request.query_params.get("view") if request else None)
        return {"item": item, "type": item.get("type"), "html": render_item(item)}


@app.get("/api/chair/history", response_class=HTMLResponse)
def api_chair_history(request: Request = None) -> str:
    with _request_context(request):
        return render_chair_history()


@app.get("/api/chair/llm", response_class=HTMLResponse)
def api_chair_llm(request: Request = None) -> str:
    with _request_context(request):
        return render_chair_llm_usage()


@app.get("/api/chair/build", response_class=HTMLResponse)
def api_chair_build(request: Request = None) -> str:
    with _request_context(request):
        return render_chair_build_report()


@app.get("/api/ticket/{item_id}/{ticket_id}")
def api_ticket(item_id: str, ticket_id: str, request: Request = None) -> dict[str, Any]:
    with _request_context(request):
        item = find_item(item_id)
        if item.get("type") != "kanban":
            raise HTTPException(status_code=404, detail=f"Item {item_id!r} is not a kanban")
        try:
            rendered = render_ticket_detail(item, ticket_id)
        except HTTPException as exc:
            rendered = f"<div class='item-error'>{html.escape(str(exc.detail))}</div>"
        return {"item_id": item_id, "ticket_id": ticket_id, "html": rendered}


@app.post("/api/document/{item_id}/source")
def api_set_source(item_id: str, update: SourceUpdate, request: Request = None) -> dict[str, Any]:
    with _request_context(request):
        item = find_item(item_id)
        if item.get("type") != "editable_markdown":
            raise HTTPException(status_code=400, detail=f"Item {item_id!r} is not editable")
        item = with_view(item, update.view)
        path = resolve_write_path(item["path"])
        path.write_text(update.content, encoding="utf-8")
        _git_save(path)
        return {"ok": True, "item_id": item_id}


class TaskToggle(BaseModel):
    line: int
    text: str
    checked: bool


@app.post("/api/document/{item_id}/task")
def api_toggle_task(item_id: str, update: TaskToggle, request: Request = None) -> dict[str, Any]:
    with _request_context(request):
        item = find_item(item_id)
        if item.get("type") != "editable_markdown" or not item.get("checklist"):
            raise HTTPException(status_code=400, detail=f"Item {item_id!r} has no checklist")
        path = resolve_write_path(item["path"])
        raw = path.read_text(encoding="utf-8")
        path.write_text(toggle_task_line(raw, update.line, update.text, update.checked), encoding="utf-8")
        _git_save(path)
        return {"ok": True, "item_id": item_id}


class StorySection(BaseModel):
    heading: str
    content: str


class StoryBeat(BaseModel):
    id: str
    order: int
    description: str
    text: str | None = None
    after: str | None = None
    characters: list[str] | None = None
    casts: list[str] | None = None


class StoryCardAdd(BaseModel):
    title: str
    order: int
    text: str
    after: str = "\n\n"
    characters: list[str] | None = None
    casts: list[str] | None = None


class StoryCardAdopt(BaseModel):
    id: str
    order: int
    text: str
    after: str = "\n\n"


class StoryCardRemove(BaseModel):
    id: str


class StoryCardShare(BaseModel):
    id: str
    story: str
    order: int


class StoryRun(BaseModel):
    cmd: str


class StoryText(BaseModel):
    content: str


def _story_item(item_id: str) -> dict[str, Any]:
    item = find_item(item_id)
    if item.get("type") != "story_thread":
        raise HTTPException(status_code=400, detail=f"Item {item_id!r} is not a story thread")
    return item


@app.post("/api/story/{item_id}/section")
def api_story_section(item_id: str, update: StorySection, request: Request = None) -> dict[str, Any]:
    with _request_context(request):
        item = _story_item(item_id)
        path = resolve_write_path(item["path"])
        with _STORY_RECORD_LOCK:
            raw = path.read_text(encoding="utf-8")
            if path.suffix == ".json":
                card = _json_card(raw, path)
                card["body"] = st_replace_section(card["body"], update.heading, update.content)
                raw = json.dumps(card, ensure_ascii=False, indent=2) + "\n"
            else:
                raw = st_replace_section(raw, update.heading, update.content)
            _atomic_write_text(path, raw, preserve_mode=True)
        return {"ok": True}


def _st_saved_paths(result: str) -> None:
    try:
        data = json.loads(result)
    except ValueError:
        return
    if not isinstance(data, dict) or not isinstance(data.get("changed"), list):
        return
    root = _current_project_root().resolve()
    for entry in data["changed"]:
        if not isinstance(entry, str):
            raise HTTPException(status_code=500, detail="Invalid changed path")
        path = (root / entry).resolve()
        if root not in path.parents:
            raise HTTPException(status_code=500, detail="Changed path outside project")
        _git_save(path)


def _st_card(item: dict[str, Any], action: str, payload: dict[str, Any]) -> str:
    command = _st_fmt(item, "story_cards_cmd")
    story = str(item.get("story", ""))
    if not command or action not in {"update", "add", "adopt", "remove", "share", "unshare"} or not re.fullmatch(r"[A-Z][A-Z0-9_]*", story):
        raise HTTPException(status_code=400, detail="Story card operation not configured")
    cwd = resolve_path(str(item.get("cwd", "..")))
    result = subprocess.run([*shlex.split(command), action, story], cwd=cwd,
                            input=json.dumps(payload), capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise HTTPException(status_code=400, detail=(result.stderr or result.stdout).strip()[-800:])
    _st_saved_paths(result.stdout)
    return result.stdout


@app.post("/api/story/{item_id}/card/add")
def api_story_card_add(item_id: str, update: StoryCardAdd, request: Request = None) -> dict[str, Any]:
    with _request_context(request):
        return {"ok": True, "output": _st_card(_story_item(item_id), "add", update.model_dump())}


@app.post("/api/story/{item_id}/card/adopt")
def api_story_card_adopt(item_id: str, update: StoryCardAdopt, request: Request = None) -> dict[str, Any]:
    with _request_context(request):
        return {"ok": True, "output": _st_card(_story_item(item_id), "adopt", update.model_dump())}


@app.post("/api/story/{item_id}/card/remove")
def api_story_card_remove(item_id: str, update: StoryCardRemove, request: Request = None) -> dict[str, Any]:
    with _request_context(request):
        return {"ok": True, "output": _st_card(_story_item(item_id), "remove", update.model_dump())}


@app.post("/api/story/{item_id}/card/share")
def api_story_card_share(item_id: str, update: StoryCardShare, request: Request = None) -> dict[str, Any]:
    with _request_context(request):
        return {"ok": True, "output": _st_card(_story_item(item_id), "share", update.model_dump())}


@app.post("/api/story/{item_id}/card/unshare")
def api_story_card_unshare(item_id: str, update: StoryCardShare, request: Request = None) -> dict[str, Any]:
    with _request_context(request):
        return {"ok": True, "output": _st_card(_story_item(item_id), "unshare", update.model_dump(exclude={"order"}))}


@app.post("/api/story/{item_id}/beat")
def api_story_beat(item_id: str, update: StoryBeat, request: Request = None) -> dict[str, Any]:
    with _request_context(request):
        item = _story_item(item_id)
        if _st_fmt(item, "story_cards_cmd"):
            if update.text is None or update.after is None:
                raise HTTPException(status_code=400, detail="Story text and separator are required")
            return {"ok": True, "output": _st_card(item, "update", update.model_dump())}
        hit = next(((p, m) for p, m, _ in _st_scenes(item) if str(m.get("id")) == update.id), None)
        if not hit:
            raise HTTPException(status_code=404, detail=f"No scene {update.id}")
        path, meta = hit
        if str(meta.get("story")) != str(item.get("story")) and int(meta.get("order") or 0) != update.order:
            raise HTTPException(status_code=400, detail="Reordering a shared card requires story-specific ordering")
        with _STORY_RECORD_LOCK:
            raw = path.read_text(encoding="utf-8")
            today = date.today().isoformat()
            if path.suffix == ".json":
                card = _json_card(raw, path)
                _, notes = _st_scene_body(card["body"])
                card["body"] = update.description.strip() + "\n" + ("\n" + notes if notes else "")
                card["updated"] = today
                new = json.dumps(card, ensure_ascii=False, indent=2) + "\n"
            else:
                new = st_replace_scene_body(raw, update.description, today)
            if new != raw:
                _atomic_write_text(path, new, preserve_mode=True)
        out = []
        if int(meta.get("order") or 0) != update.order:
            tmpl = _st_fmt(item, "reorder_cmd")
            if not tmpl:
                raise HTTPException(status_code=400, detail="reorder_cmd not configured")
            out.append(_st_run(item, tmpl.replace("{id}", update.id).replace("{order}", str(update.order))))
        if _st_fmt(item, "refresh_cmd"):
            out.append(_st_run(item, _st_fmt(item, "refresh_cmd")))
        return {"ok": True, "output": "\n".join(out)}


class StoryStatus(BaseModel):
    id: str
    status: str


@app.post("/api/story/{item_id}/status")
def api_story_status(item_id: str, update: StoryStatus, request: Request = None) -> dict[str, Any]:
    """Move one scene to a workflow state via the configured ``status_cmd``."""
    with _request_context(request):
        item = _story_item(item_id)
        tmpl = _st_fmt(item, "status_cmd")
        if not tmpl:
            raise HTTPException(status_code=400, detail="status_cmd not configured")
        if update.status not in {st for st, _ in _st_workflow(item)}:
            raise HTTPException(status_code=400, detail=f"Status {update.status!r} not in workflow")
        if not any(str(m.get("id")) == update.id for _, m, _ in _st_scenes(item)):
            raise HTTPException(status_code=404, detail=f"No scene {update.id}")
        out = [_st_run(item, tmpl.replace("{id}", update.id).replace("{status}", update.status))]
        if _st_fmt(item, "refresh_cmd"):
            out.append(_st_run(item, _st_fmt(item, "refresh_cmd")))
        return {"ok": True, "output": "\n".join(out)}


@app.post("/api/story/{item_id}/story")
def api_story_text(item_id: str, update: StoryText, request: Request = None) -> dict[str, Any]:
    """Save (or, with empty content, discard) Ed's edit of the assembled story."""
    with _request_context(request):
        item = _story_item(item_id)
        if not _st_fmt(item, "assembled_edited"):
            raise HTTPException(status_code=400, detail="assembled_edited not configured")
        path = resolve_write_path(_st_fmt(item, "assembled_edited"))
        if update.content.strip():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(update.content if _st_fmt(item, "story_cards_cmd") else update.content.rstrip() + "\n", encoding="utf-8")
        elif path.exists():
            path.unlink()
        _git_save(path)
        return {"ok": True}


@app.post("/api/story/{item_id}/run")
def api_story_run(item_id: str, update: StoryRun, request: Request = None) -> dict[str, Any]:
    with _request_context(request):
        return {"ok": True, "output": _st_run(_story_item(item_id), update.cmd)}


@app.post("/api/technology-stack/{item_id}")
def api_set_technology_stack(
    item_id: str, update: TechnologyStackUpdate, request: Request = None
) -> dict[str, Any]:
    """Persist the Technology Stack rows as TECHNOLOGY_STACK.md.

    Rows with an empty Technology cell are dropped — they carry no decision. The
    write is atomic and serialized so overlapping autosaves cannot interleave.
    """
    from drydock import technology_stack

    with _request_context(request):
        item = find_item(item_id)
        if item.get("type") != "technology_stack":
            raise HTTPException(
                status_code=400, detail=f"Item {item_id!r} is not a Technology Stack"
            )
        entries = [
            technology_stack.StackEntry(
                technology=technology,
                rigging=str(row.get("rigging") or "").strip() or None,
                notes=str(row.get("notes") or "").strip(),
            )
            for row in update.rows
            if (technology := str(row.get("technology") or "").strip())
        ]
        path = resolve_write_path(item["path"])
        with _TS_WRITE_LOCK:
            # Language and database changes require renewed Commander approval.
            try:
                prior_text = path.read_text(encoding="utf-8")
                approved = technology_stack.parse_approved(prior_text)
                if technology_stack.selection_identity(
                    technology_stack.parse(prior_text)
                ) != technology_stack.selection_identity(entries):
                    approved = None
            except OSError:
                approved = None
            _atomic_write_text(path, technology_stack.render(entries, approved))
        return {
            "ok": True,
            "item_id": item_id,
            "rows": len(entries),
            "errors": technology_stack.foundation_defects(entries),
        }


@app.post("/api/approve/{item_id}")
def api_approve_item(item_id: str, request: Request = None) -> dict[str, Any]:
    """Accept an approvable item as it stands, with no edit required.

    A questionnaire takes the terminal ``approved`` state, preserving whatever
    answers it already carries. A Technology Stack takes a dated approval marker
    inside ``TECHNOLOGY_STACK.md``, so the decision travels with the artifact.
    """
    from drydock import technology_stack

    with _request_context(request):
        item = find_item(item_id)
        item_type = item.get("type", "")
        if item_type not in _APPROVABLE_TYPES:
            raise HTTPException(
                status_code=400, detail=f"Item {item_id!r} is not an approvable item"
            )
        if item_type == "questionnaire":
            path = _q_path_for(item_id)
            if path is None:
                raise HTTPException(
                    status_code=404, detail=f"No questionnaire file for {item_id!r}"
                )
            with _Q_WRITE_LOCK:
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise HTTPException(
                        status_code=400, detail=f"Unreadable questionnaire: {exc}"
                    ) from exc
                data["state"] = "approved"
                data["answered_at"] = datetime.now(timezone.utc).isoformat()  # noqa: UP017
                _atomic_write_text(path, json.dumps(data, indent=2) + "\n")
            return {"ok": True, "item_id": item_id, "state": "approved"}

        path = resolve_write_path(item["path"])
        approved = date.today().isoformat()
        with _TS_WRITE_LOCK:
            try:
                entries = technology_stack.parse(path.read_text(encoding="utf-8"))
            except OSError:
                entries = []
            defects = technology_stack.foundation_defects(entries)
            if defects:
                raise HTTPException(status_code=400, detail="; ".join(defects))
            _atomic_write_text(path, technology_stack.render(entries, approved))
        return {"ok": True, "item_id": item_id, "state": "approved", "approved": approved}


@app.post("/api/compass/{item_id}/move")
def api_compass_move(item_id: str, move: CompassMove, request: Request = None) -> dict[str, Any]:
    from drydock.errors import SpecificationError
    from drydock.manifest_edit import apply_move

    with _request_context(request):
        item = find_item(item_id)
        if item.get("type") != "compass":
            raise HTTPException(status_code=400, detail=f"Item {item_id!r} is not a compass")
        try:
            apply_move(
                _current_project_root() / "MANIFEST.md",
                move.kind,
                move.block_id,
                direction=move.direction,
                feature=move.feature,
            )
        except SpecificationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True}


@app.post("/api/compass/{item_id}/edit")
def api_compass_edit(item_id: str, edit: CompassEdit, request: Request = None) -> dict[str, Any]:
    from drydock.errors import SpecificationError
    from drydock.manifest_edit import apply_edit

    with _request_context(request):
        item = find_item(item_id)
        if item.get("type") != "compass":
            raise HTTPException(status_code=400, detail=f"Item {item_id!r} is not a compass")
        try:
            result = apply_edit(
                _current_project_root() / "MANIFEST.md",
                edit.kind,
                block_id=edit.block_id,
                name=edit.name,
            )
        except SpecificationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, **result}


@app.post("/api/build-question/approve/{story_id}")
def api_approve_build_question(story_id: str, request: Request = None):
    from drydock.errors import SpecificationError
    from drydock.question_gates import approve_story_questions

    with _request_context(request):
        try:
            approve_story_questions(_current_project_root() / "MANIFEST.md", story_id)
        except SpecificationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True}


@app.post("/api/build-question/source")
def api_update_blueprint_source(update: BlueprintSourceUpdate, request: Request = None):
    from drydock.errors import SpecificationError
    from drydock.question_gates import synchronize_manifest_question_gates

    with _request_context(request):
        root = _current_project_root().resolve()
        path = (root / update.path).resolve()
        if (
            root / "blueprint" not in path.parents
            or path.suffix.lower() != ".md"
            or not path.is_file()
        ):
            raise HTTPException(status_code=400, detail="Blueprint path is outside blueprint/")
        try:
            _atomic_write_text(path, update.content.rstrip() + "\n")
            manifest = root / "MANIFEST.md"
            if manifest.is_file():
                synchronize_manifest_question_gates(manifest, root / "blueprint")
        except (OSError, UnicodeError, SpecificationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True}


@app.post("/api/decisions/direct")
def api_set_decision_direction(update: DecisionDirection, request: Request = None):
    """Record a Commander direction or override against one DECISIONS.json item.

    ``item_id`` names the console item (its ``path`` resolves the file); the item stays
    domain-blind at the console-index level per the generic-index-plus-purpose-built-renderer
    pattern — all Decisions intelligence lives here.
    """
    from dataclasses import replace

    from drydock.decisions import load_decisions, write_decisions

    with _request_context(request):
        item = find_item(update.item_id)
        if item.get("type") != "decisions" or "path" not in item:
            raise HTTPException(status_code=400, detail="Not a decisions item")
        path = resolve_write_path(item["path"])
        decisions = load_decisions(path)
        found = False
        updated = []
        for entry in decisions:
            if entry.id != update.decision_id:
                updated.append(entry)
                continue
            found = True
            fields: dict[str, Any] = {"status": "answered"}
            if update.commander_direction:
                fields["commander_direction"] = update.commander_direction
            if update.override_text:
                fields["override_text"] = update.override_text
            if update.archived is not None:
                fields["archived"] = update.archived
                fields["status"] = entry.status if update.archived else fields["status"]
            updated.append(replace(entry, **fields))
        if not found:
            raise HTTPException(status_code=404, detail="Unknown decision id")
        write_decisions(path, tuple(updated))
        return {"ok": True}


@app.get("/raw/{item_id}")
def raw_document(item_id: str, variant: str | None = Query(None), request: Request = None):
    with _request_context(request):
        item = find_item(item_id)
        t = item.get("type")
        if t == "document":
            if variant == "html":
                path_value = item.get("path_html")
            elif variant == "pdf":
                path_value = item.get("path_pdf")
            else:
                path_value = item.get("path_md")
        elif t == "link":
            path_value = item.get("href")
        else:
            path_value = item.get("path")
        if not path_value:
            raise HTTPException(status_code=404, detail="Item has no file path")
        path = resolve_path(path_value)
        if item_id == "commanders_chair" and variant == "html" and path.is_file():
            from drydock.quarterdeck_state import with_stop_view

            chair = path.read_text(encoding="utf-8")
            return HTMLResponse(with_stop_view(chair, _current_project_root()))
        return FileResponse(path)


@app.get("/logo.png")
def logo():
    path = _RUNTIME_DIR / "static" / "drydock_logo.png"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Logo asset not installed")
    return FileResponse(path)


@app.get("/favicon.ico")
@app.get("/favicon.svg")
def favicon():
    path = _RUNTIME_DIR / "static" / "favicon.svg"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Favicon asset not installed")
    return FileResponse(path, media_type="image/svg+xml")


@app.get("/switch-target/{target}")
def switch_target(target: str, request: Request = None):
    with _request_context(request):
        valid_targets = {item.target for item in _current_switchable_targets()}
        if target not in valid_targets:
            raise HTTPException(status_code=404, detail=f"Unknown target: {target}")
        response = RedirectResponse("/?item=commanders_chair", status_code=303)
        response.set_cookie(ACTIVE_TARGET_COOKIE, target, path="/", samesite="lax")
        return response


@app.post("/api/state/{key}")
def api_set_state(key: str, update: StateUpdate, request: Request = None) -> dict[str, Any]:
    with _request_context(request):
        if not key.startswith("questionnaire."):
            raise HTTPException(status_code=400, detail=f"Unsupported state key: {key!r}")
        _writeback_questionnaire(key, update.state, update.payload)
        q_id = key[len("questionnaire.") :]
        q_path = _find_q_path_by_id(q_id)
        state, answered_at = update.state, None
        if q_path:
            try:
                data = json.loads(q_path.read_text(encoding="utf-8"))
                state = data.get("state", update.state)
                answered_at = data.get("answered_at")
            except Exception:
                pass
        return {"key": key, "state": state, "updated_at": answered_at}


@app.get("/health")
def health(request: Request = None) -> dict[str, str]:
    with _request_context(request):
        require_config()
        return {"status": "ok"}


@app.get("/help", response_class=HTMLResponse)
def help_page(request: Request = None) -> HTMLResponse:
    with _request_context(request):
        ctx = _active_context()
        if ctx and ctx.config_error:
            raise HTTPException(status_code=503, detail=ctx.config_error)
        cfg = require_config()
        rel = cfg.get("console", {}).get("app_help_file_location", "")
        if not rel:
            raise HTTPException(
                status_code=404, detail="No app_help_file_location configured in console.yaml."
            )
        path = (_current_workspace_root() / rel).resolve()
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"Help file not found: {rel}")
        return HTMLResponse(path.read_text(encoding="utf-8"))


# ── Nav item status ──────────────────────────────────────────────────────────────

_NAV_STATUS_HTML: dict[str, str] = {
    "pending": "<span class='nav-status ns-pending'>✗</span>",
    "done": "<span class='nav-status ns-done'>✓</span>",
}


def item_nav_status(item: dict[str, Any]) -> str | None:
    """Return 'pending', 'done', or None (no icon) for the nav status box.

    Only actionable items carry a status icon. Reference pages (markdown,
    documents, boards, logs, links) are labels, not action items — flagging
    them all as done buries the few things that genuinely need attention.
    """
    if item.get("type", "") in ("questionnaire", "technology_stack"):
        return "pending" if item_pending(item) else "done"
    if item.get("id") == "blockers_doc":
        return "pending" if item_pending(item) else "done"
    if item.get("id") == "big_errors":
        return "pending"
    return None


def render_target_switcher() -> str:
    """The Fleet: the active target plus a popout muster of every project in the
    workspace, each flying the signal flag of its initial. Lives under SETUP."""
    targets = _current_switchable_targets()
    if not targets:
        return ""
    active_target = _current_active_target()

    cards = []
    for target in targets:
        active = target.target == active_target
        active_cls = " active" if active else ""
        active_attr = " aria-current='page'" if active else ""
        aboard = "<span class='fleet-card-here'>aboard</span>" if active else ""
        cards.append(
            f"<a class='fleet-card{active_cls}' "
            f"href='/switch-target/{html.escape(target.target)}'{active_attr}>"
            f"{_ics_flag(target.target[:1], 'fleet-flag', 24)}"
            f"<span class='fleet-card-name'>{html.escape(target.target)}</span>"
            f"{aboard}</a>"
        )

    return (
        "<div class='fleet'>"
        "<button class='fleet-btn' onclick='fleetToggle(event)' "
        "aria-haspopup='true' title='Muster the fleet'>"
        f"{_ics_flag(active_target[:1], 'fleet-flag', 20)}"
        "<span class='fleet-btn-text'>"
        "<span class='fleet-btn-label'>QuarterDeck:</span>"
        f"<span class='fleet-btn-name'>{html.escape(active_target)}</span>"
        "</span>"
        "<span class='fleet-btn-arrow'>&#9656;</span>"
        "</button>"
        "<div class='fleet-popout' hidden>"
        "<div class='fleet-popout-title'>The Fleet</div>"
        f"<div class='fleet-grid'>{''.join(cards)}</div>"
        "</div></div>"
    )


def render_nav() -> str:
    """Render the sidebar from the current on-disk item state."""
    nav_parts = []
    story_tags = _story_tags()
    fleet_html = render_target_switcher()
    fleet_placed = False
    for section in nav_model():
        groups = {group["type"]: group for group in section["groups"]}
        grouped_rows = {item_type: [] for item_type in groups}
        if section["items"]:
            item_htmls = []
            for item in section["items"]:
                lbl = html.escape(_item_label(item))
                iid = html.escape(item["id"])
                icon = _NAV_STATUS_HTML.get(item_nav_status(item) or "", "")
                item_flag = _ITEM_FLAGS.get(item["id"], "")
                story_tag = story_tags.get(str(item.get("story") or ""))
                if story_tag:
                    item_flag += _story_badge(story_tag)
                blockers_btn_cls = " blockers-btn" if item.get("id") == "blockers_doc" else ""
                if item.get("type") == "link":
                    href = item.get("href", "")
                    url = href if re.match(r"^https?://", href) else f"/raw/{iid}"
                    btn = (
                        f"<a class='doc-btn{blockers_btn_cls}' href='{html.escape(url)}' "
                        f"target='_blank' rel='noopener'>{icon}{item_flag}{lbl}"
                        "<span class='ext-arrow'>↗</span></a>"
                    )
                else:
                    btn = (
                        f"<button class='doc-btn{blockers_btn_cls}' data-item='{iid}'>"
                        f"{icon}{item_flag}{lbl}</button>"
                    )
                rows = grouped_rows.get(item.get("type"), item_htmls)
                rows.append(f"<div class='nav-item-row'>{btn}</div>")
            group_html = []
            for item_type, group in groups.items():
                rows = grouped_rows[item_type]
                if rows:
                    group_id = html.escape(f"{section['id']}/{item_type}")
                    label = html.escape(group["label"])
                    icon = html.escape(group.get("icon", ""))
                    group_html.append(
                        f"<details class='nav-expander nav-subgroup' data-expander='{group_id}'>"
                        f"<summary class='section-head'><span aria-hidden='true'>{icon}</span>"
                        f"<span class='section-label'>{label}</span></summary>"
                        f"{''.join(rows)}</details>"
                    )
            btns = "".join(group_html + item_htmls)
        else:
            btns = "<div class='section-empty'>— empty —</div>"
        blockers_cls = " sec-blockers" if section["id"] == "blockers" else ""
        phase_cls = (
            " section-head-target section-head-phase"
            if section["id"] in {"setup", "analyze", "implement", "refit", "plan", "build"}
            else ""
        )
        target_cls = " section-head-target" if section["id"] == "core" else ""
        flag = _SECTION_FLAGS.get(section["id"], "")
        if section["id"] in {"setup", "analyze", "implement", "refit", "plan"}:
            target = (
                "" if section["id"] == "setup" else html.escape(_current_project_name().upper())
            )
            phase = html.escape(section["label"].upper())
            heading = (
                f"<span class='section-target-name'>{target}</span>"
                f"{flag}"
                f"<span class='section-phase-name'>{phase}</span>"
            )
        else:
            heading = (
                f"{flag}"
                f"<span class='dot' style='background:{section['dot']}'></span>"
                f"<span class='section-label'>{html.escape(section['label'])}</span>"
            )
        # The fleet musters under SETUP — the workspace's projects live there.
        if section["id"] == "setup" and fleet_html:
            btns = fleet_html + (btns if section["items"] else "")
            fleet_placed = True
        sid = html.escape(section["id"])
        head_cls = f"section-head{target_cls}{phase_cls}"
        if section["expandable"] and not section["pinned"] and section["label"]:
            initially_open = "" if section["collapsed"] else " open"
            nav_parts.append(
                f"<details class='nav-section nav-expander{blockers_cls}' "
                f"data-sec='{sid}' data-expander='{sid}'{initially_open}>"
                f"<summary class='{head_cls}'>{heading}</summary>{btns}</details>"
            )
        else:
            header = f"<div class='{head_cls}'>{heading}</div>" if section["label"] else ""
            nav_parts.append(
                f"<div class='nav-section{blockers_cls}' data-sec='{sid}'>{header}{btns}</div>"
            )
    prefix = (
        f"<div class='target-dock'>{fleet_html}</div>" if fleet_html and not fleet_placed else ""
    )
    return f"{prefix}<div class='nav-scroll'>{''.join(nav_parts)}</div>"


# ── UI ───────────────────────────────────────────────────────────────────────────

_STYLE = """
  body { margin:0; font-family:'Segoe UI',Arial,sans-serif; color:#1b2430; background:#FAFAF8; }
  header { padding:10px 22px; background:#1A1D23; color:#fff; display:flex; align-items:center; gap:18px;
           border-bottom:2px solid #2CB67D; }
  header strong { font-size:16px; }
  .brand { display:inline-flex; align-items:center; padding:4px 14px; background:#FAFAF8;
           border-radius:8px; text-decoration:none; }
  .brand img { display:block; height:52px; width:auto; }
  .header-right { margin-left:auto; display:flex; flex-direction:column; align-items:flex-end; gap:7px; }
  header .header-actions { display:flex; align-items:center; gap:10px; }
  header .help-btn { padding:6px 12px; border-radius:999px; border:1px solid rgba(44,182,125,.5);
    background:rgba(44,182,125,.08); color:#2CB67D; font-size:12px; font-weight:800; letter-spacing:.04em; cursor:pointer; display:inline-flex;
    align-items:center; justify-content:center; text-decoration:none; gap:6px; flex-shrink:0; text-transform:uppercase; }
  header .help-btn:hover { border-color:#2CB67D; background:rgba(44,182,125,.18); }
  header .help-btn .flyout { font-size:11px; opacity:.88; }
  .header-copy { color:#8A8F9A; font-size:11px; font-weight:600; }
  main { display:grid; grid-template-columns:240px 1fr; min-height:calc(100vh - 86px); }
  nav { padding:14px 8px 10px; border-right:1px solid #d7dde5; background:#fff; display:flex; flex-direction:column; min-height:0; }
  .nav-scroll { flex:1 1 auto; overflow-y:auto; padding-top:0; }
  .target-dock { padding:0 8px 12px; }
  .fleet { position:relative; margin:2px 0 8px; }
  .fleet-btn { width:100%; display:flex; align-items:center; gap:9px; padding:13px 11px; box-sizing:border-box;
    border:1px solid #d7dde5; border-radius:9px; background:#fff; cursor:pointer; font-size:13px;
    font-weight:800; color:#1b2430; transition:border-color .12s, background .12s; }
  .fleet-btn:hover { border-color:#2CB67D; background:#f2faf6; }
  .fleet-btn-text { flex:1; display:flex; flex-direction:column; align-items:flex-start; gap:1px; min-width:0; }
  .fleet-btn-label { font-size:9px; font-weight:800; letter-spacing:.1em; text-transform:uppercase; color:#8A8F9A; }
  .fleet-btn-name { text-align:left; }
  .fleet-btn-arrow { font-size:11px; color:#64748b; font-weight:700; white-space:nowrap; }
  .fleet-flag { display:inline-flex; flex:none; border:1px solid rgba(15,23,42,.18); border-radius:2px; }
  .fleet-popout { position:absolute; z-index:60; top:calc(100% + 6px); left:0; right:-14px; min-width:220px;
    background:#fff; border:1px solid #d7dde5; border-radius:12px; padding:10px;
    box-shadow:0 18px 44px rgba(15,23,42,.22); }
  .fleet-popout-title { font-size:10px; font-weight:800; letter-spacing:.14em; text-transform:uppercase;
    color:#8A8F9A; padding:0 4px 8px; }
  .fleet-grid { display:grid; gap:6px; }
  .fleet-card { display:flex; align-items:center; gap:9px; padding:8px 10px; border:1px solid #eef2f7;
    border-radius:9px; text-decoration:none; color:#1b2430; font-size:13px; font-weight:700;
    transition:border-color .12s, background .12s, transform .12s; }
  .fleet-card:hover { border-color:#2CB67D; background:#f2faf6; transform:translateX(2px); }
  .fleet-card.active { border-color:#2CB67D; background:#e9f7f0; }
  .fleet-card-name { flex:1; }
  .fleet-card-here { font-size:9px; font-weight:800; letter-spacing:.08em; text-transform:uppercase;
    color:#166534; background:#d2f0e2; padding:2px 7px; border-radius:8px; }
  .nav-section { margin-bottom:16px; }
  .section-head { display:flex; align-items:center; gap:8px; font-size:11px; font-weight:700;
                  text-transform:uppercase; letter-spacing:.06em; color:#475569; padding:0 8px 5px;
                  border-bottom:1px solid #eef2f7; margin-bottom:5px; user-select:none; }
  .section-head-target { font-size:13px; font-weight:800; letter-spacing:.03em; color:#0f172a; }
  .section-head-target .section-label { line-height:1.15; }
  .section-head-phase { display:grid; grid-template-columns:minmax(0,1fr) auto minmax(58px,auto); gap:8px; align-items:center; }
  .section-target-name { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; line-height:1.15; }
  .section-phase-name { justify-self:end; text-align:right; line-height:1.15; }
  .section-head .dot { width:8px; height:8px; border-radius:50%; flex:none; }
  .nav-section.nav-expander { margin-bottom:6px; }
  .nav-expander > summary { cursor:pointer; list-style:none; margin:0; padding:8px;
    border:1px solid #d7dde5; border-radius:5px; background:#f8fafc; text-transform:none; font-size:13px; }
  .nav-expander > summary::-webkit-details-marker { display:none; }
  .nav-expander > summary:hover { background:#eef2f7; }
  .nav-expander > summary::after { content:""; width:6px; height:6px; margin-left:auto; flex:none;
    border:solid currentColor; border-width:0 2px 2px 0; transform:rotate(-45deg); }
  .nav-expander[open] > summary { margin-bottom:4px; }
  .nav-expander[open] > summary::after { transform:rotate(45deg); }
  .nav-subgroup { margin:4px 0 4px 10px; }
  .doc-btn { width:100%; margin:0 0 3px; padding:7px 10px 7px 8px; border:1px solid transparent;
             background:#fff; text-align:left; cursor:pointer; font-size:13px; color:#1b2430; border-radius:3px;
             display:flex; align-items:center; }
  .doc-btn:hover { background:#eef2f7; }
  .story-badge { display:inline-flex; align-items:center; justify-content:center; flex:none;
                 width:18px; height:18px; margin-right:7px; border-radius:50%; font-size:11px; line-height:1;
                 border:2px solid var(--story); background:color-mix(in srgb, var(--story) 18%, #fff); }
  .story-line { display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin:18px 0 4px;
                font-family:system-ui,sans-serif; font-size:12.5px; color:#64748b; }
  .story-chip { display:inline-flex; align-items:center; gap:4px; padding:1px 8px 1px 3px; border-radius:999px;
                border:1px solid var(--story); background:color-mix(in srgb, var(--story) 12%, #fff);
                color:color-mix(in srgb, var(--story) 75%, #000); font-weight:600; }
  .story-line .people { margin-left:auto; text-align:right; }
  .story-line .people .icon { font-size:15px; }
  .story-chip .story-icon { display:inline-flex; align-items:center; justify-content:center; width:16px; height:16px;
                            border-radius:50%; background:var(--story); font-size:10px; }
  .doc-btn.active { background:#1F7A55; color:#fff; }
  .section-empty { padding:4px 24px; font-size:12px; color:#cbd5e1; }
  article { padding:24px 32px; max-width:1100px; overflow-x:auto; }
  article h1 { line-height:1.2; margin-top:0; }
  .subtle { color:#64748b; font-size:13px; }
  .state-done { font-size:12px; color:#166534; }
  .item-error { background:#fef2f2; border:1px solid #fecaca; color:#991b1b; padding:10px 12px;
                border-radius:4px; margin:12px 0; font-size:13px; }
  code { background:#eef2f7; padding:1px 4px; border-radius:3px; font-size:.9em; }
  pre { background:#eef2f7; padding:12px; overflow-x:auto; border-radius:4px; }
  table { border-collapse:collapse; width:100%; } th,td { border-bottom:1px solid #d7dde5; padding:8px; text-align:left; }
  th { background:#f8fafc; font-weight:600; }
  .question { background:#fff; border:1px solid #d7dde5; padding:12px; margin:12px 0; border-radius:4px; }
  .cb-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(200px,1fr)); gap:4px 16px; margin:8px 0; }
  .cb-group { margin:10px 0; }
  .cb-group-label { margin:0 0 4px; font-size:12px; font-weight:600; text-transform:uppercase;
                    letter-spacing:.04em; color:#64748b; border-bottom:1px solid #e2e8f0; padding-bottom:3px; }
  .cb-grid-item { display:flex; align-items:center; gap:6px; font-size:13px; cursor:pointer; padding:3px 0; }
  .cb-grid-item input[type=checkbox] { width:auto; cursor:pointer; }
  input[type=text],input[type=number],select,textarea { width:100%; max-width:620px; padding:8px;
    border:1px solid #cbd5e1; border-radius:3px; box-sizing:border-box; }
  form > button { padding:10px 14px; background:#111827; color:#fff; border:none; cursor:pointer;
    border-radius:3px; margin-top:10px; }
  .kanban { display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:10px; margin:14px 0; align-items:start; }
  .kanban-column { background:#fff; border:1px solid #d7dde5; padding:10px; min-height:80px; border-radius:4px; }
  .kanban-column h3 { font-size:12px; text-transform:uppercase; letter-spacing:.05em; color:#64748b; margin:0 0 8px; }
  .kanban-empty { font-size:11px; color:#94a3b8; }
  .ticket-card { border:1px solid #d7dde5; background:#f8fafc; padding:8px; margin:6px 0; border-radius:3px; cursor:pointer; }
  .ticket-card:hover { background:#eef2f7; border-color:#94a3b8; }
  .ticket-card.blocked { border-left:3px solid #dc2626; }
  .ticket-card strong { display:block; font-size:13px; }
  .ticket-meta { font-size:11px; color:#64748b; margin-top:3px; display:flex; gap:6px; align-items:center; }
  .parent-chip { color:#7c3aed; font-weight:600; }
  .ticket-badges { margin-top:6px; display:flex; gap:4px; flex-wrap:wrap; }
  .badge { font-size:9px; font-weight:700; letter-spacing:.04em; padding:1px 6px; border-radius:10px; }
  .badge-priority { background:#fef3c7; color:#92400e; }
  .badge-urgent   { background:#ffedd5; color:#9a3412; }
  .badge-blocked  { background:#fee2e2; color:#991b1b; }
  .ticket-detail:empty { display:none; }
  .ticket-detail-inner { border-top:2px solid #d7dde5; margin-top:18px; padding-top:14px; }
  .ticket-detail-inner h2 { margin:0 0 8px; font-size:17px; }
  .analysis-doc table th:first-child, .analysis-doc table td:first-child { white-space:nowrap; min-width:92px; }
  .blocked-note { background:#fef2f2; border:1px solid #fecaca; color:#991b1b; padding:8px 10px;
                  border-radius:4px; margin:8px 0; font-size:13px; }
  .link-list { margin:4px 0 0; padding-left:18px; }
  .link-btn { background:none; border:none; color:#2563eb; cursor:pointer; padding:0; font-size:13px; text-decoration:underline; }
  .edit-btn, .save-btn, .cancel-btn { padding:6px 12px; border-radius:3px; cursor:pointer; font-size:13px; border:1px solid #cbd5e1; }
  .edit-btn { background:#fff; color:#111827; }
  .edit-btn:hover { background:#eef2f7; }
  .save-btn { background:#111827; color:#fff; border-color:#111827; }
  .cancel-btn { background:#fff; color:#475569; }
  .doc-source { width:100%; min-height:60vh; padding:12px; border:1px solid #cbd5e1; border-radius:4px;
                box-sizing:border-box; font-family:ui-monospace,'Cascadia Code',Consolas,monospace; font-size:13px; line-height:1.5; }
  .doc-edit-actions { display:flex; gap:8px; margin-top:10px; }
  .page-header { margin-bottom:0; }
  .sea-trials-doc .doc-note { margin:0 0 16px; padding:12px 14px 2px; background:#f8fafc;
                              border:1px solid #e2e8f0; border-left:3px solid #94a3b8; border-radius:4px;
                              color:#475569; font-size:13.5px; }
  .sea-trials-doc .doc-note h3 { margin:0 0 8px; font-size:12px; font-weight:600; letter-spacing:.06em;
                                 text-transform:uppercase; color:#64748b; }
  .sea-trials-doc .doc-note table { font-size:13px; }
  .sea-trials-doc .doc-note > *:last-child { margin-bottom:10px; }
  .fm-card { margin:0 0 20px; padding:16px 18px 12px; background:#fff; border:1px solid #e2e8f0;
             border-left:4px solid #7c3aed; border-radius:8px; box-shadow:0 1px 2px rgba(15,23,42,.05); }
  .fm-head { padding-bottom:10px; margin-bottom:4px; border-bottom:1px solid #f1f5f9; }
  .fm-title { margin:0 0 6px; font-size:1.35em; line-height:1.25; }
  .fm-badges { display:flex; flex-wrap:wrap; align-items:center; gap:6px; }
  .fm-badges .fm-badge { margin:0; }
  .fm-id { font-family:ui-monospace,Consolas,monospace; font-size:11.5px; color:#64748b; background:none; padding:0; }
  .fm-group { margin-top:12px; }
  .fm-group h4 { margin:0 0 6px; font-size:11px; font-weight:600; letter-spacing:.07em; text-transform:uppercase;
                 color:#7c3aed; }
  .fm-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(190px,1fr)); gap:8px 18px; margin:0; }
  .fm-field { min-width:0; } .fm-wide { grid-column:1 / -1; }
  .fm-field dt { font-size:11px; color:#64748b; margin:0 0 1px; }
  .fm-field dd { margin:0; font-size:13.5px; color:#0f172a; overflow-wrap:anywhere; }
  .fm-field dd.fm-proposed { color:#92400e; font-style:italic; }
  .fm-foot { margin-top:12px; padding-top:8px; border-top:1px solid #f1f5f9; font-size:11.5px; color:#94a3b8; }
  .fm-foot span { color:#64748b; font-family:ui-monospace,Consolas,monospace; }
  .fm-badge { display:inline-block; font-size:11px; padding:1px 8px; border-radius:9px; margin-right:4px;
              background:#e2e8f0; color:#334155; text-transform:uppercase; letter-spacing:.04em; }
  .fm-status { background:#dbeafe; color:#1e40af; }
  .fm-v-draft { background:#cffafe; color:#155e75; } .fm-v-inbox { background:#fef3c7; color:#92400e; }
  .fm-v-final, .fm-v-revised { background:#dcfce7; color:#166534; }
  .fm-v-parked { background:#f1f5f9; color:#64748b; } .fm-v-rejected { background:#fee2e2; color:#991b1b; }
  .dir-toolbar { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin:0 0 10px; }
  .dir-search { flex:1 1 220px; padding:5px 8px; border:1px solid #cbd5e1; border-radius:4px; font-size:13px; }
  .dir-count { font-size:12px; color:#64748b; }
  .dir-sort { cursor:pointer; user-select:none; white-space:nowrap; } .dir-sort:hover { background:#e2e8f0; }
  .dir-arrow { font-size:10px; margin-left:3px; color:#475569; }
  .dir-table td { vertical-align:top; font-size:13px; } .dir-row { cursor:pointer; } .dir-row:hover { background:#f1f5f9; }
  .fm-chip { display:inline-block; font-size:12.5px; padding:1px 8px; margin:2px 4px 2px 0; border-radius:10px;
             background:#ede9fe; color:#5b21b6; text-decoration:none; }
  a.fm-chip:hover { background:#ddd6fe; text-decoration:none; }
  .fm-chip-missing { background:#f1f5f9; color:#64748b; font-family:ui-monospace,Consolas,monospace; font-size:11.5px; }
  .page-note { margin:0 0 14px; padding:10px 12px; background:#eff6ff; border:1px solid #bfdbfe;
               border-radius:6px; color:#1e3a8a; font-size:13px; line-height:1.45; }
  .page-note code { font-family:ui-monospace,'Cascadia Code',Consolas,monospace; font-size:.95em; }
  .st-role { color:#475569; font-size:13.5px; margin-bottom:8px; }
  .st-section { position:relative; } .st-edit-btn { margin-top:6px; }
  .st-q { list-style:none; margin-left:-18px; } .st-q-done { color:#94a3b8; text-decoration:line-through; }
  .st-band { margin:18px 0 8px; color:#334155; border-bottom:1px solid #e2e8f0; padding-bottom:4px; }
  .st-beats { border:1px solid #e2e8f0; border-radius:6px; overflow:hidden; }
  .st-beat { border-top:1px solid #f1f5f9; } .st-beat:first-child { border-top:none; }
  .st-line { display:grid; grid-template-columns:48px 28px minmax(140px,22%) minmax(110px,14%) 1fr; gap:10px;
             align-items:start; padding:5px 10px; cursor:pointer; font-size:13px; line-height:1.45; }
  .st-line:hover { background:#f8fafc; } .st-line .fm-badge { margin:0; }
  .st-head { cursor:default; font-size:11.5px; font-weight:600; color:#64748b; text-transform:uppercase;
             background:#f8fafc; border-bottom:1px solid #e2e8f0; } .st-head:hover { background:#f8fafc; }
  .st-cell-tags { display:flex; flex-wrap:wrap; gap:3px; min-width:0; }
  .st-ttl { font-weight:600; color:#0f172a; } .st-yr { color:#64748b; font-size:12.5px; font-family:ui-monospace,Consolas,monospace; }
  .st-sum { min-width:0; } .st-dsc { color:#475569; }
  .st-beat-edit { padding:8px 12px 10px 12px; background:#f8fafc; }
  .st-beat-head { display:flex; align-items:center; gap:10px; margin-bottom:6px; }
  .st-order { width:6ch; box-sizing:content-box; font-family:ui-monospace,Consolas,monospace; font-size:12.5px; padding:2px 4px;
              border:1px solid #cbd5e1; border-radius:4px; }
  .st-beat-title { flex:1; font-weight:600; } .st-year { color:#64748b; font-size:12.5px; }
  .st-tags { margin:6px 0; display:flex; flex-wrap:wrap; gap:4px; }
  .st-tag { font-size:11.5px; padding:1px 8px; border-radius:10px; background:#f1f5f9; color:#334155; }
  .st-tag-character { background:#dbeafe; color:#1e40af; } .st-tag-cast { background:#ede9fe; color:#5b21b6; }
  .st-tag-location { background:#dcfce7; color:#166534; } .st-tag-timeline { background:#fef3c7; color:#92400e; }
  .st-tag-lore { background:#fce7f3; color:#9d174d; } .st-notag { font-size:11.5px; color:#cbd5e1; }
  .st-desc, .st-frag, .st-add-text { width:100%; box-sizing:border-box; font:inherit; font-size:13.5px; line-height:1.45; border:1px solid #e2e8f0;
             border-radius:4px; padding:6px 8px; resize:vertical; }
  .st-beat-edit label, .st-add label { display:block; margin:6px 0; }
  .st-add { padding:8px 12px; background:#f8fafc; }
  .st-beat-foot { display:flex; justify-content:space-between; align-items:center; margin-top:6px; }
  .st-id { font-size:11px; color:#94a3b8; }
  .st-header { margin:4px 0 10px; } .st-counts { font-size:13px; color:#334155; margin-bottom:4px; }
  .st-bar { display:flex; height:16px; border-radius:4px; overflow:hidden; background:#e2e8f0; font-size:10px; }
  .st-bar-seg { color:#fff; padding:0 6px; line-height:16px; white-space:nowrap; overflow:hidden; background:#64748b; }
  .st-bar-draft { background:#d97706; } .st-bar-revised { background:#2563eb; } .st-bar-final { background:#059669; }
  .st-bar-accepted { background:#7c3aed; } .st-bar-parked, .st-bar-rejected { background:#94a3b8; }
  .st-edited { background:#dc2626; color:#fff; font-weight:700; font-size:11px; padding:1px 7px; border-radius:4px; letter-spacing:.05em; }
  .st-text { display:flex; gap:16px; align-items:flex-start; }
  .st-picks { display:flex; flex-direction:column; gap:4px; min-width:200px; max-width:240px; position:sticky; top:8px; }
  .st-pick { display:flex; gap:6px; align-items:center; text-align:left; border:1px solid #e2e8f0; background:#fff; border-radius:6px; padding:6px 8px; cursor:pointer; font-size:13px; }
  .st-pick span { flex:1; } .st-pick small { color:#94a3b8; } .st-pick.active { border-color:#7c3aed; background:#f5f3ff; }
  .st-pick-empty span { color:#94a3b8; font-style:italic; }
  .st-pages { flex:1; min-width:0; } .st-ms-page { display:none; } .st-ms-page.active { display:block; }
  .st-ms-bar { display:flex; gap:14px; align-items:center; background:#7c3aed; color:#fff; padding:6px 12px; border-radius:6px; font-size:13px; margin-bottom:14px; }
  .st-ms-bar a { color:#fff; text-decoration:underline; }
  .st-status-sel { font-size:12px; border-radius:4px; border:0; padding:2px 4px; }
  .st-bar-done { background:#0f766e; }
  .st-ms-body blockquote blockquote { margin:10px 0 10px 28px; }
  .st-ms { max-width:760px; margin:0 auto; font-family:Georgia,'Times New Roman',serif; font-size:16px; line-height:1.6; color:#1e293b; }
  .st-ms-body h1 { font-size:26px; text-align:center; letter-spacing:.06em; margin:10px 0 6px; }
  .st-ms-body h2 { font-size:18px; margin:22px 0 6px; border-bottom:1px solid #e2e8f0; }
  .st-ms-body h3 { font-size:16px; margin:16px 0 4px; text-align:center; font-style:italic; }
  .st-ms-body blockquote { margin:14px 24px; padding-left:14px; border-left:3px solid #cbd5e1; }
  .st-ms-body table { border-collapse:collapse; margin:10px 0; font-size:14px; }
  .st-ms-body th, .st-ms-body td { border:1px solid #cbd5e1; padding:4px 10px; text-align:left; }
  .st-ms-body hr { border:0; border-top:1px solid #cbd5e1; margin:20px 30%; }
  .st-sheet { max-width:980px; font-size:14px; line-height:1.45; }
  .st-sheet h2 { font-size:15px; margin:16px 0 4px; padding-bottom:3px; border-bottom:1px solid #e2e8f0; color:#0f172a; }
  .st-sheet ul { list-style:none; padding:0; margin:0; } .st-sheet li { padding:2px 0; }
  .st-sheet strong { font-family:ui-monospace,Consolas,monospace; font-size:12px; color:#64748b; font-weight:500; }
  .st-sheet em { color:#64748b; font-style:normal; font-size:12.5px; }
  .st-ent { text-decoration:none; padding:0 3px; border-radius:3px; }
  .st-ent:hover { text-decoration:underline; }
  .st-ent-scene { color:#0f172a; font-weight:600; background:#f1f5f9; }
  .st-ent-character { color:#1e40af; background:#dbeafe; } .st-ent-cast { color:#5b21b6; background:#ede9fe; }
  .st-ent-location { color:#166534; background:#dcfce7; } .st-ent-timeline { color:#92400e; background:#fef3c7; }
  .st-ent-other { color:#334155; background:#f1f5f9; } .st-ent-missing { opacity:.6; border-bottom:1px dashed; }
  .st-legend { display:flex; gap:6px; margin:4px 0 8px; font-size:12px; }
  .st-stale { color:#b45309; font-weight:600; }
  .st-report { border:1px solid #e2e8f0; border-radius:6px; padding:8px 12px; margin:8px 0; }
  .st-report summary { cursor:pointer; font-weight:600; }
  .regen-strip { display:flex; align-items:center; gap:10px; margin:0 0 10px; padding:6px 10px; background:#f8fafc;
                 border:1px solid #e2e8f0; border-radius:6px; font-size:12.5px; }
  .regen-label { color:#0f766e; font-weight:600; white-space:nowrap; }
  .regen-cmd { font-family:ui-monospace,'Cascadia Code',Consolas,monospace; color:#334155; flex:1; overflow-x:auto; white-space:nowrap; }
  .checklist { list-style:none; padding:0; margin:6px 0 18px; border:1px solid #e2e8f0; border-radius:8px; overflow:hidden; }
  .ck-row { display:flex; align-items:center; gap:10px; padding:9px 12px; border-top:1px solid #f1f5f9; }
  .ck-row:first-child { border-top:none; } .ck-row:hover { background:#f8fafc; }
  .ck-box { width:17px; height:17px; flex:none; cursor:pointer; accent-color:#0d9488; }
  .ck-kind { flex:none; width:58px; text-align:center; font-size:10.5px; font-weight:700; letter-spacing:.04em;
             padding:2px 0; border-radius:4px; }
  .ck-ed .ck-kind { background:#fef3c7; color:#92400e; } .ck-prompt .ck-kind { background:#ede9fe; color:#5b21b6; }
  .ck-run .ck-kind { background:#ccfbf1; color:#115e59; }
  .ck-text { flex:1; line-height:1.4; } .ck-text code { font-size:.92em; }
  .ck-done .ck-text { text-decoration:line-through; color:#94a3b8; } .ck-done .ck-kind { opacity:.45; }
  .ck-ref { flex:none; font-family:ui-monospace,Consolas,monospace; font-size:11.5px; color:#94a3b8; }
  .ck-copy { flex:none; font-size:11px; padding:2px 8px; border:1px solid #cbd5e1; background:#fff; border-radius:4px;
             cursor:pointer; color:#475569; } .ck-copy:hover { background:#f1f5f9; }
  .ph-title-row { display:flex; align-items:baseline; justify-content:space-between; gap:12px; margin-bottom:6px; }
  .ph-title { margin:0; line-height:1.2; font-size:1.5em; }
  .ph-filename { font-size:12px; color:#94a3b8; font-family:ui-monospace,'Cascadia Code',Consolas,monospace; white-space:nowrap; }
  .ph-actions { display:flex; gap:8px; align-items:center; margin-bottom:10px; }
  .ph-btn { padding:5px 14px; border-radius:3px; cursor:pointer; font-size:13px; font-weight:600; border:1px solid transparent; }
  .ph-edit { background:#f1f5f9; color:#475569; border-color:#cbd5e1; }
  .ph-edit:hover { background:#e2e8f0; }
  .ph-approve { background:#dcfce7; color:#166534; border-color:#86efac; }
  .ph-approve:hover { background:#bbf7d0; }
  .ph-approved { font-size:13px; font-weight:600; color:#16a34a; }
  .ph-divider { border:none; border-top:1px solid #e2e8f0; margin:0 0 20px; }
  .nav-status { display:inline-flex; width:18px; height:18px; border-radius:3px; align-items:center;
               justify-content:center; font-weight:900; font-size:11px; flex:none; margin-right:6px; }
  .ns-pending { background:#fee2e2; color:#dc2626; border:1.5px solid #fca5a5; }
  .ns-done    { background:#dcfce7; color:#16a34a; border:1.5px solid #86efac; }
  .ext-arrow { font-size:10px; margin-left:3px; opacity:.55; }
  .q-done-mark { color:#16a34a; font-size:1.15em; font-weight:900; margin-right:2px; }
  .j-badge { display:inline-block; padding:1px 8px; border-radius:10px; font-size:11px; font-weight:600; color:#fff; }
  .md-tabs { margin-top:4px; }
  .md-tab-bar { display:flex; flex-wrap:wrap; gap:3px; border-bottom:2px solid #d7dde5; margin-bottom:14px; }
  .md-tab-btn { padding:8px 20px; border:1px solid #d7dde5; background:#f8fafc; border-radius:4px 4px 0 0;
                cursor:pointer; font-size:14px; font-weight:700; color:#475569; border-bottom:none; }
  .md-tab-btn.active { background:#fff; color:#111827; font-weight:700; margin-bottom:-2px; border-bottom:2px solid #fff; }
  .md-tab-btn:hover:not(.active) { background:#eef2f7; }
  .md-tab-pane { display:none; } .md-tab-pane.active { display:block; }
  .reader-doc { max-width:780px; line-height:1.6; }
  .ph-views { display:inline-flex; border:1px solid #cbd5e1; border-radius:4px; overflow:hidden; margin-right:6px; }
  .ph-view { padding:5px 12px; border:none; border-right:1px solid #cbd5e1; background:#f8fafc; color:#475569;
             cursor:pointer; font-size:13px; font-weight:600; }
  .ph-view:last-child { border-right:none; }
  .ph-view.active { background:#111827; color:#fff; }
  .ms-none { font-family:system-ui,sans-serif; font-size:11px; font-style:normal; font-weight:600; color:#92400e;
             background:#fde68a; border-radius:3px; padding:0 5px; white-space:nowrap; }
  .manuscript-doc { max-width:760px; line-height:1.7; font-family:Georgia,'Times New Roman',serif; font-size:16px; }
  .manuscript-doc blockquote { font-family:system-ui,sans-serif; font-size:13.5px; line-height:1.5; }
  .manuscript-doc blockquote:has(.ms-beat) { margin:22px 0 10px 28px; padding:6px 14px; border-left:3px solid #94a3b8;
    background:#f1f5f9; color:#334155; border-radius:0 6px 6px 0; }
  .manuscript-doc blockquote:has(.ms-gap) { margin:14px 0; padding:6px 14px; border-left:3px solid #f59e0b;
    background:#fffbeb; color:#78350f; font-style:italic; border-radius:0 6px 6px 0; }
  .manuscript-doc .ms-opening { font-size:18px; font-style:italic; line-height:1.5; margin:4px 0 22px; color:#111827; }
  .ms-beat { display:block; font-size:11.5px; font-weight:700; color:#64748b; font-style:normal; }
  .ms-gap { font-family:system-ui,sans-serif; font-size:11.5px; font-weight:700; font-style:normal; color:#b45309; }
  .reader-doc blockquote { margin:14px 0; padding:8px 16px; border-left:3px solid #0d9488; background:#f0fdfa;
    border-radius:0 6px 6px 0; color:#115e59; font-family:Georgia,'Times New Roman',serif; font-style:italic; }
  .reader-doc blockquote p { margin:6px 0; }
  .reader-doc blockquote em { font-style:normal; font-family:system-ui,sans-serif; font-size:12.5px; color:#0f766e; }
  .doc-frame { width:100%; height:80vh; border:1px solid #d7dde5; border-radius:4px; }
  .pdf-open-btn { display:inline-block; padding:10px 20px; background:#111827; color:#fff;
                  text-decoration:none; border-radius:3px; font-size:14px; margin:12px 0; }
  .pdf-open-btn:hover { opacity:.9; }
  .nav-item-row { display:flex; align-items:center; gap:2px; margin:0 0 3px; }
  .nav-item-row .doc-btn { flex:1; margin:0; }
  .sec-flag { display:inline-flex; align-items:center; flex:none; margin-right:2px;
              border:1px solid rgba(0,0,0,.15); border-radius:1px; }
  .item-flag { display:inline-flex; align-items:center; flex:none; margin-right:6px;
               border:1px solid rgba(0,0,0,.15); border-radius:1px; }
  .sec-blockers > .section-head { color:#dc2626; border-bottom-color:#fecaca; }
  .sec-blockers .doc-btn { color:#dc2626; }
  .sec-blockers .doc-btn:hover { background:#fef2f2; }
  .sec-blockers .doc-btn.active { background:#dc2626; color:#fff; }
  .doc-btn.blockers-btn { background:#b94a48; color:#fff; border-color:#9f3d3b; font-weight:800;
                           letter-spacing:.025em; box-shadow:inset 3px 0 0 #fca5a5; }
  .doc-btn.blockers-btn:hover { background:#a53f3d; }
  .doc-btn.blockers-btn.active { background:#7f1d1d; border-color:#7f1d1d; }
  .doc-btn.blockers-btn .ns-pending { background:#fff1f2; color:#b91c1c; border-color:#fecdd3; }
  .doc-btn.blockers-btn .ns-done { background:#dcfce7; color:#166534; border-color:#86efac; }
  .q-autosave-hint { font-size:12.5px; color:#64748b; margin:6px 0 16px; }
  .q-save-status { display:inline-block; min-height:18px; margin-top:12px; font-size:13px;
                   font-weight:600; color:#16a34a; }
  .q-save-status.q-save-failed { color:#b91c1c; }
  .ts-foundations { display:flex; flex-direction:column; gap:8px; margin:12px 0 20px; }
  .ts-foundation { border:1px solid #e2e8f0; border-radius:6px; padding:8px 12px 10px;
                   display:flex; flex-wrap:wrap; align-items:center; gap:14px; }
  .ts-foundation legend { font-size:13px; font-weight:600; color:#334155; padding:0 4px; }
  .ts-tier { font-weight:400; font-size:11px; color:#94a3b8; text-transform:uppercase;
              letter-spacing:.04em; margin-left:6px; }
  .ts-choice { display:inline-flex; align-items:center; gap:5px; font-size:13px;
               color:#1e293b; cursor:pointer; }
  .ts-choice input { margin:0; }
  .ts-choice-none span { color:#94a3b8; }
  .ts-tiers { margin:0 0 18px; font-size:13px; color:#475569; }
  .ts-tiers summary { cursor:pointer; color:#334155; font-weight:600; }
  .ts-tier-list { margin:8px 0 0; padding-left:0; list-style:none; }
  .ts-tier-list li { margin:2px 0; }
  .ts-table { width:100%; border-collapse:collapse; margin:12px 0; }
  .ts-table th { text-align:left; font-size:13px; color:#475569; padding:6px 8px;
    border-bottom:1px solid #e2e8f0; }
  .ts-table td { padding:4px 8px; vertical-align:middle; }
  .ts-table input, .ts-table select { width:100%; box-sizing:border-box; }
  .ts-table td:last-child { width:32px; }
  .ts-remove { border:none; background:none; color:#94a3b8; cursor:pointer; font-size:15px; }
  .ts-remove:hover { color:#b91c1c; }
  .ts-add { margin-right:12px; }
  .cmp-total { font-size:14px; font-weight:700; margin:0 0 14px; padding:8px 12px; background:#eef2f7; border-radius:4px; }
  .cmp-group { border:1px solid #d7dde5; border-radius:5px; margin:0 0 12px; overflow:hidden; }
  .cmp-ghead { display:flex; align-items:center; gap:12px; padding:8px 12px; background:#f8fafc; border:2px solid #94a3b8; }
  .cmp-traffic-light { display:inline-flex; flex-direction:column; justify-content:space-between; gap:2px;
    flex:none; width:16px; height:38px; padding:3px; box-sizing:border-box; border-radius:9px;
    background:#1f2937; border:1px solid #111827; box-shadow:0 1px 2px rgba(15,23,42,.25); }
  .cmp-traffic-lamp { display:block; width:8px; height:8px; margin:auto; border-radius:50%;
    background:#475569; box-shadow:inset 0 1px 1px rgba(255,255,255,.25); }
  .cmp-traffic-light-red .cmp-traffic-red { background:#ef4444; box-shadow:0 0 5px #ef4444; }
  .cmp-traffic-light-yellow .cmp-traffic-yellow { background:#facc15; box-shadow:0 0 5px #facc15; }
  .cmp-traffic-light-green .cmp-traffic-green { background:#22c55e; box-shadow:0 0 5px #22c55e; }
  .cmp-gname { font-weight:700; font-family:ui-monospace,Consolas,monospace; color:#4338ca; background:#eef2ff; border:1px solid #c7d2fe; padding:2px 9px; border-radius:4px; }
  .cmp-gsp { font-size:12px; color:#475569; font-weight:600; }
  .cmp-files { list-style:none; margin:0; padding:4px 12px 8px; }
  .cmp-file { display:flex; align-items:center; gap:10px; padding:5px 0; border-bottom:1px solid #f1f5f9; }
  .cmp-file:last-child { border-bottom:none; }
  .cmp-fname { font-family:ui-monospace,Consolas,monospace; font-size:13px; margin-right:auto; }
  .cmp-fsp { font-size:12px; color:#64748b; white-space:nowrap; }
  .cmp-miss { font-size:12px; font-weight:800; letter-spacing:.03em; text-transform:uppercase; color:#b91c1c; background:#fee2e2; border:1px solid #fca5a5; padding:3px 10px; border-radius:6px; white-space:nowrap; }
  .cmp-role { font-size:10px; text-transform:uppercase; letter-spacing:.04em; color:#64748b; background:#eef2f7; padding:1px 6px; border-radius:3px; min-width:74px; text-align:center; }
  .cmp-badge { font-size:10px; text-transform:uppercase; letter-spacing:.04em; padding:1px 6px; border-radius:3px; white-space:nowrap; }
  .cmp-badge-compact { color:#0e7490; background:#cffafe; border:1px solid #67e8f9; }
  .cmp-badge-dup { color:#92400e; background:#fef3c7; border:1px solid #fcd34d; }
  .cmp-step { padding:8px 12px; border-bottom:1px solid #eef2f7; }
  .cmp-step:last-child { border-bottom:none; }
  .cmp-shead { display:flex; align-items:center; gap:10px; }
  .cmp-snum { font-size:11px; font-weight:700; color:#1e3a8a; background:#dbeafe; padding:1px 7px; border-radius:3px; }
  .cmp-stype { display:inline-block; font-size:10px; text-transform:uppercase; letter-spacing:.04em; color:#475569; border:1px solid #cbd5e1; padding:1px 6px; border-radius:3px; }
  .cmp-stype-story { font-family:Georgia, 'Times New Roman', serif; font-size:12px; font-style:italic; font-weight:900; letter-spacing:0; color:#7c2d12; background:#fff7ed; border-color:#fdba74; transform:rotate(-2deg); box-shadow:1px 1px 0 #fed7aa; }
  .cmp-stype-block { font-family:Georgia, 'Times New Roman', serif; font-size:12px; font-style:italic; font-weight:900; letter-spacing:0; color:#334155; background:#f8fafc; border-color:#94a3b8; transform:rotate(-2deg); box-shadow:1px 1px 0 #cbd5e1; }
  .cmp-stack-tag { display:inline-block; font-family:Georgia, 'Times New Roman', serif; font-size:12px; font-style:italic; font-weight:900; letter-spacing:0; padding:1px 6px; border:1px solid; border-radius:3px; transform:rotate(-2deg); white-space:nowrap; }
  .cmp-stack-feature { color:#5b21b6; background:#f5f3ff; border-color:#c4b5fd; box-shadow:1px 1px 0 #ddd6fe; }
  .cmp-stack-screen { color:#1e40af; background:#eff6ff; border-color:#93c5fd; box-shadow:1px 1px 0 #bfdbfe; }
  .cmp-stack-foundation { color:#334155; background:#f1f5f9; border-color:#94a3b8; box-shadow:1px 1px 0 #cbd5e1; }
  .cmp-sname { font-weight:700; font-family:ui-monospace,Consolas,monospace; font-size:13px; color:#4338ca; }
  .cmp-warn { font-size:12px; font-weight:800; letter-spacing:.03em; text-transform:uppercase; color:#92400e; background:#fef3c7; border:1px solid #fcd34d; padding:3px 10px; border-radius:6px; white-space:nowrap; }
  .cmp-detail { margin:6px 0 0; }
  .cmp-detail summary { cursor:pointer; font-size:11px; color:#64748b; }
  .cmp-acs { list-style:none; margin:6px 0 0; padding:0 0 0 18px; }
  .cmp-ac { font-size:12px; color:#475569; padding:2px 0; }
  .cmp-ackind { font-size:10px; color:#64748b; background:#f1f5f9; padding:0 5px; border-radius:3px; }
  .cmp-group-summary { padding:6px 12px; font-size:12px; color:#64748b; background:#fbfcfe; border-bottom:1px solid #eef2f7; }
  .cmp-story-summary { margin:7px 0 0; font-size:13px; color:#334155; }
  .cmp-story-direction, .cmp-story-deps { margin:3px 0 0; font-size:12px; color:#64748b; }
  .cmp-ac-blueprint, .cmp-ac-legacy { padding:6px 0; border-bottom:1px solid #eef2f7; }
  .cmp-ac-blueprint:last-child, .cmp-ac-legacy:last-child { border-bottom:none; }
  .cmp-acline { display:flex; align-items:center; flex-wrap:wrap; gap:6px; }
  .cmp-acsource { margin-left:auto; color:#64748b; font-family:ui-monospace,Consolas,monospace; font-size:11px; }
  .cmp-acintent { margin:4px 0 0; color:#475569; }
  .cmp-acstatus { font-size:10px; font-weight:800; letter-spacing:.03em; padding:1px 6px; border-radius:8px; }
  .cmp-ac-pass { color:#166534; background:#dcfce7; border:1px solid #86efac; }
  .cmp-ac-failed { color:#991b1b; background:#fee2e2; border:1px solid #fca5a5; }
  .cmp-ac-unverified { color:#475569; background:#e2e8f0; border:1px solid #cbd5e1; }
  .cmp-ac-code { margin:4px 0 0; }
  .cmp-ac-code summary { font-size:11px; color:#64748b; cursor:pointer; }
  .cmp-ac-code pre { margin:5px 0 2px; padding:8px 10px; overflow:auto; border-radius:4px; background:#f8fafc; border:1px solid #e2e8f0; }
  .cmp-ac-code code { font-size:11px; white-space:pre; }
  .cmp-plan-table { width:100%; margin:6px 0 0; border-collapse:collapse; font-size:12px; }
  .cmp-plan-table th { width:110px; padding:4px 8px; text-align:left; vertical-align:top; color:#64748b; border-bottom:1px solid #eef2f7; }
  .cmp-plan-table td { padding:4px 8px; color:#334155; border-bottom:1px solid #eef2f7; white-space:pre-wrap; }
  .cmp-plan-section { margin:9px 8px 0; font-size:12px; color:#475569; }
  .cmp-review-section { margin:5px 8px 0; font-size:12px; color:#475569; }
  .cmp-review-source { color:#64748b; font-family:ui-monospace,Consolas,monospace; font-size:11px; }
  .cmp-review-section .markdown-body { font-size:12px; }
  .cmp-move { display:inline-flex; align-items:center; gap:4px; margin-left:auto; }
  .cmp-mbtn { font-size:11px; line-height:1; padding:2px 6px; border:1px solid #cbd5e1; background:#fff; border-radius:3px; cursor:pointer; color:#475569; }
  .cmp-mbtn:hover { background:#eef2f7; }
  .cmp-split-step { font-weight:700; color:#334155; }
  .cmp-toolbar { display:flex; justify-content:space-between; align-items:center; gap:10px; margin:0 0 10px; }
  .cmp-newgroup { display:inline-flex; align-items:center; gap:6px; font-size:13px; font-weight:700; padding:7px 16px; border:1px solid #1F7A55; background:#1F7A55; color:#fff; border-radius:7px; cursor:pointer; box-shadow:0 1px 2px rgba(31,122,85,.25); transition:background .12s, box-shadow .12s; }
  .cmp-newgroup:hover { background:#186A49; border-color:#186A49; box-shadow:0 2px 5px rgba(31,122,85,.32); }
  .cmp-normalize { display:inline-flex; align-items:center; gap:6px; font-size:13px; font-weight:700; padding:7px 16px; border:1px solid #cbd5e1; background:#fff; color:#334155; border-radius:7px; cursor:pointer; margin-left:auto; box-shadow:0 1px 2px rgba(15,23,42,.06); transition:background .12s, border-color .12s; }
  .cmp-normalize:hover { background:#f1f5f9; border-color:#94a3b8; }
  .cmp-btn-ico { font-size:15px; line-height:1; font-weight:800; }
  .cmp-acname { font-size:12px; color:#334155; }
  .cmp-accheck { font-size:11px; color:#475569; background:#eef2f7; padding:1px 6px; border-radius:3px; font-family:ui-monospace,Consolas,monospace; }
  .cmp-regroup { font-size:11px; padding:1px 4px; border:1px solid #cbd5e1; border-radius:3px; color:#475569; max-width:280px; }
  @media (max-width: 900px) {
    main { grid-template-columns:1fr; }
    nav { border-right:none; border-bottom:1px solid #d7dde5; }
    article { padding:20px 18px; }
    .target-btn-stack { flex-direction:row; }
  }
  .bp-step-done { background:#f0fdf4; border-left:4px solid #22c55e; }
  .cmp-step-buildable { background:#f6efe0; border-left:4px solid #c8a96a; }
  .cmp-step-blocked { background:#f4f5f7; border-left:4px solid #94a3b8; }
  .cmp-step-failed { background:#fef2f2; border-left:4px solid #ef4444; }
  .cmp-group-done { border-color:#86efac; box-shadow:inset 3px 0 0 #22c55e; }
  .cmp-group-done > .cmp-ghead { background:#f0fdf4; border-color:#22c55e; }
  .cmp-group-buildable { border-color:#d8c191; box-shadow:inset 3px 0 0 #c8a96a; }
  .cmp-group-buildable > .cmp-ghead { background:#f6efe0; border-color:#c8a96a; }
  .cmp-group-blocked { border-color:#cbd5e1; box-shadow:inset 3px 0 0 #94a3b8; }
  .cmp-group-blocked > .cmp-ghead { background:#f4f5f7; border-color:#94a3b8; }
  .cmp-group-failed { border-color:#fca5a5; box-shadow:inset 3px 0 0 #ef4444; }
  .cmp-group-failed > .cmp-ghead { background:#fef2f2; border-color:#ef4444; }
  .bp-check { display:inline-flex; align-items:center; justify-content:center; width:22px; height:22px;
              flex:none; font-size:15px; font-weight:900; color:#fff; background:#22c55e;
              border-radius:5px; box-shadow:0 1px 2px rgba(22,101,52,.3); }
  .bp-state { font-size:11px; font-weight:800; letter-spacing:.03em; text-transform:uppercase; padding:1px 8px; border-radius:10px; flex:none; margin-right:4px; }
  .bp-done    { background:#dcfce7; color:#166534; border:1px solid #86efac; }
  .bp-blocked { background:#e2e8f0; color:#475569; border:1px solid #cbd5e1; }
  .bp-failed  { background:#fee2e2; color:#991b1b; border:1px solid #fca5a5; }
  .bp-complete { color:#166534; font-weight:700; }
  .cmp-warn-bar { font-size:13px; font-weight:800; letter-spacing:.02em; text-transform:uppercase; color:#92400e; background:#fef3c7; border:1px solid #fcd34d; padding:6px 14px; border-radius:6px; margin:0 0 12px; display:inline-block; }
  .cmp-hdr { border:1px solid #d7dde5; border-radius:8px; padding:12px 16px; margin:0 0 14px; background:#f8fafc; }
  .cmp-hdr-counts { display:flex; flex-wrap:wrap; gap:6px; font-size:13px; font-weight:600; color:#475569; }
  .cmp-count { padding:2px 10px; border-radius:10px; background:#eef2f7; border:1px solid #dce3ec; white-space:nowrap; }
  .cmp-count-built { color:#166534; background:#dcfce7; border-color:#86efac; }
  .cmp-count-ready { color:#8a6d2f; background:#f6efe0; border-color:#d8c191; }
  .cmp-count-blocked { color:#475569; background:#e2e8f0; border-color:#cbd5e1; }
  .cmp-count-failed { color:#991b1b; background:#fee2e2; border-color:#fca5a5; }
  .cmp-count-sp { font-weight:700; color:#334155; }
  .cmp-hdr-buildable { font-size:13px; color:#475569; margin-top:3px; }
  .cmp-buildable { font-size:11px; font-weight:800; letter-spacing:.03em; text-transform:uppercase; color:#166534; background:#dcfce7; border:1px solid #4ade80; padding:1px 9px; border-radius:10px; flex:none; margin-right:4px; }
  .cmp-fail-reason { font-size:12px; color:#991b1b; background:#fef2f2; border-left:3px solid #f87171; padding:5px 10px; margin:4px 0 6px; border-radius:0 4px 4px 0; }
  .cmp-blocked-by { font-size:12px; color:#475569; background:#f1f5f9; border-left:3px solid #94a3b8; padding:5px 10px; margin:4px 0 6px; border-radius:0 4px 4px 0; }
  .cmp-gname-edit { cursor:pointer; }
  .cmp-gname-edit:hover { text-decoration:underline; text-decoration-style:dotted; }
  .tk-kind { font-size:10px; font-weight:700; letter-spacing:.04em; padding:1px 6px; border-radius:3px; margin-right:4px; text-transform:uppercase; }
  .tk-kind-feature { background:#ede9fe; color:#5b21b6; }
  .tk-kind-story   { background:#dbeafe; color:#1e40af; }
  .tk-kind-spike   { background:#fef9c3; color:#854d0e; }
  .tk-kind-task    { background:#f0fdf4; color:#166534; }
  .tk-kind-bug     { background:#fee2e2; color:#991b1b; }
  .tk-kind-other   { background:#f1f5f9; color:#475569; }
  .dec-filters { display:flex; gap:6px; margin:0 0 14px; flex-wrap:wrap; }
  .dec-filter { font-size:12px; padding:3px 10px; border-radius:10px; border:1px solid #dce3ec;
                background:#fff; cursor:pointer; }
  .dec-filter.active { background:#eef2f7; font-weight:700; }
  .dec-card { border:1px solid #d7dde5; border-radius:8px; padding:12px 16px; margin:0 0 12px; background:#fff; }
  .dec-card h3 { margin:0 0 6px; font-size:14px; }
  .dec-blueprint { float:right; font-size:11px; color:#64748b; background:#f1f5f9; padding:1px 8px; border-radius:8px; }
  .dec-option { display:block; font-size:13px; margin:3px 0; }
  .dec-options textarea, .dec-card textarea { width:100%; box-sizing:border-box; }
  .dec-actions { display:flex; gap:8px; margin-top:8px; }
  .dec-archived summary { cursor:pointer; font-size:13px; color:#64748b; margin:8px 0; }
  .refit-clear { background:#e9f7f0; border:1px solid #9fd8bd; color:#166534; padding:12px 16px;
                 border-radius:8px; font-size:14px; font-weight:600; margin:4px 0 12px; }
  .refit-callout { background:#fef3c7; border:1px solid #fcd34d; color:#92400e; padding:12px 16px;
                   border-radius:8px; font-size:14px; font-weight:700; margin:4px 0 14px; }
  .refit-files { list-style:none; margin:0; padding:0; }
  .refit-file { display:flex; align-items:center; gap:10px; padding:7px 4px; border-bottom:1px solid #eef2f7; }
  .refit-file:last-child { border-bottom:none; }
  .refit-badge { font-size:10px; font-weight:800; letter-spacing:.05em; text-transform:uppercase;
                 padding:2px 9px; border-radius:9px; flex:none; }
  .refit-changed { background:#fef3c7; color:#92400e; border:1px solid #fcd34d; }
  .refit-ticket { background:#e0e7ff; color:#3730a3; border:1px solid #c7d2fe; }
"""


def _config_missing_page() -> str:
    detail = config_error_payload()
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>QuarterDeck</title>
<style>body{{font-family:'Segoe UI',Arial,sans-serif;background:#f6f7f9;color:#1b2430;}}
main{{max-width:760px;margin:48px auto;background:#fff;border:1px solid #d7dde5;padding:28px 32px;border-radius:6px;}}
code{{background:#eef2f7;padding:2px 6px;border-radius:4px;}}</style></head>
<body><main><h1>QuarterDeck Config Missing</h1><p>{html.escape(detail["detail"] or "")}</p>
<p>The QuarterDeck runtime is installed, but this project has no <code>QuarterDeck/console.yaml</code>.
See <code>console.yaml.sample</code> for the contract.</p>
<pre>{html.escape(detail["config_path"])}</pre></main></body></html>"""


@app.get("/", response_class=HTMLResponse)
def index(request: Request = None) -> str:
    with _request_context(request):
        ctx = _active_context()
        if ctx and ctx.config_error:
            return _config_missing_page()
        if not ctx and CONFIG_ERROR:
            return _config_missing_page()
        cfg = require_config()
        console = cfg.get("console", {})
        nav = render_nav()
        project_name = _current_project_name()
        copyright_notice = _current_copyright()

        all_items = items()
        default_id = console.get("default_item") or (all_items[0]["id"] if all_items else "")
        home_btn = (
            '<a class="help-btn" href="https://webcloudstudio.net" target="_blank" rel="noopener" '
            'title="Web Cloud Studio">Web Cloud Studio <span class="flyout">↗</span></a>'
        )
        help_btn = (
            '<a class="help-btn" '
            'href="https://webcloudstudio.com/project-docs/drydock/Drydock_Specification.html" '
            'target="_blank" rel="noopener" title="Drydock documentation">'
            'Help <span class="flyout">↗</span></a>'
        )
        brand = (
            '<a class="brand" href="/" title="Drydock"><img src="/logo.png" alt="Drydock"></a>'
            if (_RUNTIME_DIR / "static" / "drydock_logo.png").is_file()
            else "<strong>Drydock</strong>"
        )

        return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="alternate icon" href="/favicon.ico" type="image/svg+xml">
<title>{html.escape(project_name)}</title><style>{_STYLE}</style></head>
<body>
  <header>{brand}<div class="header-right">
    <div class="header-actions">{home_btn}{help_btn}</div>
    <div class="header-copy">{html.escape(copyright_notice)}</div>
  </div></header>
  <main>
    <nav>{nav}</nav>
    <article id="content">Loading…</article>
  </main>
  <script>
    const contentEl = document.getElementById('content');
    const navEl = document.querySelector('nav');
    const defaultItemId = {json.dumps(default_id)};
    const activeTarget = {json.dumps(_current_active_target())};
    const lastItemKey = `quarterdeck:last-item:${{activeTarget}}`;
    // One view choice (e.g. Beats | Manuscript | Both) shared by every item that offers views.
    const viewKey = `quarterdeck:view:${{activeTarget}}`;
    function setView(itemId, view) {{ localStorage.setItem(viewKey, view); loadDoc(itemId); }}

    function setActive(itemId, reveal = true) {{
      navEl.querySelectorAll('.doc-btn').forEach(btn => {{
        const active = btn.dataset.item === itemId;
        btn.classList.toggle('active', active);
        if (active && reveal) {{
          for (let group = btn.closest('.nav-expander'); group;
               group = group.parentElement.closest('.nav-expander')) {{
            group.open = true;
          }}
        }}
      }});
    }}
    function bindNavButtons() {{
      document.querySelectorAll('button.doc-btn[data-item]').forEach(btn => {{
        btn.onclick = () => loadDoc(btn.dataset.item);
      }});
    }}
    async function refreshNav(activeItemId) {{
      const res = await fetch('/api/nav');
      const data = await res.json();
      if (!res.ok) return;
      const openStates = new Map(Array.from(navEl.querySelectorAll('.nav-expander'),
        group => [group.dataset.expander, group.open]));
      navEl.innerHTML = data.html;
      navEl.querySelectorAll('.nav-expander').forEach(group => {{
        if (openStates.has(group.dataset.expander)) group.open = openStates.get(group.dataset.expander);
      }});
      bindNavButtons();
      if (activeItemId) setActive(activeItemId, false);
    }}
    async function loadDoc(itemId) {{
      setActive(itemId);
      const view = localStorage.getItem(viewKey) || '';
      const res = await fetch(`/api/document/${{itemId}}` + (view ? `?view=${{encodeURIComponent(view)}}` : ''));
      const data = await res.json();
      if (!res.ok) {{
        // ERRORS.md is removed after recovery. A restored browser tab must fall
        // back to a visible item rather than treat that normal absence as an error.
        const fallback = document.querySelector('button.doc-btn[data-item]')?.dataset.item;
        if (res.status === 404 && fallback && fallback !== itemId) {{
          loadDoc(fallback);
          return;
        }}
        contentEl.innerHTML = `<p style="color:#991b1b">${{data.detail || 'Error'}}</p>`;
        return;
      }}
      localStorage.setItem(lastItemKey, itemId);
      contentEl.innerHTML = data.html;
      const form = contentEl.querySelector('form[data-questionnaire]');
      if (form) wireAutosave(form);
      const stack = contentEl.querySelector('.ts-editor');
      if (stack) wireTechnologyStack(stack);
    }}
    async function loadDirectory(itemId, filename) {{
      setActive(itemId);
      const res = await fetch(`/api/document/${{itemId}}?file=${{encodeURIComponent(filename)}}`);
      const data = await res.json();
      if (!res.ok) {{ contentEl.innerHTML = `<p style="color:#991b1b">${{data.detail || 'Error'}}</p>`; return; }}
      localStorage.setItem(lastItemKey, itemId);
      contentEl.innerHTML = data.html;
    }}
    function qdSortTable(th) {{
      const table = th.closest('table'), col = +th.dataset.col, tbody = table.tBodies[0];
      const dir = th.dataset.dir === 'asc' ? 'desc' : 'asc';
      table.querySelectorAll('th.dir-sort').forEach(h => {{ delete h.dataset.dir; h.querySelector('.dir-arrow').textContent = ''; }});
      th.dataset.dir = dir; th.querySelector('.dir-arrow').textContent = dir === 'asc' ? '\u25B2' : '\u25BC';
      const val = r => {{ const c = r.cells[col]; return (c.dataset.v ?? c.textContent).trim(); }};
      const rows = Array.from(tbody.rows), sign = dir === 'asc' ? 1 : -1;
      rows.sort((a, b) => {{
        const x = val(a), y = val(b);
        if (!x !== !y) return x ? -1 : 1;
        const nx = Number(x), ny = Number(y);
        const c = (x !== '' && y !== '' && !isNaN(nx) && !isNaN(ny)) ? nx - ny
          : x.localeCompare(y, undefined, {{numeric: true, sensitivity: 'base'}});
        return c * sign;
      }});
      rows.forEach(r => tbody.appendChild(r));
    }}
    function qdFilterTable(el) {{
      const wrap = el.closest('.dir-wrap'), q = wrap.querySelector('.dir-search').value.trim().toLowerCase();
      const sels = Array.from(wrap.querySelectorAll('select[data-attr]')).filter(s => s.value);
      let shown = 0; const rows = wrap.querySelectorAll('tr.dir-row');
      rows.forEach(r => {{
        const ok = sels.every(s => r.getAttribute('data-' + s.dataset.attr) === s.value)
          && (!q || q.split(/\\s+/).every(t => r.textContent.toLowerCase().includes(t)));
        r.style.display = ok ? '' : 'none'; if (ok) shown++;
      }});
      wrap.querySelector('.dir-count').textContent = shown + ' of ' + rows.length;
    }}
    async function loadTicket(itemId, ticketId) {{
      const res = await fetch(`/api/ticket/${{itemId}}/${{ticketId}}`);
      const data = await res.json();
      const el = document.getElementById('ticket-detail');
      if (el) {{ el.innerHTML = data.html; el.scrollIntoView({{behavior:'smooth', block:'start'}}); }}
    }}
    function _editable(itemId) {{ return contentEl.querySelector(`.editable[data-item="${{itemId}}"]`); }}
    function editDoc(itemId) {{
      const e = _editable(itemId); if (!e) return;
      e.querySelector('.doc-view').style.display = 'none';
      e.querySelector('.doc-edit').style.display = 'block';
    }}
    function cancelDoc(itemId) {{ loadDoc(itemId); }}
    async function approveItem(itemId) {{
      const r = await fetch(`/api/approve/${{itemId}}`, {{method: 'POST'}});
      if (!r.ok) {{ const d = await r.json().catch(() => ({{}})); alert(d.detail || 'Approve failed'); return; }}
      await loadDoc(itemId);
      await refreshNav(itemId);
    }}
    async function compassMove(itemId, kind, blockId, direction) {{
      const r = await fetch(`/api/compass/${{itemId}}/move`, {{
        method: 'POST', headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify({{kind, block_id: blockId, direction}})
      }});
      if (r.ok) loadDoc(itemId);
      else {{ const d = await r.json().catch(() => ({{}})); alert(d.detail || 'Move failed'); }}
    }}
    async function compassRegroup(itemId, blockId, feature) {{
      const r = await fetch(`/api/compass/${{itemId}}/move`, {{
        method: 'POST', headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify({{kind: 'regroup_step', block_id: blockId, feature}})
      }});
      if (r.ok) loadDoc(itemId);
      else {{ const d = await r.json().catch(() => ({{}})); alert(d.detail || 'Move failed'); loadDoc(itemId); }}
    }}
    function compassSplitStep(itemId, blockId) {{
      compassEdit(itemId, {{kind: 'split_step', block_id: blockId}});
    }}
    async function compassEdit(itemId, payload) {{
      const r = await fetch(`/api/compass/${{itemId}}/edit`, {{
        method: 'POST', headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify(payload)
      }});
      if (r.ok) loadDoc(itemId);
      else {{ const d = await r.json().catch(() => ({{}})); alert(d.detail || 'Edit failed'); }}
    }}

    async function saveBlueprintSource(path, inputId) {{
      const input = document.getElementById(inputId);
      const r = await fetch('/api/build-question/source', {{
        method: 'POST', headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify({{path, content: input ? input.value : ''}})
      }});
      if (!r.ok) {{ alert((await r.json()).detail || 'Unable to save Blueprint'); return; }}
      location.reload();
    }}

    async function approveBlueprintQuestions(itemId, storyId) {{
      if (!confirm('Approve this story for the current Manifest without answering its questions?')) return;
      const r = await fetch(`/api/build-question/approve/${{storyId}}`, {{method: 'POST'}});
      if (!r.ok) {{ alert((await r.json()).detail || 'Unable to approve questions'); return; }}
      await loadItem(itemId);
    }}

    async function saveDecision(itemId, decisionId, kind) {{
      const input = document.getElementById(`dec-input-${{decisionId}}`);
      const payload = {{item_id: itemId, decision_id: decisionId}};
      if (kind === 'choice') {{
        const checked = input ? input.querySelector('input[type=radio]:checked') : null;
        if (!checked) {{ alert('Select a direction.'); return; }}
        payload.commander_direction = checked.value;
      }} else {{
        const text = input ? input.value.trim() : '';
        if (!text) {{ alert('A direction is required.'); return; }}
        payload.override_text = text;
      }}
      const r = await fetch('/api/decisions/direct', {{
        method: 'POST', headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify(payload)
      }});
      if (!r.ok) {{ alert((await r.json()).detail || 'Unable to save direction'); return; }}
      await loadDoc(itemId);
    }}
    async function archiveDecision(itemId, decisionId, archived) {{
      const r = await fetch('/api/decisions/direct', {{
        method: 'POST', headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify({{item_id: itemId, decision_id: decisionId, archived}})
      }});
      if (!r.ok) {{ alert((await r.json()).detail || 'Unable to update decision'); return; }}
      await loadDoc(itemId);
    }}
    function filterDecisions(itemId, severity) {{
      const list = document.getElementById(`dec-list-${{itemId}}`);
      if (!list) return;
      list.querySelectorAll('.dec-card').forEach(card => {{
        card.style.display = (!severity || card.dataset.severity === severity) ? '' : 'none';
      }});
      const bar = document.getElementById(`dec-filters-${{itemId}}`);
      if (bar) bar.querySelectorAll('.dec-filter').forEach(b =>
        b.classList.toggle('active', b.dataset.severity === severity));
    }}
    function compassRename(itemId, blockId, current) {{
      const name = prompt('Rename to:', current);
      if (name === null) return;
      if (!name.trim()) {{ alert('Name must not be empty'); return; }}
      compassEdit(itemId, {{kind: 'rename', block_id: blockId, name: name.trim()}});
    }}
    function compassAddFeature(itemId) {{
      const name = prompt('New group name:');
      if (name === null) return;
      if (!name.trim()) {{ alert('Name must not be empty'); return; }}
      compassEdit(itemId, {{kind: 'add_feature', name: name.trim()}});
    }}
    function compassSplit(itemId, featureId) {{
      if (!confirm('Split this group into one group per story?')) return;
      compassEdit(itemId, {{kind: 'split_group', block_id: featureId}});
    }}
    function compassNormalize(itemId) {{
      if (!confirm('Reorder all groups into canonical layer-band order?')) return;
      compassEdit(itemId, {{kind: 'normalize'}});
    }}
    function qdCopy(btn) {{
      navigator.clipboard.writeText(btn.dataset.copy).then(() => {{
        const t = btn.textContent; btn.textContent = 'copied'; setTimeout(() => btn.textContent = t, 1200);
      }});
    }}
    function _stTab(el) {{
      const t = el.closest('.md-tabs'); return t ? [...t.querySelectorAll('.md-tab-btn')].findIndex(b => b.classList.contains('active')) : 0;
    }}
    async function _stReload(itemId, tab) {{
      await loadDoc(itemId);
      const b = contentEl.querySelectorAll('.story-thread .md-tab-btn')[tab]; if (b) b.click();
    }}
    async function _stPost(itemId, kind, body, el) {{
      const tab = _stTab(el);
      const r = await fetch(`/api/story/${{itemId}}/${{kind}}`, {{
        method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify(body)
      }});
      if (!r.ok) {{ const d = await r.json().catch(() => ({{}})); alert('Failed: ' + (d.detail || r.status)); return; }}
      await _stReload(itemId, tab);
    }}
    function stToggle(btn, on) {{
      const s = btn.closest('.st-section');
      s.querySelector('.st-view').style.display = on ? 'none' : '';
      s.querySelector('.st-edit-btn').style.display = on ? 'none' : '';
      s.querySelector('.st-edit').style.display = on ? '' : 'none';
    }}
    function stSaveSection(itemId, btn) {{
      const s = btn.closest('.st-section');
      _stPost(itemId, 'section', {{heading: s.dataset.heading, content: s.querySelector('.st-src').value}}, btn);
    }}
    function stBeatOpen(el) {{
      const e = el.closest('.st-beat').querySelector('.st-beat-edit');
      e.style.display = e.style.display === 'none' ? '' : 'none';
    }}
    function stSaveBeat(itemId, btn) {{
      const c = btn.closest('.st-beat');
      const payload = {{id: c.dataset.id, order: +c.querySelector('.st-order').value,
        description: c.querySelector('.st-desc').value}};
      if (c.querySelector('.st-frag')) {{
        payload.text = c.querySelector('.st-frag').value;
        payload.characters = c.querySelector('.st-characters').value.split(',').map(x => x.trim()).filter(Boolean);
        payload.casts = c.querySelector('.st-casts').value.split(',').map(x => x.trim()).filter(Boolean);
        try {{ payload.after = JSON.parse(c.querySelector('.st-after').value); }}
        catch (_) {{ alert('Separator must be a JSON string, such as "\\n\\n".'); return; }}
      }}
      _stPost(itemId, 'beat', payload, btn);
    }}
    function stAddBeat(itemId, btn) {{
      const c = btn.closest('.st-add');
      const existing = c.querySelector('.st-add-id').value.trim();
      if (!c.querySelector('.st-add-order').value) {{ alert('Enter the beat order.'); return; }}
      const payload = {{order: +c.querySelector('.st-add-order').value,
        text: c.querySelector('.st-add-text').value, after: '\\n\\n'}};
      if (existing) payload.id = existing;
      else {{
        payload.title = c.querySelector('.st-add-title').value;
        payload.characters = c.querySelector('.st-add-characters').value.split(',').map(x => x.trim()).filter(Boolean);
        payload.casts = c.querySelector('.st-add-casts').value.split(',').map(x => x.trim()).filter(Boolean);
      }}
      _stPost(itemId, existing ? 'card/adopt' : 'card/add', payload, btn);
    }}
    function stRemoveBeat(itemId, btn) {{
      _stPost(itemId, 'card/remove', {{id: btn.closest('.st-beat').dataset.id}}, btn);
    }}
    function stShareBeat(itemId, btn) {{
      const c = btn.closest('.st-beat');
      if (!c.querySelector('.st-share-order').value) {{ alert('Enter the order in the other story.'); return; }}
      _stPost(itemId, 'card/share', {{id: c.dataset.id,
        story: c.querySelector('.st-share-story').value.trim().toUpperCase(),
        order: +c.querySelector('.st-share-order').value}}, btn);
    }}
    function stUnshareBeat(itemId, btn) {{
      const c = btn.closest('.st-beat');
      _stPost(itemId, 'card/unshare', {{id: c.dataset.id,
        story: c.querySelector('.st-share-story').value.trim().toUpperCase(), order: 0}}, btn);
    }}
    function stRun(itemId, cmd, btn) {{
      if (btn) {{ btn.disabled = true; btn.textContent = 'Running...'; }}
      _stPost(itemId, 'run', {{cmd}}, contentEl.querySelector('.story-thread .md-tab-btn.active'));
    }}
    function stStoryEdit(btn, on) {{
      const p = btn.closest('.md-tab-pane');
      p.querySelector('.st-story-view').style.display = on ? 'none' : '';
      p.querySelector('.st-story-tools').style.display = on ? 'none' : '';
      p.querySelector('.st-story-edit').style.display = on ? '' : 'none';
    }}
    function stSaveStory(itemId, btn) {{
      _stPost(itemId, 'story', {{content: btn.closest('.md-tab-pane').querySelector('.st-story-src').value}}, btn);
    }}
    function stDiscardStory(itemId, btn) {{
      if (confirm('Discard your story edits?')) _stPost(itemId, 'story', {{content: ''}}, btn);
    }}
    async function toggleTask(itemId, box) {{
      const r = await fetch(`/api/document/${{itemId}}/task`, {{
        method: 'POST', headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify({{line: +box.dataset.line, text: box.dataset.text, checked: box.checked}})
      }});
      if (!r.ok) {{ const d = await r.json().catch(() => ({{}})); alert('Update failed: ' + (d.detail || r.status)); }}
      loadDoc(itemId);
    }}
    async function saveDoc(itemId) {{
      const e = _editable(itemId); if (!e) return;
      const content = e.querySelector('.doc-source').value;
      const view = e.dataset.view || null;
      const r = await fetch(`/api/document/${{itemId}}/source`, {{
        method: 'POST', headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify({{content, view}})
      }});
      if (!r.ok) {{ const d = await r.json().catch(() => ({{}})); alert('Save failed: ' + (d.detail || r.status)); return; }}
      loadDoc(itemId);
    }}
    function questionnairePayload(form) {{
      const payload = {{}};
      for (const [k, v] of new FormData(form).entries()) {{
        if (payload[k] !== undefined)
          payload[k] = Array.isArray(payload[k]) ? [...payload[k], v] : [payload[k], v];
        else payload[k] = v;
      }}
      return payload;
    }}
    function _qAllAnswered(form) {{
      for (const el of form.querySelectorAll('[name]')) {{
        if (el.dataset.optional !== undefined) continue;
        if (!el.value || !el.value.trim()) return false;
      }}
      return true;
    }}
    function wireAutosave(form) {{
      const status = form.querySelector('.q-save-status');
      let hideTimer = null;
      // A select fires change then blur for one edit. Overlapping POSTs raced each
      // other writing the same JSON file, so saves are chained and identical
      // consecutive payloads are dropped.
      let pending = Promise.resolve();
      let lastSent = null;
      const saveOnce = async () => {{
        if (status) {{ status.textContent = 'Saving…'; status.className = 'q-save-status'; }}
        const r = await fetch(`/api/state/questionnaire.${{form.dataset.questionnaire}}`, {{
          method: 'POST', headers: {{'Content-Type': 'application/json'}},
          body: JSON.stringify({{document_id: form.dataset.questionnaire, state: 'answered',
                                 payload: questionnairePayload(form)}})
        }});
        if (!status) return;
        clearTimeout(hideTimer);
        if (r.ok) {{
          const allDone = _qAllAnswered(form);
          status.textContent = allDone ? 'Complete ✓' : 'Saved ✓';
          hideTimer = setTimeout(() => {{ status.textContent = ''; }}, 1500);
          const active = document.querySelector('.doc-btn.active');
          await refreshNav(active ? active.dataset.item : null);
        }} else {{
          const d = await r.json().catch(() => ({{}}));
          status.textContent = 'Save failed: ' + (d.detail || r.status);
          status.className = 'q-save-status q-save-failed';
        }}
      }};
      const save = () => {{
        const body = JSON.stringify(questionnairePayload(form));
        if (body === lastSent) return pending;
        lastSent = body;
        pending = pending.then(saveOnce, saveOnce);
        return pending;
      }};
      form.querySelectorAll('input, select, textarea').forEach(el => {{
        el.addEventListener('blur', save);
        if (el.tagName === 'SELECT' || el.type === 'checkbox' || el.type === 'radio') el.addEventListener('change', save);
      }});
    }}
    function _tsEditor(el) {{ return el.closest('.ts-editor'); }}
    function _tsNormalize(value) {{
      return (value || '').toLowerCase().replace(/[^a-z0-9]+/g, '');
    }}
    // Seeding only: a technology whose name matches a catalog file preselects it.
    // An explicit choice is never overwritten, so the Commander always wins.
    function tsSuggest(editor, row) {{
      const select = row.querySelector('.ts-rigging');
      if (!select || select.value || select.dataset.touched) return;
      const catalog = JSON.parse(editor.dataset.catalog || '{{}}');
      const match = catalog[_tsNormalize(row.querySelector('.ts-technology').value)];
      if (match) select.value = match;
    }}
    // Foundations lead the file, in the order they are built. A kind left on "None" emits no
    // row at all — that is how a Target says it has no web server.
    function tsPayload(editor) {{
      const foundations = [...editor.querySelectorAll('.ts-foundation')]
        .flatMap(set => [...set.querySelectorAll('input:checked')])
        .filter(input => input && input.value)
        .map(input => ({{
          technology: input.value.replace(/[.]md$/, ''),
          rigging: input.value,
          notes: '',
        }}));
      const rows = [...editor.querySelectorAll('.ts-row')].map(row => ({{
        technology: row.querySelector('.ts-technology').value,
        rigging: row.querySelector('.ts-rigging').value,
        notes: row.querySelector('.ts-notes').value,
      }}));
      return foundations.concat(rows);
    }}
    function tsAddRow(btn) {{
      const editor = _tsEditor(btn);
      const body = editor.querySelector('tbody');
      const template = editor.querySelector('.ts-row');
      if (!template) return;
      const row = template.cloneNode(true);
      row.querySelectorAll('input').forEach(i => {{ i.value = ''; }});
      const select = row.querySelector('.ts-rigging');
      select.value = '';
      delete select.dataset.touched;
      body.appendChild(row);
      wireTechnologyStack(editor);
      row.querySelector('.ts-technology').focus();
    }}
    function tsRemoveRow(btn) {{
      const editor = _tsEditor(btn);
      btn.closest('.ts-row').remove();
      editor.dispatchEvent(new CustomEvent('ts-save'));
    }}
    function wireTechnologyStack(editor) {{
      if (editor.dataset.wired) {{ editor.dispatchEvent(new CustomEvent('ts-save')); return; }}
      editor.dataset.wired = '1';
      const status = editor.querySelector('.q-save-status');
      let hideTimer = null;
      // Same contract as the questionnaire autosave: chained saves and a
      // dropped duplicate payload, so overlapping writes cannot race.
      let pending = Promise.resolve();
      let lastSent = null;
      const saveOnce = async () => {{
        if (status) {{ status.textContent = 'Saving…'; status.className = 'q-save-status'; }}
        const r = await fetch(`/api/technology-stack/${{editor.dataset.item}}`, {{
          method: 'POST', headers: {{'Content-Type': 'application/json'}},
          body: JSON.stringify({{rows: tsPayload(editor)}})
        }});
        if (!status) return;
        clearTimeout(hideTimer);
        if (r.ok) {{
          const d = await r.json();
          status.textContent = d.errors?.length ? 'Saved draft: ' + d.errors.join('; ') : 'Saved ✓';
          if (!d.errors?.length) hideTimer = setTimeout(() => {{ status.textContent = ''; }}, 1500);
        }} else {{
          const d = await r.json().catch(() => ({{}}));
          status.textContent = 'Save failed: ' + (d.detail || r.status);
          status.className = 'q-save-status q-save-failed';
        }}
      }};
      const save = () => {{
        const body = JSON.stringify(tsPayload(editor));
        if (body === lastSent) return pending;
        lastSent = body;
        pending = pending.then(saveOnce, saveOnce);
        return pending;
      }};
      editor.addEventListener('ts-save', save);
      editor.querySelectorAll('.ts-foundation input').forEach(input => {{
        input.addEventListener('change', save);
      }});
      editor.querySelectorAll('.ts-row').forEach(row => {{
        if (row.dataset.wired) return;
        row.dataset.wired = '1';
        const tech = row.querySelector('.ts-technology');
        const select = row.querySelector('.ts-rigging');
        tech.addEventListener('blur', () => {{ tsSuggest(editor, row); save(); }});
        select.addEventListener('change', () => {{ select.dataset.touched = '1'; save(); }});
        row.querySelector('.ts-notes').addEventListener('blur', save);
      }});
    }}
    function fleetToggle(ev) {{
      ev.stopPropagation();
      const p = document.querySelector('.fleet-popout');
      if (p) p.hidden = !p.hidden;
    }}
    document.addEventListener('click', (e) => {{
      const p = document.querySelector('.fleet-popout');
      if (p && !p.hidden && !e.target.closest('.fleet')) p.hidden = true;
    }});
    document.addEventListener('keydown', (e) => {{
      if (e.key !== 'Escape') return;
      const p = document.querySelector('.fleet-popout');
      if (p) p.hidden = true;
    }});
    async function stSetStatus(itemId, sceneId, sel) {{
      sel.disabled = true;
      await _stPost(itemId, 'status', {{id: sceneId, status: sel.value}}, sel);
      const b = contentEl.querySelector(`.st-pick[data-id="${{sceneId}}"]`); if (b) b.click();
    }}
    function stPage(btn, index) {{
      const t = btn.closest('.st-text');
      t.querySelectorAll('.st-pick').forEach((b, i) => b.classList.toggle('active', i === index));
      t.querySelectorAll('.st-ms-page').forEach((p, i) => p.classList.toggle('active', i === index));
    }}
    function mdTab(btn, index) {{
      const t = btn.closest('.md-tabs');
      t.querySelectorAll('.md-tab-btn').forEach((b, i) => b.classList.toggle('active', i === index));
      t.querySelectorAll('.md-tab-pane').forEach((p, i) => p.classList.toggle('active', i === index));
    }}
    bindNavButtons();
    const requestedItem = new URLSearchParams(window.location.search).get('item');
    const _qp = new URLSearchParams(window.location.search);
    const initialItem = requestedItem || localStorage.getItem(lastItemKey) || defaultItemId;
    if (requestedItem && _qp.get('file')) loadDirectory(requestedItem, _qp.get('file'));
    else loadDoc(initialItem || defaultItemId);
  </script>
</body></html>"""


@app.exception_handler(HTTPException)
def http_exception_handler(_request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(ConsoleConfigError)
def console_config_error_handler(request, exc: ConsoleConfigError):
    if request.url.path == "/":
        return HTMLResponse(_config_missing_page(), status_code=503)
    return JSONResponse(status_code=503, content=config_error_payload())
