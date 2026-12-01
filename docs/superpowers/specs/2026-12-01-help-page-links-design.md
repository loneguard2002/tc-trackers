# Help with this page: links from every screen to its step, and a Getting started tab

Date: 2026-12-01. Ships as one pull request (owner's answer): the links, the Getting started tab, the zoom pictures and the step lists. Builds on the user guide (`docs/superpowers/specs/2026-11-30-user-guide-design.md`, merged #152, #156, #158, #160).

## Intent

People open a screen and do not know what it is for. The Help page explains each task, but they have to find the right part themselves. The owner wants every screen to carry a link that opens the Help page at the step describing that screen.

While checking which screens the guide describes, two gaps showed: Home (the card and list views, the filters and sort) is not explained anywhere, and neither is sending feedback. About 30 other screens belong to an existing step that does not yet name them.

## Goals

1. A **Getting started** tab, first on the Help page, for everyone whatever their role: Home in its card and list views, the tools above them, opening a tracker, finding help, and sending feedback.
2. Every step has its own **bookmark** on the Help page.
3. Every signed-in screen shows a **Help with this page** link that opens the Help page at the step for that screen.
4. Every screen a person can open is named by a step; a test fails when a new screen is added without one.
5. Pictures for the new steps, from the same fictional sample data and the same local layout check.

## Non-goals

- No pop-up help on the screen itself (approach C below); it can be added later on top of this.
- No change to how the Help page hides administrator parts.
- No help link on signed-out screens (sign-in, pending approval, declined).
- No new hints at dead ends beyond the three that exist.

## Anti-goals

- A link that lands on the wrong role's tab, or on a part the person cannot see.
- A link whose bookmark does not exist, so the page opens at the top without saying why.
- The jump landing in the wrong place because pictures above it load late and push it down.

## Approaches

- **A. Use the screen list each step already has (chosen by the owner).** Each `Step` names its `endpoints`. Add the missing screens to those lists; one shared link in the layout looks up `request.endpoint` and points at the step. One file holds the mapping and one test checks every screen.
- **B. Each template names its help step.** Readable per screen, but spread over about 50 templates and nothing ties it to the guide, so it drifts.
- **C. Show the step in a pop-up on the screen.** Nicer, but a second way of showing the guide and more work. Possible later on top of A.

## Decisions

### Getting started tab (owner: "sounds good")

A new section `key="start"`, `title="Getting started"`, `role=None`, first in the Help page tabs with the blurb "Home, help and feedback". Its steps (wording plain, active voice, no contractions; final wording is the builder's):

1. **Find your trackers** — Home › Cards. Each card: the ring (done against the plan; the tick is where the plan says you should be by now), the status and progress line, who is in charge, region pills, the timeline with Start, Today, Target and Forecast, the three facts (This week, Red risks, Last entry), and the folded things to do (with buttons for Editors and Owners). Clicking the name opens the tracker's report. Picture `start-home-cards`.
2. **Switch to the list** — Home › List. The same trackers as a table: Status, Tracker, Progress, This week, Forecast, Red risks, Last entry; click a column heading to sort. Picture `start-home-list`.
3. **Narrow what you see** — Home, above the cards. The chips (Red, Amber, Green, Not set, Behind target, Weekly update not written, Status disagrees with forecast; a chip shows only when a tracker matches), search, Business line, Region and Sort. They work in both views. Picture `start-home-tools` (the tools row), unless the list picture already shows it clearly; builder's call.
4. **Open a tracker** — a tracker's tabs. The tabs you see depend on your role on that tracker; the ⓘ next to Your role explains it; the Help with this page link on every screen opens the step for that screen. No picture.
5. **Send feedback** — Feedback on this page, at the top of the content. Report a problem or share an idea; follow your requests and replies under My feedback, which appears in the sidebar once you have sent something. Picture `start-feedback` (the send form). The step always shows, with one line (owner's answer, option b): "If you cannot see Feedback, your administrator has switched it off. Earlier requests stay under My feedback." The `start-feedback` picture is taken with Feedback switched on.

Endpoints: step 1 names `index`, so Home's link lands on step 1 with steps 2 and 3 straight below it; steps 2–4 name none (an empty list is already allowed, as "See every tracker" shows); step 5 names `feedback.send`, `feedback.sent`, `feedback.mine`, `feedback.mine_request`. These routes need no role and no permission; the drift test checks that a Getting started step's routes require neither.

The Help page opens on Getting started when the person holds no role on any tracker, or when `?section=start` is asked for. Otherwise the rule stays: the asked-for section, else the role on the tracker, else the highest role held.

A one-page PDF for Getting started, like the role PDFs (`/help/quick-start/start.pdf`), so every tab has one. My call; drop it if it does not fit on one page.

### Steps that gain screens

| Step | Screens added |
|---|---|
| Record what was completed (Editor) | `entries.list_entries`, `entries.edit_entry` |
| Add the {groups} (Owner) | `trackers.groups` — see note |
| Keep the risks current (Editor) | `entries.new_risk`, `entries.edit_risk` |
| Write the weekly update (Editor) | `entries.calendar_reminder_history` (reached from History on that tab) |
| Set up the report email (Owner) | `mail.preview` |
| Approve and manage people (`manage_users`) | `admin.new_user`, `admin.password`, `admin.access` |
| Keep the lists current (`manage_lists`) | `lists.business_lines`, `lists.locations`, `lists.new_region`, `lists.edit_region`, `lists.new_business_line`, `lists.edit_business_line`, `lists.new_location`, `lists.edit_location` |
| Arrange teams (`manage_teams`) | `teams.view`, `teams.structure`, `teams.person`, `teams.sits`, `teams.add_below`, `teams.move_trackers`, `teams.parents` |
| Permission sets (administrators) | `permsets.view`, `permsets.new` |
| Feedback (`manage_feedback`) | `feedback.admin_request` |

Note on the {Groups} tab: `trackers.groups` needs only the Editor role, and the Editor step "Update each {group}" also describes that tab. The link should go to the Editor step for Editors and the Owner step for Owners. Put `trackers.groups` on the Editor step "Update each {group}" (the drift test allows a route needing Editor on an Editor step); the role preference below sends Owners to the Owner tab only where an Owner step names the screen. Builder may choose the opposite if it reads better; the test must pass either way.

### New steps

- **Owner: Change the tracker's settings** — Settings tab: scheduled sending, the team, and archiving. Names `trackers.settings` (needs Owner). Picture `owner-settings`. The administrator step "Archive a tracker" keeps `trackers.archive`.
- **Administrators only: Delete someone** — Administration › Users. Names `admin.delete` (administrator-only route). Administrators only, as the route is. No picture (it is a confirm screen); builder's call.

`feedback.admin_request` carries no permission tag on its route; the builder checks how it guards access and adds it to `INNER_PERMISSION_CHECKS` if it checks `manage_feedback` inside, so the drift test stays exact.

### One screen, one step

The link needs one target per screen. A screen may still be named by more than one step (New tracker: Owner "Create the tracker" and administrator "Create trackers"). The link picks, in order:

1. A step in the section for the person's role on the current tracker (on tracker screens).
2. A Getting started step.
3. The first role section that names it, in the order Owner, Editor, Viewer.
4. The first administrator step that names it and that the person can see on the Help page (same rule as `visible_admin_sections`).

`trackers.new` therefore goes to Owner "Create the tracker" for everyone (it is not a tracker screen). Fine: the two steps say the same thing.

### Bookmarks

Each step gets `id="step-<slug>"`, the slug made from its unfilled title (`Add the {groups}` → `add-the-groups`), lowercase, words joined by hyphens. A test checks every slug is unique across all sections. Section headings keep their `guide-<key>` ids.

### The link

- In the top bar, on every signed-in screen, before the user chip: an info icon and "Help with this page" (the words hide at phone width; the icon keeps an accessible name).
- It points to `/help?section=<tab>[&tracker=<id>]#step-<slug>`: `section` is the tab holding the step (for an administrator step, the tab the Help page would open anyway, since administrator parts show under every tab); `tracker` is set on tracker screens so the steps use the tracker's own words.
- A screen with no step (only the exclusions below, or a screen added later before its test fails) links to the Help page top for the right tab.
- On the Help page itself the link is not shown.
- On tracker screens, "How to use this tracker" next to Your role is removed; the top-bar link replaces it. My call: one help link, in one place.
- Computed in one helper (for example `help_link(endpoint, user, tracker, role)` in `tracker/guide/links.py`) registered as a template global; base.html calls it.

### Landing in the right place

- Every guide picture gets `width` and `height` attributes from its PNG, so its space is held before it loads and the jump does not shift.
- Step headings get `scroll-margin-top` so the top bar does not cover them.
- The Help page briefly highlights the step it opened on (a background fade). Builder's call on the exact effect; it must respect reduced motion.

### Pictures: small previews that zoom in place

Mock-up: https://claude.ai/artifact/DUWj1Ucfit12ciMJNjDe1p (file `help-picture-sizes.html` in the session scratchpad `help-shots/`).

- **Computers and tablets:** each picture shows as a 300 px wide preview with a round zoom icon (magnifier with "+") at its top right. Clicking the icon or the picture grows it in place, downwards, to the step's width but never past the picture's real size; the icon then shows "−". A second click shrinks it. Nothing opens over the page.
- **Show all:** a button at the top right of each section, with the same icon and the words "Show all pictures large" / "Show all pictures small", switches every picture in that section.
- **Keyboard and motion:** Tab reaches each picture; Enter and Space switch it. Accessible names such as "Enlarge picture: Add the sites". With reduced motion the change has no slide.
- **Phones (touch screens only), upright or sideways:** pictures fill the width; no icon, no Show all button, nothing to tap. A narrow or short computer window with a mouse keeps the zoom.
- Without JavaScript, pictures show full size as today.
- The one-page PDFs keep their pictures as they are.
- A step linked to from another screen opens with its picture small, like the rest.

### Steps that hold a list

A step's text may end in a short list. `Step` gains an optional `points: tuple[tuple[str, str], ...]` (bold lead, rest of line) and an optional `after` paragraph; the Help page and the one-page PDFs both show them. First use: "Create the tracker" reads "Five short steps:" then Details (its name and what it counts), Who sees it (the regions decide who can see it), Weeks (the weeks it covers), Forecast (optional), Review; after the list, "Nothing is saved until you press Create tracker. If you do not see New tracker, ask an administrator." Other steps may use lists where they read better; builder's call. Point texts go through the same `{group}` filling and the same fill test.

### Screens that need no link

A named set in the test, each with a reason: `static` (files), downloads (`entries.entries_csv`, `entries.calendar_reminder_ics`, `report.chart_data`, `report.chart_image`, `report.export_pdf` and `report.export_png` are named by a step but are files), pop-up panels (`*_panel`), `feedback.file`, `importer.template`, `healthz`, `guide.index`, `guide.quick_start`, `trackers.role_guide` (is itself help), `trackers.view` (redirects to the report), and signed-out screens (`auth.login`, `auth.pending`, `auth.declined`). POST-only routes are not screens, except where a POST shows a full page: `importer.preview` (the reconciliation page) goes on Import a workbook, and a create or edit form shown again with errors is already the step's own screen. Error pages (404, 403, 500) built on the same layout do not show the link.

### Tests

- `tests/test_guide_content.py`: every GET route is named by a step or is in the no-link set (and every no-link entry is a real route); Getting started steps' routes need no role and no permission; slugs unique; section order `["start", "owner", "editor", "viewer"]` for the tabs (keep `ROLE_SECTIONS` for the three roles if that is simpler and add `START_SECTION` beside it — builder's call).
- `tests/test_guide_page.py` (or a new `test_guide_links.py`): the link on a tracker's Entries tab for an Editor goes to `section=editor`, `tracker=<id>`, `#step-record-what-was-completed`; Home goes to `section=start#step-find-your-trackers`; an administrator screen goes to its administrator step; a person with no tracker roles opens on Getting started; every bookmark the helper can produce exists in the rendered Help page for an administrator.
- `pytest -m guide` with the new pictures; README "Guide screenshots" lists the new pictures if it lists what is pictured.

## Sample data

Home with one tracker shows a lonely card. `tests/guide_sample.py` gains two more fictional trackers with different statuses (for example one Green and ahead, one Red and late) so the card and list pictures show the colours, filters and sort. Names stay fictional and plain (for example "Meeting room screens", "Printer replacement"). The existing pictures must not change because of this except `admin-all-trackers`, which shows Home; refresh it. If the extra trackers change other pictures (for example the Users or Activity lists), refresh those too and view them.

One feedback request already exists for `admin-feedback`; the send form picture needs none.

## Constraints

- Wording lives in `tracker/guide/content.py`; plain, active voice, no contractions.
- Guide CSS stays in `tracker.css`'s "Help page and guide hints" block before "/* Status at a glance".
- Pictures at 1440 px, light theme, frozen time, 16 px margin, as now.
- Targeted tests only (the guide test files and any test file for a template touched); never the full suite.
- Another session is designing "What's new" (branch `feat/whats-new`, design only so far). It may also touch the top bar or sidebar; whichever merges second rebases.

## Calls made after the builder check

- The Getting started tab reads "Getting started", not its key.
- `test_every_step_has_a_picture` is relaxed: a step may have no picture where this design says so.
- `feedback.admin_request` goes into `INNER_PERMISSION_CHECKS` (it checks `manage_feedback` inside).

## Left to the builder

Final wording; whether the tools get their own picture; the highlight effect; where the helper lives; whether to keep `ROLE_SECTIONS` as is and add a separate start section; the Delete someone picture.
