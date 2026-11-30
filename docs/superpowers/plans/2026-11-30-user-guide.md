# User Guide Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Help page in the app (role sections, administrator parts by permission, Stuck? list), hints at the dead ends, screenshots kept current by a local check, and a one-page quick-start PDF per role.

**Architecture:** The guide's wording lives in one Python module (`tracker/guide/content.py`) of sections and steps; each step names the routes it describes, and a test checks them against the role, permission or administrator tag each route's decorator now carries. A new `guide` blueprint renders the Help page and the PDFs from that module. Screenshots are taken by a pytest check against fictional sample data with the clock frozen, compared with committed PNGs, and rewritten on request.

**Tech Stack:** Flask, Jinja2, SQLAlchemy, Postgres, Playwright (sync), Pillow (already installed with matplotlib), time-machine (new, tests only).

**Spec:** `docs/superpowers/specs/2026-11-30-user-guide-design.md`

## Global Constraints

- Two pull requests. PR 1 = Tasks 1–3 on branch `feat/user-guide-pr1`; PR 2 = Tasks 4–5 on `feat/user-guide-pr2`, branched from main after PR 1 merges.
- Work in a git worktree in the session scratchpad, using the main folder's `.venv` by absolute path (`/mnt/c/Users/AlexKrovina/Documents/GitHub/tc-trackers/.venv/bin/...`). Database tests need `TEST_DATABASE_URL` from the main folder's `.env` and the sandbox disabled.
- Run only the tests for the areas touched (named in each task), never the full suite.
- Commit as `git -c user.name="Alex Krovina" -c user.email="alex.krovina@tradition.ch" commit`, message ending `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Wording: plain, active voice, no contractions, the app's own names (Owner, Editor, Viewer, Entries, Weekly update, Risks, Targets, Groups, Email, Settings, Access). The tracker's group label replaces "group" when the guide is opened from a tracker; otherwise "groups".
- No external assets (CSP allows the app's own scripts only). Styles go in `tracker/static/tracker.css` and follow `docs/design-rules.md`.
- No database migration and no change to deployment.
- Screenshots and PDFs use fictional sample data only.
- The screenshot check is a local check: `pytest -m guide`; refresh with `GUIDE_SCREENSHOTS=update pytest -m guide`. Failure message, exactly: `Guide screenshots are out of date: run GUIDE_SCREENSHOTS=update pytest -m guide`.

## Review Focus

1. **A person with no role on any tracker opens Help** — the page opens on the Viewer section and does not error (Task 2 test `test_help_with_no_roles_opens_on_viewer`).
2. **`?tracker=` names a tracker the person cannot open, a missing one, or garbage** — ignored, not 404, and the tracker's name and label do not leak (Task 2 test `test_help_ignores_a_tracker_you_cannot_open`).
3. **An archived tracker with no groups** — no hints at all (Task 3 test `test_archived_tracker_shows_no_hints`).
4. **The only group is retired** — counts as no groups: the Entries hint shows (Task 3 test `test_retired_only_group_counts_as_none`).
5. **A PDF request while another render is running, or over the export limit** — back to Help with the reason, not a 500 (Task 5 test `test_quick_start_busy_goes_back_to_help`).

---

## PR 1

### Task 1: Guide content and the drift test

**Files:**
- Modify: `tracker/auth/permissions.py` (`permission_required`: tag the wrapper)
- Modify: `tracker/auth/session.py` (`admin_required`: tag the wrapper)
- Create: `tracker/guide/__init__.py` (blueprint `bp = Blueprint("guide", __name__)`; views imported in Task 2)
- Create: `tracker/guide/content.py`
- Test: `tests/test_guide_content.py`

**Interfaces:**
- Produces:
  - Route tags: `view.required_permission: str` (set by `permission_required`), `view.admin_only = True` (set by `admin_required`); `required_role` already exists. `functools.wraps` copies these onto outer decorators, so stacked decorators keep both.
  - `@dataclass(frozen=True) class Step: title: str; text: str; where: str; endpoints: tuple[str, ...]; permission: str | None = None; admin_only: bool = False; must: str | None = None; shot: str | None = None`
  - `@dataclass(frozen=True) class Section: key: str; title: str; intro: str; steps: tuple[Step, ...]; role: str | None = None; reads: tuple[tuple[str, str], ...] = ()`
  - `ROLE_SECTIONS: tuple[Section, Section, Section]` keyed `owner`, `editor`, `viewer` (in that order, each with `role` = its key)
  - `ADMIN_SECTIONS: tuple[Section, ...]` keyed `people`, `lists`, `trackers`, `application`, `admins`
  - `STUCK: tuple[tuple[str, str], ...]` (question, answer)
  - `INNER_PERMISSION_CHECKS: dict[str, str] = {"teams.create": "create_teams"}` (a route whose decorator says one permission but which checks another inside)
  - `words(label: str | None) -> dict[str, str]` → keys `group`, `groups`, `Group`, `Groups`; `None` gives group/groups; `"Site"` gives site/sites/Site/Sites (plural via `tracker.formatting.fmt_plural`)
  - `fill(text: str, label: str | None) -> str` → `text.format(**words(label))`

- [ ] **Step 1: Write the failing tests** in `tests/test_guide_content.py`:

```python
def test_words_follow_the_trackers_label():
    assert words(None) == {"group": "group", "groups": "groups", "Group": "Group", "Groups": "Groups"}
    assert words("Site") == {"group": "site", "groups": "sites", "Group": "Site", "Groups": "Sites"}
    assert fill("Add the {groups} on the {Groups} tab", "Country") == "Add the countries on the Countries tab"

