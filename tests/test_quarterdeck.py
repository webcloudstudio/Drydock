"""Focused tests for reusable QuarterDeck renderers."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml


def _load_quarterdeck():
    path = Path(__file__).parents[1] / "QuarterDeck" / "app.py"
    spec = importlib.util.spec_from_file_location("quarterdeck_app_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _console_config():
    root = Path(__file__).parents[1]
    return yaml.safe_load((root / "QuarterDeck" / "console.yaml").read_text(encoding="utf-8"))


def test_jsonl_renderer_sorts_fields_and_isolates_invalid_lines(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    source = tmp_path / "events.jsonl"
    source.write_text(
        "\n".join([
            json.dumps({"recorded_at": "2026-01-01T00:00:00Z", "title": "Older"}),
            "{broken",
            json.dumps({"recorded_at": "2026-02-01T00:00:00Z", "title": "Newer"}),
        ]),
        encoding="utf-8",
    )
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _path: source)

    rendered = quarterdeck.render_jsonl_item({
        "label": "Events",
        "path": "events.jsonl",
        "fields": ["recorded_at", "title"],
        "sort": "recorded_at",
        "sort_direction": "desc",
    })

    assert rendered.index("Newer") < rendered.index("Older")
    assert "2 record(s)" in rendered
    assert "line 2" in rendered


def test_markdown_directory_starts_empty_and_renders_selected_file(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    directory = tmp_path / "evidence"
    directory.mkdir()
    (directory / "runtime-application.md").write_text(
        "# Runtime Application\n\n**Implemented.**", encoding="utf-8"
    )
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _path: directory)

    item = {"id": "evidence", "label": "Evidence", "path": "../evidence"}
    empty = quarterdeck.render_markdown_directory(item)
    assert "Select a filename to view it." in empty
    assert "runtime-application.md" in empty
    assert "Implemented." not in empty

    selected = quarterdeck.render_markdown_directory({
        **item,
        "selected_file": "runtime-application.md",
    })
    assert "Implemented." in selected
    assert "<strong>Implemented.</strong>" in selected


def test_backlink_index_resolves_inbound_links_once(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    directory = tmp_path / "scenes"
    directory.mkdir()
    (directory / "S1.md").write_text(
        "---\nid: S1\ntype: scene\nlinks:\n  cast: [CREW]\n---\n", encoding="utf-8"
    )
    (directory / "S2.md").write_text(
        "---\nid: S2\ntype: scene\nlinks:\n  cast: CREW\n  location: [BASE]\n---\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _path: directory)
    item = {"backlinks": ["../scenes"]}
    index = quarterdeck._backlink_index(item)
    assert quarterdeck._record_backlinks(item, "CREW", "cast", index) == {"scene": ["S1", "S2"]}
    assert quarterdeck._record_backlinks(item, "BASE", "location") == {"scene": ["S2"]}


def test_markdown_directory_table_sorts_rows_by_frontmatter_key(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    directory = tmp_path / "timeline"
    directory.mkdir()
    (directory / "B_EVENT.md").write_text(
        "---\nid: B_EVENT\ndate: '2016-06-23'\n---\nLater.\n", encoding="utf-8"
    )
    (directory / "A_EVENT.md").write_text(
        "---\nid: A_EVENT\ndate: '2001'\n---\nEarlier.\n", encoding="utf-8"
    )
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _path: directory)

    item = {
        "id": "tl",
        "label": "Timeline",
        "path": "../timeline",
        "table": {"columns": ["id", "date", "text"], "sort": "date"},
    }
    table = quarterdeck.render_markdown_directory(item)
    assert "Select a filename" not in table
    assert "data-col='1'" in table and ">date<span class='dir-arrow'>" in table
    assert "class='dir-search'" in table and "qdSortTable(this)" in table
    assert table.index("Earlier.") < table.index("Later.")

    (directory / "A_EVENT.md").write_text(
        "---\nid: A_EVENT\norder: 100\n---\nHundred.\n", encoding="utf-8"
    )
    (directory / "B_EVENT.md").write_text(
        "---\nid: B_EVENT\norder: 20\n---\nTwenty.\n", encoding="utf-8"
    )
    numeric = quarterdeck.render_markdown_directory({
        **item,
        "table": {"columns": ["id"], "sort": "order"},
    })
    filtered = quarterdeck.render_markdown_directory({
        **item,
        "table": {"columns": ["id"], "filter": "id"},
    })
    assert (
        "<option value='A_EVENT'>A_EVENT</option>" in filtered
        and "data-group='B_EVENT'" in filtered
    )
    assert numeric.index("B_EVENT") < numeric.index("A_EVENT")

    (directory / "B_EVENT.md").write_text("---\nid: B_EVENT\n---\nLater.\n", encoding="utf-8")
    selected = quarterdeck.render_markdown_directory({**item, "selected_file": "B_EVENT.md"})
    assert "Later." in selected and "&larr; Timeline" in selected


def test_markdown_directory_backlinks_and_compact_status(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    cast = tmp_path / "cast"
    chars = tmp_path / "characters"
    cast.mkdir()
    chars.mkdir()
    (cast / "CREW.md").write_text(
        "---\nid: CREW\ntype: cast\nstatus: accepted\n---\nCrew.\n", encoding="utf-8"
    )
    (chars / "ANN.md").write_text(
        "---\nid: ANN\ntype: character\nstatus: draft\nlinks:\n  cast: [CREW]\n---\nAnn.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda p: tmp_path / Path(p).name)
    item = {
        "id": "c",
        "label": "Cast",
        "path": "cast",
        "frontmatter": "card",
        "compact_status": True,
        "backlinks": ["characters"],
        "table": {"columns": ["id", "status", "backlinks.character"]},
    }
    table = quarterdeck.render_markdown_directory(item)
    assert "<td>ANN</td>" in table and "title='accepted'>A<" in table
    card = quarterdeck.render_markdown_directory({**item, "selected_file": "CREW.md"})
    assert "Linked from" in card and "<dt>Character</dt>" in card and "ANN" in card
    assert "fm-table" not in card and "<dt>Status</dt>" not in card


def test_frontmatter_card_groups_fields_and_humanises_labels():
    quarterdeck = _load_quarterdeck()
    card = quarterdeck._render_frontmatter_card({
        "id": "ANN", "title": "Ann", "type": "character", "status": "accepted", "year": "2018",
        "attributes": {"good_trait_1": "Brave"}, "notes": {"links.timeline": "(proposed) ERA_2"},
        "source": "x.csv", "updated": "2026-11-22",
    })
    assert "<h4>Details</h4>" in card and "<dt>Year</dt>" in card
    assert "<h4>Attributes</h4>" in card and "<dt>Good trait 1</dt>" in card
    assert "<dt>Links › timeline</dt><dd class='fm-proposed'>" in card
    assert "<code class='fm-id'>ANN</code>" in card and "title='accepted'>accepted<" in card
    assert "fm-foot" in card and "x.csv" in card and "<dt>Source</dt>" not in card


def test_markdown_directory_rejects_path_traversal(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    directory = tmp_path / "blueprint"
    directory.mkdir()
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _path: directory)

    with pytest.raises(quarterdeck.HTTPException) as exc:
        quarterdeck.render_markdown_directory({
            "id": "blueprints",
            "label": "Blueprints",
            "path": "../blueprint",
            "selected_file": "../secret.md",
        })
    assert exc.value.status_code == 400


def test_drydock_console_has_three_configured_sections():
    config = _console_config()
    section_ids = [s["id"] for s in config["sections"]]
    assert section_ids == ["core", "actions", "docs"]


def test_drydock_console_has_no_archive_section():
    config = _console_config()
    assert "archive" not in {s["id"] for s in config["sections"]}


def test_drydock_console_core_has_master_blueprint():
    config = _console_config()
    items = {item["id"]: item for item in config["items"]}
    assert "master_blueprint" in items
    assert items["master_blueprint"]["section"] == "core"
    assert items["master_blueprint"]["label"] == "Master Blueprint"


def test_drydock_console_exposes_existing_owned_documents():
    root = Path(__file__).parents[1]
    config = _console_config()
    items = {item["id"]: item for item in config["items"]}

    # Simple items that resolve to a single file path
    simple_items = {"master_blueprint", "rendered_docs"}
    assert simple_items <= items.keys()
    for item_id in simple_items:
        item = items[item_id]
        relative = item.get("path") or item.get("href")
        assert relative, item_id
        assert (root / "QuarterDeck" / relative).resolve().is_file(), item_id

    # SOUNDINGS.md and SEA_TRIALS.md are Target artifacts — Soundings is written by
    # `drydock score` against a scored Target. The Drydock repository is not a Target,
    # so its own console carries neither. See tests/test_standard_artifacts.py for the
    # generated Target console, which does pin them.
    assert "soundings" not in items
    assert "sea_trials" not in items

    pypi = items["pypi_reservation"]
    assert pypi["type"] == "document"
    assert (root / "QuarterDeck" / pypi["path_md"]).resolve().is_file()
    assert (root / "QuarterDeck" / pypi["path_pdf"]).resolve().is_file()


def test_drydock_console_pins_the_commanders_chair_in_core():
    config = _console_config()
    items = {item["id"]: item for item in config["items"]}
    assert items["commanders_chair"]["section"] == "core"
    assert items["commanders_chair"]["label"] == "Commanders Chair"


# ── Acceptance status (Core Docs only, read-only) ──────────────────────────────


def _soundings_markdown(
    *,
    done_evidence: str = "`test_done`",
    stubbed_state: str = "STUBBED",
) -> str:
    return f"""# Soundings

