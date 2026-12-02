"""The "Help with this page" link in the top bar: the Help page step that explains the current screen."""

from __future__ import annotations

import logging

from flask import url_for

from ..auth.roles import ROLE_ORDER, tracker_roles
from ..db import get_session
from ..models import Tracker, User
from .content import ADMIN_SECTIONS, ROLE_SECTIONS, START_SECTION, TAB_SECTIONS, step_slug
from .views import open_section, visible_admin_sections

logger = logging.getLogger(__name__)


def help_link(endpoint: str | None, user: User | None, tracker: Tracker | None, role: str | None) -> str | None:
    """The URL of the Help page step for this screen, or None where no link belongs.

    The step is chosen in order: one in the section for the person's role on this tracker; a Getting started step;
    the first role section that names the screen; the first administrator step the person can see.
    """
    if user is None or endpoint is None or endpoint == "guide.index":
        return None
    extra = {"tracker": tracker.id} if tracker is not None else {}

    def link(section: str, step) -> str:
        return url_for("guide.index", section=section, _anchor=step_slug(step), **extra)

    if tracker is not None and role in ROLE_ORDER:
        own = next(item for item in ROLE_SECTIONS if item.key == role)
        for step in own.steps:
            if endpoint in step.endpoints:
                return link(own.key, step)
    for section in (START_SECTION, *ROLE_SECTIONS):
        for step in section.steps:
            if endpoint in step.endpoints:
                return link(section.key, step)
    for _section, steps in visible_admin_sections(user):
        for step in steps:
            if endpoint in step.endpoints:
                tab = open_section(tracker_roles(get_session(), user), role if tracker is not None else None, None)
                return link(tab, step)
    # No step names the screen: the top of the Help page, on the tab it would open anyway.
    tab = open_section(tracker_roles(get_session(), user), role if tracker is not None else None, None)
    return url_for("guide.index", section=tab, **extra)


def help_topic_url(topic: str) -> str:
    """The Help page address for a What's new topic: a section key or a step bookmark.

    A tab section opens on its tab; an administrator section or step needs no tab. A tab step opens on its own tab.
    """
    if any(section.key == topic for section in ADMIN_SECTIONS):
        return url_for("guide.index", _anchor=f"guide-{topic}")
    if any(section.key == topic for section in TAB_SECTIONS):
        return url_for("guide.index", section=topic, _anchor=f"guide-{topic}")
    for section in TAB_SECTIONS:
        if any(step_slug(step) == topic for step in section.steps):
            return url_for("guide.index", section=section.key, _anchor=topic)
    if any(step_slug(step) == topic for section in ADMIN_SECTIONS for step in section.steps):
        return url_for("guide.index", _anchor=topic)
    # A topic Help no longer has (a renamed or removed step): the top of Help, and a warning so it gets noticed.
    logger.warning("What's new names a Help topic that does not exist: %s", topic)
    return url_for("guide.index")