def test_every_named_route_exists(app): ...          # each step's endpoints in app.view_functions

def test_role_steps_need_no_more_than_their_section(app):
    # for each ROLE_SECTIONS step without a permission: ROLE_ORDER[view.required_role] <= ROLE_ORDER[section.role]
    # (so "Set the weekly targets", an editor route, may sit in the owner section)

def test_permission_steps_name_what_the_route_requires(app):
    # any step with permission P: getattr(view, "required_permission") == P or INNER_PERMISSION_CHECKS.get(endpoint) == P
    # any step with admin_only: getattr(view, "admin_only", False) is True

def test_every_admin_step_needs_a_permission_or_administrator(): ...  # permission or admin_only on each ADMIN_SECTIONS step

def test_every_permission_is_in_the_guide():
    assert {s.permission for sec in ADMIN_SECTIONS for s in sec.steps} - {None} == set(PERMISSIONS)

def test_section_order_and_keys():
    assert [s.key for s in ROLE_SECTIONS] == ["owner", "editor", "viewer"]
    assert [s.key for s in ADMIN_SECTIONS] == ["people", "lists", "trackers", "application", "admins"]

def test_every_text_fills_without_error():
    # fill() every title, text, where, must, reads pair and STUCK pair with None and with "Site": no KeyError, no "{" left
```

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv/bin/pytest tests/test_guide_content.py -v`
Expected: FAIL (`ModuleNotFoundError: tracker.guide`)

- [ ] **Step 3: Tag the decorators.** In `permission_required`, set `wrapped.required_permission = permission` before returning `wrapped`; in `admin_required`, set `wrapped.admin_only = True`. Comment both "read by tests/test_guide_content.py".

- [ ] **Step 4: Write `tracker/guide/content.py`** with the dataclasses, `words`, `fill`, `INNER_PERMISSION_CHECKS` and this content (first draft, reviewed by the owner in the PR). Format: title — where — endpoints — permission/admin — text; `must` lines marked ⚠.

**owner** · "Owner: setting up a tracker" · intro: "You set the tracker up once, then keep it in order. Do the steps in this order: people cannot record anything until step 2 is done."
1. Create the tracker — "Home › New tracker" — `trackers.new` — `create_trackers` — "Five short steps: Details (its name and what it counts), Who sees it (the regions decide who can see it), Weeks (the weeks it covers), Forecast (optional), then Review. Nothing is saved until you press Create tracker. If you do not see New tracker, ask an administrator."
2. Add the {groups} — "{Groups} tab" — `trackers.new_group` — "Add each {group} the work is counted by, with its baseline and starting figure." ⚠ "Add at least one {group}. Until you do, nobody can record entries."
3. Set the weekly targets — "Targets tab" — `entries.targets` — "How many you plan to complete each week. The report compares what was completed with these targets."
4. Give people a role — "Access tab" — `trackers.roles` — `manage_teams` — "Editors fill the tracker in; Viewers read the report. If you do not see the Access tab, ask whoever manages teams."
5. Set up the report email — "Email tab" — `mail.settings` — "Choose who receives the weekly report, preview it and send a test."