| ID | Acceptance Criterion | State | Evidence |
|---|---|---|---|
| AC-001 | `drydock done` works | DONE | {done_evidence} |
| AC-002 | `drydock later` is deferred | {stubbed_state} | exits 2 |
"""


def _configure_command_status(quarterdeck, monkeypatch, sources):
    config_items = [
        {
            "id": item_id,
            "label": label,
            "section": section,
            "type": "markdown",
            "path": f"{item_id}.md",
        }
        for item_id, label, section, _text in sources
    ]
    monkeypatch.setattr(quarterdeck, "CONFIG", {"items": config_items})
    monkeypatch.setattr(quarterdeck, "CONFIG_ERROR", None)
    texts = {f"{item_id}.md": text for item_id, _label, _section, text in sources}

    class Source:
        def __init__(self, text):
            self.text = text

        def read_text(self, encoding="utf-8"):
            return self.text

    monkeypatch.setattr(quarterdeck, "resolve_path", lambda path: Source(texts[path]))


def test_command_status_calculates_acceptance_totals(monkeypatch):
    quarterdeck = _load_quarterdeck()
    _configure_command_status(
        quarterdeck,
        monkeypatch,
        [
            ("soundings", "Soundings", "core", _soundings_markdown()),
        ],
    )

    rendered = quarterdeck.render_command_status({"label": "Acceptance Status"})

    assert "Derived from Core Doc: Soundings" in rendered
    assert "Total criteria</strong><br>2" in rendered
    assert "DONE (1)" in rendered
    assert "STUBBED (1)" in rendered
    assert "no structured findings" in rendered


def test_command_status_reports_structured_findings(monkeypatch):
    quarterdeck = _load_quarterdeck()
    _configure_command_status(
        quarterdeck,
        monkeypatch,
        [
            (
                "soundings",
                "Soundings",
                "core",
                _soundings_markdown(done_evidence="", stubbed_state="UNKNOWN"),
            )
        ],
    )

    rendered = quarterdeck.render_command_status({"label": "Command Status"})

    assert "DONE row has no evidence" in rendered
    assert "Unknown state" in rendered


def test_command_status_requires_exactly_one_core_soundings_table(monkeypatch):
    quarterdeck = _load_quarterdeck()
    _configure_command_status(
        quarterdeck,
        monkeypatch,
        [
            ("one", "One", "core", _soundings_markdown()),
            ("two", "Two", "core", _soundings_markdown()),
        ],
    )

    rendered = quarterdeck.render_command_status({"label": "Command Status"})

    assert "Expected exactly one Core Doc Soundings table; found 2" in rendered


def test_drydock_command_status_reports_no_soundings_for_the_repository_console():
    """Command Status projects a Target's Soundings board. The Drydock repository is
    not a scored Target, so its console has no Soundings core doc and must say so
    rather than invent totals."""
    quarterdeck = _load_quarterdeck()

    rendered = quarterdeck.render_command_status({"label": "Command Status"})

    assert "Expected exactly one Core Doc Soundings table; found 0" in rendered


def test_drydock_console_core_artifact_order():
    config = _console_config()
    core = sorted(
        (item for item in config["items"] if item["section"] == "core" and item.get("order")),
        key=lambda item: item["order"],
    )

    assert [item["id"] for item in core] == [
        "commanders_chair",
        "master_blueprint",
        "board",
    ]


# ── document type renderer ────────────────────────────────────────────────────


def test_document_renderer_html_takes_priority(tmp_path, monkeypatch):
    """With all three variants present, html is rendered (highest priority)."""
    quarterdeck = _load_quarterdeck()
    md_file = tmp_path / "doc.md"
    html_file = tmp_path / "doc.html"
    pdf_file = tmp_path / "doc.pdf"
    md_file.write_text("# Hello\nworld", encoding="utf-8")
    html_file.write_text("<html><body>hello</body></html>", encoding="utf-8")
    pdf_file.write_bytes(b"%PDF-1.4")

    def fake_resolve(path_value: str):
        m = {"../doc.md": md_file, "../doc.html": html_file, "../doc.pdf": pdf_file}
        p = m.get(path_value)
        if p is None:
            raise quarterdeck.HTTPException(status_code=404, detail="not found")
        return p

    monkeypatch.setattr(quarterdeck, "resolve_path", fake_resolve)

    rendered = quarterdeck.render_document_item({
        "id": "test_doc",
        "label": "Test Doc",
        "type": "document",
        "path_md": "../doc.md",
        "path_html": "../doc.html",
        "path_pdf": "../doc.pdf",
        "help_text": "Document help.",
    })

    assert "doc-frame" in rendered  # html iframe rendered
    assert "variant=html" in rendered
    assert "md-tabs" not in rendered  # no tabs
    assert "Document help." not in rendered
    assert "<h1>Test Doc</h1>" not in rendered


def test_document_renderer_pdf_fallback_when_no_html(tmp_path, monkeypatch):
    """Without html, pdf is rendered next."""
    quarterdeck = _load_quarterdeck()
    pdf_file = tmp_path / "doc.pdf"
    pdf_file.write_bytes(b"%PDF-1.4")

    def fake_resolve(path_value: str):
        m = {"../doc.pdf": pdf_file}
        p = m.get(path_value)
        if p is None:
            raise quarterdeck.HTTPException(status_code=404, detail="not found")
        return p

    monkeypatch.setattr(quarterdeck, "resolve_path", fake_resolve)

    rendered = quarterdeck.render_document_item({
        "id": "test_doc",
        "label": "Test Doc",
        "type": "document",
        "path_pdf": "../doc.pdf",
    })

    assert "pdf-open-btn" in rendered
    assert "variant=pdf" in rendered
    assert "<h1>Test Doc</h1>" not in rendered


def test_document_renderer_single_md_no_tabs(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    md_file = tmp_path / "doc.md"
    md_file.write_text("# Source Heading\ncontent", encoding="utf-8")

    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _: md_file)

    rendered = quarterdeck.render_document_item({
        "id": "solo",
        "label": "Solo",
        "type": "document",
        "path_md": "../doc.md",
        "help_text": "Document help.",
    })

    assert "md-tabs" not in rendered
    assert "<h1>Solo</h1>" not in rendered
    assert "Source Heading" not in rendered
    assert "Document help." in rendered


def test_document_renderer_missing_all_paths():
    quarterdeck = _load_quarterdeck()

    rendered = quarterdeck.render_document_item({
        "id": "empty",
        "label": "Empty",
        "type": "document",
    })

    assert "No files found" in rendered


def test_markdown_renderer_tabs_splits_h2_sections(tmp_path, monkeypatch):
    """A markdown item with tabs: true renders each ## section as a switchable tab."""
    quarterdeck = _load_quarterdeck()
    md_file = tmp_path / "ANALYSIS.md"
    md_file.write_text(
        "# Blueprint Analysis\n\n## Story List\n- Story.\n\n## Analysis Notes\nQuality: Ready\n\nNone.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _: md_file)

    rendered = quarterdeck.render_markdown_item({
        "id": "analysis",
        "label": "Analysis",
        "type": "markdown",
        "tabs": True,
        "path": "../ANALYSIS.md",
        "help_text": "Markdown help.",
    })

    assert "md-tabs" in rendered
    assert rendered.count("<button class='md-tab-btn") == 2
    assert "<h1>Analysis</h1>" not in rendered
    assert "Overview" not in rendered
    assert "Story List" in rendered
    assert "Analysis Notes" in rendered
    assert "Markdown help." in rendered


def test_sea_trials_renderer_boxes_documentation_blocks(tmp_path, monkeypatch):
    """Embedded h3 documentation renders as standout notes; criteria render outside them."""
    quarterdeck = _load_quarterdeck()
    md_file = tmp_path / "SEA_TRIALS.md"
    md_file.write_text(
        "# Sea Trials: Demo\n\n"
        "### About Sea Trials\nWhat they are.\n\n"
        "### Guardrails\nWhat they prohibit.\n\n"
        "## st-001: Catalog responds\n"
        "Type: behavioral\nPattern: event\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _: md_file)

    rendered = quarterdeck.render_markdown_item({
        "id": "sea_trials",
        "label": "Sea Trials",
        "type": "markdown",
        "path": "../SEA_TRIALS.md",
        "help_text": "Sea Trials help.",
    })

    assert "sea-trials-doc" in rendered
    assert rendered.count("<div class='doc-note'>") == 2
    assert "What they are." in rendered

    outside_notes = re.sub(r"(?s)<div class='doc-note'>.*?</div>", "", rendered)
    assert "st-001" in outside_notes
    assert "What they are." not in outside_notes


def test_ordinary_markdown_pages_do_not_box_h3_headings(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    md_file = tmp_path / "doc.md"
    md_file.write_text("# Title\n\n### Section\nBody.\n", encoding="utf-8")
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _: md_file)

    rendered = quarterdeck.render_markdown_item({
        "id": "plain",
        "label": "Plain",
        "type": "markdown",
        "path": "../doc.md",
    })

    assert "doc-note" not in rendered
    assert "<h3>Section</h3>" in rendered


def test_markdown_renderer_without_tabs_flag_renders_plain(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    md_file = tmp_path / "doc.md"
    md_file.write_text("# Title\n\n## One\na\n\n## Two\nb\n", encoding="utf-8")
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _: md_file)

    rendered = quarterdeck.render_markdown_item({
        "id": "plain",
        "label": "Plain",
        "type": "markdown",
        "path": "../doc.md",
        "help_text": "Markdown help.",
    })

    assert "md-tabs" not in rendered
    assert "Markdown help." in rendered
    assert "<h1>Title</h1>" not in rendered
    assert "Title" not in rendered


# ── _item_file_exists ────────────────────────────────────────────────────────


def test_item_file_exists_document_hidden_until_path_html_present(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(quarterdeck, "BASE_DIR", tmp_path / "QuarterDeck")

    item = {"id": "chair", "type": "document", "path_html": "commanders_chair.html"}
    assert not quarterdeck._item_file_exists(item)

    (tmp_path / "QuarterDeck" / "commanders_chair.html").parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "QuarterDeck" / "commanders_chair.html").write_text("<html/>", encoding="utf-8")
    assert quarterdeck._item_file_exists(item)


def test_item_file_exists_document_visible_when_any_variant_exists(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(quarterdeck, "BASE_DIR", tmp_path / "QuarterDeck")

    item = {
        "id": "doc",
        "type": "document",
        "path_md": "doc.md",
        "path_html": "doc.html",
        "path_pdf": "doc.pdf",
    }
    assert not quarterdeck._item_file_exists(item)

    (tmp_path / "QuarterDeck" / "doc.md").parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "QuarterDeck" / "doc.md").write_text("# Doc", encoding="utf-8")
    assert quarterdeck._item_file_exists(item)


def test_item_file_exists_document_no_paths_always_visible(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(quarterdeck, "BASE_DIR", tmp_path / "QuarterDeck")

    item = {"id": "doc", "type": "document"}
    assert quarterdeck._item_file_exists(item)


def test_item_file_exists_refit_requires_manifest(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    target_dir = tmp_path / "Example"
    target_dir.mkdir()
    monkeypatch.setattr(quarterdeck, "PROJECT_ROOT", target_dir)

    item = {"id": "refit_status", "type": "refit"}
    assert not quarterdeck._item_file_exists(item)

    (target_dir / "MANIFEST.md").write_text("# MANIFEST: Example\n", encoding="utf-8")
    assert quarterdeck._item_file_exists(item)


def test_legacy_drydock_console_surfaces_blockers_on_refresh_without_rewrite(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    target_dir = tmp_path / "Example"
    base_dir = target_dir / "QuarterDeck"
    base_dir.mkdir(parents=True)
    (target_dir / "METADATA.md").write_text("name: Example\n", encoding="utf-8")
    console_path = base_dir / "console.yaml"
    console_text = "sections:\n  - { id: setup, label: Setup }\nitems: []\nsources: []\n"
    console_path.write_text(console_text, encoding="utf-8")

    config, error = quarterdeck.load_config(base_dir=base_dir, project_root=target_dir)

    assert error is None
    assert console_path.read_text(encoding="utf-8") == console_text
    monkeypatch.setattr(quarterdeck, "BASE_DIR", base_dir)
    monkeypatch.setattr(quarterdeck, "PROJECT_ROOT", target_dir)
    monkeypatch.setattr(quarterdeck, "CONFIG", config)
    monkeypatch.setattr(quarterdeck, "CONFIG_ERROR", None)
    assert all(
        item["id"] != "blockers_doc"
        for section in quarterdeck.nav_model()
        for item in section["items"]
    )

    blockers_path = target_dir / "BLOCKERS.md"
    blockers_path.write_text("# Blockers\n", encoding="utf-8")

    blocker_item = next(
        item
        for section in quarterdeck.nav_model()
        for item in section["items"]
        if item["id"] == "blockers_doc"
    )
    assert quarterdeck.item_nav_status(blocker_item) == "pending"
    rendered = quarterdeck.render_nav()
    assert "blockers-btn" in rendered
    assert "ns-pending" in rendered

    blockers_path.write_text(
        "## blocker-one: Confirm decision\n\n### Commander Resolution\n\nUse option A.\n",
        encoding="utf-8",
    )

    assert quarterdeck.item_nav_status(blocker_item) == "done"
    assert "ns-done" in quarterdeck.render_nav()


def test_legacy_drydock_console_surfaces_specification_scorecard_with_target_command(
    tmp_path, monkeypatch
):
    quarterdeck = _load_quarterdeck()
    target_dir = tmp_path / "Example"
    base_dir = target_dir / "QuarterDeck"
    base_dir.mkdir(parents=True)
    (target_dir / "METADATA.md").write_text("name: Example\n", encoding="utf-8")
    console_text = (
        "sections:\n"
        "  - { id: setup, label: Setup }\n"
        "  - { id: analyze, label: Analysis }\n"
        "items: []\n"
        "sources: []\n"
    )
    (base_dir / "console.yaml").write_text(console_text, encoding="utf-8")

    config, error = quarterdeck.load_config(base_dir=base_dir, project_root=target_dir)
    assert error is None
    scorecard = next(item for item in config["items"] if item["id"] == "specification_scorecard")
    assert scorecard["label"] == "Specification Scorecard"
    assert "drydock score specification Example" in scorecard["help_text"]

    monkeypatch.setattr(quarterdeck, "BASE_DIR", base_dir)
    monkeypatch.setattr(quarterdeck, "PROJECT_ROOT", target_dir)
    monkeypatch.setattr(quarterdeck, "CONFIG", config)
    monkeypatch.setattr(quarterdeck, "CONFIG_ERROR", None)
    assert all(
        item["id"] != "specification_scorecard"
        for section in quarterdeck.nav_model()
        for item in section["items"]
    )

    (target_dir / "SPECIFICATION_SCORECARD.md").write_text(
        "# Specification Scorecard\n\n| Result | Value |\n|---|---|\n| Score | 9 |\n",
        encoding="utf-8",
    )
    assert "Specification Scorecard" in quarterdeck.render_nav()
    rendered = quarterdeck.render_item(scorecard)
    assert "Specification quality and coverage report." in rendered
    assert "Score" in rendered


def test_big_errors_is_pending_while_error_record_exists(tmp_path, monkeypatch):
    from drydock.errors import write_error_record
    from drydock.standard_artifacts import render_console

    quarterdeck = _load_quarterdeck()
    target_dir = tmp_path / "Example"
    base_dir = target_dir / "QuarterDeck"
    base_dir.mkdir(parents=True)
    (target_dir / "METADATA.md").write_text("name: Example\n", encoding="utf-8")
    (base_dir / "console.yaml").write_text(render_console("Example"), encoding="utf-8")
    config, error = quarterdeck.load_config(base_dir=base_dir, project_root=target_dir)
    assert error is None
    monkeypatch.setattr(quarterdeck, "BASE_DIR", base_dir)
    monkeypatch.setattr(quarterdeck, "PROJECT_ROOT", target_dir)
    monkeypatch.setattr(quarterdeck, "CONFIG", config)
    monkeypatch.setattr(quarterdeck, "CONFIG_ERROR", None)

    write_error_record(
        target_dir,
        command="plan",
        phase="product decision",
        classification="plan requires a product decision",
        detail="sources/a.md conflicts with sources/b.md.",
        recovery="Correct one source.",
        state="Deferred",
    )

    item = next(
        item
        for section in quarterdeck.nav_model()
        for item in section["items"]
        if item["id"] == "big_errors"
    )
    assert quarterdeck.item_nav_status(item) == "pending"
    assert "ns-pending" in quarterdeck.render_nav()


def test_legacy_drydock_console_blocker_uses_critical_error_marker(tmp_path):
    quarterdeck = _load_quarterdeck()
    target_dir = tmp_path / "Example"
    base_dir = target_dir / "QuarterDeck"
    base_dir.mkdir(parents=True)
    (target_dir / "METADATA.md").write_text("name: Example\n", encoding="utf-8")
    (target_dir / "BLOCKERS.md").write_text("# Blockers\n", encoding="utf-8")
    (base_dir / "console.yaml").write_text(
        "sections:\n  - { id: setup, label: Setup }\nitems: []\nsources: []\n",
        encoding="utf-8",
    )

    config, error = quarterdeck.load_config(base_dir=base_dir, project_root=target_dir)

    assert error is None
    blocker = next(item for item in config["items"] if item["id"] == "blockers_doc")
    assert blocker["label"] == "⛔ Blockers"


# ── sources expansion ────────────────────────────────────────────────────────


def test_expand_sources_adds_discovered_files(tmp_path):
    quarterdeck = _load_quarterdeck()
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "GUIDE.md").write_text("# Guide", encoding="utf-8")

    project_root_orig = quarterdeck.PROJECT_ROOT
    base_dir_orig = quarterdeck.BASE_DIR
    quarterdeck.PROJECT_ROOT = tmp_path
    quarterdeck.BASE_DIR = tmp_path / "QuarterDeck"

    try:
        config: dict = {
            "sources": [{"glob": "docs/*.md", "section": "project_pages", "type": "markdown"}],
            "items": [],
        }
        quarterdeck._expand_sources(config)
        ids = [item["id"] for item in config["items"]]
        assert "guide" in ids
        item = next(i for i in config["items"] if i["id"] == "guide")
        assert item["section"] == "project_pages"
        assert item["type"] == "markdown"
    finally:
        quarterdeck.PROJECT_ROOT = project_root_orig
        quarterdeck.BASE_DIR = base_dir_orig


def test_expand_sources_resolves_view_path_for_each_file(tmp_path):
    quarterdeck = _load_quarterdeck()
    manuscript = tmp_path / "manuscript"
    manuscript.mkdir()
    (manuscript / "01.1.md").touch()
    (manuscript / "01.2.md").touch()
    config = {"sources": [{"glob": "manuscript/*.md", "type": "editable_markdown",
                           "view_path": "../reports/chapters/{stem}.md"}]}

    quarterdeck._expand_sources(config, project_root=tmp_path, base_dir=tmp_path / "QuarterDeck")

    assert [(item["path"], item["view_path"]) for item in config["items"]] == [
        ("../manuscript/01.1.md", "../reports/chapters/01.1.md"),
        ("../manuscript/01.2.md", "../reports/chapters/01.2.md"),
    ]


def test_expand_sources_skips_files_covered_by_explicit_items(tmp_path):
    quarterdeck = _load_quarterdeck()
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "SPEC.md").write_text("# Spec", encoding="utf-8")

    base_dir = tmp_path / "QuarterDeck"
    quarterdeck.PROJECT_ROOT = tmp_path
    quarterdeck.BASE_DIR = base_dir

    try:
        config: dict = {
            "sources": [{"glob": "docs/*.md", "section": "project_pages", "type": "markdown"}],
            "items": [
                {
                    "id": "master_blueprint",
                    "label": "Master Blueprint",
                    "section": "core",
                    "type": "markdown",
                    "path": "../docs/SPEC.md",
                }
            ],
        }
        quarterdeck._expand_sources(config)
        ids = [item["id"] for item in config["items"]]
        assert ids == ["master_blueprint"], (
            "source must not duplicate a path covered by an explicit item"
        )
    finally:
        quarterdeck.PROJECT_ROOT = tmp_path.parent
        quarterdeck.BASE_DIR = tmp_path.parent / "QuarterDeck"


def test_expand_sources_keeps_discovery_items_last_when_rule_sets_order(tmp_path):
    quarterdeck = _load_quarterdeck()
    q_dir = tmp_path / "QuarterDeck" / "questionnaires"
    q_dir.mkdir(parents=True)
    (q_dir / "discovery-stack.json").write_text(_discovery_json(), encoding="utf-8")

    project_root_orig = quarterdeck.PROJECT_ROOT
    base_dir_orig = quarterdeck.BASE_DIR
    quarterdeck.PROJECT_ROOT = tmp_path
    quarterdeck.BASE_DIR = tmp_path / "QuarterDeck"

    try:
        config: dict = {
            "sources": [
                {
                    "glob": "QuarterDeck/questionnaires/discovery-*.json",
                    "section": "analyze",
                    "type": "questionnaire",
                    "template": "discovery",
                    "order": 99,
                }
            ],
            "items": [
                {
                    "id": "analysis",
                    "label": "Analysis",
                    "section": "analyze",
                    "type": "markdown",
                    "path": "../ANALYSIS.md",
                    "order": 4,
                }
            ],
        }
        quarterdeck._expand_sources(config)
        generated = next(item for item in config["items"] if item["id"] == "discovery_stack")
        assert generated["order"] == 99
    finally:
        quarterdeck.PROJECT_ROOT = project_root_orig
        quarterdeck.BASE_DIR = base_dir_orig


# ── navigation controls ───────────────────────────────────────────────────────


def test_nav_has_no_archive_controls(monkeypatch):
    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(
        quarterdeck,
        "CONFIG",
        {
            "sections": [{"id": "docs", "label": "Docs"}],
            "items": [{"id": "spec", "section": "docs", "type": "markdown", "path": "x.md"}],
        },
    )
    monkeypatch.setattr(quarterdeck, "CONFIG_ERROR", None)
    monkeypatch.setattr(quarterdeck, "_item_file_exists", lambda _item: True)

    rendered = quarterdeck.render_nav()

    assert "arc-btn" not in rendered
    assert "archiveToggle" not in rendered
    assert not hasattr(quarterdeck, "api_archive_item")
    assert not hasattr(quarterdeck, "api_unarchive_item")


# ── Spike questionnaire template ──────────────────────────────────────────────


def _discovery_json(**overrides) -> str:
    data = {
        "id": "discovery-intent",
        "title": "Discovery: Intent",
        "purpose": "What does this product do?",
        "questions": [
            {
                "id": "primary_goal",
                "label": "Primary Goal",
                "prompt": "In one sentence, what must this product do?",
                "input": "textarea",
            }
        ],
    }
    data.update(overrides)
    return json.dumps(data, indent=2)


def _discovery_item() -> dict:
    return {
        "id": "discovery_intent",
        "label": "Discovery: Intent",
        "section": "analyze",
        "type": "questionnaire",
        "template": "discovery",
        "path": "questionnaires/discovery-intent.json",
    }


def test_spike_questionnaire_is_buttonless_with_autosave(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    discovery_file = tmp_path / "discovery-intent.json"
    discovery_file.write_text(
        _discovery_json(additional_notes="<Clarification>"),
        encoding="utf-8",
    )
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _: discovery_file)

    rendered = quarterdeck.render_questionnaire(_discovery_item())

    # The two nonsensical resolution buttons are gone.
    assert "Implement as Story" not in rendered
    assert "Commander Implements" not in rendered
    assert "Save Answers" not in rendered
    assert "<button" not in rendered
    # A buttonless discovery form that autosaves remains.
    assert "data-template='discovery'" in rendered
    assert "save automatically" in rendered
    assert "q-save-status" in rendered
    assert rendered.index("Primary Goal") < rendered.index("Additional Notes")
    assert "name='__additional_notes' data-optional" in rendered
    assert "&lt;Clarification&gt;" in rendered


def test_spike_questionnaire_done_still_renders_editable_form(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    discovery_file = tmp_path / "discovery-intent.json"
    discovery_file.write_text(_discovery_json(state="answered"), encoding="utf-8")
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _: discovery_file)

    rendered = quarterdeck.render_questionnaire(_discovery_item())

    # No resolution label / buttons; a done discovery stays editable and shows the done mark.
    assert "Implement as Story" not in rendered
    assert "<form data-questionnaire=" in rendered
    assert "q-done-mark" in rendered


def test_non_spike_questionnaire_is_also_buttonless(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    q_file = tmp_path / "q.json"
    q_file.write_text(
        json.dumps({"id": "q1", "title": "Q", "purpose": "p", "questions": []}),
        encoding="utf-8",
    )
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _: q_file)

    item = {
        "id": "q1",
        "label": "Q",
        "section": "analyze",
        "type": "questionnaire",
        "path": "q.json",
    }
    rendered = quarterdeck.render_questionnaire(item)

    assert "Save Answers" not in rendered
    assert "<button" not in rendered


def test_editable_markdown_renders_configured_help_and_prompt_text(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(quarterdeck, "BASE_DIR", tmp_path / "QuarterDeck")
    monkeypatch.setattr(quarterdeck, "PROJECT_ROOT", tmp_path)
    (tmp_path / "ANALYZE_COMPASS.md").write_text("# Analyze Compass\n", encoding="utf-8")

    rendered = quarterdeck.render_editable_markdown({
        "id": "analyze_compass",
        "type": "editable_markdown",
        "path": "../ANALYZE_COMPASS.md",
        "help_text": "Injected into every analyze run.",
        "prompt_text": "Short steering only.",
    })

    assert "Injected into every analyze run." in rendered
    assert "<h1>Analyze Compass</h1>" not in rendered
    assert "Prompt Text." not in rendered
    assert "Short steering only." not in rendered


def test_writeback_questionnaire_writes_resolution(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    discovery_file = tmp_path / "discovery-intent.json"
    discovery_file.write_text(_discovery_json(), encoding="utf-8")

    item = {
        "id": "discovery_intent",
        "type": "questionnaire",
        "path": str(discovery_file.relative_to(tmp_path)),
    }
    monkeypatch.setattr(quarterdeck, "items", lambda: [item])
    monkeypatch.setattr(quarterdeck, "BASE_DIR", tmp_path)

    quarterdeck._writeback_questionnaire(
        "questionnaire.discovery-intent",
        "promoted",
        {
            "primary_goal": "Build a ship.",
            "__additional_notes": "The question assumes a new build; this is a refit.",
            "resolution": "promoted",
        },
    )

    written = json.loads(discovery_file.read_text(encoding="utf-8"))
    assert written["state"] == "promoted"
    assert written["resolution"] == "promoted"
    assert written["questions"][0]["answer"] == "Build a ship."
    assert written["additional_notes"] == "The question assumes a new build; this is a refit."


def test_optional_questionnaire_notes_do_not_prevent_answered_state(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    discovery_file = tmp_path / "discovery-intent.json"
    discovery_file.write_text(_discovery_json(), encoding="utf-8")

    item = {
        "id": "discovery_intent",
        "type": "questionnaire",
        "path": str(discovery_file.relative_to(tmp_path)),
    }
    monkeypatch.setattr(quarterdeck, "items", lambda: [item])
    monkeypatch.setattr(quarterdeck, "BASE_DIR", tmp_path)

    quarterdeck._writeback_questionnaire(
        "questionnaire.discovery-intent",
        "answered",
        {"primary_goal": "Build a ship.", "__additional_notes": ""},
    )

    written = json.loads(discovery_file.read_text(encoding="utf-8"))
    assert written["state"] == "answered"
    assert written["additional_notes"] == ""


def test_answered_discovery_stays_in_analyze_section(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    q_dir = tmp_path / "QuarterDeck" / "questionnaires"
    q_dir.mkdir(parents=True)
    discovery_file = q_dir / "discovery-guardrails.json"
    discovery_file.write_text(
        _discovery_json(id="discovery-guardrails", title="Discovery: Guardrails"), encoding="utf-8"
    )
    item = {
        "id": "discovery_guardrails",
        "label": "Discovery: Guardrails",
        "section": "analyze",
        "type": "questionnaire",
        "template": "discovery",
        "path": "questionnaires/discovery-guardrails.json",
    }
    monkeypatch.setattr(quarterdeck, "BASE_DIR", tmp_path / "QuarterDeck")
    monkeypatch.setattr(
        quarterdeck,
        "CONFIG",
        {
            "sections": [
                {"id": "analyze", "label": "Analyze", "dot": "#0d9488"},
            ],
            "items": [item],
        },
    )
    monkeypatch.setattr(quarterdeck, "CONFIG_ERROR", None)

    assert [section["id"] for section in quarterdeck.nav_model()] == ["analyze"]

    quarterdeck.api_set_state(
        "questionnaire.discovery-guardrails",
        quarterdeck.StateUpdate(
            document_id="discovery-guardrails",
            state="answered",
            payload={"primary_goal": "Keep generated work inside the guardrails."},
        ),
    )

    # Answering does not archive; the item stays in Analyze and shows as done.
    assert [section["id"] for section in quarterdeck.nav_model()] == ["analyze"]
    rendered = quarterdeck.render_nav()
    assert "data-sec='analyze'" in rendered
    assert "data-item='discovery_guardrails'" in rendered
    assert "ns-done" in rendered


def _write_target_console(target_dir: Path, name: str) -> None:
    quarterdeck_dir = target_dir / "QuarterDeck"
    (quarterdeck_dir / "pages").mkdir(parents=True, exist_ok=True)
    (quarterdeck_dir / "pages" / "help.html").write_text(
        f"<p>{name} help</p>",
        encoding="utf-8",
    )
    (quarterdeck_dir / "pages" / "overview.md").write_text(
        f"# {name} Commanders Chair\n\nStatus.\n",
        encoding="utf-8",
    )
    (quarterdeck_dir / "console.yaml").write_text(
        "\n".join([
            "console:",
            f"  name: {name} QuarterDeck",
            "  default_item: commanders_chair",
            "  app_help_file_location: pages/help.html",
            "project:",
            f"  id: {name.lower()}",
            f"  name: {name}",
            '  description: "Workspace target"',
            f"  copyright: Copyright (c) 2026 {name} Studio. All rights reserved.",
            "sections:",
            '  - { id: core, label: "Core", dot: "#0d9488", pinned: true }',
            "items:",
            '  - { id: commanders_chair, label: "Commanders Chair", section: core, type: markdown, path: pages/overview.md }',
            "",
        ]),
        encoding="utf-8",
    )


def _configure_quarterdeck_workspace(quarterdeck, monkeypatch, tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    alpha = workspace / "targets" / "Alpha"
    beta = workspace / "targets" / "Beta"
    _write_target_console(alpha, "Alpha")
    _write_target_console(beta, "Beta")

    monkeypatch.setattr(quarterdeck, "WORKSPACE_ROOT", workspace)
    monkeypatch.setattr(quarterdeck, "PROJECT_ROOT", alpha)
    monkeypatch.setattr(quarterdeck, "BASE_DIR", alpha / "QuarterDeck")
    monkeypatch.setattr(quarterdeck, "CONFIG_PATH", alpha / "QuarterDeck" / "console.yaml")
    quarterdeck.CONFIG, quarterdeck.CONFIG_ERROR = quarterdeck.load_config(
        base_dir=quarterdeck.BASE_DIR,
        project_root=quarterdeck.PROJECT_ROOT,
        config_path=quarterdeck.CONFIG_PATH,
    )
    return workspace


class _RequestStub:
    def __init__(self, cookies=None, query_params=None):
        self.cookies = cookies or {}
        self.query_params = query_params or {}


def test_nav_renders_bottom_target_switcher(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    _configure_quarterdeck_workspace(quarterdeck, monkeypatch, tmp_path)

    rendered = quarterdeck.api_nav(_RequestStub())["html"]
    assert "fleet-btn" in rendered
    assert "fleet-popout" in rendered
    assert "Targets" not in rendered
    assert "/switch-target/Alpha" in rendered
    assert "/switch-target/Beta" in rendered
    assert "fleet-card active" in rendered
    assert ">Alpha</span>" in rendered
    assert ">Beta</span>" in rendered
    assert "Workspace target" not in rendered
    assert "<span class='section-label'>Alpha</span>" in rendered
    assert "collapse-arrow" not in rendered


def test_render_nav_renames_implement_flag_to_build(monkeypatch):
    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(
        quarterdeck,
        "CONFIG",
        {
            "sections": [
                {"id": "plan", "label": "Implement", "dot": "#2563eb"},
            ],
            "items": [
                {
                    "id": "plan",
                    "label": "Plan",
                    "section": "plan",
                    "type": "markdown",
                    "path": "plan.md",
                },
            ],
        },
    )
    monkeypatch.setattr(quarterdeck, "CONFIG_ERROR", None)
    monkeypatch.setattr(quarterdeck, "_item_file_exists", lambda _item: True)

    rendered = quarterdeck.render_nav()

    assert "BUILD" in rendered
    assert "IMPLEMENT" not in rendered
    assert "sec-flag" in rendered
    assert "onclick='toggleSection" not in rendered
    assert "collapse-arrow" not in rendered


def test_render_nav_phase_headers_show_target_flag_and_right_phase(monkeypatch):
    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(quarterdeck, "PROJECT_ROOT", Path("/tmp/workspace/targets/stim"))
    monkeypatch.setattr(
        quarterdeck,
        "CONFIG",
        {
            "sections": [
                {"id": "setup", "label": "Setup", "dot": "#64748b", "pinned": True},
                {"id": "analyze", "label": "Analysis", "dot": "#0d9488", "pinned": True},
                {"id": "plan", "label": "Implement", "dot": "#2563eb"},
            ],
            "items": [
                {
                    "id": "commanders_chair",
                    "label": "Commanders Chair",
                    "section": "setup",
                    "type": "markdown",
                    "path": "overview.md",
                },
                {
                    "id": "analysis",
                    "label": "Analysis",
                    "section": "analyze",
                    "type": "markdown",
                    "path": "analysis.md",
                },
                {
                    "id": "board",
                    "label": "Kanban Board",
                    "section": "plan",
                    "type": "kanban",
                    "path": "../MANIFEST.md",
                },
            ],
        },
    )
    monkeypatch.setattr(quarterdeck, "CONFIG_ERROR", None)
    monkeypatch.setattr(quarterdeck, "_item_file_exists", lambda _item: True)

    rendered = quarterdeck.render_nav()

    assert "section-head-phase" in rendered
    assert "<span class='section-target-name'>STIM</span>" in rendered
    assert "<span class='section-phase-name'>SETUP</span>" in rendered
    assert "<span class='section-phase-name'>ANALYSIS</span>" in rendered
    assert "<span class='section-phase-name'>BUILD</span>" in rendered
    assert "data-sec='plan'" in rendered


def test_nav_moves_legacy_plan_compass_to_analysis_after_analyze(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    target_dir = tmp_path / "Example"
    target_dir.mkdir()
    (target_dir / "ANALYSIS.md").write_text("# Analysis\n", encoding="utf-8")
    (target_dir / "PLAN_COMPASS.md").write_text("# Plan Compass\n", encoding="utf-8")
    monkeypatch.setattr(quarterdeck, "PROJECT_ROOT", target_dir)
    monkeypatch.setattr(
        quarterdeck,
        "CONFIG",
        {
            "sections": [
                {"id": "analyze", "label": "Analysis"},
                {"id": "implement", "label": "Implement"},
            ],
            "items": [
                {
                    "id": "plan_compass",
                    "label": "Plan Compass",
                    "section": "implement",
                    "type": "editable_markdown",
                    "path": "../PLAN_COMPASS.md",
                },
            ],
        },
    )
    monkeypatch.setattr(quarterdeck, "CONFIG_ERROR", None)
    monkeypatch.setattr(quarterdeck, "_item_file_exists", lambda _item: True)

    sections = {section["id"]: section for section in quarterdeck.nav_model()}

    assert [item["id"] for item in sections["analyze"]["items"]] == ["plan_compass"]
    assert sections["implement"]["label"] == "Build"
    assert sections["implement"]["items"] == []


def test_render_nav_includes_build_compass_item_flag(monkeypatch):
    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(
        quarterdeck,
        "CONFIG",
        {
            "sections": [
                {"id": "core", "label": "Core", "dot": "#0d9488", "pinned": True},
            ],
            "items": [
                {
                    "id": "build_compass",
                    "label": "Build Compass",
                    "section": "core",
                    "type": "compass",
                    "path": "../MANIFEST.md",
                }
            ],
        },
    )
    monkeypatch.setattr(quarterdeck, "CONFIG_ERROR", None)
    monkeypatch.setattr(quarterdeck, "_item_file_exists", lambda _item: True)

    rendered = quarterdeck.render_nav()

    assert "MANIFEST" in rendered
    assert "Build Compass" not in rendered
    assert 'class="item-flag"' in rendered or "class='item-flag'" in rendered


def test_switch_target_sets_cookie_and_changes_active_context(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    _configure_quarterdeck_workspace(quarterdeck, monkeypatch, tmp_path)

    response = quarterdeck.switch_target("Beta", _RequestStub())

    assert response.status_code == 303
    assert response.headers["location"] == "/?item=commanders_chair"
    assert "quarterdeck_target=Beta" in response.headers["set-cookie"]

    config = quarterdeck.api_config(_RequestStub({"quarterdeck_target": "Beta"}))
    assert config["project"]["name"] == "Beta"


def test_commanders_chair_uses_single_navigation_surface(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    _configure_quarterdeck_workspace(quarterdeck, monkeypatch, tmp_path)

    response = quarterdeck.api_document(
        "commanders_chair", _RequestStub({"quarterdeck_target": "Beta"})
    )
    html = response["html"]
    assert "commanders_chair.html" not in html
    assert "ph-title-row" not in html
    assert "Viewing Target" not in html
    assert "target-panel" not in html
    assert "/switch-target/Beta" not in html


def test_commanders_chair_template_has_no_logs_tab():
    template = (
        Path(__file__).parents[1] / "QuarterDeck" / "templates" / "commanders_chair.html"
    ).read_text(encoding="utf-8")

    assert 'data-chair-tab="logs"' not in template
    assert 'id="chair-logs"' not in template
    assert 'data-chair-tab="history"' in template


def test_commanders_chair_history_phase_uses_only_real_subcommands():
    quarterdeck = _load_quarterdeck()

    assert quarterdeck._history_phase("drydock build Beta") == "build"
    assert quarterdeck._history_phase("drydock build status Beta") == "build status"
    assert quarterdeck._history_phase("drydock --debug score release Beta") == "score release"


def test_commanders_chair_history_is_live_filtered_and_newest_first(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    workspace = _configure_quarterdeck_workspace(quarterdeck, monkeypatch, tmp_path)
    logs = workspace / "logs"
    logs.mkdir()
    history = logs / "history.jsonl"
    history.write_text(
        "\n".join([
            json.dumps({
                "command": "drydock analyze Beta",
                "time": "2026-07-20 10:00",
                "target": "Beta",
                "return_code": 0,
            }),
            json.dumps({
                "command": "drydock build Alpha",
                "time": "2026-07-21 10:00",
                "target": "Alpha",
                "return_code": 0,
            }),
            json.dumps({
                "command": "drydock plan Beta",
                "time": "2026-07-22 10:00",
                "target": "Beta",
                "return_code": 1,
            }),
        ])
        + "\n",
        encoding="utf-8",
    )

    first = quarterdeck.api_chair_history(_RequestStub({"quarterdeck_target": "Beta"}))
    assert "drydock build Alpha" not in first
    assert first.index("run-phase'>plan</span>") < first.index("run-phase'>analyze</span>")
    assert "Failed · 1" in first
    assert "run-history-table" in first
    assert "Date / Time" in first
    assert "run-status-success" in first
    assert "run-status-failed" in first
    assert "run-phase'>plan</span>" in first
    assert "run-command-tool'>drydock</span> plan Beta" in first
    assert "read live from logs/history.jsonl" in first

    with history.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps({
                "command": "drydock build Beta",
                "time": "2026-07-23 10:00",
                "target": "Beta",
                "return_code": 0,
            })
            + "\n"
        )
    refreshed = quarterdeck.api_chair_history(_RequestStub({"quarterdeck_target": "Beta"}))
    assert refreshed.index("run-phase'>build</span>") < refreshed.index("run-phase'>plan</span>")


def test_commanders_chair_template_exposes_the_llm_usage_tab():
    template = (
        Path(__file__).parents[1] / "QuarterDeck" / "templates" / "commanders_chair.html"
    ).read_text(encoding="utf-8")

    assert 'data-chair-tab="llm">LLM Usage</button>' in template
    assert 'id="chair-llm"' in template
    assert '["overview", "build", "history", "llm"]' in template


def test_commanders_chair_llm_usage_is_live_target_scoped_and_normalized(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    workspace = _configure_quarterdeck_workspace(quarterdeck, monkeypatch, tmp_path)
    logs = workspace / "logs"
    logs.mkdir()
    raw = logs / "beta.raw.jsonl"
    raw.write_text(
        json.dumps({"type": "item.completed", "item": {"type": "command_execution"}}) + "\n",
        encoding="utf-8",
    )
    records = logs / "llm.jsonl"

    def record(target, command, llm, model, started, stats, artifacts=None, returncode=0):
        return json.dumps({
            "execution_id": f"{target}-{command}",
            "status": "succeeded" if returncode == 0 else "failed",
            "started_at": started,
            "completed_at": started,
            "job": {
                "command_name": command,
                "llm": llm,
                "model": model,
                "target": target,
                "parameters": {},
            },
            "prompt": {"bytes": 4000, "total_tokens_estimate": 1000},
            "artifacts": artifacts or {},
            "result": {
                "returncode": returncode,
                "stats": stats,
                "error": None,
                "timed_out": False,
            },
        })

    records.write_text(
        "\n".join([
            record(
                "Alpha",
                "build",
                "codex",
                "gpt-5.6-luna",
                "2026-07-24T10:00:00.000Z",
                {"input_tokens": 999_999, "cached_input_tokens": 0, "output_tokens": 1},
            ),
            record(
                "Beta",
                "analyze",
                "codex",
                "gpt-5.6-luna",
                "2026-07-24T11:00:00.000Z",
                {
                    "input_tokens": 1000,
                    "cached_input_tokens": 900,
                    "output_tokens": 50,
                    "elapsed_ms": 12_000,
                },
                artifacts={"raw": str(raw)},
            ),
            record(
                "Beta",
                "build",
                "claude",
                "opus",
                "2026-07-24T12:00:00.000Z",
                {"input_tokens": 4, "cached_input_tokens": 900, "output_tokens": 10},
                returncode=1,
            ),
        ])
        + "\n",
        encoding="utf-8",
    )

    rendered = quarterdeck.api_chair_llm(_RequestStub({"quarterdeck_target": "Beta"}))

    assert "2 LLM execution(s) for Beta" in rendered
    assert "read live from logs/llm.jsonl" in rendered
    assert "999,999" not in rendered  # Alpha's run belongs to another Target
    assert rendered.index("run-phase'>build</span>") < rendered.index("run-phase'>analyze</span>")
    assert "claude · opus" in rendered
    assert "run-status-failed" in rendered
    assert ">904<" in rendered  # Claude cache reads are added to its reported input
    assert ">100<" in rendered  # Codex fresh input is reported input minus cache reads
    assert "Est. prompt" in rendered
    assert "assembled prompt text only" in rendered

    with records.open("a", encoding="utf-8") as handle:
        handle.write(
            record(
                "Beta",
                "plan",
                "codex",
                "gpt-5.6-luna",
                "2026-07-24T13:00:00.000Z",
                {"input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 5},
            )
            + "\n"
        )
    refreshed = quarterdeck.api_chair_llm(_RequestStub({"quarterdeck_target": "Beta"}))
    assert "3 LLM execution(s) for Beta" in refreshed
    assert refreshed.index("run-phase'>plan</span>") < refreshed.index("run-phase'>build</span>")


def test_commanders_chair_llm_usage_reports_an_absent_log(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    _configure_quarterdeck_workspace(quarterdeck, monkeypatch, tmp_path)

    rendered = quarterdeck.api_chair_llm(_RequestStub({"quarterdeck_target": "Beta"}))

    assert "No LLM execution evidence found." in rendered


def test_index_uses_project_title_copyright_and_help_button(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    _configure_quarterdeck_workspace(quarterdeck, monkeypatch, tmp_path)

    html = quarterdeck.index(_RequestStub({"quarterdeck_target": "Beta"}))

    assert "<title>Beta</title>" in html
    assert (
        '<a class="brand" href="/" title="Drydock"><img src="/logo.png" alt="Drydock"></a>' in html
        or "<header><strong>Drydock</strong>" in html
    )
    assert "Workspace target" not in html
    assert "Copyright (c) 2026 Beta Studio. All rights reserved." in html
    assert 'Web Cloud Studio <span class="flyout">↗</span>' in html
    assert 'Help <span class="flyout">↗</span>' in html
    assert 'href="https://webcloudstudio.net"' in html
    assert (
        'href="https://webcloudstudio.com/project-docs/drydock/Drydock_Specification.html"' in html
    )
    assert '<link rel="icon" href="/favicon.svg" type="image/svg+xml">' in html
    assert '<link rel="alternate icon" href="/favicon.ico" type="image/svg+xml">' in html


def test_favicon_serves_the_green_nautical_asset():
    quarterdeck = _load_quarterdeck()

    response = quarterdeck.favicon()

    assert response.media_type == "image/svg+xml"
    assert response.path.name == "favicon.svg"
    assert response.path.read_text(encoding="utf-8").startswith("<svg")


def test_target_identity_uses_slug_not_project_name(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    workspace = _configure_quarterdeck_workspace(quarterdeck, monkeypatch, tmp_path)

    stim_console = workspace / "targets" / "stim" / "QuarterDeck"
    stim_console.mkdir(parents=True, exist_ok=True)
    (stim_console / "pages").mkdir(parents=True, exist_ok=True)
    (stim_console / "pages" / "help.html").write_text("<p>stim help</p>", encoding="utf-8")
    (stim_console / "commanders_chair.html").write_text("<h1>stim</h1>", encoding="utf-8")
    (stim_console / "console.yaml").write_text(
        "\n".join([
            "console:",
            "  name: Secure Team Inventory Matrix QuarterDeck",
            "  default_item: commanders_chair",
            "  app_help_file_location: pages/help.html",
            "project:",
            "  id: stim",
            "  name: Secure Team Inventory Matrix",
            '  description: "Target description"',
            "  copyright: Copyright (c) 2026 Stim Studio. All rights reserved.",
            "sections:",
            '  - { id: core, label: "Core", dot: "#0d9488", pinned: true }',
            "items:",
            '  - { id: commanders_chair, label: "Commanders Chair", section: core, type: document, path_html: commanders_chair.html }',
            "",
        ]),
        encoding="utf-8",
    )

    nav_html = quarterdeck.api_nav(_RequestStub({"quarterdeck_target": "stim"}))["html"]
    index_html = quarterdeck.index(_RequestStub({"quarterdeck_target": "stim"}))

    assert "/switch-target/stim" in nav_html
    assert ">stim</span>" in nav_html
    assert "Secure Team Inventory Matrix" not in nav_html
    assert "<title>stim</title>" in index_html
    assert "Secure Team Inventory Matrix" not in index_html


def test_index_respects_requested_item_query_parameter(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    _configure_quarterdeck_workspace(quarterdeck, monkeypatch, tmp_path)

    request = _RequestStub({"quarterdeck_target": "Beta"})
    request.query_params = {"item": "commanders_chair"}

    html = quarterdeck.index(request)

    assert "new URLSearchParams(window.location.search).get('item')" in html
    assert "localStorage.getItem(lastItemKey)" in html


def test_render_refit_reports_only_changed_not_never_applied(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    target = tmp_path / "targets" / "Alpha"
    blueprint = target / "blueprint"
    blueprint.mkdir(parents=True)
    (blueprint / "APPLIED.md").write_text("applied content\n", encoding="utf-8")
    (blueprint / "TOUCHED.md").write_text("edited after apply\n", encoding="utf-8")
    (blueprint / "NEW.md").write_text("never applied\n", encoding="utf-8")
    import hashlib

    applied_hash = hashlib.sha256(b"applied content\n").hexdigest()
    stale_hash = hashlib.sha256(b"original content\n").hexdigest()
    (target / "MANIFEST.md").write_text(
        "# MANIFEST: Alpha\n\n"
        "applied_specs: |\n"
        f"  APPLIED.md sha256={applied_hash} commit=- applied_by=x applied_at=now\n"
        f"  TOUCHED.md sha256={stale_hash} commit=- applied_by=x applied_at=now\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(quarterdeck, "PROJECT_ROOT", target)

    out = quarterdeck.render_refit({"id": "refit_status", "type": "refit"})

    assert "drydock refit" in out
    # Never-applied blueprints are build items, not refit items.
    assert "NEW.md" not in out
    # Only the drifted (previously applied, now changed) blueprint is reported.
    assert "TOUCHED.md" in out
    assert "APPLIED.md" not in out
    assert "1 item adrift" in out


def test_render_refit_reports_change_tickets(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    target = tmp_path / "targets" / "Alpha"
    blueprint = target / "blueprint"
    changes = blueprint / "changes"
    changes.mkdir(parents=True)
    (blueprint / "APPLIED.md").write_text("applied content\n", encoding="utf-8")
    (changes / "TICKET-001-Fix.md").write_text("Amends: APPLIED.md\n", encoding="utf-8")
    import hashlib

    applied_hash = hashlib.sha256(b"applied content\n").hexdigest()
    (target / "MANIFEST.md").write_text(
        f"applied_specs: |\n  APPLIED.md sha256={applied_hash} commit=-\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(quarterdeck, "PROJECT_ROOT", target)

    out = quarterdeck.render_refit({"id": "refit_status", "type": "refit"})

    assert "TICKET-001-Fix.md" in out
    assert "blueprint/changes/TICKET-001-Fix.md" in out
    assert "1 item adrift" in out
    assert "steady as she goes" not in out


def test_render_refit_all_applied_is_clear(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    target = tmp_path / "targets" / "Alpha"
    blueprint = target / "blueprint"
    blueprint.mkdir(parents=True)
    (blueprint / "APPLIED.md").write_text("applied content\n", encoding="utf-8")
    import hashlib

    applied_hash = hashlib.sha256(b"applied content\n").hexdigest()
    (target / "MANIFEST.md").write_text(
        f"applied_specs: |\n  APPLIED.md sha256={applied_hash} commit=-\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(quarterdeck, "PROJECT_ROOT", target)

    out = quarterdeck.render_refit({"id": "refit_status", "type": "refit"})

    assert "steady as she goes" in out
    assert "drydock refit" not in out


def test_render_refit_never_built_target_is_clear(tmp_path, monkeypatch):
    # A drafted-but-never-built target has an empty applied_specs registry and
    # many pending blueprints. Nothing has been applied, so nothing is adrift.
    quarterdeck = _load_quarterdeck()
    target = tmp_path / "targets" / "Alpha"
    blueprint = target / "blueprint"
    blueprint.mkdir(parents=True)
    for name in ("A.md", "B.md", "C.md"):
        (blueprint / name).write_text(f"{name} content\n", encoding="utf-8")
    (target / "MANIFEST.md").write_text(
        "# MANIFEST: Alpha\nstate: draft\napplied_specs: |\n\n## feature 1\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(quarterdeck, "PROJECT_ROOT", target)

    out = quarterdeck.render_refit({"id": "refit_status", "type": "refit"})

    assert "steady as she goes" in out
    assert "A.md" not in out
    assert "drydock refit" not in out


def test_render_step_files_badges_compact_and_duplicate(tmp_path):
    from hashlib import sha256

    from drydock.build import StepRoots, assemble_step, group_duplicate_flags
    from drydock.build_plan import parse_build_plan

    quarterdeck = _load_quarterdeck()

    target = tmp_path / "target"
    blueprint = target / "blueprint"
    stack = tmp_path / "rigging" / "stack"
    rigging = tmp_path / "rigging"
    for d in (blueprint, stack, rigging):
        d.mkdir(parents=True, exist_ok=True)
    (target / "COMPASS.md").write_text("compass" * 10, encoding="utf-8")
    (blueprint / "FEATURE-A.md").write_text("feature-a" * 100, encoding="utf-8")
    feature_b = ("feature-b" * 100).encode()
    (blueprint / "FEATURE-B.md").write_bytes(feature_b)
    (blueprint / "FEATURE-B_compact.md").write_text(
        f"<!-- Compacted from FEATURE-B.md sha256={sha256(feature_b).hexdigest()} "
        "on 2026-07-27 by test -->\n" + ("b-compact" * 10),
        encoding="utf-8",
    )
    roots = StepRoots(
        target_dir=target, blueprint_dir=blueprint, stack_dir=stack, rigging_dir=rigging
    )
    manifest = tmp_path / "MANIFEST.md"
    manifest.write_text(
        """# MANIFEST: Demo
state: approved

## story 1: One
id: s1
implements: FEATURE-A.md
context: FEATURE-B.md
state: pending

## story 2: Two
id: s2
implements: FEATURE-A.md
context: FEATURE-B.md
state: pending
""",
        encoding="utf-8",
    )
    plan = parse_build_plan(manifest)
    steps = (
        assemble_step(plan.by_id()["s1"], roots),
        assemble_step(plan.by_id()["s2"], roots),
    )
    flags = group_duplicate_flags(steps)

    first = quarterdeck._render_step_files(steps[0], flags[0])
    second = quarterdeck._render_step_files(steps[1], flags[1])

    # context FEATURE-B substitutes its compact sibling in both steps
    assert "FEATURE-B_compact.md" in first
    assert "cmp-badge-compact" in first
    # first occurrence is not a duplicate
    assert "cmp-badge-dup" not in first
    # second step repeats every file — duplicate badges appear
    assert "cmp-badge-dup" in second


def test_target_scoped_responses_are_never_browser_cached():
    """A cached iframe response must not survive a target switch.

    ``/raw/<item>`` is the same URL for every Target; only the cookie differs.
    Heuristic caching of that response is what lets one Target's Commanders
    Chair — including its BIG ERRORS banner — appear under another Target.
    """
    import asyncio

    from fastapi.responses import HTMLResponse

    quarterdeck = _load_quarterdeck()

    async def call(path: str) -> dict[str, str]:
        request = SimpleNamespace(url=SimpleNamespace(path=path))

        async def call_next(_request):
            return HTMLResponse("<p>ok</p>")

        response = await quarterdeck._no_store_target_scoped_responses(request, call_next)
        return dict(response.headers)

    headers = asyncio.run(call("/raw/commanders_chair"))
    assert headers["cache-control"] == "no-store, must-revalidate"
    assert headers["vary"] == "Cookie"

    # The logo is target-independent and stays cacheable.
    assert "cache-control" not in asyncio.run(call("/logo.png"))


def test_document_iframe_url_is_target_qualified(tmp_path, monkeypatch):
    """Two Targets must never share a raw-document URL.

    The Commanders Chair is embedded as an iframe. When both Targets point at
    ``/raw/commanders_chair?variant=html`` a browser cache can satisfy one
    Target's iframe from the other Target's cached response.
    """
    quarterdeck = _load_quarterdeck()
    workspace = _configure_quarterdeck_workspace(quarterdeck, monkeypatch, tmp_path)
    item = {
        "id": "commanders_chair",
        "label": "Commanders Chair",
        "type": "document",
        "path_html": "commanders_chair.html",
    }

    urls = {}
    for name in ("Alpha", "Beta"):
        chair = workspace / "targets" / name / "QuarterDeck" / "commanders_chair.html"
        chair.write_text(f"<p>{name}</p>", encoding="utf-8")
        with quarterdeck._request_context(_RequestStub({"quarterdeck_target": name})):
            urls[name] = quarterdeck.render_document_item(item)

    assert "target=Alpha" in urls["Alpha"]
    assert "target=Beta" in urls["Beta"]
    assert urls["Alpha"] != urls["Beta"]


def test_explicit_target_query_parameter_overrides_the_cookie(tmp_path, monkeypatch):
    """A subresource carrying ?target= resolves against that Target, not the cookie."""
    quarterdeck = _load_quarterdeck()
    _configure_quarterdeck_workspace(quarterdeck, monkeypatch, tmp_path)

    request = _RequestStub({"quarterdeck_target": "Alpha"}, {"target": "Beta"})
    with quarterdeck._request_context(request):
        assert quarterdeck._current_active_target() == "Beta"


# --- Build Report pane -------------------------------------------------------
#
# The pane reads the target's evidence files and logs/llm.jsonl on every request. It is
# withheld while a build is running: a partial report invites conclusions from blocks that
# have not been graded, and the evidence it reads is what the running build is rewriting.

_BUILD_EVIDENCE = """# Evidence: Block Parsing (feature-block-parsing)

- block type: feature
- date: 2026-07-29
- resulting state: closed/verified
- story points (combined assembled cost): 100
- execution id: exec-one

## Post-build programmatic acceptance
- PASS: block-basics (FEATURE-Block-Basics.md)
- PASS: block-code (FEATURE-Block-Code.md)
"""

_REPAIRED_EVIDENCE = """# Evidence: Inline Parsing (feature-inline-parsing)

- block type: feature
- date: 2026-07-29
- resulting state: closed/failed
- execution id: exec-three

## Post-build programmatic acceptance
- PASS: inline-emphasis (FEATURE-Inline-Emphasis.md)
- FAIL: inline-links (FEATURE-Inline-Links.md)

## Repair attempts
- attempt 0 (initial build): failed; 1/2 checks model=gpt-5.6-luna; execution exec-two
- attempt 1 (repair 1): failed; 1/2 checks model=gpt-5.6-luna; execution exec-three; stopped: acceptance criterion reported defective
"""


def _build_target(tmp_path, *, state="built", sub_state="complete", evidence=None):
    target_dir = tmp_path / "commonmark"
    (target_dir / "evidence").mkdir(parents=True)
    for name, text in (evidence or {"feature-block-parsing.md": _BUILD_EVIDENCE}).items():
        (target_dir / "evidence" / name).write_text(text, encoding="utf-8")
    (target_dir / "METADATA.md").write_text(
        f"name: commonmark\nbuild_state: {state}\nbuild_sub_state: {sub_state}\n",
        encoding="utf-8",
    )
    logs = tmp_path / "logs"
    logs.mkdir()
    records = [
        {
            "execution_id": execution_id,
            "job": {"command_name": "build", "llm": "codex", "model": "gpt-5.6-luna"},
            "result": {
                "returncode": 0,
                "stats": {
                    "input_tokens": 1000,
                    "cached_input_tokens": 900,
                    "output_tokens": 40,
                    "elapsed_ms": 60000,
                },
            },
            "status": "succeeded",
        }
        for execution_id in ("exec-one", "exec-two", "exec-three")
    ]
    (logs / "llm.jsonl").write_text(
        "".join(json.dumps(record) + "\n" for record in records), encoding="utf-8"
    )
    return target_dir


def _patch_chair_context(quarterdeck, monkeypatch, target_dir, workspace_root):
    monkeypatch.setattr(quarterdeck, "_current_project_root", lambda: target_dir)
    monkeypatch.setattr(quarterdeck, "_current_workspace_root", lambda: workspace_root)
    monkeypatch.setattr(quarterdeck, "_current_active_target", lambda: "commonmark")


def test_build_report_pane_is_withheld_while_a_build_is_running(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    target_dir = _build_target(tmp_path, state="building", sub_state="running")
    _patch_chair_context(quarterdeck, monkeypatch, target_dir, tmp_path)

    rendered = quarterdeck.render_chair_build_report()

    assert "available once the build completes" in rendered
    assert "building · running" in rendered
    # Nothing from the report itself leaks through the gate.
    assert "Blocks verified" not in rendered


def test_build_report_pane_renders_totals_and_per_block_rows(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    target_dir = _build_target(tmp_path)
    _patch_chair_context(quarterdeck, monkeypatch, target_dir, tmp_path)

    rendered = quarterdeck.render_chair_build_report()

    assert "Blocks verified" in rendered
    assert "Cache hit rate" in rendered
    assert "90.0%" in rendered
    assert "Block Parsing" in rendered
    assert "feature-block-parsing" in rendered
    assert "Verified" in rendered
    assert "Repairs" not in rendered
    assert "Not verified" not in rendered


def test_build_report_pane_breaks_out_repairs_and_failures(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    target_dir = _build_target(
        tmp_path,
        evidence={
            "feature-block-parsing.md": _BUILD_EVIDENCE,
            "feature-inline-parsing.md": _REPAIRED_EVIDENCE,
        },
    )
    _patch_chair_context(quarterdeck, monkeypatch, target_dir, tmp_path)

    rendered = quarterdeck.render_chair_build_report()

    assert "Repairs" in rendered
    assert "initial build" in rendered
    assert "repair 1" in rendered
    assert "Not verified" in rendered
    assert "failing AC: inline-links" in rendered
    assert "stopped: acceptance criterion reported defective" in rendered


def test_build_report_pane_reports_a_target_with_no_evidence(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    target_dir = tmp_path / "commonmark"
    (target_dir / "evidence").mkdir(parents=True)
    (target_dir / "METADATA.md").write_text(
        "name: commonmark\nbuild_state: built\nbuild_sub_state: complete\n", encoding="utf-8"
    )
    (tmp_path / "logs").mkdir()
    _patch_chair_context(quarterdeck, monkeypatch, target_dir, tmp_path)

    assert "No build evidence recorded" in quarterdeck.render_chair_build_report()


def test_commanders_chair_template_exposes_the_build_report_tab():
    root = Path(__file__).parents[1]
    markup = (root / "QuarterDeck" / "templates" / "commanders_chair.html").read_text(
        encoding="utf-8"
    )

    assert 'data-chair-tab="build"' in markup
    assert 'id="chair-build"' in markup
    # The pane refreshes itself so a tab left open tracks the logs it reads.
    assert "setInterval" in markup
    assert "showLoading: false" in markup
    assert '"build"' in markup


# ── Questionnaire writeback concurrency ───────────────────────────────────────


def test_questionnaire_writeback_serializes_concurrent_saves(tmp_path, monkeypatch):
    """A select fires change and blur, so two saves can overlap on one edit.

    Unserialized read-modify-write left a shorter write's tail appended to a longer
    one, and the next read failed with "Extra data".
    """
    quarterdeck = _load_quarterdeck()
    q_path = tmp_path / "discovery-stack.json"
    q_path.write_text(
        _discovery_json(id="discovery-stack", questions=[{"id": "stack", "label": "Stack"}]),
        encoding="utf-8",
    )
    monkeypatch.setattr(quarterdeck, "_find_q_path_by_id", lambda _q_id: q_path)

    active = 0
    overlapped = False
    real_write = quarterdeck._atomic_write_text

    def slow_write(path, text):
        nonlocal active, overlapped
        active += 1
        overlapped = overlapped or active > 1
        try:
            time.sleep(0.01)
            real_write(path, text)
        finally:
            active -= 1

    monkeypatch.setattr(quarterdeck, "_atomic_write_text", slow_write)

    answers = ["python" * 200, "go"] * 6
    threads = [
        threading.Thread(
            target=quarterdeck._writeback_questionnaire,
            args=("questionnaire.discovery-stack", "answered", {"stack": answer}),
        )
        for answer in answers
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not overlapped
    data = json.loads(q_path.read_text(encoding="utf-8"))
    assert data["questions"][0]["answer"] in answers
    assert not list(tmp_path.glob(".*.tmp"))


def test_atomic_write_text_replaces_longer_content_completely(tmp_path):
    quarterdeck = _load_quarterdeck()
    path = tmp_path / "q.json"
    path.write_text("x" * 5000, encoding="utf-8")

    quarterdeck._atomic_write_text(path, '{"state": "open"}\n')

    assert path.read_text(encoding="utf-8") == '{"state": "open"}\n'
    assert not list(tmp_path.glob(".*.tmp"))


# ── Technology Stack row editor ───────────────────────────────────────────────


def _stack_item():
    return {"id": "technology_stack", "type": "technology_stack", "path": "../TECHNOLOGY_STACK.md"}


def test_technology_stack_renders_one_row_per_technology(tmp_path, monkeypatch):
    from drydock import technology_stack

    quarterdeck = _load_quarterdeck()
    source = tmp_path / "TECHNOLOGY_STACK.md"
    technology_stack.write(
        tmp_path,
        [
            technology_stack.StackEntry("FastAPI", "fastapi.md"),
            technology_stack.StackEntry("marina-library", None, "Internal."),
        ],
    )
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _path: source)

    rendered = quarterdeck.render_technology_stack(_stack_item())

    # The foundation rows leave the table: an exclusive choice is a radio, not free text.
    assert rendered.count("class='ts-row'") == 1
    assert "value='marina-library'" in rendered
    assert "<input type='radio' name='ts-foundation-web-server' value='fastapi.md' checked>" in (
        rendered
    )
    # A technology with no Rigging file keeps the explicit "none" option selected.
    assert f"<option value='' selected>{technology_stack.NONE_CELL}</option>" in rendered
    assert "value='Internal.'" in rendered


def test_technology_stack_offers_each_foundation_kind_once_in_build_order(tmp_path, monkeypatch):
    """Language first, then the platform built into it in tier-2 sub-order — database, web
    server, CLI. One radio group per exclusive kind."""
    quarterdeck = _load_quarterdeck()

    def _missing(_path):
        raise quarterdeck.HTTPException(status_code=404, detail="Missing file")

    monkeypatch.setattr(quarterdeck, "resolve_path", _missing)

    rendered = quarterdeck.render_technology_stack(_stack_item())
    order = [
        rendered.index(f"data-kind='{kind}'")
        for kind in ("language", "database", "web-server", "cli")
    ]

    assert order == sorted(order)
    assert rendered.count("class='ts-foundation'") == 4
    assert "type='radio' name='ts-foundation-database'" in rendered


def test_technology_stack_preselects_the_default_for_an_undecided_target(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()

    def _missing(_path):
        raise quarterdeck.HTTPException(status_code=404, detail="Missing file")

    monkeypatch.setattr(quarterdeck, "resolve_path", _missing)

    rendered = quarterdeck.render_technology_stack(_stack_item())

    for kind, default in (
        ("language", "python.md"),
        ("web-server", "fastapi.md"),
        ("database", "sqlite.md"),
    ):
        assert f"name='ts-foundation-{kind}' value='{default}' checked" in rendered
    # Nothing is chosen for the Commander beyond the starting point: CLI stays on None.
    assert "name='ts-foundation-cli' value='' checked" in rendered


def test_technology_stack_renders_empty_editor_when_file_is_absent(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()

    def _missing(_path):
        raise quarterdeck.HTTPException(status_code=404, detail="Missing file")

    monkeypatch.setattr(quarterdeck, "resolve_path", _missing)

    rendered = quarterdeck.render_technology_stack(_stack_item())

    assert "class='ts-row'" not in rendered
    assert "ts-editor" in rendered
    assert "+ Add technology" in rendered


def test_technology_stack_keeps_an_uncatalogued_rigging_file_selectable(tmp_path, monkeypatch):
    from drydock import technology_stack

    quarterdeck = _load_quarterdeck()
    source = tmp_path / "TECHNOLOGY_STACK.md"
    technology_stack.write(tmp_path, [technology_stack.StackEntry("Custom", "not-in-catalog.md")])
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _path: source)

    rendered = quarterdeck.render_technology_stack(_stack_item())

    assert "<option value='not-in-catalog.md' selected>not-in-catalog.md</option>" in rendered


def test_technology_stack_escapes_html_in_cells(tmp_path, monkeypatch):
    from drydock import technology_stack

    quarterdeck = _load_quarterdeck()
    source = tmp_path / "TECHNOLOGY_STACK.md"
    technology_stack.write(
        tmp_path, [technology_stack.StackEntry("<script>x</script>", None, "<b>note</b>")]
    )
    monkeypatch.setattr(quarterdeck, "resolve_path", lambda _path: source)

    rendered = quarterdeck.render_technology_stack(_stack_item())

    assert "<script>x</script>" not in rendered
    assert "&lt;script&gt;" in rendered


def test_technology_stack_writeback_persists_rows_and_drops_empty_ones(tmp_path, monkeypatch):
    from drydock import technology_stack

    quarterdeck = _load_quarterdeck()
    target = tmp_path / "TECHNOLOGY_STACK.md"
    monkeypatch.setattr(quarterdeck, "find_item", lambda _id: _stack_item())
    monkeypatch.setattr(quarterdeck, "resolve_write_path", lambda _path: target)

    result = quarterdeck.api_set_technology_stack(
        "technology_stack",
        quarterdeck.TechnologyStackUpdate(
            rows=[
                {
                    "technology": " FastAPI ",
                    "rigging": "fastapi.md",
                    "notes": " Served by uvicorn ",
                },
                {"technology": "", "rigging": "flask.md", "notes": "no technology"},
                {"technology": "marina-library", "rigging": "", "notes": ""},
            ]
        ),
        None,
    )

    assert result["ok"] is True and result["rows"] == 2
    assert result["errors"]
    assert technology_stack.load(tmp_path) == [
        technology_stack.StackEntry("FastAPI", "fastapi.md", "Served by uvicorn"),
        technology_stack.StackEntry("marina-library", None, ""),
    ]


def test_technology_stack_writeback_rejects_a_non_stack_item(tmp_path, monkeypatch):
    import pytest

    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(
        quarterdeck, "find_item", lambda _id: {"id": "compass_edit", "type": "editable_markdown"}
    )

    with pytest.raises(quarterdeck.HTTPException) as exc:
        quarterdeck.api_set_technology_stack(
            "compass_edit", quarterdeck.TechnologyStackUpdate(rows=[]), None
        )
    assert exc.value.status_code == 400


def test_technology_stack_writeback_serializes_concurrent_saves(tmp_path, monkeypatch):
    """Autosave fires on blur and change, so two writes can overlap on one edit."""
    quarterdeck = _load_quarterdeck()
    target = tmp_path / "TECHNOLOGY_STACK.md"
    monkeypatch.setattr(quarterdeck, "find_item", lambda _id: _stack_item())
    monkeypatch.setattr(quarterdeck, "resolve_write_path", lambda _path: target)

    active = 0
    overlapped = False
    real_write = quarterdeck._atomic_write_text

    def slow_write(path, text):
        nonlocal active, overlapped
        active += 1
        overlapped = overlapped or active > 1
        try:
            time.sleep(0.01)
            real_write(path, text)
        finally:
            active -= 1

    monkeypatch.setattr(quarterdeck, "_atomic_write_text", slow_write)

    names = ["FastAPI" * 200, "Go"] * 6
    threads = [
        threading.Thread(
            target=quarterdeck.api_set_technology_stack,
            args=(
                "technology_stack",
                quarterdeck.TechnologyStackUpdate(rows=[{"technology": name}]),
                None,
            ),
        )
        for name in names
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not overlapped
    from drydock import technology_stack

    assert [e.technology for e in technology_stack.load(tmp_path)][0] in names
    assert not list(tmp_path.glob(".*.tmp"))


def test_technology_stack_is_a_registered_renderer_type():
    quarterdeck = _load_quarterdeck()
    assert "technology_stack" in quarterdeck.TYPES
    assert quarterdeck.validate_item(_stack_item()) is None
    assert quarterdeck.validate_item({"id": "x", "type": "technology_stack"}) is not None


# ── Commander approval (questionnaires and the Technology Stack) ──────────────


def test_technology_stack_is_pending_until_it_is_approved(tmp_path, monkeypatch):
    from drydock import technology_stack

    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(quarterdeck, "BASE_DIR", tmp_path)
    monkeypatch.setattr(quarterdeck, "_current_base_dir", lambda: tmp_path)
    item = {**_stack_item(), "path": "TECHNOLOGY_STACK.md"}

    # An unwritten stack is an outstanding action, not a settled one.
    assert quarterdeck.item_nav_status(item) == "pending"

    technology_stack.write(
        tmp_path,
        [
            technology_stack.StackEntry("Python", "python.md"),
            technology_stack.StackEntry("FastAPI", "fastapi.md"),
        ],
    )
    assert quarterdeck.item_pending(item)
    assert quarterdeck.item_nav_status(item) == "pending"

    technology_stack.approve(tmp_path, "2026-08-06")
    assert not quarterdeck.item_pending(item)
    assert quarterdeck.item_nav_status(item) == "done"


def test_approving_the_technology_stack_records_the_marker_without_changing_rows(
    tmp_path, monkeypatch
):
    from drydock import technology_stack

    quarterdeck = _load_quarterdeck()
    target = tmp_path / "TECHNOLOGY_STACK.md"
    technology_stack.write(
        tmp_path,
        [
            technology_stack.StackEntry("Python", "python.md"),
            technology_stack.StackEntry("FastAPI", "fastapi.md", "Served by uvicorn"),
        ],
    )
    monkeypatch.setattr(quarterdeck, "find_item", lambda _id: _stack_item())
    monkeypatch.setattr(quarterdeck, "resolve_write_path", lambda _path: target)

    result = quarterdeck.api_approve_item("technology_stack", None)

    assert result["ok"] is True
    assert result["state"] == "approved"
    assert technology_stack.is_approved(tmp_path)
    assert technology_stack.load(tmp_path) == [
        technology_stack.StackEntry("Python", "python.md"),
        technology_stack.StackEntry("FastAPI", "fastapi.md", "Served by uvicorn"),
    ]


def test_technology_stack_refuses_a_database_in_a_language_with_no_adapter(tmp_path, monkeypatch):
    import pytest

    from drydock import technology_stack

    quarterdeck = _load_quarterdeck()
    target = tmp_path / "TECHNOLOGY_STACK.md"
    (tmp_path / "blueprint").mkdir()
    (tmp_path / "blueprint" / "DATABASE.md").write_text("# DATABASE: Example\n", encoding="utf-8")
    technology_stack.write(tmp_path, [technology_stack.StackEntry("Rust", "rust.md")])
    monkeypatch.setattr(quarterdeck, "find_item", lambda _id: _stack_item())
    monkeypatch.setattr(quarterdeck, "resolve_write_path", lambda _path: target)

    with pytest.raises(quarterdeck.HTTPException) as exc:
        quarterdeck.api_approve_item("technology_stack", None)

    assert exc.value.status_code == 400
    assert "language" in str(exc.value.detail)


def test_technology_stack_approves_a_python_database_without_an_orm_selection(
    tmp_path, monkeypatch
):
    from drydock import technology_stack

    quarterdeck = _load_quarterdeck()
    target = tmp_path / "TECHNOLOGY_STACK.md"
    (tmp_path / "blueprint").mkdir()
    (tmp_path / "blueprint" / "DATABASE.md").write_text("# DATABASE: Example\n", encoding="utf-8")
    technology_stack.write(tmp_path, [technology_stack.StackEntry("Python", "python.md")])
    monkeypatch.setattr(quarterdeck, "find_item", lambda _id: _stack_item())
    monkeypatch.setattr(quarterdeck, "resolve_write_path", lambda _path: target)

    assert quarterdeck.api_approve_item("technology_stack", None)["state"] == "approved"


def test_editing_the_technology_stack_preserves_an_existing_approval(tmp_path, monkeypatch):
    from drydock import technology_stack

    quarterdeck = _load_quarterdeck()
    target = tmp_path / "TECHNOLOGY_STACK.md"
    technology_stack.write(
        tmp_path, [technology_stack.StackEntry("FastAPI", "fastapi.md")], "2026-08-06"
    )
    monkeypatch.setattr(quarterdeck, "find_item", lambda _id: _stack_item())
    monkeypatch.setattr(quarterdeck, "resolve_write_path", lambda _path: target)

    quarterdeck.api_set_technology_stack(
        "technology_stack",
        quarterdeck.TechnologyStackUpdate(rows=[{"technology": "Go", "rigging": "", "notes": ""}]),
        None,
    )

    assert technology_stack.approved_on(tmp_path) == "2026-08-06"
    assert technology_stack.load(tmp_path) == [technology_stack.StackEntry("Go", None, "")]


def test_approve_button_appears_only_until_the_item_is_approved(tmp_path, monkeypatch):
    from drydock import technology_stack

    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(quarterdeck, "_current_base_dir", lambda: tmp_path)
    item = {**_stack_item(), "path": "TECHNOLOGY_STACK.md", "label": "Technology Stack"}
    technology_stack.write(
        tmp_path,
        [
            technology_stack.StackEntry("Python", "python.md"),
            technology_stack.StackEntry("FastAPI", "fastapi.md"),
        ],
    )

    page = quarterdeck._wrap_page(item, "<h1>Technology Stack</h1><p>body</p>")
    assert "approveItem('technology_stack')" in page

    technology_stack.approve(tmp_path, "2026-08-06")
    approved_page = quarterdeck._wrap_page(item, "<h1>Technology Stack</h1><p>body</p>")
    assert "approveItem(" not in approved_page
    assert "Approved ✓" in approved_page


def _approvable_questionnaire(tmp_path):
    path = tmp_path / "discovery-identity.json"
    path.write_text(
        json.dumps({
            "id": "discovery-identity",
            "title": "Discovery — Identity",
            "state": "open",
            "questions": [{"id": "q1", "prompt": "Who?", "answer": ""}],
        }),
        encoding="utf-8",
    )
    return path


def test_approving_a_questionnaire_closes_it_without_answers(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    path = _approvable_questionnaire(tmp_path)
    item = {"id": "discovery_identity", "type": "questionnaire", "path": path.name}
    monkeypatch.setattr(quarterdeck, "find_item", lambda _id: item)
    monkeypatch.setattr(quarterdeck, "_q_path_for", lambda _id: path)
    monkeypatch.setattr(quarterdeck, "_current_base_dir", lambda: tmp_path)

    assert quarterdeck.item_nav_status(item) == "pending"

    result = quarterdeck.api_approve_item("discovery_identity", None)

    assert result["state"] == "approved"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["state"] == "approved"
    assert data["questions"][0]["answer"] == ""
    assert quarterdeck.item_nav_status(item) == "done"


def test_answering_an_approved_questionnaire_does_not_reopen_it(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    path = _approvable_questionnaire(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["state"] = "approved"
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(quarterdeck, "_find_q_path_by_id", lambda _id: path)

    quarterdeck._writeback_questionnaire(
        "questionnaire.discovery-identity", "answered", {"__additional_notes": "context"}
    )

    updated = json.loads(path.read_text(encoding="utf-8"))
    assert updated["state"] == "approved"
    assert updated["additional_notes"] == "context"


def test_identity_questionnaire_updates_and_reads_metadata(tmp_path, monkeypatch):
    from drydock.metadata import parse_metadata, render_metadata

    quarterdeck = _load_quarterdeck()
    questionnaire_dir = tmp_path / "QuarterDeck" / "questionnaires"
    questionnaire_dir.mkdir(parents=True)
    (tmp_path / "METADATA.md").write_text(render_metadata("Demo", version="0.10"), encoding="utf-8")
    path = questionnaire_dir / "discovery-identity.json"
    path.write_text(
        json.dumps({
            "id": "discovery-identity",
            "questions": [
                {"id": "display_name", "answer": ""},
                {"id": "short_description", "answer": ""},
            ],
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(quarterdeck, "_find_q_path_by_id", lambda _id: path)
    monkeypatch.setattr(quarterdeck, "_current_base_dir", lambda: tmp_path / "QuarterDeck")

    quarterdeck._writeback_questionnaire(
        "questionnaire.discovery-identity",
        "answered",
        {"display_name": "Demo Application", "short_description": "A demo application."},
    )

    metadata = parse_metadata(tmp_path / "METADATA.md")
    questionnaire = json.loads(path.read_text(encoding="utf-8"))
    assert metadata["display_name"] == "Demo Application"
    assert metadata["short_description"] == "A demo application."
    assert metadata["version"] == "0.11"
    assert [item["answer"] for item in questionnaire["questions"]] == [
        "Demo Application",
        "A demo application.",
    ]


def test_approve_rejects_an_item_that_is_not_approvable(tmp_path, monkeypatch):
    import pytest

    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(
        quarterdeck, "find_item", lambda _id: {"id": "compass_edit", "type": "editable_markdown"}
    )

    with pytest.raises(quarterdeck.HTTPException) as exc:
        quarterdeck.api_approve_item("compass_edit", None)
    assert exc.value.status_code == 400


def test_technology_stack_labels_the_columns_and_shows_the_tier_chain(tmp_path, monkeypatch):
    """Tiers 3-6 hold no exclusive choice and so have no radio group. Without the legend the
    page shows two of six tiers and implies there are two."""
    quarterdeck = _load_quarterdeck()

    def _missing(_path):
        raise quarterdeck.HTTPException(status_code=404, detail="Missing file")

    monkeypatch.setattr(quarterdeck, "resolve_path", _missing)

    rendered = quarterdeck.render_technology_stack(_stack_item())

    assert "<th>Technology Label</th><th>Rigging File</th>" in rendered
    assert "Tier 1 · language" in rendered
    assert "Tier 2.1 · platform" in rendered
    assert "Tier 2.2 · platform" in rendered
    for number, name in (
        ("1", "language"),
        ("2.1", "database"),
        ("2.2", "web server"),
        ("2.3", "cli"),
        ("3", "branding"),
        ("4", "interface"),
        ("5", "screen foundation"),
        ("6", "application"),
    ):
        assert f"Tier {number} · {name}" in rendered


def test_technology_approval_requires_language_and_refuses_two_databases(tmp_path, monkeypatch):
    import pytest

    from drydock import technology_stack

    quarterdeck = _load_quarterdeck()
    path = tmp_path / "TECHNOLOGY_STACK.md"
    monkeypatch.setattr(quarterdeck, "find_item", lambda _id: _stack_item())
    monkeypatch.setattr(quarterdeck, "resolve_write_path", lambda _path: path)
    engines = [
        technology_stack.StackEntry("SQLite", "sqlite.md"),
        technology_stack.StackEntry("PostgreSQL", "postgres.md"),
    ]
    technology_stack.write(tmp_path, engines)
    with pytest.raises(quarterdeck.HTTPException, match="language: 0 selected"):
        quarterdeck.api_approve_item("technology_stack", None)
    technology_stack.write(tmp_path, [technology_stack.StackEntry("Go", "go.md"), *engines])
    with pytest.raises(quarterdeck.HTTPException, match="database: 2 selected"):
        quarterdeck.api_approve_item("technology_stack", None)
    technology_stack.write(tmp_path, [technology_stack.StackEntry("Go", "go.md"), engines[1]])
    assert quarterdeck.api_approve_item("technology_stack", None)["ok"]
    assert technology_stack.is_approved(tmp_path)


def test_language_change_clears_approval_and_invalid_draft_returns_errors(tmp_path, monkeypatch):
    from drydock import technology_stack

    quarterdeck = _load_quarterdeck()
    target = tmp_path / "TECHNOLOGY_STACK.md"
    technology_stack.write(
        tmp_path, [technology_stack.StackEntry("Python", "python.md")], "2026-10-19"
    )
    monkeypatch.setattr(quarterdeck, "find_item", lambda _id: _stack_item())
    monkeypatch.setattr(quarterdeck, "resolve_write_path", lambda _path: target)
    result = quarterdeck.api_set_technology_stack(
        "technology_stack",
        quarterdeck.TechnologyStackUpdate(
            rows=[
                {"technology": "Go", "rigging": "go.md"},
                {"technology": "FastAPI", "rigging": "fastapi.md"},
            ]
        ),
        None,
    )
    assert result["ok"] and result["errors"]
    assert technology_stack.approved_on(tmp_path) is None


_CHAIR = (
    '<nav class="chair-tabs"></nav>\n'
    '<main id="chair-overview" class="chair-pane"><p>overview</p></main>\n'
    '<section id="chair-build" class="chair-pane live-pane" hidden></section>\n'
)


def _uat_stage_block(target):
    from drydock.blockers import UAT_STAGE, Blockers, environmental_blocker, write_blockers

    declared = "2026-10-24T18:38:12Z"
    return write_blockers(
        target,
        Blockers(
            summary="UAT Stage",
            target=target.name,
            source=f"drydock uat {target.name}",
            owner=f"uat {target.name}",
            declared=declared,
            blockers=(
                environmental_blocker(
                    UAT_STAGE, "criteria still cannot run", declared=declared, title="plan-repair"
                ),
            ),
        ),
    )


def test_a_blocked_target_chair_shows_the_block_in_place_of_its_overview(tmp_path):
    from drydock.quarterdeck_state import with_stop_view

    target = tmp_path / "FxRates"
    target.mkdir()
    assert with_stop_view(_CHAIR, target) == _CHAIR
    path = _uat_stage_block(target)

    html = with_stop_view(_CHAIR, target)

    assert "<p>overview</p>" not in html
    assert "BLOCKED: FxRates · uat FxRates" in html
    assert "plan-repair" in html and "criteria still cannot run" in html
    assert f"Contents of {path}" in html and "- source: drydock uat FxRates" in html
    assert f"rm '{path}'" in html
    assert 'id="chair-build"' in html
    assert with_stop_view(html, target) == html


def test_the_served_chair_follows_the_blockers_file(tmp_path, monkeypatch):
    """The view is applied when served, so clearing the block restores the overview unrefreshed."""
    from drydock.blockers import clear_blockers

    quarterdeck = _load_quarterdeck()
    workspace = _configure_quarterdeck_workspace(quarterdeck, monkeypatch, tmp_path)
    alpha = workspace / "targets" / "Alpha"
    console = alpha / "QuarterDeck" / "console.yaml"
    console.write_text(
        console.read_text(encoding="utf-8").replace(
            "type: markdown, path: pages/overview.md", "type: document, path_html: chair.html"
        ),
        encoding="utf-8",
    )
    quarterdeck.CONFIG, quarterdeck.CONFIG_ERROR = quarterdeck.load_config(
        base_dir=quarterdeck.BASE_DIR,
        project_root=quarterdeck.PROJECT_ROOT,
        config_path=quarterdeck.CONFIG_PATH,
    )
    (alpha / "QuarterDeck" / "chair.html").write_text(_CHAIR, encoding="utf-8")

    def served() -> str:
        request = _RequestStub({"quarterdeck_target": "Alpha"})
        return quarterdeck.raw_document("commanders_chair", "html", request).body.decode()

    _uat_stage_block(alpha)
    assert "BLOCKED: Alpha · uat Alpha" in served()
    clear_blockers(alpha)
    assert "<p>overview</p>" in served()


def test_checklist_renders_task_rows_and_toggles_one_line():
    quarterdeck = _load_quarterdeck()
    raw = "# T\n\n## Actions\n- [ ] Ed: Decide X  (DECIDE-1)\n- [x] Prompt: `do y`\n- [ ] Run: `ls -l`\n\n## Board\ntext\n"
    out = quarterdeck._render_checklist_document({"id": "ns", "checklist": "## Actions"}, raw)
    assert out.count("class='ck-box'") == 3
    assert "ck-ed" in out and "ck-prompt ck-done" in out and "ck-run" in out
    assert "DECIDE-1" in out and "data-copy='ls -l'" in out and "Board" in out
    flipped = quarterdeck.toggle_task_line(raw, 3, "- [ ] Ed: Decide X  (DECIDE-1)", True)
    assert flipped == raw.replace("- [ ] Ed: Decide X", "- [x] Ed: Decide X")
    with pytest.raises(quarterdeck.HTTPException):
        quarterdeck.toggle_task_line(raw, 4, "- [ ] Ed: Decide X  (DECIDE-1)", True)


def test_regen_strip_renders_on_commanders_chair():
    quarterdeck = _load_quarterdeck()
    out = quarterdeck._wrap_page(
        {"id": "commanders_chair", "regen": "python3 bin/corpus.py dashboard"}, "<iframe></iframe>"
    )
    assert "regen-strip" in out and "python3 bin/corpus.py dashboard" in out


def test_story_thread_section_and_scene_body_edits_preserve_rest():
    quarterdeck = _load_quarterdeck()
    page = "---\nid: X\n---\n\nRole.\n\n## Ed's Direction\n\n- keep\n\n## Open Questions\n\n- [ ] old\n\n## Main Beats\n\nT\n"
    out = quarterdeck.st_replace_section(page, "Open Questions", "- [ ] new")
    assert (
        "- [ ] new" in out and "old" not in out and "- keep" in out and "## Main Beats\n\nT" in out
    )
    scene = "---\nid: S\nupdated: '2026-01-01'\n---\n\nOld desc.\n\n## Notes\n\nOriginal.\n"
    new = quarterdeck.st_replace_scene_body(scene, "New desc.", "2026-11-10")
    assert "New desc." in new and "Old desc." not in new and "## Notes\n\nOriginal." in new
    assert "updated: '2026-11-10'" in new


def test_story_thread_text_section_extraction_and_beat_edit_preserve_text():
    quarterdeck = _load_quarterdeck()
    body = "Desc.\n\n## Text\n\n# DOC\n\n## 1. PART\n\nBody.\n\n## Revision Notes\n\n- n\n"
    assert quarterdeck._st_scene_text(body) == "# DOC\n\n## 1. PART\n\nBody."
    assert quarterdeck._st_scene_text("Desc only.") is None
    scene = "---\nid: S\nupdated: '2026-01-01'\n---\n\nOld.\n\n## Text\n\nPROSE\n"
    new = quarterdeck.st_replace_scene_body(scene, "New.", "2026-11-11")
    assert "New." in new and "Old." not in new and "## Text\n\nPROSE" in new


def test_story_thread_workflow_status_select():
    quarterdeck = _load_quarterdeck()
    item = {
        "workflow": [
            {"status": "draft", "label": "Draft"},
            {"status": "revised", "label": "2nd Draft"},
        ]
    }
    wf = quarterdeck._st_workflow(item)
    assert wf == [("draft", "Draft"), ("revised", "2nd Draft")]
    sel = quarterdeck._st_status_select("t", "S_0010_x", "revised", wf)
    assert "value='revised' selected" in sel and "2nd Draft" in sel
    assert "value='parked' selected" in quarterdeck._st_status_select("t", "S", "parked", wf)


def test_editable_markdown_view_path_renders_generated_view_and_flags_stale(tmp_path, monkeypatch):
    import os

    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(quarterdeck, "BASE_DIR", tmp_path / "QuarterDeck")
    monkeypatch.setattr(quarterdeck, "PROJECT_ROOT", tmp_path)
    source = tmp_path / "rows.md"
    view = tmp_path / "view.md"
    source.write_text("# Rows\n\n+, A, 0001, 1999, 1, Raw row.\n", encoding="utf-8")
    view.write_text("# Rows\n\n> *scene #0002*\n>\n> A scene.\n\nA story card.\n", encoding="utf-8")
    os.utime(source, (1, 1))
    item = {"id": "rows", "type": "editable_markdown", "path": "../rows.md",
            "view_path": "../view.md", "style": "reader", "regen": "./sync.sh"}

    rendered = quarterdeck.render_editable_markdown(item)
    view_html = rendered.split("<div class='doc-edit'")[0]
    assert "<div class='reader-doc'>" in view_html
    assert "<blockquote>" in view_html and "A story card." in view_html
    assert "Raw row." not in view_html            # the view, not the source
    assert "+, A, 0001, 1999, 1, Raw row." in rendered  # the editor still holds the source
    assert "edited after this view" not in rendered

    os.utime(view, (0, 0))
    assert "./sync.sh" in quarterdeck.render_editable_markdown(item)

    view.unlink()
    assert "Raw row." in quarterdeck.render_editable_markdown(item).split("<div class='doc-edit'")[0]


def test_views_toggle_switches_source_view_and_save_target(tmp_path, monkeypatch):
    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(quarterdeck, "BASE_DIR", tmp_path / "QuarterDeck")
    monkeypatch.setattr(quarterdeck, "PROJECT_ROOT", tmp_path)
    for name, text in {"beats.md": "+, A, 0001, Beat row.\n", "beats_view.md": "Beat view.\n",
                       "ms.md": "<!-- beat 0001 -->\nProse source.\n", "ms_view.md": "Prose view.\n"}.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    item = {"id": "tl", "label": "Frooth", "type": "editable_markdown", "path": "../beats.md",
            "view_path": "../beats_view.md", "style": "reader",
            "views": [{"id": "beats", "label": "Beats"},
                      {"id": "manuscript", "label": "Manuscript", "path": "../ms.md",
                       "view_path": "../ms_view.md", "style": "manuscript"}]}

    beats = quarterdeck.with_view(item, None)
    assert beats["active_view"] == "beats" and beats["path"] == "../beats.md"
    assert quarterdeck.with_view(item, "nope")["active_view"] == "beats"
    manuscript = quarterdeck.with_view(item, "manuscript")
    assert manuscript["path"] == "../ms.md" and manuscript["style"] == "manuscript"
    assert quarterdeck.with_view({"id": "plain", "path": "x"}, "manuscript") == {"id": "plain", "path": "x"}

    rendered = quarterdeck.render_editable_markdown(manuscript)
    assert "data-view='manuscript'" in rendered
    assert "<div class='manuscript-doc'>" in rendered and "Prose view." in rendered
    assert "Prose source." in rendered            # the editor holds the manuscript source
    page = quarterdeck._wrap_page(manuscript, rendered)
    assert "class='ph-view active' onclick=\"setView('tl', 'manuscript')\">Manuscript" in page
    assert "class='ph-view' onclick=\"setView('tl', 'beats')\">Beats" in page

    monkeypatch.setattr(quarterdeck, "find_item", lambda item_id: item)
    monkeypatch.setattr(quarterdeck, "_git_save", lambda path: None)
    quarterdeck.api_set_source("tl", quarterdeck.SourceUpdate(content="new prose\n", view="manuscript"))
    assert (tmp_path / "ms.md").read_text(encoding="utf-8") == "new prose\n"
    assert (tmp_path / "beats.md").read_text(encoding="utf-8") == "+, A, 0001, Beat row.\n"
    quarterdeck.api_set_source("tl", quarterdeck.SourceUpdate(content="new beats\n"))
    assert (tmp_path / "beats.md").read_text(encoding="utf-8") == "new beats\n"


def _story_config():
    return {
        "stories": {
            "TEAMRED": {"label": "Team Red", "color": "#dc2626", "icon": "R"},
            "FROOTH": {"label": "Frooth", "color": "#16a34a", "icon": "F"},
        },
        "sections": [{"id": "timeline", "label": "Timeline", "dot": "#2563eb"}],
        "items": [
            {"id": "tl_red", "label": "Team Red", "section": "timeline", "type": "markdown",
             "path": "red.md", "story": "TEAMRED"},
            {"id": "tl_plain", "label": "Plain", "section": "timeline", "type": "markdown", "path": "p.md"},
        ],
    }


def test_render_nav_shows_configured_story_badge(monkeypatch):
    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(quarterdeck, "CONFIG", _story_config())
    monkeypatch.setattr(quarterdeck, "CONFIG_ERROR", None)
    monkeypatch.setattr(quarterdeck, "_item_file_exists", lambda _item: True)

    rendered = quarterdeck.render_nav()

    assert rendered.count("story-badge") == 1
    assert "--story:#dc2626" in rendered


def test_story_lines_render_one_chip_per_configured_story(monkeypatch):
    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(quarterdeck, "CONFIG", _story_config())
    monkeypatch.setattr(quarterdeck, "CONFIG_ERROR", None)

    rendered = quarterdeck._styled(
        {"style": "reader"},
        "<p><em>1787 · Frooth · Team Red</em></p><p><em>Just emphasis</em></p>",
    )

    assert "<p class='story-line'><span>1787</span>" in rendered
    assert rendered.count("story-chip") == 2
    assert "<p><em>Just emphasis</em></p>" in rendered
    assert rendered.startswith("<div class='reader-doc'>")


def test_story_line_keeps_people_icons_on_the_same_line(monkeypatch):
    quarterdeck = _load_quarterdeck()
    monkeypatch.setattr(quarterdeck, "CONFIG", _story_config())
    monkeypatch.setattr(quarterdeck, "CONFIG_ERROR", None)
    people = '<span class="people"><strong>Cast:</strong> <span class="icon" title="Crew">⚓</span></span>'

    rendered = quarterdeck._styled({}, f"<p><em>1787 · Frooth · Team Red</em> {people}</p>"
                                       "<p><em>Just emphasis</em> <span>x</span></p>")

    assert rendered.count("story-chip") == 2
    assert f"Team Red</span>{people}</p>" in rendered
    assert "<p><em>Just emphasis</em> <span>x</span></p>" in rendered
