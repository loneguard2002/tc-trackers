# Help with this page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A "Help with this page" link on every signed-in screen that opens the Help page at the step for that screen, a Getting started tab covering Home and Feedback, zoomable picture previews, and steps that can hold a list.

**Architecture:** Each guide `Step` already names its routes (`endpoints`); this plan completes those lists, adds a Getting started section, gives each step a bookmark, and adds one helper (`tracker/guide/links.py`) that maps the current route to a step and builds the link. A content test fails when a GET route is neither named by a step nor listed as needing no link. Zoom is a small script on the Help page; pictures are taken by the existing screenshot check.

**Tech Stack:** Flask, Jinja, SQLAlchemy/Postgres, plain JavaScript and CSS, pytest with Playwright for browser and screenshot tests.

**Spec:** `docs/superpowers/specs/2026-12-01-help-page-links-design.md`. Picture mock-up: https://claude.ai/artifact/DUWj1Ucfit12ciMJNjDe1p (file `/tmp/claude-1000/-home-alexkrovina/d93ca547-ef5b-492e-820f-6e98b3d1a587/scratchpad/help-shots/help-picture-sizes.html`; `template.html` beside it is out of date).

## Global Constraints

- Worktree `/tmp/claude-1000/-home-alexkrovina/d93ca547-ef5b-492e-820f-6e98b3d1a587/scratchpad/wt-help`, branch `feat/help-page-links`. If git says "not a git repository" (Windows git prunes these worktrees), stop and report.
- Tests: `set -a && . /mnt/c/Users/AlexKrovina/Documents/GitHub/tc-trackers/.env && set +a && /mnt/c/Users/AlexKrovina/Documents/GitHub/tc-trackers/.venv/bin/pytest <files> -v`, Bash sandbox disabled. Targeted files only, never the full suite. Skipped database or browser tests mean a broken run.
- `ruff check` and `ruff format --check` (venv ruff, line length 120) on touched Python.
- Wording lives in `tracker/guide/content.py`; plain, active voice, no contractions.
- Guide CSS goes in `tracker/static/tracker.css`'s "Help page and guide hints" block, before "/* Status at a glance".
- Pictures: 1440 px, light theme, `FROZEN_AT`, 16 px margin, fictional sample data only (Sample people at example.com).
- Commit with `git -c user.name="Alex Krovina" -c user.email="alex.krovina@tradition.ch" commit -m "<message>" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"`. Do not push.

## Review Focus

1. A person whose role on the tracker is Viewer opens a screen named only by an Editor or Owner step (cannot happen through the routes, but `trackers.groups` and `entries.*` are Editor routes reached by Owners): the link still lands on a tab that has the step. Test in Task 4 (`test_owner_on_groups_tab_lands_on_a_step_that_exists`).
2. An administrator step the person cannot see on the Help page: the link must not point at a missing bookmark. Test in Task 4 (`test_every_link_target_exists_on_the_help_page`).
3. Error pages (404 inside a tracker route) must not show the link. Test in Task 4.
4. Help page opened with a bookmark and JavaScript on: the jump must land on the step after previews shrink. Browser test in Task 5.
5. A tracker whose group label is set ("Site"): bookmarks come from the unfilled title, so links do not change with the label. Test in Task 1 (`test_slugs_ignore_the_label`).

---

### Task 1: Guide content: Getting started, lists, bookmarks, complete screen lists

**Files:**
- Modify: `tracker/guide/content.py`
- Modify: `tests/test_guide_content.py`

**Interfaces:**
- Produces:
  - `Step.points: tuple[tuple[str, str], ...] = ()` — (bold lead, rest of the line); `Step.after: str | None = None` — a paragraph after the list.
  - `START_SECTION: Section` with `key="start"`, `title="Getting started"`, `role=None`.
  - `TAB_SECTIONS: tuple[Section, ...] = (START_SECTION, *ROLE_SECTIONS)` — the Help page tabs in order. `ROLE_SECTIONS` stays the three roles.
  - `step_slug(step: Step) -> str` — `"step-" +` the unfilled title, lowercased, braces removed, runs of non-letters/digits replaced by one hyphen, hyphens trimmed. `Add the {groups}` → `step-add-the-groups`.
  - `NO_HELP_LINK: dict[str, str]` — route name to the reason it needs no link.
  - `TAB_BLURBS` moved here from views: `{"start": "Home, help and feedback", "owner": "Sets the tracker up", "editor": "Fills it in each week", "viewer": "Reads the report"}`.