**editor** · "Editor: the weekly routine" · intro: "Each week, record what was completed and say how it is going. The report is built from what you enter here."
1. Record what was completed — "Entries tab" — `entries.new_entry` — "Choose the {group}, the date and the quantity, then record it. The {group} and date stay filled in, so the next entry is quick. The note is optional and does not appear on the report." ⚠ "No form on the Entries tab? The tracker has no {groups} yet. Ask the tracker Owner to add them."
2. Update each {group} — "{Groups} tab" — `trackers.set_group_status` — "Set each {group}'s status, planned date, ready figure and comment."
3. Write the weekly update — "Weekly update tab" — `entries.inputs` — "A short commentary for the report. You can set a calendar reminder here so you do not forget."
4. Keep the risks current — "Risks tab" — `entries.risks` — "Add anything that could stop the work finishing on time. Closed risks drop off the report."

**viewer** · "Viewer: reading the report" · intro: "Open a tracker and you land on its Report, showing the latest week. Here is what each part tells you."
reads: ("Needed from you", "Anything waiting on the person reading the report."), ("Completed, This week, Forecast", "The total so far, this week's figure, and when the work is forecast to finish."), ("Remaining", "What is left, against the plan."), ("Status, last 12 weeks", "Whether each week was on track."), ("Top risks", "What could cause a delay."), ("{Groups}, furthest behind first", "Which {groups} need attention.")
1. Switch the view if you prefer — "Report › New or Classic" — `report.view` — "New is the Status at a glance layout; Classic is the original report."
2. Download or receive the report — "Report › PDF or PNG" — `report.export_pdf`, `report.export_png` — "Download the report to share it, or wait for the weekly email if the Owner has added you."

**people** · "People and teams"
1. Approve and manage people — "Administration › Users" — `admin.users` — `manage_users` — "Approve people who asked for access, add accounts, reset passwords and switch accounts off."
2. Arrange teams — "Administration › Teams" — `teams.index` — `manage_teams` — "Put people in teams and choose where each team sits. A team's trackers and roles decide what its members can open."
3. Create teams — "Administration › Teams" — `teams.create` — `create_teams` — "Add a new team. Creating teams is a separate permission from managing them."
4. Unblock sign-ins — "Administration › Sign-in protection" — `admin.sign_in_protection` — `manage_sign_in_protection` — "See accounts and addresses blocked after repeated failed sign-ins, and unblock them."

**lists** · "Lists"
1. Keep the lists current — "Administration › Regions & business lines" — `lists.regions` — `manage_lists` — "Keep the regions, locations and business lines that trackers are labelled with up to date."

**trackers** · "Trackers"
1. Create trackers — "Home › New tracker" — `trackers.new` — `create_trackers` — "Start a tracker in any team or in none. The Owner section above takes you through it."
2. Import a workbook — "Import workbook" — `importer.upload` — `import_workbooks` — "Create a tracker from the Excel workbook. A reconciliation check shows whether the figures match."
3. Archive a tracker — "Settings tab" — `trackers.archive` — `archive_trackers` — "Archive a finished tracker. Nobody can change it afterwards."
4. See every tracker — "Home" — no endpoints — `view_all_trackers` — "You are a Viewer on every tracker, so all of them appear on Home."

**application** · "Application"
1. Email settings — "Administration › Email settings" — `admin.smtp` — `manage_email_settings` — "The server the app sends email through. Send a test after any change."
2. Activity — "Administration › Activity" — `activity.overview`, `activity.index` — `view_activity` — "Who did what, and when: an overview by day, and the full log."
3. Feedback — "Administration › Feedback" — `feedback.admin_index` — `manage_feedback` — "Read what people send through Feedback on this page, set its status and reply."

**admins** · "Administrators only"
1. Permission sets — "Administration › Permission sets" — `permsets.index` — admin_only — "Group permissions into sets and give them to people or teams."
2. Region access — "Regions & business lines › a region's Access" — `lists.region_access` — admin_only — "Give people access to every tracker in a region."
3. Make someone an administrator — "Administration › Users" — `admin.set_admin` — admin_only — "Administrators can do everything, so give this sparingly."

