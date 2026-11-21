from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import yaml


def load_app():
    path = Path(__file__).parents[1] / "QuarterDeck" / "app.py"
    spec = importlib.util.spec_from_file_location("qd_story_cards_test", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def scene(path, meta):
    path.write_text("---\n" + yaml.safe_dump(meta, sort_keys=False) + "---\n\nBackground.\n")


def test_shared_cards_use_each_story_order_and_exclusions(tmp_path, monkeypatch):
    app = load_app()
    scene(
        tmp_path / "shared.md",
        {
            "id": "FROOTH_1010_one",
            "story": "FROOTH",
            "order": 1010,
            "additional_stories": {"AETHER": 40},
            "story_orders": {"AETHER": 30},
            "story_fragments": {"AETHER": {"order": 10, "text": "Exact.", "after": "\n\n"}},
        },
    )
    scene(tmp_path / "primary.md", {"id": "AETHER_1020_two", "story": "AETHER", "order": 20})
    scene(
        tmp_path / "removed.md",
        {
            "id": "AETHER_1030_removed",
            "story": "AETHER",
            "order": 30,
            "excluded_stories": ["AETHER"],
        },
    )
    monkeypatch.setattr(app, "resolve_path", lambda _: tmp_path)
    rows = app._st_scenes({"story": "AETHER", "scenes_dir": "."})
    assert [(m["id"], m["order"]) for _, m, _ in rows] == [
        ("FROOTH_1010_one", 10),
        ("AETHER_1020_two", 20),
    ]


def test_card_editor_shows_exact_text_and_safe_separator():
    app = load_app()
    meta = {
        "id": "FROOTH_1010_one",
        "order": 1010,
        "story_fragments": {"FROOTH": {"text": "A < B & C", "after": "\n\n"}},
    }
    output = app._st_beat_row("frooth", meta, "Background.", story="FROOTH", card_mode=True)
    assert "A &lt; B &amp; C" in output
    assert "Paragraph break" in output
    assert "Remove from story" in output
    assert "Add to story" in output


def test_card_operation_uses_configured_argv_and_json(tmp_path, monkeypatch):
    app = load_app()
    captured = {}

    def run(argv, **kwargs):
        captured["argv"] = argv
        captured["payload"] = json.loads(kwargs["input"])
        return SimpleNamespace(returncode=0, stdout='{"changed": []}', stderr="")

    monkeypatch.setattr(app, "resolve_path", lambda _: tmp_path)
    monkeypatch.setattr(app.subprocess, "run", run)
    monkeypatch.setattr(app, "_st_saved_paths", lambda result: None)
    app._st_card(
        {"story": "FROOTH", "story_cards_cmd": "python3 bin/story_cards.py"},
        "update",
        {"id": "FROOTH_1010_one", "text": "literal; $(test)"},
    )
    assert captured["argv"] == ["python3", "bin/story_cards.py", "update", "FROOTH"]
    assert captured["payload"]["text"] == "literal; $(test)"


def test_saved_paths_rejects_escape(tmp_path, monkeypatch):
    import pytest

    app = load_app()
    monkeypatch.setattr(app, "_current_project_root", lambda: tmp_path)
    monkeypatch.setattr(app, "_git_save", lambda path: None)
    with pytest.raises(app.HTTPException):
        app._st_saved_paths('{"changed": ["../elsewhere.md"]}')


def test_card_mode_has_add_remove_and_edit_controls():
    app = load_app()
    meta = {
        "id": "FROOTH_1010_one",
        "order": 1010,
        "story_fragments": {"FROOTH": {"text": "Original.", "after": " "}},
    }
    output = app._st_beat_row("frooth", meta, "Background.", story="FROOTH", card_mode=True)
    assert "class='st-frag'" in output
    assert "class='st-share-story'" in output
    assert "class='st-share-order'" in output
    assert "class='st-after'" in output


def test_card_operation_executes_project_command_and_preserves_literal_input(tmp_path, monkeypatch):
    app = load_app()
    backend = tmp_path / "backend.py"
    backend.write_text(
        "import json,pathlib,sys\n"
        "data=json.load(sys.stdin)\n"
        'pathlib.Path("story.txt").write_text(data["text"],encoding="utf-8")\n'
        'print(json.dumps({"changed":["story.txt"]}))\n'
    )
    saved = []
    monkeypatch.setattr(app, "resolve_path", lambda _: tmp_path)
    monkeypatch.setattr(app, "_current_project_root", lambda: tmp_path)
    monkeypatch.setattr(app, "_git_save", saved.append)
    text = "Bob meets Amy.\n\nNo invented speaker: $(literal)"
    app._st_card(
        {"story": "FROOTH", "story_cards_cmd": f"{sys.executable} {backend}"},
        "update",
        {"id": "FROOTH_1010_a", "text": text},
    )
    assert (tmp_path / "story.txt").read_text() == text
    assert saved == [tmp_path / "story.txt"]


def test_unplaced_card_offers_real_story_destination():
    app = load_app()
    meta = {
        "id": "UNPLACED_0010_one",
        "story": "UNPLACED",
        "order": 10,
        "story_fragments": {"UNPLACED": {"text": "An idea.", "after": "\n\n"}},
    }
    output = app._st_beat_row(
        "unplaced",
        meta,
        "Background.",
        story="UNPLACED",
        card_mode=True,
        story_options=[("FROOTH", "Frooth"), ("AETHER", "Aether Command")],
    )
    assert "Place in story" in output
    assert "value='FROOTH'" in output
    assert "value='AETHER'" in output
    assert "Remove from that story" not in output


def test_unimported_shared_story_displays_stored_fragment_without_overwriting_background():
    app = load_app()
    meta = {
        "id": "UNPLACED_0010_one",
        "story": "UNPLACED",
        "order": 10,
        "story_fragments": {"AETHER": {"text": "Author wording.", "after": "\n\n"}},
    }
    output = app._st_beat_row(
        "aether", meta, "Unrelated background.", story="AETHER", card_mode=False
    )
    assert "Author wording." in output
    assert "import this story to edit and regenerate it" in output
    assert "class='st-desc'" not in output


def test_json_directory_and_story_edits_preserve_card_metadata(tmp_path, monkeypatch):
    app = load_app()
    scenes = tmp_path / "scenes"
    scenes.mkdir()
    card = {
        "id": "FIRST",
        "story": "A",
        "order": 10,
        "title": "First encounter",
        "links": {"cast": ["CREW"]},
        "body": "Old.\n\n## Notes\n\nRetain me.\n",
        "story_fragments": {"A": {"text": "Exact.", "after": "\n\n"}},
    }
    path = scenes / "FIRST.json"
    path.write_text(json.dumps(card))
    thread = tmp_path / "A.json"
    thread.write_text(json.dumps({"id": "A", "title": "A", "body": "## Intent\n\nOld intent.\n"}))
    item = {"path": str(thread), "scenes_dir": str(scenes), "story": "A", "record_format": "json"}
    monkeypatch.setattr(app, "resolve_path", Path)
    monkeypatch.setattr(app, "resolve_write_path", Path)
    monkeypatch.setattr(app, "_story_item", lambda _: item)
    saved = []
    monkeypatch.setattr(app, "_git_save", saved.append)

    directory = {
        "id": "scenes",
        "path": str(scenes),
        "table": {"columns": ["title"]},
        "record_format": "json",
        "frontmatter": "card",
    }
    assert "First encounter" in app.render_markdown_directory(directory)
    assert "Retain me." in app.render_markdown_directory({**directory, "selected_file": "FIRST.md"})
    assert "FIRST.json" in app._st_text_tab({"id": "A"}, app._st_scenes(item), "scenes")
    app.api_story_beat("A", app.StoryBeat(id="FIRST", order=10, description="New encounter."))
    result = json.loads(path.read_text())
    assert result.pop("updated")
    assert result.pop("body") == "New encounter.\n\n## Notes\n\nRetain me.\n"
    assert result == {k: v for k, v in card.items() if k != "body"}
    app.api_story_section("A", app.StorySection(heading="Intent", content="New intent."))
    assert json.loads(thread.read_text()) == {
        "id": "A",
        "title": "A",
        "body": "## Intent\n\nNew intent.\n\n",
    }
    assert saved == [path, thread]
