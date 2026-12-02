"""Admin › What's new: loading drafts, editing, publishing, announcing, hiding and deleting (database)."""

from __future__ import annotations

import html
import re
from datetime import timedelta

import pytest
from conftest import post, sign_in
from sqlalchemy import select

from tracker.models import AuditLog, ChangeNote
from tracker.whatsnew import loader

URL = "/admin/whats-new"
NOTE = "---\ntitle: {title}\narea: teams\naudience: everyone\nannounce: {announce}\n---\nSome words.\n"


@pytest.fixture(autouse=True)
def changes_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(loader, "CHANGES_DIR", tmp_path)
    return tmp_path


def _file(folder, key: str, title: str = "Org chart", announce: str = "no") -> None:
    (folder / f"{key}.md").write_text(NOTE.format(title=title, announce=announce), encoding="utf-8")


@pytest.fixture
def keeper(client, user_factory, give_set):
    user = user_factory(full_name="Kim Keeper")
    give_set(["manage_whats_new"], user=user)
    sign_in(client, user)
    return user


def text_of(response) -> str:
    return html.unescape(response.get_data(as_text=True))


def _draft(db, changes_folder, key="2026-12-01-org-chart", **kwargs) -> ChangeNote:
    _file(changes_folder, key, **kwargs)
    loader.load_changes(db)
    return db.scalar(select(ChangeNote).where(ChangeNote.key == key))


def _fields(**overrides) -> dict:
    values = {"title": "Org chart", "body": "Some words.", "area": "teams", "audience": "everyone", "help_topic": ""}
    values.update(overrides)
    return values


def _actions(db, action: str) -> list[AuditLog]:
    return db.scalars(select(AuditLog).where(AuditLog.action == action)).all()


def test_admin_page_needs_the_permission(client, user_factory, give_set):
    plain = user_factory()
    sign_in(client, plain)
    assert client.get(URL).status_code == 403
    keeper = user_factory()
    give_set(["manage_whats_new"], user=keeper)
    sign_in(client, keeper)
    assert client.get(URL).status_code == 200
    sign_in(client, user_factory(is_admin=True))
    assert client.get(URL).status_code == 200


def test_opening_the_page_loads_new_notes(client, keeper, changes_folder):
    _file(changes_folder, "2026-12-01-org-chart", title="Teams: the Org chart")
    page = text_of(client.get(URL))
    assert "Teams: the Org chart" in page
    assert "2026-12-01-org-chart.md" in page


def test_publish_sets_time_and_logs(client, db, keeper, changes_folder):
    note = _draft(db, changes_folder)
    response = post(client, f"{URL}/{note.id}/publish", _fields(announce="1"))
    assert response.status_code == 302
    db.expire_all()
    assert note.status == "published"
    assert note.published_by == keeper.id
    assert note.announce is True
    assert note.announce_until == note.published_at + timedelta(days=14)
    entries = _actions(db, "whats_new_published")
    assert len(entries) == 1
    assert entries[0].detail == {"title": "Org chart", "announced": True}


def test_publish_from_a_closed_card_keeps_the_saved_fields(client, db, keeper, changes_folder):
    note = _draft(db, changes_folder, title="Kept as loaded")
    post(client, f"{URL}/{note.id}/publish")
    db.expire_all()
    assert (note.status, note.title, note.announce_until) == ("published", "Kept as loaded", None)


def test_publish_again_after_unpublish_counts_as_new(client, db, keeper, changes_folder):
    note = _draft(db, changes_folder)
    post(client, f"{URL}/{note.id}/publish", _fields())
    db.expire_all()
    first = note.published_at
    post(client, f"{URL}/{note.id}/unpublish")
    db.expire_all()
    assert note.status == "draft"
    post(client, f"{URL}/{note.id}/publish", _fields())
    db.expire_all()
    assert note.published_at > first
    assert len(_actions(db, "whats_new_unpublished")) == 1


def test_saving_a_published_note_keeps_it_live(client, db, keeper, changes_folder):
    note = _draft(db, changes_folder)
    post(client, f"{URL}/{note.id}/publish", _fields())
    db.expire_all()
    published_at = note.published_at
    post(client, f"{URL}/{note.id}/save", _fields(title="Org chart, corrected"))
    db.expire_all()
    assert (note.status, note.title, note.published_at) == ("published", "Org chart, corrected", published_at)
    assert len(_actions(db, "whats_new_edited")) == 1
    post(client, f"{URL}/{note.id}/save", _fields(title="Org chart, corrected"))
    assert len(_actions(db, "whats_new_edited")) == 1  # nothing changed, nothing logged


def test_ticking_announce_on_a_published_note_starts_the_banner(client, db, keeper, changes_folder):
    note = _draft(db, changes_folder)
    post(client, f"{URL}/{note.id}/publish", _fields())
    post(client, f"{URL}/{note.id}/save", _fields(announce="1"))
    db.expire_all()
    assert note.announce is True and note.announce_until is not None
    post(client, f"{URL}/{note.id}/stop-announcing")
    db.expire_all()
    assert (note.announce, note.announce_until) == (False, None)
    assert len(_actions(db, "whats_new_announce_stopped")) == 1


def test_save_rejects_bad_fields(client, db, keeper, changes_folder):
    note = _draft(db, changes_folder)
    response = post(client, f"{URL}/{note.id}/save", _fields(title="x" * 81, body="Typed text"))
    assert response.status_code == 200
    page = text_of(response)
    assert "Keep the title to 80 characters at most." in page
    assert "Typed text" in page
    db.expire_all()
    assert note.title == "Org chart"


