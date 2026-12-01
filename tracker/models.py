"""SQLAlchemy models for the progress tracker (spec section 5)."""

from __future__ import annotations

from datetime import date, datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    SmallInteger,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, validates

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _now():
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("auth_source IN ('local', 'sso')", name="auth_source"),
        CheckConstraint("status IN ('pending', 'active', 'disabled', 'deleted', 'declined')", name="status"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(Text)
    full_name: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str | None] = mapped_column(Text)
    sso_subject: Mapped[str | None] = mapped_column(Text, unique=True)
    auth_source: Mapped[str] = mapped_column(Text, default="local", server_default="local")
    status: Mapped[str] = mapped_column(Text, default="pending", server_default="pending")
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # Raised on sign-out and by End sessions: every session started before then stops working (auth/session.py).
    session_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = _now()
    # What's new: when the person last opened the page (null: never; counts from created_at) and last closed a banner.
    whats_new_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    banner_closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @validates("email")
    def _normalise_email(self, _key: str, value: str) -> str:
        return value.strip().lower()


# A deleted person keeps their row, and so their name in the history, but no longer holds their email: it is free for
# a new account.
Index("uq_users_email", User.email, unique=True, postgresql_where=text("status <> 'deleted'"))


class Region(Base):
    __tablename__ = "regions"
    __table_args__ = (CheckConstraint("colour BETWEEN 1 AND 8", name="colour"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    colour: Mapped[int] = mapped_column(SmallInteger, default=1, server_default=text("1"))  # REGION_COLOURS, from 1
    retired: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = _now()


Index("uq_regions_code_lower", func.lower(Region.code), unique=True)
Index("uq_regions_name_lower", func.lower(Region.name), unique=True)


class RegionGrant(Base):
    """A role on every tracker covering the region, held by one person."""

    __tablename__ = "region_grants"
    __table_args__ = (
        CheckConstraint("role IN ('viewer', 'editor', 'owner')", name="role"),
        Index("ix_region_grants_user_id", "user_id"),
    )

    region_id: Mapped[int] = mapped_column(ForeignKey("regions.id", ondelete="RESTRICT"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class Location(Base):
    __tablename__ = "locations"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    region_id: Mapped[int] = mapped_column(ForeignKey("regions.id", ondelete="RESTRICT"))
    city: Mapped[str] = mapped_column(Text)
    code: Mapped[str | None] = mapped_column(Text)
    country_code: Mapped[str | None] = mapped_column(Text)
    retired: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = _now()

    # The target of a team's (location, region) key, so a team's region always equals its location's region.
    __table_args__ = (UniqueConstraint("id", "region_id", name="uq_locations_id_region_id"),)


Index("uq_locations_code_lower", func.lower(Location.code), unique=True)
Index("uq_locations_city_country_code", func.lower(Location.city), Location.country_code, unique=True)
Index("ix_locations_region_id", Location.region_id)


class BusinessLine(Base):
    __tablename__ = "business_lines"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    retired: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = _now()


Index("uq_business_lines_name_lower", func.lower(BusinessLine.name), unique=True)


class Team(Base):
    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    region_id: Mapped[int | None] = mapped_column(ForeignKey("regions.id", ondelete="RESTRICT"))
    location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = _now()

    # A team has a region and, optionally, a location in that region. Moving a location to another region moves its
    # teams with it (ON UPDATE CASCADE).
    __table_args__ = (
        ForeignKeyConstraint(
            ["location_id", "region_id"],
            ["locations.id", "locations.region_id"],
            name="fk_teams_location_id_region_id_locations",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        CheckConstraint("location_id IS NULL OR region_id IS NOT NULL", name="location_has_region"),
    )


Index("uq_teams_name_lower", func.lower(Team.name), unique=True)
Index("ix_teams_region_id", Team.region_id)
Index("ix_teams_location_id", Team.location_id)


class TeamParent(Base):
    """A link from a team to one of its higher teams; a team without links is top level."""

    __tablename__ = "team_parents"
    __table_args__ = (
        CheckConstraint("team_id <> parent_id", name="not_self"),
        Index("ix_team_parents_parent_id", "parent_id"),
        # One main higher team per team: where the Teams screens show it (tracker/teams/tree.py set_team_parents).
        Index("uq_team_parents_main", "team_id", unique=True, postgresql_where=text("is_main")),
    )

    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"), primary_key=True)
    is_main: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


class TeamMember(Base):
    __tablename__ = "team_members"
    __table_args__ = (
        CheckConstraint("role IN ('viewer', 'editor', 'owner')", name="role"),
        Index("ix_team_members_user_id", "user_id"),
    )

    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(Text)


class PermissionSet(Base):
    __tablename__ = "permission_sets"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = _now()


Index("uq_permission_sets_name_lower", func.lower(PermissionSet.name), unique=True)


class PermissionSetPermission(Base):
    __tablename__ = "permission_set_permissions"

    set_id: Mapped[int] = mapped_column(ForeignKey("permission_sets.id", ondelete="CASCADE"), primary_key=True)
    permission: Mapped[str] = mapped_column(Text, primary_key=True)


class PermissionSetHolder(Base):
    __tablename__ = "permission_set_holders"
    __table_args__ = (
        CheckConstraint("num_nonnulls(team_id, user_id) = 1", name="one_holder"),
        Index(
            "uq_permission_set_holders_set_team",
            "set_id",
            "team_id",
            unique=True,
            postgresql_where=text("team_id IS NOT NULL"),
        ),
        Index(
            "uq_permission_set_holders_set_user",
            "set_id",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    set_id: Mapped[int] = mapped_column(ForeignKey("permission_sets.id", ondelete="CASCADE"))
    team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))


class Tracker(Base):
    __tablename__ = "trackers"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'archived')", name="status"),
        CheckConstraint("week_ending_weekday BETWEEN 0 AND 6", name="weekday"),
        CheckConstraint("last_week_ending >= first_week_ending", name="span_order"),
        CheckConstraint("last_week_ending - first_week_ending <= 721", name="span_104_weeks"),
        CheckConstraint("moving_average_weeks BETWEEN 1 AND 12", name="moving_average_weeks"),
        Index("ix_trackers_team_id", "team_id"),
        Index("ix_trackers_business_line_id", "business_line_id"),
        Index("ix_trackers_lead_user_id", "lead_user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    unit_label: Mapped[str] = mapped_column(Text, default="", server_default="")
    group_label: Mapped[str] = mapped_column(Text, default="", server_default="")
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    status: Mapped[str] = mapped_column(Text, default="active", server_default="active")
    week_ending_weekday: Mapped[int] = mapped_column(SmallInteger)
    first_week_ending: Mapped[date] = mapped_column(Date)
    last_week_ending: Mapped[date] = mapped_column(Date)
    target_completion: Mapped[date | None] = mapped_column(Date)
    completed_before_first: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    moving_average_weeks: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    send_time: Mapped[time] = mapped_column(Time, default=time(17, 0), server_default=text("'17:00'"))
    send_timezone: Mapped[str] = mapped_column(Text, default="Europe/London", server_default="Europe/London")
    schedule_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"))
    business_line_id: Mapped[int | None] = mapped_column(ForeignKey("business_lines.id", ondelete="RESTRICT"))
    lead_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))  # person in charge
    created_at: Mapped[datetime] = _now()


class TargetChange(Base):
    """One change of a tracker's target completion date: set, moved or removed, with who made it and why."""

    __tablename__ = "target_changes"
    __table_args__ = (Index("ix_target_changes_tracker_id_id", "tracker_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    tracker_id: Mapped[int] = mapped_column(ForeignKey("trackers.id", ondelete="CASCADE"))
    changed_at: Mapped[datetime] = _now()
    changed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    old_date: Mapped[date | None] = mapped_column(Date)
    new_date: Mapped[date | None] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text, default="", server_default="")


class TrackerRegion(Base):
    __tablename__ = "tracker_regions"
    __table_args__ = (Index("ix_tracker_regions_region_id", "region_id"),)

    tracker_id: Mapped[int] = mapped_column(ForeignKey("trackers.id", ondelete="CASCADE"), primary_key=True)
    region_id: Mapped[int] = mapped_column(ForeignKey("regions.id", ondelete="RESTRICT"), primary_key=True)


class TrackerRole(Base):
    __tablename__ = "tracker_roles"
    __table_args__ = (CheckConstraint("role IN ('viewer', 'editor', 'owner')", name="role"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    tracker_id: Mapped[int] = mapped_column(ForeignKey("trackers.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(Text)


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_at", "at"),
        Index("ix_audit_log_target_user_id", "target_user_id"),
        Index("ix_audit_log_action", "action"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    tracker_id: Mapped[int | None] = mapped_column(ForeignKey("trackers.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(Text)
    entity: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[str | None] = mapped_column(Text)
    detail: Mapped[dict | None] = mapped_column(JSONB)
    target_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Group(Base):
    __tablename__ = "groups"
    __table_args__ = (
        UniqueConstraint("tracker_id", "name", name="uq_groups_tracker_id_name"),
        CheckConstraint("baseline >= 0", name="baseline"),
        CheckConstraint("starting_completed >= 0", name="starting_completed"),
        CheckConstraint("ready_not_complete >= 0", name="ready_not_complete"),
        CheckConstraint("rag IN ('Green', 'Amber', 'Red')", name="rag"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    tracker_id: Mapped[int] = mapped_column(ForeignKey("trackers.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    baseline: Mapped[int] = mapped_column(Integer)
    starting_completed: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    ready_not_complete: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    planned_completion: Mapped[date | None] = mapped_column(Date)
    rag: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str] = mapped_column(Text, default="", server_default="")
    retired: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class CompletionEntry(Base):
    __tablename__ = "completion_entries"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity"),
        Index("ix_completion_entries_tracker_week", "tracker_id", "week_ending"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    tracker_id: Mapped[int] = mapped_column(ForeignKey("trackers.id", ondelete="CASCADE"))
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"))
    entry_date: Mapped[date] = mapped_column(Date)
    week_ending: Mapped[date] = mapped_column(Date)
    quantity: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()


class Week(Base):
    __tablename__ = "weeks"

    tracker_id: Mapped[int] = mapped_column(ForeignKey("trackers.id", ondelete="CASCADE"), primary_key=True)
    week_ending: Mapped[date] = mapped_column(Date, primary_key=True)
    target: Mapped[int | None] = mapped_column(Integer)
    imported_actual: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(Text, default="", server_default="")  # why the target is what it is


class ReportInput(Base):
    __tablename__ = "report_inputs"
    __table_args__ = (CheckConstraint("status IN ('Green', 'Amber', 'Red')", name="status"),)

    tracker_id: Mapped[int] = mapped_column(ForeignKey("trackers.id", ondelete="CASCADE"), primary_key=True)
    week_ending: Mapped[date] = mapped_column(Date, primary_key=True)
    status: Mapped[str | None] = mapped_column(Text)
    headline: Mapped[str] = mapped_column(Text, default="", server_default="")
    decisions: Mapped[str] = mapped_column(Text, default="", server_default="")
    prepared_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Risk(Base):
    __tablename__ = "risks"
    __table_args__ = (
        UniqueConstraint("tracker_id", "ref", name="uq_risks_tracker_id_ref"),
        CheckConstraint("status IN ('Open', 'In progress', 'Closed')", name="status"),
        CheckConstraint("rag IN ('Green', 'Amber', 'Red')", name="rag"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    tracker_id: Mapped[int] = mapped_column(ForeignKey("trackers.id", ondelete="CASCADE"))
    ref: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    impact: Mapped[str] = mapped_column(Text, default="", server_default="")
    group_id: Mapped[int | None] = mapped_column(ForeignKey("groups.id", ondelete="SET NULL"))
    owner_role: Mapped[str] = mapped_column(Text, default="", server_default="")
    raised_on: Mapped[date | None] = mapped_column(Date)
    target_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, default="Open", server_default="Open")
    rag: Mapped[str | None] = mapped_column(Text)
    latest_update: Mapped[str] = mapped_column(Text, default="", server_default="")


class Recipient(Base):
    __tablename__ = "recipients"
    __table_args__ = (UniqueConstraint("tracker_id", "email", name="uq_recipients_tracker_id_email"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    tracker_id: Mapped[int] = mapped_column(ForeignKey("trackers.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text, default="", server_default="")


class EmailTemplate(Base):
    __tablename__ = "email_templates"

    tracker_id: Mapped[int] = mapped_column(ForeignKey("trackers.id", ondelete="CASCADE"), primary_key=True)
    subject: Mapped[str] = mapped_column(Text)
    body_html: Mapped[str] = mapped_column(Text)


class ReportReminder(Base):
    """The reminder for one tracker and week, sent to the person in charge before the automatic send (one at most)."""

    __tablename__ = "report_reminders"

    tracker_id: Mapped[int] = mapped_column(ForeignKey("trackers.id", ondelete="CASCADE"), primary_key=True)
    week_ending: Mapped[date] = mapped_column(Date, primary_key=True)
    recipients: Mapped[list] = mapped_column(JSONB)
    sent_at: Mapped[datetime] = _now()


class CalendarReminder(Base):
    """One person's calendar reminder for one tracker: whether it is switched on and what was last delivered.

    ``sent_state`` and ``sent_fingerprint`` describe the invitation the person's calendar holds now; ``sequence`` is the
    ``SEQUENCE`` of the last delivery.
    """

    __tablename__ = "calendar_reminders"
    __table_args__ = (
        CheckConstraint("sent_state IN ('none', 'sent', 'cancelled')", name="sent_state"),
        Index("ix_calendar_reminders_tracker_id", "tracker_id"),
    )

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    tracker_id: Mapped[int] = mapped_column(ForeignKey("trackers.id", ondelete="CASCADE"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    sequence: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    sent_state: Mapped[str] = mapped_column(Text, default="none", server_default="none")
    sent_fingerprint: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class CalendarReminderEvent(Base):
    """One thing that happened to a person's calendar reminder for a tracker: a switch, a delivery or a download."""

    __tablename__ = "calendar_reminder_events"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('switched_on', 'switched_off', 'sent', 'updated', 'cancelled', 'failed', 'downloaded')",
            name="kind",
        ),
        Index("ix_calendar_reminder_events_user_id_tracker_id_at", "user_id", "tracker_id", "at"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    tracker_id: Mapped[int] = mapped_column(ForeignKey("trackers.id", ondelete="CASCADE"))
    at: Mapped[datetime] = _now()
    kind: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text, default="", server_default="")


class ReportSend(Base):
    __tablename__ = "report_sends"
    __table_args__ = (
        CheckConstraint("trigger IN ('scheduled', 'manual')", name="trigger"),
        CheckConstraint("status IN ('sending', 'sent', 'queued', 'failed')", name="status"),
        Index(
            "uq_report_sends_scheduled_week",
            "tracker_id",
            "week_ending",
            unique=True,
            postgresql_where=text("trigger = 'scheduled'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    tracker_id: Mapped[int] = mapped_column(ForeignKey("trackers.id", ondelete="CASCADE"))
    week_ending: Mapped[date] = mapped_column(Date)
    trigger: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    recipients: Mapped[list] = mapped_column(JSONB)
    pdf: Mapped[bytes | None] = mapped_column(LargeBinary)
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class LoginFailure(Base):
    """One refused sign-in, counted by the sign-in limiter (auth/throttle.py) once for the account (the email entered)
    and once for the address (the client's IP). Kept in the database so every worker and every instance shares one
    count, and a restart or deploy does not reset it; rows older than a day are deleted."""

    __tablename__ = "login_failures"
    __table_args__ = (
        CheckConstraint("kind IN ('account', 'address')", name="kind"),
        Index("ix_login_failures_kind_value_at", "kind", "value", "at"),
        Index("ix_login_failures_at", "at"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    value: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ExportRequest(Base):
    """One PDF or PNG report download, counted by the per-person export limit (report/limits.py). Kept in the database
    so every worker shares one count; rows older than an hour are deleted."""

    __tablename__ = "export_requests"
    __table_args__ = (Index("ix_export_requests_user_id_at", "user_id", "at"), Index("ix_export_requests_at", "at"))

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FeedbackRequest(Base):
    """One idea or problem sent by a signed-in person; a conversation with the people who run the application."""

    __tablename__ = "feedback_requests"
    __table_args__ = (
        CheckConstraint("kind IN ('idea', 'problem')", name="kind"),
        CheckConstraint(
            "status IN ('new', 'under_review', 'waiting', 'planned', 'done', 'will_not_do', 'withdrawn')",
            name="status",
        ),
        Index("ix_feedback_requests_status_last_activity_at", "status", "last_activity_at"),
        Index("ix_feedback_requests_sender_id", "sender_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    details: Mapped[str] = mapped_column(Text, default="", server_default="")
    status: Mapped[str] = mapped_column(Text, default="new", server_default="new")
    sender_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    page_title: Mapped[str] = mapped_column(Text, default="", server_default="")
    page_url: Mapped[str] = mapped_column(Text, default="", server_default="")
    browser: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = _now()
    last_activity_at: Mapped[datetime] = _now()
    sender_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_note: Mapped[str] = mapped_column(Text, default="", server_default="")


class FeedbackMessage(Base):
    """One entry in a request's conversation: a message, an update, a question, a status change or an email note."""

    __tablename__ = "feedback_messages"
    __table_args__ = (
        CheckConstraint("role IN ('sender', 'reviewer', 'system')", name="role"),
        CheckConstraint("kind IN ('message', 'update', 'question', 'status', 'email')", name="kind"),
        Index("ix_feedback_messages_request_id_id", "request_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("feedback_requests.id", ondelete="CASCADE"))
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    role: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, default="", server_default="")
    status_from: Mapped[str | None] = mapped_column(Text)
    status_to: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class FeedbackFile(Base):
    """A file that came with a message, kept in the database."""

    __tablename__ = "feedback_files"
    __table_args__ = (
        Index("ix_feedback_files_request_id", "request_id"),
        Index("ix_feedback_files_message_id", "message_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("feedback_requests.id", ondelete="CASCADE"))
    message_id: Mapped[int] = mapped_column(ForeignKey("feedback_messages.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(Text)
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = _now()


class ChangeNote(Base):
    """One change note from ``changes/<key>.md``: loaded as a draft, then published, hidden or deleted by a holder of
    Manage what's new. A deleted note keeps its row so the loader never brings its file back."""

    __tablename__ = "change_notes"
    __table_args__ = (
        CheckConstraint("suggest IN ('suggested', 'no', 'internal')", name="suggest"),
        CheckConstraint("status IN ('draft', 'published', 'hidden', 'deleted')", name="status"),
        Index("ix_change_notes_status_published_at", "status", "published_at"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    key: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    area: Mapped[str] = mapped_column(Text)
    audience: Mapped[str] = mapped_column(Text)
    help_topic: Mapped[str | None] = mapped_column(Text)
    pr: Mapped[int | None] = mapped_column(Integer)
    suggest: Mapped[str] = mapped_column(Text, default="no", server_default="no")
    status: Mapped[str] = mapped_column(Text, default="draft", server_default="draft")
    announce: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    announce_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()
