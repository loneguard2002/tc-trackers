"""The guide's content: the label words, and that every step matches what its route requires (database-free)."""

from __future__ import annotations

from tracker.auth.permissions import PERMISSIONS
from tracker.auth.roles import ROLE_ORDER
from tracker.guide.content import (
    ADMIN_SECTIONS,
    INNER_PERMISSION_CHECKS,
    NO_HELP_LINK,
    ROLE_SECTIONS,
    START_SECTION,
    STUCK,
    TAB_BLURBS,
    TAB_SECTIONS,
    fill,
    step_slug,
    words,
)


def _steps(sections):
    return [(sec, step) for sec in sections for step in sec.steps]


def test_words_follow_the_trackers_label():
    assert words(None) == {"group": "group", "groups": "groups", "Group": "Group", "Groups": "Groups"}
    assert words("Site") == {"group": "site", "groups": "sites", "Group": "Site", "Groups": "Sites"}
    assert fill("Add the {groups} on the {Groups} tab", "Country") == "Add the countries on the Countries tab"


def test_every_named_route_exists(app):
    for _sec, step in _steps((START_SECTION, *ROLE_SECTIONS, *ADMIN_SECTIONS)):
        for endpoint in step.endpoints:
            assert endpoint in app.view_functions, f"{endpoint} is not a route"


def test_role_steps_need_no_more_than_their_section(app):
    for sec, step in _steps(ROLE_SECTIONS):
        if step.permission:
            continue
        for endpoint in step.endpoints:
            role = getattr(app.view_functions[endpoint], "required_role", None)
            assert role is not None, f"{endpoint} has no required_role"
            assert ROLE_ORDER[role] <= ROLE_ORDER[sec.role], f"{endpoint} needs {role}, more than {sec.role}"


def test_permission_steps_name_what_the_route_requires(app):
    for _sec, step in _steps((START_SECTION, *ROLE_SECTIONS, *ADMIN_SECTIONS)):
        for endpoint in step.endpoints:
            view = app.view_functions[endpoint]
            if step.permission:
                assert (
                    getattr(view, "required_permission", None) == step.permission
                    or INNER_PERMISSION_CHECKS.get(endpoint) == step.permission
                ), f"{endpoint} does not require {step.permission}"
            if step.admin_only:
                assert getattr(view, "admin_only", False) is True, f"{endpoint} is not administrator-only"
            else:
                assert not getattr(view, "admin_only", False), f"{endpoint} is administrator-only; the step is not"
            if step.also_needs:
                assert getattr(view, "required_permission", None) == step.also_needs, (
                    f"{endpoint} does not require {step.also_needs}"
                )
            if not step.permission and not step.admin_only:
                assert getattr(view, "required_permission", None) is None, (
                    f"{endpoint} requires {view.required_permission}; step '{step.title}' names no permission"
                )


def test_owner_only_steps_match_owner_routes(app):
    for _sec, step in _steps(ADMIN_SECTIONS):
        owner_routes = [e for e in step.endpoints if getattr(app.view_functions[e], "required_role", None) == "owner"]
        assert bool(owner_routes) == step.owner_only, (
            f"'{step.title}': owner_only={step.owner_only} but owner routes are {owner_routes}"
        )


def test_every_admin_step_needs_a_permission_or_administrator():
    for _sec, step in _steps(ADMIN_SECTIONS):
        assert step.permission or step.admin_only, step.title


def test_every_permission_is_in_the_guide():
    assert {s.permission for sec in ADMIN_SECTIONS for s in sec.steps} - {None} == set(PERMISSIONS)


def test_section_order_and_keys():
    assert [s.key for s in ROLE_SECTIONS] == ["owner", "editor", "viewer"]
    assert [s.role for s in ROLE_SECTIONS] == ["owner", "editor", "viewer"]
    assert [s.key for s in TAB_SECTIONS] == ["start", "owner", "editor", "viewer"]
    assert [s.key for s in ADMIN_SECTIONS] == ["people", "lists", "trackers", "application", "admins"]


def test_every_text_fills_without_error():
    texts = []
    for sec in (START_SECTION, *ROLE_SECTIONS, *ADMIN_SECTIONS):
        texts += [sec.title, sec.intro]
        for question, answer in sec.reads:
            texts += [question, answer]
        for step in sec.steps:
            texts += [step.title, step.text, step.where]
            if step.must:
                texts.append(step.must)
            for lead, rest in step.points:
                texts += [lead, rest]
            if step.after:
                texts.append(step.after)
    for question, answer in STUCK:
        texts += [question, answer]
    for label in (None, "Site"):
        for text in texts:
            assert "{" not in fill(text, label), text


def test_every_get_route_is_named_or_excused(app):
    named = {e for _sec, step in _steps((START_SECTION, *ROLE_SECTIONS, *ADMIN_SECTIONS)) for e in step.endpoints}
    get_routes = {r.endpoint for r in app.url_map.iter_rules() if "GET" in r.methods}
    missing = sorted(get_routes - named - set(NO_HELP_LINK))
    assert missing == [], f"no guide step names {missing}; add it to a step or to NO_HELP_LINK"
    assert set(NO_HELP_LINK) <= set(app.view_functions), "NO_HELP_LINK names a route that does not exist"


def test_start_steps_need_no_role_or_permission(app):
    for step in START_SECTION.steps:
        assert not step.permission and not step.admin_only
        for endpoint in step.endpoints:
            view = app.view_functions[endpoint]
            assert getattr(view, "required_role", None) is None, endpoint
            assert getattr(view, "required_permission", None) is None, endpoint
            assert not getattr(view, "admin_only", False), endpoint


def test_slugs_are_unique():
    slugs = [step_slug(s) for _sec, s in _steps((START_SECTION, *ROLE_SECTIONS, *ADMIN_SECTIONS))]
    assert len(slugs) == len(set(slugs))


def test_slugs_ignore_the_label():
    step = next(s for s in ROLE_SECTIONS[0].steps if s.title == "Add the {groups}")
    assert step_slug(step) == "step-add-the-groups"


def test_slugs_drop_apostrophes():
    step = next(s for _sec, s in _steps(ROLE_SECTIONS) if s.title == "Change the tracker's settings")
    assert step_slug(step) == "step-change-the-trackers-settings"


def test_create_the_tracker_lists_its_five_parts():
    step = ROLE_SECTIONS[0].steps[0]
    assert [lead for lead, _ in step.points] == ["Details", "Who sees it", "Weeks", "Forecast", "Review"]
    assert step.after.startswith("Nothing is saved until you press Create tracker.")


def test_feedback_step_mentions_it_may_be_off():
    step = next(s for s in START_SECTION.steps if s.title == "Send feedback")
    assert "your administrator has switched it off" in step.text + (step.must or "")


def test_tab_blurbs_cover_every_tab():
    assert set(TAB_BLURBS) == {s.key for s in TAB_SECTIONS}
