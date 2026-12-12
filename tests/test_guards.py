"""The self-promotion guard (spec section 6.3); database required."""

import threading

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from tracker.auth.guards import SELF_PROMOTION_MESSAGE, raises_own_access, snapshot_access
from tracker.models import TeamMember, TrackerRole, User
from tracker.teams.tree import set_team_parents


def test_message():
    assert SELF_PROMOTION_MESSAGE == (
        "You cannot make a change that gives you more access to a tracker. Ask an administrator."
    )


def test_joining_a_team_with_trackers_raises_own_access(db, user_factory, team_factory, tracker_factory):
    actor = user_factory()
    team = team_factory()
    tracker_factory(team_id=team.id)
    before = snapshot_access(db, actor)
    assert before == {}
    db.add(TeamMember(team_id=team.id, user_id=actor.id, role="viewer"))
    assert raises_own_access(db, actor, before) is True


def test_raising_own_direct_role_raises_own_access(db, user_factory, tracker_factory, grant):
    actor = user_factory()
    tracker = tracker_factory()
    grant(actor, tracker, "viewer")
    before = snapshot_access(db, actor)
    db.scalar(select(TrackerRole).where(TrackerRole.user_id == actor.id)).role = "owner"
    assert raises_own_access(db, actor, before) is True


def test_lowering_own_role_does_not(db, user_factory, tracker_factory, grant):
    actor = user_factory()
    tracker = tracker_factory()
    grant(actor, tracker, "owner")
    before = snapshot_access(db, actor)
    db.scalar(select(TrackerRole).where(TrackerRole.user_id == actor.id)).role = "viewer"
    assert raises_own_access(db, actor, before) is False


def test_moving_a_tracker_into_own_team_raises_own_access(db, user_factory, team_factory, tracker_factory, add_member):
    actor = user_factory()
    own = team_factory()
    add_member(own, actor, "viewer")
    tracker = tracker_factory()
    before = snapshot_access(db, actor)
    tracker.team_id = own.id
    assert raises_own_access(db, actor, before) is True


def test_moving_another_team_under_own_team_raises_own_access(
    db, user_factory, team_factory, tracker_factory, add_member
):
    actor = user_factory()
    own = team_factory("W")
    other = team_factory("X")
    tracker_factory(team_id=other.id)
    add_member(own, actor, "editor")
    before = snapshot_access(db, actor)
    set_team_parents(db, other.id, [own.id])
    assert raises_own_access(db, actor, before) is True


def test_moving_own_team_without_new_trackers_does_not(db, user_factory, team_factory, tracker_factory, add_member):
    actor = user_factory()
    parent = team_factory("P")
    own = team_factory("W", parent=parent)
    tracker = tracker_factory(team_id=own.id)
    add_member(own, actor, "editor")
    before = snapshot_access(db, actor)
    assert before == {tracker.id: "editor"}
    set_team_parents(db, own.id, [])
    assert raises_own_access(db, actor, before) is False


def test_change_for_someone_else_does_not(db, user_factory, team_factory, tracker_factory):
    actor = user_factory()
    someone = user_factory()
    team = team_factory()
    tracker_factory(team_id=team.id)
    before = snapshot_access(db, actor)
    db.add(TeamMember(team_id=team.id, user_id=someone.id, role="owner"))
    assert raises_own_access(db, actor, before) is False


def test_administrator_is_exempt(db, user_factory, tracker_factory):
    admin = user_factory(is_admin=True)
    before = snapshot_access(db, admin)
    assert before is None
    tracker_factory()
    assert raises_own_access(db, admin, before) is False


def test_moving_own_team_under_a_team_where_the_actor_is_owner_raises_own_access(
    db, user_factory, team_factory, tracker_factory, add_member
):
    actor = user_factory()
    parent = team_factory("P")
    own = team_factory("W")
    tracker = tracker_factory(team_id=own.id)
    add_member(own, actor, "viewer")
    add_member(parent, actor, "owner")
    before = snapshot_access(db, actor)
    assert before == {tracker.id: "viewer"}
    set_team_parents(db, own.id, [parent.id])
    assert raises_own_access(db, actor, before) is True


def test_joining_a_team_holding_view_all_trackers_raises_own_access(
    db, user_factory, team_factory, tracker_factory, give_set
):
    actor = user_factory()
    team = team_factory()
    give_set(["view_all_trackers"], team=team)
    tracker_factory()
    before = snapshot_access(db, actor)
    assert before == {}
    db.add(TeamMember(team_id=team.id, user_id=actor.id, role="viewer"))
    assert raises_own_access(db, actor, before) is True


def test_snapshot_after_the_change_is_refused(db, user_factory, team_factory, tracker_factory):
    actor = user_factory()
    team = team_factory()
    tracker_factory(team_id=team.id)
    db.add(TeamMember(team_id=team.id, user_id=actor.id, role="owner"))
    with pytest.raises(RuntimeError, match="snapshot_access must run before the change is made"):
        snapshot_access(db, actor)


@pytest.mark.parametrize("is_admin", [False, True])
def test_two_guarded_changes_take_turns(db, _db_engine, user_factory, is_admin):
    """Finding 1 of the 2026-12-01 security review: two requests at the same moment each checked the state without
    the other's change. The second now waits until the first is saved, then checks the saved state."""
    actor = user_factory(is_admin=is_admin)
    first, second = Session(_db_engine), Session(_db_engine)
    checked = threading.Event()

    def other_request():
        snapshot_access(second, second.get(User, actor.id))
        checked.set()

    try:
        snapshot_access(first, first.get(User, actor.id))
        thread = threading.Thread(target=other_request)
        thread.start()
        assert not checked.wait(0.5)  # waits while the first change is in progress
        first.commit()
        assert checked.wait(5)  # goes ahead once it is saved
        thread.join()
    finally:
        second.rollback()
        first.close()
        second.close()


def test_the_second_of_two_racing_changes_sees_the_first(db, _db_engine, user_factory, team_factory, tracker_factory):
    """The race itself: joining an empty team, while moving a tracker under it, at the same moment."""
    actor = user_factory()
    team = team_factory()
    tracker = tracker_factory()
    join, move = Session(_db_engine), Session(_db_engine)
    outcome = {}

    def move_request():
        before = snapshot_access(move, move.get(User, actor.id))
        move.get(type(tracker), tracker.id).team_id = team.id
        outcome["move_refused"] = raises_own_access(move, move.get(User, actor.id), before)

    try:
        before = snapshot_access(join, join.get(User, actor.id))
        thread = threading.Thread(target=move_request)
        thread.start()
        join.add(TeamMember(team_id=team.id, user_id=actor.id, role="owner"))
        assert raises_own_access(join, join.get(User, actor.id), before) is False  # an empty team reaches nothing
        thread.join(0.5)  # without turns, the move would check and finish here, before the join is saved
        join.commit()
        thread.join(5)
        assert outcome == {"move_refused": True}  # the move now sees the actor in the team
    finally:
        move.rollback()
        join.close()
        move.close()
