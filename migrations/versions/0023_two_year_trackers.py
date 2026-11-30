"""Trackers can span up to 104 weeks, two years (the owner, 30 Nov 2026). Going back to 52 weeks is refused while a
tracker is longer, naming it, so a rollback never cuts a tracker short.

Revision ID: 0023
Revises: 0022
"""

from alembic import op
from sqlalchemy import text

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_trackers_span_52_weeks"), "trackers", type_="check")
    op.create_check_constraint(
        op.f("ck_trackers_span_104_weeks"), "trackers", "last_week_ending - first_week_ending <= 721"
    )


def downgrade() -> None:
    longer = (
        op.get_bind()
        .execute(text("SELECT name FROM trackers WHERE last_week_ending - first_week_ending > 357 ORDER BY name"))
        .scalars()
        .all()
    )
    if longer:
        raise RuntimeError("Cannot go back to 52 weeks: these trackers are longer: " + ", ".join(longer))
    op.drop_constraint(op.f("ck_trackers_span_104_weeks"), "trackers", type_="check")
    op.create_check_constraint(
        op.f("ck_trackers_span_52_weeks"), "trackers", "last_week_ending - first_week_ending <= 357"
    )
