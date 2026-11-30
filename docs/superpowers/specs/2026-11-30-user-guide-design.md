# A user guide in the app: Help page, hints and quick-start sheets

Agreed with the owner on 30 Nov 2026. A project (two pull requests).

## Why

Some people open the tracker and do not know what to do next. The clearest case: every entry is recorded against a
group (the tracker's own label, for example "Site" or "Location"), and while a tracker has no active group the Entries
tab shows no form at all and says nothing about why (`tracker/templates/entries/list.html:16`). Only the Owner can add
groups, so an Editor who meets this cannot fix it and does not know who can.

The owner wants a good, simple guide to the whole app, for every kind of user: the Owner who sets a tracker up, the
Editor who fills it in each week, the Viewer who reads the report, and the people who hold administrator permissions.

## What success looks like

- A person with any role can find, in the app, what to do next and who does each step.
- Nobody meets a dead end without being told why and who can fix it.
- The guide's screenshots match the app as it is, because a change to a screen cannot be merged without refreshing them.
- A one-page quick start per role can be sent to people who have not opened the app yet.

## Goals

1. **A Help page** at `/help`, linked from the sidebar for every signed-in user. Sections, each shown only to the
   people it concerns (rules below):
   - **Owner: setting up a tracker.** Create the tracker (New tracker, five steps; "If you do not see New tracker,
     ask an administrator", since creating needs the Create trackers permission); add the groups (with the warning
     that nobody can record entries until there is at least one); set weekly targets; give people roles (Access tab,
     or ask whoever manages teams); set up the report email.
   - **Editor: the weekly routine.** Record entries; update each group's status, planned date, ready figure and
     comment; write the weekly update (and the calendar reminder); keep risks current.
   - **Viewer: reading the report.** What each part of the report means (Needed from you; Completed, This week, the
     rate, Forecast; Remaining; Status, last 12 weeks; Top risks; groups furthest behind first), the New / Classic
     switch, PDF and PNG downloads, the weekly email.
   - **Administrator topics**, one part per permission area, each shown only to holders of that permission
     (administrators see all): People and teams (Manage users, Manage teams, Create teams, Manage sign-in
     protection); Lists (Manage lists); Trackers (Create trackers, Import workbooks, Archive trackers, View all
     trackers); Application (Manage email settings, View activity, Manage feedback). A part covers what the area is
     for and its main tasks, at the same plain level as the role sections. A fifth part, **Administrators only**,
     covers what no permission grants (permission sets, region access) and shows to administrators only.
   - **Stuck?** Short questions and answers for the common dead ends: no Entries tab (you are a Viewer), no form on
     Entries (no groups yet), a tracker missing from Home (no access to its region), what my role allows (the ⓘ
     beside "Your role").
2. **Who sees which section.** Role sections are about tracker roles, which a person holds per tracker, so every
   signed-in user sees the Owner, Editor and Viewer sections and the Stuck? list; the page opens on the section for
   the highest role the person holds anywhere (Viewer if none). Administrator parts follow the permission rule above,
   using the existing `can()` check, and the server leaves out what a person cannot see (not hidden with CSS).
3. **From a tracker.** A "How to use this tracker" link next to "Your role" in the tracker tab bar opens
   `/help?tracker=<id>` on the section for the reader's role on that tracker, and the wording uses that tracker's
   group label ("Add the sites") instead of "groups". Without a tracker (or one the person cannot open, which is
   ignored rather than refused), the wording says "groups".
4. **Hints at the dead ends**, each saying why, who can fix it and linking to the right tab when the reader can act:
   - Entries tab, tracker with no active groups: to an Editor, "No {groups} yet, so entries cannot be recorded. The
     tracker Owner adds them on the {Groups} tab."; to an Owner, the same with a link "Add {groups}".
   - An Owner on a tracker with no groups (the Report, which a tracker opens on): "Add at least one {group} so people
     can record entries", linking to the Groups tab.
   - Targets tab with no targets set: what targets are for and that the report compares actual figures with them.
   Hints stop showing once the condition is met. Archived trackers show no hints.
5. **Quick-start PDFs**, one page each for Owner, Editor and Viewer (no administrator sheet), downloaded from links
   on the Help page. They are built from the same wording and screenshots as the page, through the existing
   `html_to_pdf` (`tracker/report/render.py`), using the generic word "groups".
6. **Screenshots with sample data** of the parts each step refers to (cropped to the element, not whole pages), at
   desktop width in the light theme.
   - A command (for example `flask guide-screenshots`) builds an invented sample tracker in a throwaway database
     (fictional tracker, sites and people; never real data), signs in as a sample Owner, Editor, Viewer and
     administrator, visits each page with Playwright, and saves PNGs under `tracker/static/guide/`. The PNGs are
     committed.
   - A check (one command, for example `pytest -m guide`) retakes them and compares with the committed files; when a
     screen has changed it fails with "Guide screenshots are out of date: run flask guide-screenshots". The owner's
     concern is an old layout, not font differences, so the comparison looks for layout changes and tolerates small
     font rendering differences.
   - **A local check, not a hard block** (the owner's choice). No CI runs the tests today. The reference screenshots
     are taken on the development machine (WSL), and every change that touches templates, styles or screens runs the
     guide check alongside its targeted tests and refreshes the pictures in the same pull request, where they are
     reviewed. The check is written as a single command so a CI pipeline can run it later without changes (the owner
     will look at GitLab CI/CD separately).
7. **The guide cannot drift from the app.** Each guide step names the route(s) it describes, as the role guide does
   (`tracker/auth/role_guide.py`), and a test checks that every named route exists and that each step's section is
   allowed to use it: a role section's role is at least the route's required role (so "Set weekly targets", an
   Editor route, may sit in the Owner's setup steps), and a step that needs a permission or administrator rights
   names it, the test checks the route requires exactly that, and the step shows "Needs the {permission} permission"
   (for example "Create the tracker" needs Create trackers; "Give people roles" on the Access tab needs Manage teams,
   otherwise "ask whoever manages teams").

## Non-goals

- Editing the guide's wording inside the app. The wording lives in the code and changes go through pull requests,
  as now; in-app editing would need its own storage, editor and permission (a separate project).
- A video, a step-by-step pop-up tour, or an administrator quick-start PDF.
- Translations, or a dark-theme set of screenshots.
- Rebuilding the screenshots on every deploy (considered and rejected below).

## Anti-goals

- A guide that shows broken, stale or unreviewed pictures.
- Any real tracker, person or counterparty data in a screenshot or PDF.
- A long manual. Each section stays short enough to read in a couple of minutes; detail beyond that is left out.
- Hints that nag: they show only at a real dead end and disappear once it is resolved.

## Constraints

- The Content Security Policy allows scripts from the application only, so the page and PDFs use no external assets.
- Follow `docs/design-rules.md` and the app's existing page, tab and table styles; plain wording in the app's own
  terms (Owner, Editor, Viewer, Entries, Weekly update, Risks, Targets, Groups, Email, Settings, Access).
- Tests: targeted runs for the areas touched; the screenshot test needs Playwright Chromium and a test database,
  like the existing browser tests.
- Deployment is unchanged: no new Render step and no database migration.

## Approaches

**How to deliver the guide** (shown to the owner side by side):

- A. Help page in the app, plus hints at the dead ends. Found where people get stuck; each role sees its own steps;
  can stay current. Costs a build and release. **Chosen.**
- B. Short videos per role. Easiest first look and easy to share, but slow for finding one step and goes stale as
  screens change. Not now.
- C. A one-page quick-start sheet per role. Cheap and easy to send, but lives outside the app and goes stale.
  **Chosen together with A**, generated from A's wording and screenshots so the two never disagree.
- A step-by-step pop-up tour was dropped: the most costly, fragile when screens change, and in the way of regular
  users.

**How to keep screenshots current:**

- 1. Committed screenshots plus a check that fails when a screen has changed, refreshed by one command in the same
  pull request (run locally for now; no CI exists yet). Pictures are reviewed before they go live; deploys unchanged; failures show in testing. Costs a
  manual refresh step, slightly longer tests and image files in the repository. **Chosen.**
- 2. Rebuild the screenshots on every deploy on Render. Fully automatic, but unreviewed pictures go live, deploys
  need a temporary database and a browser run, a failure either blocks deploys or leaves gaps, and the setup has to
  move again with the Supabase-to-Postgres migration. Rejected.

## Decided by the owner

- Deliver A and C; no video for now.
- Real screenshots with sample data, kept current by option 1, as a local check run with every change that touches
  screens; font differences do not matter, layout changes do. CI (GitLab CI/CD) is a later, separate project.
- Administrator tasks are covered, each part visible only to holders of the matching permission.

## My calls (for the owner to check)

- Wording lives in the code and is reviewed in pull requests; I write the first draft from the mock-up at
  https://claude.ai/artifact/AdzMsHPEm6EFoQ4nBnVyy9.
- Help link in the sidebar for everyone, plus "How to use this tracker" beside "Your role".
- The three hints listed in goal 4.
- No administrator PDF; administrators use the Help page.
- An "Administrators only" part for permission sets and region access, which no permission grants.
- Steps that need a permission say so ("Needs the Create trackers permission"), and the drift test allows a step in
  a higher role's section than its route needs.
- Delivery in two pull requests: (1) Help page with all wording, the tracker link and the hints; (2) screenshots,
  the refresh command and test, and the PDFs.

## Left to the builder

- The data model for guide content (for example a Python module of sections and steps, like `role_guide.py`) and
  the template structure.
- Exact hint placement and styling within the existing patterns.
- The sample data set, provided it is fictional and covers every pictured screen.
- The comparison method and tolerance for the screenshot test.
- The PDF layout, provided each role fits on one A4 page.
