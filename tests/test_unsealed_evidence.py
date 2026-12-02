from drydock.refit_build import files
from drydock.report_render import _iter_files


def test_sqlite_sidecars_are_not_application_files(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data/app.db").write_bytes(b"db")
    (tmp_path / "app.py").write_text("x")
    before = files(tmp_path)
    (tmp_path / "data/app.db-wal").write_bytes(b"")
    (tmp_path / "data/app.db-shm").write_bytes(b"\0" * 8)
    assert files(tmp_path) == before
    (tmp_path / "app.py").write_text("y")
    assert files(tmp_path) != before


def test_inventory_skips_git_and_environments(tmp_path):
    for rel in (
        ".git/drydock-candidates/a/x.py",
        ".venv/lib/y.py",
        "venv/z.py",
        "src/app.py",
        "src/.env",
    ):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
    paths = {record.path for record in _iter_files(tmp_path, tmp_path)}
    assert paths == {"src/app.py", "src/.env"}
