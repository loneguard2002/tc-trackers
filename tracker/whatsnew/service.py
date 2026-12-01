"""Who sees each published change note, the unread count beside What's new, the drafts count beside Admin › What's
new, and the one banner on Home.

Visibility is worked out in Python over the published notes: the table stays small (a few notes per release).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth.permissions import PERMISSIONS, user_permissions
from ..auth.roles import ROLE_ORDER, tracker_roles
from ..models import ChangeNote, User


@dataclass(frozen=True)
class Reach:
    """What a person holds, for deciding which audiences include them."""

    is_admin: bool
    permissions: frozenset[str]
    best_role: int  # 0 none, then ROLE_ORDER's ranks

    def includes(self, audience: str) -> bool:
        if self.is_admin or audience == "everyone":
            return True
        if audience == "owners":
            return self.best_role >= ROLE_ORDER["owner"]
        if audience == "editors":
            return self.best_role >= ROLE_ORDER["editor"]
        if audience in PERMISSIONS:
            return audience in self.permissions
        return False  # "admin", or a permission that no longer exists: administrators only


def reach(session: Session, user: User) -> Reach:
    roles = tracker_roles(session, user)
    best = max((ROLE_ORDER[role] for role in roles.values()), default=0)
    return Reach(user.is_admin and user.status == "active", user_permissions(session, user), best)


def can_see(session: Session, user: User, audience: str) -> bool:
    return reach(session, user).includes(audience)


def visible_published(session: Session, user: User, area: str | None = None) -> list[ChangeNote]:
    """The published notes this person may see, newest first; only one area's when ``area`` is given."""
    query = select(ChangeNote).where(ChangeNote.status == "published")
    if area:
        query = query.where(ChangeNote.area == area)
    notes = session.scalars(query.order_by(ChangeNote.published_at.desc(), ChangeNote.id.desc())).all()
    if not notes:
        return []
    person = reach(session, user)
    return [note for note in notes if person.includes(note.audience)]


def seen_since(user: User) -> datetime:
    """When the person last opened What's new; a new account counts from its creation."""
    return user.whats_new_seen_at or user.created_at


def unread_count(session: Session, user: User) -> int:
    notes = visible_published(session, user)  # first: with nothing published, nothing about the person is read
    if not notes:
        return 0
    since = seen_since(user)
    return sum(1 for note in notes if note.published_at > since)


def drafts_count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(ChangeNote).where(ChangeNote.status == "draft")) or 0


def current_banner(session: Session, user: User, now: datetime) -> ChangeNote | None:
    """The newest announced note, still within its days, that the person may see and has not closed."""
    closed = user.banner_closed_at or user.created_at
    query = (
        select(ChangeNote)
        .where(
            ChangeNote.status == "published",
            ChangeNote.announce.is_(True),
            ChangeNote.announce_until > now,
            ChangeNote.published_at > closed,
        )
        .order_by(ChangeNote.published_at.desc(), ChangeNote.id.desc())
    )
    notes = session.scalars(query).all()
    if not notes:
        return None
    person = reach(session, user)
    return next((note for note in notes if person.includes(note.audience)), None)


def mark_seen(session: Session, user: User, now: datetime) -> None:
    """Opening What's new: nothing is unread and no banner shows. The caller commits."""
    user.whats_new_seen_at = now
    user.banner_closed_at = now


def close_banner(session: Session, user: User, now: datetime) -> None:
    """Closing the banner; the notes stay unread. The caller commits."""
    user.banner_closed_at = now