**STUCK:** ("I cannot see the Entries tab.", "You are a Viewer on this tracker. Ask the Owner for the Editor role."), ("The Entries tab has no form.", "The tracker has no {groups} yet. The Owner adds them on the {Groups} tab."), ("A tracker is missing from Home.", "You do not have access to its region yet. Ask the Owner or an administrator."), ("I do not know what my role allows.", "Click the ⓘ next to Your role at the top of the tracker.")

If a named endpoint turns out to differ in the app, use the real one and keep the wording.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `.venv/bin/pytest tests/test_guide_content.py tests/test_role_guide.py tests/test_permissions.py -v`
Expected: PASS

- [ ] **Step 6: Commit** — `feat: the guide's content, checked against what each route requires`

### Task 2: The Help page and its links

**Files:**
- Create: `tracker/guide/views.py`, `tracker/templates/guide/index.html`
- Modify: `tracker/guide/__init__.py` (import views), `tracker/app.py` (register `guide_bp`), `tracker/templates/base.html` (sidebar), `tracker/templates/trackers/_nav.html` (tracker link), `tracker/static/tracker.css`
- Test: `tests/test_guide_page.py`

**Interfaces:**
- Consumes: Task 1's `ROLE_SECTIONS`, `ADMIN_SECTIONS`, `STUCK`, `fill`, `words`; `tracker_roles`, `user_role`, `ROLE_ORDER`, `has_permission`, `PERMISSIONS`.
- Produces:
  - Route `guide.index` at `GET /help`, `@login_required`, query args `tracker` (int, optional) and `section` (`owner|editor|viewer`, optional).
  - `open_section(user, tracker_role: str | None, requested: str | None) -> str` in `views.py`: requested if valid, else the role on the tracker, else the highest role in `tracker_roles(...)`, else `"viewer"`.
  - `visible_admin_sections(user) -> list[tuple[Section, list[Step]]]`: each step kept when `has_permission(user, step.permission)` or (`step.admin_only` and `user.is_admin`); sections with no kept step dropped.
  - Template context: `sections` (ROLE_SECTIONS), `open_key`, `label` (tracker's `group_label` or `None`), `tracker` (or `None`), `admin_sections`, `stuck`, `permission_names` (`{key: PERMISSIONS[key][0]}`); a Jinja global or filter `guide_fill` = `fill`.

- [ ] **Step 1: Write the failing tests** in `tests/test_guide_page.py` (db): 
  - `test_help_needs_sign_in` — anonymous `GET /help` redirects to `/login`.
  - `test_sidebar_has_help_for_everyone` — a signed-in user with no permissions sees `href="/help"` with the text `Help` in the sidebar.
  - `test_help_with_no_roles_opens_on_viewer` — no roles anywhere: 200, the Viewer section heading `Viewer: reading the report` is shown, the Owner section's steps are not, and the three section links (`?section=owner`, `editor`, `viewer`) are present.
  - `test_help_opens_on_the_highest_role` — editor on one tracker, viewer on another: opens on Editor.
  - `test_help_from_a_tracker_uses_its_label` — owner of a tracker with `group_label="Site"`: `GET /help?tracker=<id>` opens on Owner and contains `Add the sites` and `Sites tab`; links keep `tracker=<id>`.
  - `test_help_ignores_a_tracker_you_cannot_open` — `?tracker=<other id>`, `?tracker=999999`, `?tracker=abc`: each 200, says `groups`, and does not contain the other tracker's name.
  - `test_permission_steps_say_what_they_need` — Owner section shows `Needs the Create trackers permission` and `Needs the Manage teams permission`.
  - `test_admin_parts_follow_permissions` — user with only `manage_teams` (via `give_set`): sees `People and teams` with `Arrange teams`, not `Approve and manage people`, not `Email settings`, not `Administrators only`; an administrator sees all five admin headings.
  - `test_tracker_nav_links_to_help` — on a tracker report, `href="/help?tracker=<id>"` with text `How to use this tracker` sits inside `<p class="tracker-role">`.
  - `test_stuck_list_is_always_shown` — `Stuck?` and `The Entries tab has no form.` present for any user.
  - Browser (`@pytest.mark.browser`): `test_help_page_fits_a_phone_and_has_no_errors` — signed in, at 390×844, `scrollWidth <= innerWidth`; no CSP violations or script errors (use the `RECORDER` init script from `test_report_page_browser`).

- [ ] **Step 2: Run them to verify they fail** — `.venv/bin/pytest tests/test_guide_page.py -v` → FAIL (404 on `/help`).

- [ ] **Step 3: Implement.** `views.py` per the interfaces; a non-integer `tracker` arg is ignored (`tracker.ids.parse_id` or equivalent). `index.html` extends `base.html`: `<h1>How to use the tracker</h1>`; a role picker of three links (`?section=…`, keeping `tracker`), `aria-current="page"` on the open one, each with its one-line role description (Owner "Sets the tracker up", Editor "Fills it in each week", Viewer "Reads the report"); the open section's intro, `reads` (as a two-column list) and numbered steps (title, `where` as a tag, text, `must` as a warning line, `Needs the {name} permission` under permission steps); then, if any, `<h2>For administrators</h2>` and each visible admin section with its kept steps; then `<h2>Stuck?</h2>` as a `<dl>`. Sidebar: `nav_link('help', 'guide.index', 'Help', 'info')` after the My feedback link, for every signed-in user. `_nav.html`: inside `p.tracker-role`, after the role-guide icon link, ` · <a href="{{ url_for('guide.index', tracker=tracker.id) }}">How to use this tracker</a>`. CSS: reuse the existing tab, tag and table styles; add only what the steps list needs.

- [ ] **Step 4: Run the tests to verify they pass** — `.venv/bin/pytest tests/test_guide_page.py tests/test_role_guide.py tests/test_home.py -v` → PASS.

- [ ] **Step 5: Commit** — `feat: a Help page for each role, linked from the sidebar and each tracker`

### Task 3: Hints at the dead ends

**Files:**
- Create: `tracker/guide/hints.py`, `tracker/templates/guide/_hint.html`
- Modify: `tracker/templates/entries/list.html`, `tracker/report/views.py` (`view`), `tracker/templates/report/page.html`, `tracker/templates/report/dashboard.html`, `tracker/templates/entries/targets.html`, `tracker/static/tracker.css`
- Test: `tests/test_guide_hints.py`

**Interfaces:**
- Consumes: Task 1's `fill`.
- Produces: `has_active_group(session, tracker_id: int) -> bool` (any `Group` of the tracker with `retired` false); Jinja macro `guide_hint(text, link_url=none, link_text=none)` in `guide/_hint.html` rendering `<p class="guide-hint" role="note">text <a href=…>link_text</a></p>`; report context flag `needs_groups: bool` = owner role and active tracker and not `has_active_group`.

Exact copy (filled with the tracker's label; `{unit}` = `tracker.unit_label or 'units'`):
- Entries, editor: "No {groups} yet, so entries cannot be recorded. The tracker Owner adds them on the {Groups} tab."
- Entries, owner: "No {groups} yet, so entries cannot be recorded. Add at least one on the {Groups} tab." link "Add {groups}" → `trackers.groups`
- Report, owner: "Add at least one {group} so people can record entries." link "Add {groups}" → `trackers.groups`
- Targets (any role that sees the tab): "No weekly targets yet. Enter below how many {unit} you plan to complete each week. The report compares what was completed with these targets."

- [ ] **Step 1: Write the failing tests** (db) in `tests/test_guide_hints.py`:
  - `test_entries_hint_for_an_editor` — no groups, editor: text present, no `Add sites` link (tracker label "Site").
  - `test_entries_hint_for_an_owner_links_to_groups` — owner: text and `href="/trackers/<id>/groups"` with `Add sites`.
  - `test_retired_only_group_counts_as_none` — one retired group: the Entries hint shows.
  - `test_no_entries_hint_once_a_group_exists` — one active group: no `guide-hint` on Entries.
  - `test_report_hint_only_for_owners` — no groups: owner sees it on both `?view=new` and `?view=classic`; editor and viewer do not.
  - `test_targets_hint_until_a_target_is_set` — no targets: hint shown; after one weekly target is saved: gone.
  - `test_archived_tracker_shows_no_hints` — archived, no groups, no targets, as owner: no `guide-hint` on Entries, Report or Targets.

- [ ] **Step 2: Run them to verify they fail** — `.venv/bin/pytest tests/test_guide_hints.py -v` → FAIL.

- [ ] **Step 3: Implement.** Entries: show the hint where the quick-add form would be, when `active and not active_groups and not errors`. Report: compute `needs_groups` in `report.view` for both layouts and include the hint after `_nav.html`. Targets: show when the tracker is active and `not last_planned`. Style `.guide-hint` as a warning-toned note (border and text from `--warning`, as `.flash-warning`), readable in both themes.

- [ ] **Step 4: Run the tests to verify they pass** — `.venv/bin/pytest tests/test_guide_hints.py tests/test_entries.py tests/test_report_page.py tests/test_inputs_targets_browser.py -v` → PASS (use the report test files that exist; skip any that do not).

- [ ] **Step 5: Commit** — `feat: hints say why entries or targets are missing and who can fix it`

- [ ] **Step 6: Hand over PR 1.** Push with Windows git (`"/mnt/c/Program Files/Git/cmd/git.exe" push origin feat/user-guide-pr1`), create the PR with `gh.exe pr create --body-file` (no double quotes in the body), and give the owner the merge command.

---

## PR 2

### Task 4: Screenshots with sample data, and the check

**Files:**
- Modify: `requirements.txt` (add `time-machine`), `pyproject.toml` (marker `guide: guide screenshots (run with GUIDE_SCREENSHOTS=update to refresh)`), `tracker/guide/content.py` (set `shot` on steps), `tracker/templates/guide/index.html` (show the picture), `README.md` (a "Guide screenshots" section)
- Create: `tests/guide_sample.py`, `tests/guide_compare.py`, `tests/test_guide_screenshots.py`, `tracker/static/guide/*.png`

**Interfaces:**
- Consumes: Task 1's `Step.shot`; conftest's `db`, `live_server`, `page`, `browser_sign_in`, `user_factory`, `grant`, `tracker_factory`.
- Produces:
  - `FROZEN_AT = datetime(2026, 10, 14, 9, 0, tzinfo=timezone.utc)` (a Wednesday mid-tracker) in `guide_sample.py`.
  - `build_sample(db) -> Sample` with `Sample(owner, editor, viewer, admin, tracker, empty_tracker)`. Fictional only: tracker "Office cabling refresh", unit "outlets", group label "Site", sites "North building", "South building", "Warehouse"; weeks 4 Sep – 18 Dec 2026; entries up to the frozen week, weekly targets, one open risk, a weekly update; `empty_tracker` "New fit-out" with no groups (for the hint shots). People "Sample Owner", "Sample Editor", "Sample Viewer", "Sample Administrator" at `@example.com`.
  - `SHOTS: dict[str, Shot]` where `Shot(user: str, path: str, selector: str)`; `path` may contain `{tracker}` / `{empty}`. Names (each a Step.shot): `owner-new-tracker`, `owner-groups`, `owner-targets`, `owner-access`, `owner-email`, `editor-entry`, `editor-entries-hint`, `editor-group-status`, `editor-update`, `editor-risks`, `viewer-glance`, `viewer-downloads`. The builder picks each selector so the crop shows the part the step describes.
  - `same_layout(expected: bytes, actual: bytes) -> bool` in `guide_compare.py`: False when width or height differ by more than 4 px; otherwise resize to the expected size and return True when at most 1.5 % of pixels differ by more than 48 in any channel.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_guide_screenshots.py::test_same_layout_tolerates_font_noise_but_not_moves` (no browser): an image vs itself with a few changed pixels → True; vs the same image with a block shifted 40 px → False; vs one 20 px taller → False.
  - `test_every_shot_is_used_and_exists`: the set of `Step.shot` values equals `set(SHOTS)` and each has `tracker/static/guide/<name>.png`.
  - `@pytest.mark.guide @pytest.mark.browser @pytest.mark.parametrize("name", SHOTS) test_guide_screenshot(name, ...)`: inside `time_machine.travel(FROZEN_AT, tick=True)`, build the sample, sign in as the shot's user, viewport 1280×900, light theme (`color_scheme="light"`), go to the path, screenshot the selector. If `GUIDE_SCREENSHOTS == "update"`, write the PNG; otherwise fail with the exact Global Constraints message when the file is missing or `same_layout` is False.
  - `tests/test_guide_page.py::test_steps_show_their_screenshot` — the Owner section has `<img` with `src="/static/guide/owner-groups.png"` and alt `Screenshot: Add the groups`.

- [ ] **Step 2: Run to verify they fail** — `.venv/bin/pytest tests/test_guide_screenshots.py tests/test_guide_page.py -v` → FAIL.

- [ ] **Step 3: Implement** the sample, `same_layout`, the shots, the `shot` fields and the `<img>` (`loading="lazy"`, `class="guide-shot"`, bordered, `max-width: 100%`).

- [ ] **Step 4: Take the pictures** — `GUIDE_SCREENSHOTS=update .venv/bin/pytest -m guide -v`, then open each PNG and check it shows the right part with sample data only.

- [ ] **Step 5: Run the check twice to show it is stable** — `.venv/bin/pytest -m guide -v` twice → PASS both times; then change one CSS rule that moves a pictured block, confirm the check FAILS with the exact message, and revert.

- [ ] **Step 6: README** — a "Guide screenshots" section: what the check is, the two commands, that any change touching templates, styles or screens runs it and commits refreshed PNGs.

- [ ] **Step 7: Commit** — `feat: guide screenshots from sample data, with a check that flags an old layout`

### Task 5: Quick-start PDFs

**Files:**
- Create: `tracker/templates/guide/print.html`
- Modify: `tracker/guide/views.py`, `tracker/templates/guide/index.html`
- Test: `tests/test_guide_pdf.py`

**Interfaces:**
- Consumes: Task 1's `ROLE_SECTIONS`, `fill`; Task 4's PNGs; `tracker.report.render.html_to_pdf`, `RenderBusy`; `tracker.report.limits` (`load_per_minute`, `allow`, `limit_message`); `EXPORT_WAIT_SECONDS`.
- Produces: route `guide.quick_start` at `GET /help/quick-start/<section>.pdf` (`@login_required`; `section` not in owner/editor/viewer → 404); download name `tracker-quick-start-<section>.pdf`; on `RenderBusy` or over the limit, flash the reason (warning) and redirect to `/help?section=<section>`.

- [ ] **Step 1: Write the failing tests** (db):
  - `test_quick_start_needs_sign_in`; `test_unknown_section_is_404` (`/help/quick-start/admin.pdf`).
  - `test_quick_start_busy_goes_back_to_help` — monkeypatch `html_to_pdf` to raise `RenderBusy`: 302 to `/help?section=editor`, flash text is the busy message.
  - `test_help_links_to_the_open_sections_pdf` — on `?section=viewer`, `href="/help/quick-start/viewer.pdf"` with text `Download as a one-page PDF`.
  - `test_print_html_is_self_contained` — render the print template for `owner`: no `<script`, no `src="/static`, pictures as `data:image/png;base64,`, says `groups` (generic), and contains no admin section heading.
  - Browser: `test_each_quick_start_is_one_a4_page` — for each role, the real PDF has exactly one page (`len(re.findall(rb"/Type\s*/Page[^s]", pdf)) == 1`).

- [ ] **Step 2: Run to verify they fail** — `.venv/bin/pytest tests/test_guide_pdf.py -v` → FAIL.

- [ ] **Step 3: Implement.** `print.html` is a standalone document like `report/print.html`: `tracker.css` inlined plus print rules, the role section's title, intro, reads and steps with their pictures embedded as base64, the `Needs the … permission` notes, and a footer line "Open Help in the tracker for more." Size pictures so each role fits one A4 page.

- [ ] **Step 4: Run the tests to verify they pass** — `.venv/bin/pytest tests/test_guide_pdf.py tests/test_guide_page.py -v` → PASS; open each PDF once to check it reads well.

- [ ] **Step 5: Commit** — `feat: a one-page quick start PDF for each role`

- [ ] **Step 6: Hand over PR 2** as in Task 3 Step 6, on `feat/user-guide-pr2`.