def test_preview_shows_typed_text_without_saving(client, db, keeper, changes_folder):
    note = _draft(db, changes_folder)
    response = post(client, f"{URL}/{note.id}/preview", _fields(body="Previewed words"))
    assert response.status_code == 200
    assert "Previewed words" in text_of(response)
    db.expire_all()
    assert note.body == "Some words."


def test_hide_move_to_drafts_delete(client, db, keeper, changes_folder):
    note = _draft(db, changes_folder)
    post(client, f"{URL}/{note.id}/hide")
    db.expire_all()
    assert note.status == "hidden"
    post(client, f"{URL}/{note.id}/to-drafts")
    db.expire_all()
    assert note.status == "draft"
    post(client, f"{URL}/{note.id}/publish", _fields())
    assert post(client, f"{URL}/{note.id}/delete").status_code == 409
    post(client, f"{URL}/{note.id}/unpublish")
    assert post(client, f"{URL}/{note.id}/delete").status_code == 302
    db.expire_all()
    assert note.status == "deleted"
    assert client.get(f"{URL}?edit={note.id}").status_code == 404
    assert "Org chart" not in text_of(client.get(URL))
    for action in ("whats_new_hidden", "whats_new_unhidden", "whats_new_deleted"):
        assert len(_actions(db, action)) == 1


def test_delete_asks_first(client, db, keeper, changes_folder):
    note = _draft(db, changes_folder)
    page = text_of(client.get(f"{URL}?confirm={note.id}"))
    assert "Delete this note for good?" in page


def test_unknown_note_is_404(client, keeper):
    assert post(client, f"{URL}/999/publish").status_code == 404


def test_drafts_count_in_the_menu(client, db, keeper, changes_folder):
    _file(changes_folder, "2026-12-01-one")
    page = text_of(client.get(URL))
    assert 'title="waiting for approval">1<' in page


def test_load_failures_are_shown(client, keeper, changes_folder):
    (changes_folder / "2026-12-01-broken.md").write_text("nothing\n", encoding="utf-8")
    page = text_of(client.get(URL))
    assert "2026-12-01-broken.md" in page
    assert "could not be read" in page


def test_a_stale_audience_stays_selected_instead_of_widening(client, db, keeper):
    note = ChangeNote(
        key="2026-12-01-stale",
        title="Stale",
        body="Words.",
        area="retired_area",
        audience="manage_retired",
        suggest="no",
    )
    db.add(note)
    db.commit()
    page = client.get(f"{URL}?edit={note.id}").get_data(as_text=True)
    assert '<option value="manage_retired" selected>' in page
    assert '<option value="retired_area" selected>' in page
    response = post(client, f"{URL}/{note.id}/save", _fields(area="retired_area", audience="manage_retired"))
    assert "Unknown audience" in text_of(response) or "Unknown area" in text_of(response)
    db.expire_all()
    assert note.audience == "manage_retired"


def test_edited_entries_say_what_changed(client, db, keeper, changes_folder):
    note = _draft(db, changes_folder)
    post(client, f"{URL}/{note.id}/save", _fields(title="Org chart, corrected", audience="manage_teams"))
    detail = _actions(db, "whats_new_edited")[0].detail
    assert detail["before"] == {"title": "Org chart", "audience": "everyone"}
    assert detail["after"] == {"title": "Org chart, corrected", "audience": "manage_teams"}


def test_the_open_cards_side_buttons_skip_the_form_checks(client, db, keeper, changes_folder):
    note = _draft(db, changes_folder)
    page = client.get(f"{URL}?edit={note.id}").get_data(as_text=True)
    hide = page[page.index("whatsnew.hide") if "whatsnew.hide" in page else page.index(f"/{note.id}/hide") :]
    assert "formnovalidate" in hide[: hide.index(">")]
    assert "do not save what you typed" in text_of(client.get(f"{URL}?edit={note.id}"))


def test_an_open_published_card_offers_stop_announcing(client, db, keeper, changes_folder):
    note = _draft(db, changes_folder)
    post(client, f"{URL}/{note.id}/publish", _fields(announce="1"))
    page = client.get(f"{URL}?edit={note.id}").get_data(as_text=True)
    start = page.index(f'formaction="/admin/whats-new/{note.id}/stop-announcing"')
    assert "formnovalidate" in page[start : page.index(">", start)]
    unpublish = page.index(f'formaction="/admin/whats-new/{note.id}/unpublish"')
    assert "formnovalidate" in page[unpublish : page.index(">", unpublish)]


def test_an_open_hidden_card_offers_move_to_drafts_not_hide(client, db, keeper, changes_folder):
    note = _draft(db, changes_folder)
    post(client, f"{URL}/{note.id}/hide")
    page = client.get(f"{URL}?edit={note.id}").get_data(as_text=True)
    assert f'formaction="/admin/whats-new/{note.id}/to-drafts"' in page
    assert f'formaction="/admin/whats-new/{note.id}/hide"' not in page


def test_the_help_picker_names_section_and_step(client, db, keeper, changes_folder):
    note = _draft(db, changes_folder)
    page = text_of(client.get(f"{URL}?edit={note.id}"))
    assert ">Getting started › Whole section<" in page
    assert re.search(r">Getting started › [^<]+<", page.replace(">Getting started › Whole section<", ""))
