"""Release resources must survive the source-distribution-to-wheel build."""

import tomllib
from pathlib import Path


def test_sdist_includes_every_forced_wheel_resource():
    root = Path(__file__).resolve().parents[1]
    config = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    targets = config["tool"]["hatch"]["build"]["targets"]
    included = [Path(entry) for entry in targets["sdist"]["only-include"]]

    for source in targets["wheel"]["force-include"]:
        path = Path(source)
        assert (root / path).exists(), f"Missing wheel resource: {source}"
        assert any(path == entry or entry in path.parents for entry in included), (
            f"Wheel resource missing from sdist: {source}"
        )


def test_sdist_walks_only_explicit_release_inputs(tmp_path, monkeypatch):
    from hatchling.builders.plugin import interface
    from hatchling.builders.sdist import SdistBuilder

    source = Path(__file__).resolve().parents[1]
    project = tmp_path / "release"
    project.mkdir()
    config_text = (source / "pyproject.toml").read_text(encoding="utf-8")
    (project / "pyproject.toml").write_text(config_text, encoding="utf-8")
    selected = tomllib.loads(config_text)["tool"]["hatch"]["build"]["targets"]["sdist"][
        "only-include"
    ]
    for entry in selected:
        path = project / entry
        if entry.endswith("/"):
            path.mkdir(parents=True, exist_ok=True)
            (path / "example.txt").write_text("release input", encoding="utf-8")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.write_text("release input", encoding="utf-8")
    private = project / "operator-data"
    private.mkdir()
    (private / "private.txt").write_text("must not be visited", encoding="utf-8")
    walk = interface.safe_walk
    visited = []

    def bounded_walk(path, *args, **kwargs):
        root = Path(path)
        assert root != project, "Release builder started a whole-repository search"
        assert any(
            root.is_relative_to(project / entry) for entry in selected if entry.endswith("/")
        )
        visited.append(root)
        yield from walk(path, *args, **kwargs)

    monkeypatch.setattr(interface, "safe_walk", bounded_walk)
    files = list(SdistBuilder(str(project)).recurse_selected_project_files())
    assert visited
    assert files
    assert all("operator-data" not in item.relative_path for item in files)
