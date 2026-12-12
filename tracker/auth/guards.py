"""The self-promotion guard (spec section 6.3).

A ``manage_teams`` holder who is not an administrator cannot make a change that raises their own role on any tracker
or gives them a tracker they could not reach. Every such change follows one pattern::

    before = snapshot_access(db, actor)
    ...apply the change...
    if raises_own_access(db, actor, before):
        db.rollback()
        flash(SELF_PROMOTION_MESSAGE, "danger")
        return redirect(...)
    record(...)
    db.commit()

Validate the input (duplicates, names, stale ids) before calling ``raises_own_access``: its flush is where an
``IntegrityError`` would otherwise surface.

Guarded changes take turns: ``snapshot_access`` takes a database lock held until the change is saved or undone, so
two requests from the same person (one joining an empty team, one moving a tracker under it) can never each check
the state without the other and both pass (security review 2026-12-01, finding 1). Administrators take the lock too,
so a guarded check never runs halfway through an administrator's change either.
"""

from __future__ import annotations

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from ..models import PermissionSetHolder, User
from .roles import ROLE_ORDER, tracker_roles

SELF_PROMOTION_MESSAGE = "You cannot make a change that gives you more access to a tracker. Ask an administrator."
# Adding a member to a team that holds a permission set chooses who holds the set, which is for administrators only.
TEAM_WITH_SETS_MESSAGE = "This team holds permission sets, so only an administrator can add people to it."
# The advisory lock every guarded change takes, until its transaction ends (report/limits.py uses 0x6578).
ACCESS_LOCK = 0x6163


def take_turns(session: Session) -> None:
    """Wait until no other team or access change is in progress, and hold the turn until this transaction ends."""
    session.execute(select(func.pg_advisory_xact_lock(ACCESS_LOCK)))


def snapshot_access(session: Session, actor: User) -> dict[int, str] | None:
    """The actor's tracker roles before a change, or ``None`` for an administrator (exempt from the guard).

    Raises ``RuntimeError`` when the session already holds pending changes: the snapshot would include them (by
    autoflush) and the guard would then compare the change with itself.
    """
    if actor.is_admin:
        take_turns(session)
        return None
    if session.new or session.dirty or session.deleted:
        raise RuntimeError("snapshot_access must run before the change is made")
    take_turns(session)
    return tracker_roles(session, actor)


def raises_own_access(session: Session, actor: User, before: dict[int, str] | None) -> bool:
    """Whether the pending change gives the actor a tracker or a higher role than ``before``.

    Flushes the session and recomputes the roles in the same transaction, straight from the database (no cache).
    """
    if before is None:
        return False
    session.flush()
    after = tracker_roles(session, actor)
    return any(
        tracker_id not in before or ROLE_ORDER[role] > ROLE_ORDER[before[tracker_id]]
        for tracker_id, role in after.items()
    )


def team_holds_sets(session: Session, team_id: int) -> bool:
    """Whether the team holds any permission set."""
    return bool(session.scalar(select(exists().where(PermissionSetHolder.team_id == team_id))))
