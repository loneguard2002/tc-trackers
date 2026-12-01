import pytest
from alembic import command
from conftest import alembic_config
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError


def _user_columns(db) -> set[str]:
    return {c["name"] for c in inspect(db.get_bind()).get_columns("users")}


def test_change_notes_table_and_user_columns_come_and_go(db):
    try:
        command.downgrade(alembic_config(), "0023")
        command.upgrade(alembic_config(), "0024")
        insert = (
            "INSERT INTO change_notes (key, title, body, area, audience, suggest) "
            "VALUES (:k, 'A title', 'Some words.', 'teams', 'everyone', 'no') RETURNING status, announce"
        )
        status, announce = db.execute(text(insert), {"k": "2026-12-01-one"}).one()
        assert (status, announce) == ("draft", False)
        db.commit()
        with pytest.raises(IntegrityError):
            db.execute(
                text(
                    "INSERT INTO change_notes (key, title, body, area, audience, suggest, status) "
                    "VALUES ('2026-12-01-two', 't', 'b', 'teams', 'everyone', 'no', 'live')"
                )
            )
        db.rollback()
        assert {"whats_new_seen_at", "banner_closed_at"} <= _user_columns(db)
        db.commit()
        command.downgrade(alembic_config(), "0023")
        assert "change_notes" not in inspect(db.get_bind()).get_table_names()
        assert not {"whats_new_seen_at", "banner_closed_at"} & _user_columns(db)
    finally:
        db.rollback()
        command.upgrade(alembic_config(), "head")
        db.execute(text("DELETE FROM change_notes"))
        db.commit()