- [ ] **Step 1: Write the failing tests** in `tests/test_guide_content.py` (extend `_steps` to include `START_SECTION`):

```python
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


def test_create_the_tracker_lists_its_five_parts():
    step = ROLE_SECTIONS[0].steps[0]
    assert [lead for lead, _ in step.points] == ["Details", "Who sees it", "Weeks", "Forecast", "Review"]
    assert step.after.startswith("Nothing is saved until you press Create tracker.")


def test_feedback_step_mentions_it_may_be_off():
    step = next(s for s in START_SECTION.steps if s.title == "Send feedback")
    assert "your administrator has switched it off" in step.text + (step.must or "")
```

Also update: `test_section_order_and_keys` adds `assert [s.key for s in TAB_SECTIONS] == ["start", "owner", "editor", "viewer"]`; `test_every_named_route_exists` and `test_permission_steps_name_what_the_route_requires` cover `START_SECTION` too; `test_every_text_fills_without_error` fills `points` and `after`.

- [ ] **Step 2: Run** `pytest tests/test_guide_content.py -v`. Expected: FAIL on the import of `START_SECTION`.

Note: `tests/test_guide_screenshots.py` fails between this task and Task 2 (new picture names without pictures); Task 2 fixes it. Do not run it here.

- [ ] **Step 3: Implement in `tracker/guide/content.py`:**
  - The two `Step` fields, `step_slug`, `TAB_BLURBS`, `TAB_SECTIONS`.
  - `START_SECTION` with the five steps of the spec ("Find your trackers" names `("index",)`, shot `start-home-cards`; "Switch to the list" shot `start-home-list`; "Narrow what you see" no endpoints, shot `start-home-tools`; "Open a tracker" no endpoints, no shot; "Send feedback" names `("feedback.send", "feedback.sent", "feedback.mine", "feedback.mine_request")`, shot `start-feedback`, and its text ends with the spec's line "If you cannot see Feedback, your administrator has switched it off. Earlier requests stay under My feedback."). Its intro is one sentence saying this tab is for everyone.
  - "Create the tracker": `points` and `after` exactly as in the spec; its `text` becomes "Five short steps:".
  - Add the screens from the spec's table to their steps, plus `importer.preview` on "Import a workbook". Put `trackers.groups` on "Update each {group}" (Editor).
  - New Owner step "Change the tracker's settings" (where "Settings tab", `endpoints=("trackers.settings",)`, shot `owner-settings`), placed after "Set up the report email".
  - New "Administrators only" step "Delete someone" (where "Administration › Users", `endpoints=("admin.delete",)`, `admin_only=True`, no shot).
  - `"See every tracker"` shot changes from `admin-all-trackers` to `start-home-cards` (same screen; the old picture is removed in Task 2).
  - `INNER_PERMISSION_CHECKS["feedback.admin_request"] = "manage_feedback"` (check `tracker/feedback/views.py` that it does check this inside; if it checks something else, use that).
  - `NO_HELP_LINK` with one reason per entry: `static`, `healthz`, `guide.index`, `guide.quick_start`, `trackers.role_guide`, `trackers.view`, `auth.login`, `auth.pending`, `auth.declined`, `entries.entries_csv`, `entries.calendar_reminder_ics`, `report.chart_data`, `report.chart_image`, `feedback.file`, `importer.template`, and every `*_panel` route (list them by name; the test needs exact names). Add any other GET route the new test reports, after checking it is a file, a panel, a redirect or signed-out; a real screen goes on a step instead.

- [ ] **Step 4: Run** `pytest tests/test_guide_content.py -v`. Expected: PASS.

- [ ] **Step 5: Commit** `feat: guide steps for every screen, Getting started, step lists and bookmarks`.

---

### Task 2: Sample data and new pictures

**Files:**
- Modify: `tests/guide_sample.py`, `tests/test_guide_screenshots.py`, `README.md` ("Guide screenshots")
- Create: `tracker/static/guide/start-home-cards.png`, `start-home-list.png`, `start-home-tools.png`, `start-feedback.png`, `owner-settings.png`
- Delete: `tracker/static/guide/admin-all-trackers.png`
- Refresh: any other picture the check reports

**Interfaces:**
- Consumes: shot names from Task 1.
- Produces: `Shot.before: str | None = None` — a JavaScript snippet run after the page loads and before the picture (for the list view: click `[data-layout=list]`). Add only if a shot needs it.

- [ ] **Step 1: Update the tests.** `test_every_step_has_a_picture` becomes:

```python
NO_PICTURE = {"Open a tracker", "Delete someone"}


def test_every_step_has_a_picture():
    assert [s.title for s in _all_steps() if not s.shot and s.title not in NO_PICTURE] == []
```
and `_all_steps` includes `START_SECTION`. Run `pytest tests/test_guide_screenshots.py -k "every" -v`; expected FAIL (`SHOTS` lacks the new names).

- [ ] **Step 2: Extend the sample.** In `build_sample`, two more fictional trackers with the existing `_tracker` helper, reachable by the Viewer like the others: "Meeting room screens" (Green, ahead of plan) and "Printer replacement" (Red, late), each with a few weeks of completions and one weekly update so Home shows a ring, a forecast and a status. Keep every name fictional.

- [ ] **Step 3: Add the shots** to `SHOTS` and remove `admin-all-trackers`:
  - `start-home-cards`: viewer, `/`, `.home-head` until `.tracker-cards`.
  - `start-home-list`: viewer, `/`, the list (`[data-home-list]`) after switching to List.
  - `start-home-tools`: viewer, `/`, `[data-home-tools]`.
  - `start-feedback`: viewer, `/feedback/new`, `.feedback-page`.
  - `owner-settings`: owner, `/trackers/{tracker}/settings`, from the page's first settings section until `#archive` (or the settings form; pick the selector that shows Scheduled sending, Team and Archive).

- [ ] **Step 4: Take the pictures:** `GUIDE_SCREENSHOTS=update pytest -m guide -v`. View EVERY new or changed PNG with the Read tool: right subject, nothing cut off, 16 px margin, sample names only, UK dates. Then `pytest -m guide -v` twice; both PASS.

- [ ] **Step 5: README.** In "Guide screenshots", mention the Getting started pictures if the section lists what is pictured.

- [ ] **Step 6: Run** `pytest tests/test_guide_screenshots.py tests/test_guide_page.py tests/test_guide_content.py tests/test_guide_pdf.py -v`. Expected: PASS.

- [ ] **Step 7: Commit** `feat: pictures for Getting started and tracker Settings`, including the PNGs.

---

### Task 3: Help page and PDFs show Getting started, bookmarks and lists

**Files:**
- Modify: `tracker/guide/views.py`, `tracker/templates/guide/index.html`, `tracker/templates/guide/print.html`, `tracker/static/tracker.css`
- Test: `tests/test_guide_page.py`, `tests/test_guide_pdf.py`

**Interfaces:**
- Consumes: Task 1's `TAB_SECTIONS`, `TAB_BLURBS`, `START_SECTION`, `step_slug`, `Step.points`, `Step.after`.
- Produces:
  - `open_section(roles, tracker_role, requested) -> str` now accepts `"start"` and returns `"start"` when nothing is asked for, no tracker role is given and `roles` is empty.
  - `shot_size(name: str) -> tuple[int, int]` in `tracker/guide/views.py`, cached, reading width and height from the PNG header (bytes 16–24 of the file, big-endian; no new dependency); Task 2 guarantees every named picture exists; registered for templates as `guide_shot_size`.
  - Each step `<li>` carries `id="{{ step_slug(step) }}"` and class `guide-step`.

- [ ] **Step 1: Write the failing tests.**

`tests/test_guide_page.py`:
```python
def test_help_with_no_roles_opens_on_getting_started(client, logged_in_user):
    html = client.get("/help").get_data(as_text=True)
    assert 'aria-current="page"' in html and ">Getting started<" in html
    assert 'id="step-find-your-trackers"' in html


def test_getting_started_is_the_first_tab_and_can_be_asked_for(client, logged_in_user, grant, tracker_factory):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "owner")
    html = client.get("/help?section=start").get_data(as_text=True)
    assert html.index(">Getting started<") < html.index(">Owner<")
    assert 'id="step-send-feedback"' in html


def test_every_shown_step_has_its_bookmark(client, logged_in_user, grant, tracker_factory):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "owner")
    html = client.get("/help?section=owner").get_data(as_text=True)
    for step in ROLE_SECTIONS[0].steps:
        assert f'id="{step_slug(step)}"' in html


def test_steps_show_their_list(client, logged_in_user):
    html = client.get("/help?section=owner").get_data(as_text=True)
    assert "<strong>Who sees it</strong>" in html
    assert "Nothing is saved until you press Create tracker." in html


def test_pictures_carry_their_size(client, logged_in_user):
    html = client.get("/help?section=owner").get_data(as_text=True)
    width, height = shot_size("owner-groups")
    assert f'width="{width}" height="{height}"' in html
```
Replace `test_help_with_no_roles_opens_on_viewer` with the first test above (the rule changed by design).

`tests/test_guide_pdf.py`: add `"start"` to the `role` parametrisation of `test_each_quick_start_is_one_a4_page`, and a test that `/help/quick-start/start.pdf` sends a PDF (copy `test_quick_start_sends_the_pdf` with `start`). Add to `test_print_html_is_self_contained` (or a new test) that the owner print HTML contains "<strong>Who sees it</strong>".

- [ ] **Step 2: Run** `pytest tests/test_guide_page.py tests/test_guide_pdf.py -v`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement.**
  - `views.py`: tabs from `TAB_SECTIONS`, blurbs from `TAB_BLURBS`; tab label is `section.title` for `start` and `section.key|title` for roles (or a `tab_label` mapping; builder's call). `open_section` as in Interfaces. `quick_start` looks up `TAB_SECTIONS`. Pass `step_slug` and `guide_shot_size` to both templates.
  - `index.html` `step_list`: `id` on each step; after the text, when `step.points`, a `<ul class="guide-points">` of `<li><strong>{lead}</strong>: {rest}</li>` (filled), then `step.after` as a paragraph; the `<img>` gains `width`/`height` from `guide_shot_size`.
  - `print.html`: the same list and paragraph.
  - CSS: `.guide-step { scroll-margin-top: <top bar height + 16px>; }` and a short highlight for `.guide-step:target` (background fade, none under `prefers-reduced-motion: reduce`).

- [ ] **Step 4: Run** `pytest tests/test_guide_page.py tests/test_guide_pdf.py tests/test_guide_content.py -v`. Expected: PASS, including the one-page A4 checks for all four PDFs. If the start PDF overflows one page, shorten its wording, not the page.

- [ ] **Step 5: Commit** `feat: Help page Getting started tab, step bookmarks and lists`.

---

### Task 4: The Help with this page link

**Files:**
- Create: `tracker/guide/links.py`
- Modify: `tracker/app.py` (register the template global; error handlers pass `no_help_link=True`), `tracker/templates/base.html` (top bar), `tracker/templates/trackers/_nav.html` (remove "How to use this tracker"), `tracker/templates/macros.html` (add icons `zoom-in`, `zoom-out` for Task 5 if not present), `tracker/static/tracker.css`
- Create: `tests/test_guide_links.py`
- Modify: `tests/test_guide_page.py` (`test_tracker_nav_links_to_help` becomes a check that the top bar link is there and the old link is gone)

**Interfaces:**
- Consumes: Task 1's sections, `step_slug`; Task 3's `open_section` rules and `visible_admin_sections`.
- Produces: `help_link(endpoint: str | None, user: User | None, tracker: Tracker | None, role: str | None) -> str | None` — `None` when there is no signed-in user or the endpoint is `guide.index`; otherwise a URL `/help?section=<key>[&tracker=<id>]#<slug>`, or without the `#` part when no step names the endpoint. Registered as template global `help_link`; base.html calls `help_link(request.endpoint, current_user, g.get('tracker'), g.get('role'))` unless `no_help_link` is set.

Choice of step, in order (spec "One screen, one step"): a step in the section for `role` when `tracker` is set; a Getting started step; the first role section naming it (Owner, Editor, Viewer); the first administrator step naming it that `visible_admin_sections(user)` shows. The `section` parameter is the step's tab; for an administrator step it is what `open_section` would choose for this user, so the tab does not jump. The `tracker` parameter is set whenever `tracker` is.

- [ ] **Step 1: Write the failing tests** in `tests/test_guide_links.py` (fixtures as in `tests/test_guide_page.py`: `client`, `logged_in_user`, `grant`, `tracker_factory`, `db`, `user_factory`, `give_set`):

```python
def _link(html: str) -> str:
    match = re.search(r'<a class="help-link" href="([^"]+)"', html)
    assert match, "no Help with this page link"
    return unescape(match.group(1))


def test_entries_tab_links_to_recording_for_an_editor(client, logged_in_user, grant, tracker_factory):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "editor")
    html = client.get(f"/trackers/{tracker.id}/entries").get_data(as_text=True)
    assert _link(html) == f"/help?section=editor&tracker={tracker.id}#step-record-what-was-completed"


def test_home_links_to_getting_started(client, logged_in_user):
    assert _link(client.get("/").get_data(as_text=True)) == "/help?section=start#step-find-your-trackers"


def test_admin_screen_links_to_its_admin_step(client, db, user_factory, give_set):
    # a user holding only Manage lists, on Business lines
    ...
    assert _link(html).endswith("#step-keep-the-lists-current")


def test_owner_on_groups_tab_lands_on_a_step_that_exists(client, logged_in_user, grant, tracker_factory):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "owner")
    link = _link(client.get(f"/trackers/{tracker.id}/groups").get_data(as_text=True))
    path, slug = link.split("#")
    assert f'id="{slug}"' in client.get(path).get_data(as_text=True)


def test_every_link_target_exists_on_the_help_page(app, client, db, user_factory):
    # an administrator; for each named endpoint, help_link(...) with role None and with each role,
    # then GET the path and assert the bookmark id is on it
    ...


def test_no_link_on_help_or_error_pages(client, logged_in_user):
    assert 'class="help-link"' not in client.get("/help").get_data(as_text=True)
    assert 'class="help-link"' not in client.get("/trackers/999999/entries").get_data(as_text=True)


def test_no_link_when_signed_out(client):
    assert 'class="help-link"' not in client.get("/login").get_data(as_text=True)


def test_tracker_nav_has_no_second_help_link(client, logged_in_user, grant, tracker_factory):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "viewer")
    assert "How to use this tracker" not in client.get(f"/trackers/{tracker.id}/report").get_data(as_text=True)
```
The `...` bodies follow the existing `test_admin_parts_follow_permissions` pattern for setting up a permission holder; write them in full.

- [ ] **Step 2: Run** `pytest tests/test_guide_links.py -v`. Expected: FAIL (no link).

- [ ] **Step 3: Implement.** `links.py` with `help_link` as in Interfaces, using `url_for("guide.index", section=..., tracker=..., _anchor=slug)`. In base.html's top bar, before the user chip: `<a class="help-link" href="...">{{ icon('info') }}<span class="help-link-text">Help with this page</span></a>`, with the words hidden below the phone breakpoint already used by `.user-label` and an `aria-label="Help with this page"` so the icon alone still has a name. Error handlers in `app.py` pass `no_help_link=True`. Remove the link from `_nav.html` (keep Your role and the ⓘ).

- [ ] **Step 4: Run** `pytest tests/test_guide_links.py tests/test_guide_page.py tests/test_guide_content.py -v`, then the template tests for any other template touched. Expected: PASS.

- [ ] **Step 5: Commit** `feat: Help with this page link on every screen`.

---

### Task 5: Picture previews that zoom in place

**Files:**
- Create: `tracker/static/guide.js`
- Modify: `tracker/templates/guide/index.html` (script tag, zoom button per picture, Show all button per section), `tracker/static/tracker.css`, `tracker/templates/macros.html` (icons, if not added in Task 4)
- Test: `tests/test_guide_page.py`

**Interfaces:**
- Consumes: Task 3's picture markup with `width`/`height`.
- Produces: markup `<figure class="guide-shot-wrap"><img class="guide-shot" ...><button type="button" class="guide-zoom" aria-pressed="false" aria-label="Enlarge picture: {title}" hidden>{{ icon('zoom-in') }}</button></figure>`; one `<button type="button" class="button guide-zoom-all" aria-pressed="false" hidden>` per section; `guide.js` adds class `guide-zoomable` to `.guide-section` elements and unhides the buttons.

Behaviour (spec "Pictures: small previews that zoom in place", and the mock-up for look): with `guide-zoomable`, pictures show at `max-width: 300px`; `.is-large` grows to `min(100%, natural width)`; clicking the picture or its button toggles `.is-large`, `aria-pressed`, the label ("Enlarge picture: …" / "Reduce picture: …") and the icon (+ / −). The section button toggles all and reads "Show all pictures large" / "Show all pictures small". Under `@media (hover: none) and (pointer: coarse)` pictures are full width and both buttons stay hidden (touch screens only; a short or narrow window with a mouse keeps the zoom). Reduced motion: no transition. Without JavaScript, pictures show full size as today. After setting up, if `location.hash` names a step, scroll it into view again (previews changed the heights).

- [ ] **Step 1: Write the failing browser test** in `tests/test_guide_page.py`, marked `@pytest.mark.browser`, following `test_help_page_fits_a_phone_and_has_no_errors`:

```python
def test_pictures_start_small_and_zoom_in_place(page, live_server, user_factory):
    # sign in, open /help?section=owner at 1440x900
    shot = page.locator(".guide-shot").first
    assert shot.bounding_box()["width"] <= 300
    page.locator(".guide-zoom").first.click()
    assert shot.bounding_box()["width"] > 300
    assert page.locator(".guide-zoom").first.get_attribute("aria-pressed") == "true"
    page.locator(".guide-zoom").first.press("Enter")
    assert shot.bounding_box()["width"] <= 300
    page.locator(".guide-zoom-all").first.click()
    assert all(b["width"] > 300 for b in [s.bounding_box() for s in page.locator(".guide-section .guide-shot").all()])


def test_bookmark_lands_on_its_step(page, live_server, user_factory):
    # open /help?section=owner#step-set-the-weekly-targets at 1440x900
    box = page.locator("#step-set-the-weekly-targets").bounding_box()
    assert 0 <= box["y"] < 200
```
Also a server-side test: the Help page HTML has one `guide-zoom` button per picture and `guide.js` loaded.

- [ ] **Step 2: Run** `pytest tests/test_guide_page.py -v`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement** `guide.js`, the markup and the CSS. Take sizes, the round icon and its hover from the mock-up file.

- [ ] **Step 4: Run** `pytest tests/test_guide_page.py -v`. Expected: PASS, including the existing phone-fit test.

- [ ] **Step 5: Commit** `feat: Help pictures show as previews that zoom in place`.

- [ ] **Step 6: Final picture check.** Tasks 4 and 5 changed the top bar and the tracker header, which pictured screens may show. Run `pytest -m guide -v`; if it fails, `GUIDE_SCREENSHOTS=update pytest -m guide -v`, view every changed PNG with the Read tool, run `pytest -m guide -v` twice (both PASS), and commit the PNGs as `chore: refresh guide pictures`.
