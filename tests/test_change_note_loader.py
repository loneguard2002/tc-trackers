"""Loading change note files as drafts: once per key, never over an administrator's edits (database)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from tracker.models import ChangeNote
from tracker.whatsnew import loader

NOTE = "---\ntitle: {title}\narea: teams\naudience: everyone\nannounce: {announce}\n---\nSome words.\n"


def _file(folder, key: str, title: str = "A change", announce: str = "no") -> None:
    (folder / f"{key}.md").write_text(NOTE.format(title=title, announce=announce), encoding="utf-8")


def _rows(db) -> dict[str, ChangeNote]:
    db.expire_all()
    return {note.key: note for note in db.scalars(select(ChangeNote))}


def test_load_adds_drafts_once(db, tmp_path):
    _file(tmp_path, "2026-12-01-one")
    _file(tmp_path, "2026-12-01-two")
    first = loader.load_changes(db, tmp_path)
    assert first.added == ["2026-12-01-one", "2026-12-01-two"]
    assert first.failed == []
    assert {note.status for note in _rows(db).values()} == {"draft"}
    assert loader.load_changes(db, tmp_path).added == []
    assert len(_rows(db)) == 2


def test_load_presets_announce_from_suggestion(db, tmp_path):
    _file(tmp_path, "2026-12-01-big", announce="suggested")
    _file(tmp_path, "2026-12-01-small", announce="no")
    _file(tmp_path, "2026-12-01-inside", announce="internal")
    loader.load_changes(db, tmp_path)
    rows = _rows(db)
    assert rows["2026-12-01-big"].announce is True
    assert rows["2026-12-01-small"].announce is False
    assert rows["2026-12-01-inside"].announce is False
    assert rows["2026-12-01-inside"].suggest == "internal"


def test_load_skips_deleted_and_edited_keys(db, tmp_path):
    _file(tmp_path, "2026-12-01-gone")
    _file(tmp_path, "2026-12-01-kept", title="From the file")
    loader.load_changes(db, tmp_path)
    rows = _rows(db)
    rows["2026-12-01-gone"].status = "deleted"
    rows["2026-12-01-kept"].title = "Edited by the administrator"
    db.commit()
    assert loader.load_changes(db, tmp_path).added == []
    rows = _rows(db)
    assert len(rows) == 2
    assert rows["2026-12-01-gone"].status == "deleted"
    assert rows["2026-12-01-kept"].title == "Edited by the administrator"


def test_load_reports_bad_files_and_keeps_going(db, tmp_path):
    (tmp_path / "2026-12-01-bad.md").write_text("no front matter\n", encoding="utf-8")
    _file(tmp_path, "2026-12-01-good")
    result = loader.load_changes(db, tmp_path)
    assert result.added == ["2026-12-01-good"]
    assert [name for name, _ in result.failed] == ["2026-12-01-bad.md"]
    assert result.failed[0][1]


def test_cli_load_changes(app, db, tmp_path, monkeypatch):
    monkeypatch.setattr(loader, "CHANGES_DIR", tmp_path)
    _file(tmp_path, "2026-12-01-one")
    (tmp_path / "2026-12-01-bad.md").write_text("nothing\n", encoding="utf-8")
    result = app.test_cli_runner().invoke(args=["load-changes"])
    assert "Loaded 1 change note." in result.output
    assert "2026-12-01-bad.md:" in result.output
    _file(tmp_path, "2026-12-01-two")
    _file(tmp_path, "2026-12-01-three")
    result = app.test_cli_runner().invoke(args=["load-changes"])
    assert "Loaded 2 change notes." in result.output


def test_scheduler_cycle_loads_changes(db, monkeypatch, caplog):
    from tracker.sched.runner import run_scheduler_cycle

    calls = []
    monkeypatch.setattr(loader, "load_changes", lambda session: calls.append(session))
    now = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
    run_scheduler_cycle(db, now)
    assert calls == [db]

    def broken(session):
        raise RuntimeError("no folder")

    monkeypatch.setattr(loader, "load_changes", broken)
    run_scheduler_cycle(db, now)  # carries on
    assert "Loading change notes failed" in caplog.text


def test_load_parses_only_files_not_yet_loaded(db, tmp_path, monkeypatch):
    _file(tmp_path, "2026-12-01-one")
    loader.load_changes(db, tmp_path)
    _file(tmp_path, "2026-12-01-two")
    parsed = []
    real = loader.parse_note
    monkeypatch.setattr(loader, "parse_note", lambda path: parsed.append(path.name) or real(path))
    assert loader.load_changes(db, tmp_path).added == ["2026-12-01-two"]
    assert parsed == ["2026-12-01-two.md"]


def test_a_broken_file_is_logged_once_but_always_reported(db, tmp_path, caplog):
    (tmp_path / "2026-12-01-broken.md").write_text("nothing\n", encoding="utf-8")
    first = loader.load_changes(db, tmp_path)
    second = loader.load_changes(db, tmp_path)
    assert [name for name, _ in first.failed] == [name for name, _ in second.failed] == ["2026-12-01-broken.md"]
    assert caplog.text.count("2026-12-01-broken.md could not be read") == 1
