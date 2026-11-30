"""Migration 0023: the database takes trackers of up to 104 weeks, and going back is refused while one is longer."""

from datetime import date, timedelta

import pytest
from alembic import command
from conftest import alembic_config
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

FIRST = date(2026, 9, 4)


def span_checks(db) -> set[str]:
    rows = db.execute(text("SELECT conname FROM pg_constraint WHERE conname LIKE 'ck_trackers_span_%'")).scalars()
    return set(rows)


def test_the_database_takes_two_years_and_refuses_more(db, tracker_factory):
    tracker = tracker_factory(first_week_ending=FIRST, last_week_ending=FIRST + timedelta(weeks=103))
    db.commit()
    tracker.last_week_ending = FIRST + timedelta(weeks=104)
    with pytest.raises(IntegrityError, match="ck_trackers_span_104_weeks"):
        db.commit()
    db.rollback()


def test_downgrade_is_refused_while_a_tracker_is_longer_than_52_weeks(db, tracker_factory):
    tracker_factory(name="Long rollout", first_week_ending=FIRST, last_week_ending=FIRST + timedelta(weeks=103))
    db.commit()
    try:
        with pytest.raises(Exception, match="Long rollout"):
            command.downgrade(alembic_config(), "0022")
        db.rollback()
        assert "ck_trackers_span_104_weeks" in span_checks(db)
    finally:
        db.rollback()
        command.upgrade(alembic_config(), "head")


def test_downgrade_restores_the_52_week_check(db):
    try:
        command.downgrade(alembic_config(), "0022")
        assert span_checks(db) == {"ck_trackers_span_52_weeks", "ck_trackers_span_order"}
    finally:
        db.rollback()
        command.upgrade(alembic_config(), "head")
    assert span_checks(db) == {"ck_trackers_span_104_weeks", "ck_trackers_span_order"}
