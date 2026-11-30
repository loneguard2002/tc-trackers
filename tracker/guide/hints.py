"""Short notes at the places where a user gets stuck: no groups to record against, no targets set."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Group
from .content import words

NO_GROUPS_EDITOR = "No {groups} yet, so entries cannot be recorded. The tracker Owner adds them on the {Groups} tab."
NO_GROUPS_OWNER = "No {groups} yet, so entries cannot be recorded. Add at least one on the {Groups} tab."
NO_GROUPS_REPORT = "Add at least one {group} so people can record entries."
ADD_GROUPS_LINK = "Add {groups}"
NO_TARGETS = (
    "No weekly targets yet. Enter below how many {unit} you plan to complete each week. "
    "The report compares what was completed with these targets."
)


def has_active_group(session: Session, tracker_id: int) -> bool:
    """Whether the tracker has any group that is not retired."""
    return (
        session.scalar(select(Group.id).where(Group.tracker_id == tracker_id, Group.retired.is_(False)).limit(1))
        is not None
    )


def hint_text(text: str, label: str | None, unit: str | None = None) -> str:
    """A hint's text with the tracker's own words for its groups and its unit."""
    return text.format(unit=unit or "units", **words(label))
