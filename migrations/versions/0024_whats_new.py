"""What's new: change notes loaded from changes/*.md as drafts, published by holders of Manage what's new; each
person's last visit to What's new and last closed banner (the What's new spec, 1 Dec 2026).

Revision ID: 0024
Revises: 0023
"""

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

FALSE = sa.text("false")


def upgrade() -> None:
    op.create_table(
        "change_notes",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("area", sa.Text(), nullable=False),
        sa.Column("audience", sa.Text(), nullable=False),
        sa.Column("help_topic", sa.Text(), nullable=True),
        sa.Column("pr", sa.Integer(), nullable=True),
        sa.Column("suggest", sa.Text(), server_default="no", nullable=False),
        sa.Column("status", sa.Text(), server_default="draft", nullable=False),
        sa.Column("announce", sa.Boolean(), server_default=FALSE, nullable=False),
        sa.Column("announce_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("suggest IN ('suggested', 'no', 'internal')", name=op.f("ck_change_notes_suggest")),
        sa.CheckConstraint(
            "status IN ('draft', 'published', 'hidden', 'deleted')", name=op.f("ck_change_notes_status")
        ),
        sa.ForeignKeyConstraint(
            ["published_by"], ["users.id"], name=op.f("fk_change_notes_published_by_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_change_notes")),
        sa.UniqueConstraint("key", name=op.f("uq_change_notes_key")),
    )
    op.create_index("ix_change_notes_status_published_at", "change_notes", ["status", "published_at"])
    op.add_column("users", sa.Column("whats_new_seen_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("banner_closed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "banner_closed_at")
    op.drop_column("users", "whats_new_seen_at")
    op.drop_index("ix_change_notes_status_published_at", table_name="change_notes")
    op.drop_table("change_notes")
