"""Who sees each change note, the unread count and the banner (database)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import event

from tracker.models import ChangeNote
from tracker.whatsnew import service

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
LONG_AGO = datetime(2020, 1, 1, tzinfo=timezone.utc)


def _note(db, key, audience="everyone", published_at=NOW, announce=False, status="published", until=None):
    note = ChangeNote(
        key=key,
        title=key,
        body="Words.",
        area="general",
        audience=audience,
        suggest="no",
        status=status,
        announce=announce,
        published_at=published_at if status == "published" else None,
        announce_until=until or (published_at + timedelta(days=14) if announce else None),
    )
    db.add(note)
    db.commit()
    return note


def _person(user_factory, **values):
    values.setdefault("created_at", LONG_AGO)
    return user_factory(**values)


def test_can_see_everyone_admin_owners_editors_permission(db, user_factory, tracker_factory, grant, give_set):
    plain = _person(user_factory)
    admin = _person(user_factory, is_admin=True)
    editor = _person(user_factory)
    owner = _person(user_factory)
    keeper = _person(user_factory)
    tracker = tracker_factory()
    grant(editor, tracker, "editor")
    grant(owner, tracker, "owner")
    give_set(["manage_teams"], user=keeper)

    def sees(user):
        return {a for a in ("everyone", "admin", "owners", "editors", "manage_teams") if service.can_see(db, user, a)}

    assert sees(plain) == {"everyone"}
    assert sees(admin) == {"everyone", "admin", "owners", "editors", "manage_teams"}
    assert sees(editor) == {"everyone", "editors"}
    assert sees(owner) == {"everyone", "editors", "owners"}
    assert sees(keeper) == {"everyone", "manage_teams"}
    assert service.can_see(db, admin, "manage_retired_thing") is True
    assert service.can_see(db, keeper, "manage_retired_thing") is False


def test_visible_published_newest_first_and_by_area(db, user_factory):
    person = _person(user_factory)
    _note(db, "old", published_at=NOW - timedelta(days=3))
    _note(db, "new", published_at=NOW)
    _note(db, "draft", status="draft")
    _note(db, "admins", audience="admin")
    assert [n.key for n in service.visible_published(db, person)] == ["new", "old"]
    assert service.visible_published(db, person, area="teams") == []


def test_unread_counts_from_last_visit_or_account_creation(db, user_factory):
    person = _person(user_factory, created_at=NOW - timedelta(days=5))
    _note(db, "before-account", published_at=NOW - timedelta(days=10))
    _note(db, "after-account", published_at=NOW - timedelta(days=1))
    assert service.seen_since(person) == NOW - timedelta(days=5)
    assert service.unread_count(db, person) == 1
    service.mark_seen(db, person, NOW)
    db.commit()
    assert service.unread_count(db, person) == 0
    _note(db, "later", published_at=NOW + timedelta(hours=1))
    assert service.unread_count(db, person) == 1


def test_drafts_count_ignores_other_statuses(db):
    _note(db, "a", status="draft")
    _note(db, "b", status="draft")
    _note(db, "c", status="hidden")
    _note(db, "d", status="deleted")
    _note(db, "e")
    assert service.drafts_count(db) == 2


def test_banner_newest_announced_visible_unexpired(db, user_factory):
    person = _person(user_factory)
    _note(db, "expired", announce=True, published_at=NOW - timedelta(days=20))
    _note(db, "not-for-them", audience="admin", announce=True)
    _note(db, "quiet")
    assert service.current_banner(db, person, NOW) is None
    _note(db, "older", announce=True, published_at=NOW - timedelta(days=2))
    _note(db, "newer", announce=True, published_at=NOW - timedelta(days=1))
    assert service.current_banner(db, person, NOW).key == "newer"


def test_banner_uses_publish_time_not_id(db, user_factory):
    person = _person(user_factory)
    first_loaded = _note(db, "a", status="draft")
    _note(db, "b", announce=True, published_at=NOW - timedelta(days=2))
    service.close_banner(db, person, NOW - timedelta(days=1))
    db.commit()
    assert service.current_banner(db, person, NOW) is None
    first_loaded.status = "published"
    first_loaded.published_at = NOW - timedelta(hours=1)
    first_loaded.announce = True
    first_loaded.announce_until = NOW + timedelta(days=14)
    db.commit()
    assert service.current_banner(db, person, NOW).key == "a"


def test_close_banner_does_not_clear_unread(db, user_factory):
    person = _person(user_factory)
    _note(db, "big", announce=True)
    service.close_banner(db, person, NOW + timedelta(minutes=1))
    db.commit()
    assert service.current_banner(db, person, NOW + timedelta(minutes=2)) is None
    assert service.unread_count(db, person) == 1


class QueryCounter:
    """Counts the SQL statements sent through the session's engine while active."""

    def __init__(self, db):
        self.engine = db.get_bind()
        self.statements: list[str] = []

    def _count(self, _conn, _cursor, statement, *_args):
        self.statements.append(statement)

    def __enter__(self):
        event.listen(self.engine, "before_cursor_execute", self._count)
        return self

    def __exit__(self, *_exc):
        event.remove(self.engine, "before_cursor_execute", self._count)


def test_unread_count_with_nothing_new_is_one_query(db, user_factory):
    person = _person(user_factory)
    _note(db, "read-already", published_at=NOW - timedelta(days=3))
    person.whats_new_seen_at = NOW - timedelta(days=1)
    db.commit()
    with QueryCounter(db) as counter:
        assert service.unread_count(db, person) == 0
    assert len(counter.statements) == 1


def test_unread_count_reads_roles_only_when_something_is_new(db, user_factory):
    person = _person(user_factory)
    _note(db, "new", published_at=NOW)
    with QueryCounter(db) as counter:
        assert service.unread_count(db, person) == 1
    assert len(counter.statements) > 1


def test_an_administrators_reach_needs_no_queries(db, user_factory):
    admin = _person(user_factory, is_admin=True)
    with QueryCounter(db) as counter:
        person = service.reach(db, admin)
    assert counter.statements == []
    assert person.includes("admin") and person.includes("manage_teams") and person.includes("owners")


def test_reach_is_worked_out_once_per_request(app, db, user_factory, tracker_factory, grant):
    person = _person(user_factory)
    grant(person, tracker_factory(), "owner")
    with app.test_request_context("/"):
        first = service.reach(db, person)
        with QueryCounter(db) as counter:
            second = service.reach(db, person)
        assert counter.statements == []
        assert second == first and first.includes("owners")
    with app.test_request_context("/"):  # a new request works it out again
        with QueryCounter(db) as counter:
            service.reach(db, person)
        assert counter.statements
