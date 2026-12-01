# What's new: design

Date: 2026-12-01. Status: mock-up approved by the owner; this document awaits approval.
Mock-up: https://claude.ai/artifact/3qaBMum9QF7XZPcJQoYcRR

## Intent

People do not notice new features, and nothing in the app tells them what changed. The owner wants each change
described once, by whoever builds it, and an administrator to decide what users are told and when. Nothing reaches
users without that approval.

Success: after a release, users who can use a changed area see a short, plain description of it in What's new, with a
count in the menu; big changes also show a banner on Home once. Administrators spend a minute per release approving
drafts.

## Goals

- Every PR that changes what users see carries a change note file written in plain English.
- The app loads new change notes into the database as drafts by itself. No manual import step.
- Admin › What's new lists drafts. An administrator edits, publishes, publishes and announces, hides or deletes each one.
- A What's new page shows each person only the published changes for areas they can use, newest first, with the ones
  new since their last visit at the top.
- The menu shows a count of unread changes. An announced change shows a banner on Home.

## Non-goals

- Email about changes (SMTP is not set up; revisit later).
- Pop-up tours, step-by-step walkthroughs, or highlighting buttons on screens.
- Publishing several drafts in one action. The owner accepted the one-at-a-time page as drawn.
- Writing notes for changes made before this feature. The first release may seed a few by hand.

## Anti-goals

- A note reaching users before an administrator has published it.
- Telling someone about a screen they cannot open.
- A banner that keeps coming back after it is closed, or several banners stacking up.
- Technical wording (PR numbers, file names, field names) shown to users.

## Approaches considered

- **A. Change note file in each PR, loaded as drafts, approved by an administrator (chosen).** The writing happens
  next to the code, so it is never forgotten, and the administrator still controls what users see. Costs a small
  file per PR.
- B. Administrator writes every note by hand in the app. No developer effort, but notes are forgotten and the
  administrator must know what changed.
- C. Generate notes from Git commit messages at deploy. No extra files, but commit messages are written for
  developers and would need heavy rewriting; it also needs Git on the server.

The owner chose A, with an administrator approving each note before users are told.

## The change note file

Location: `changes/YYYY-MM-DD-<slug>.md` at the repository root. The file name without `.md` is the note's key; it
never changes once merged.

```
---
title: Teams: the Org chart
area: teams
audience: manage_teams
help: people
announce: suggested
pr: 147
---
"Whole structure" is now called Org chart ...
```

- `title` (required): up to 80 characters.
- `area` (required): one of a fixed list in code: `trackers`, `entries`, `reports`, `teams`, `access`, `lists`,
  `feedback`, `help`, `email`, `admin`, `general`. Each has a display name and a tag colour.
- `audience` (required): `everyone`, `admin` (administrators only), `owners` (people who are Owner on at least one
  tracker), `editors` (Editor or Owner on at least one tracker), or the name of a permission in `PERMISSIONS`
  (holders of it, and administrators).
- `help` (optional): the key of a Help section (`owner`, `editor`, `viewer`, `people`, `lists`, `trackers`,
  `application`, `admins`, and any added later); shown as "Read more in Help ›", linking to `guide-<key>`. Sections
  only: Help steps have no stable keys, and adding them is out of scope.
- `announce` (optional, default `no`): `suggested`, `no`, or `internal`. Only a suggestion. `suggested` pre-ticks
  "Announce it on Home"; `internal` labels the draft "Behind the scenes" and makes Hide the suggested button.
- `pr` (optional): shown to administrators only.
- Body (required): plain text. Blank lines separate paragraphs. No Markdown or HTML is rendered; the text is escaped.

A test reads every file in `changes/` and fails on a missing or unknown field, a body over 1,000 characters, a title
over 80, or a malformed file name. This replaces the "fail if a PR has no note" rule drawn on the mock-up, which
needs CI that knows the PR's diff; there is no CI yet (GitLab CI later). Until then the PR template gets a checklist
line, "Change note added in `changes/`, or not needed because …".

## Loading

`tracker/whatsnew/loader.py` reads `changes/*.md` and inserts a draft for each key not yet in the table. It never
updates or re-creates a row that exists, whatever its status, so an administrator's edits and deletions stick.

It runs:
- each time Admin › What's new is opened;
- once per scheduler cycle (`run-scheduler`), so the drafts count appears in the menu without anyone opening the page;
- through `flask load-changes`, added to `docs/runbooks/update-server.md` after the migrations step (production
  runs only the web service, not the scheduler, so this step is what loads drafts there).

A file that fails to parse is skipped and logged; the admin page shows "1 change note could not be read: <file>".

## Data (migration 0024)

Table `change_notes`:
- `id`, `key` (unique, the file stem), `title`, `body`, `area`, `audience`, `help_topic` (nullable), `pr` (nullable),
  `suggest` (`suggested` / `no` / `internal`);
- `status`: `draft`, `published`, `hidden`, `deleted`. Deleting keeps the row as a tombstone so the loader skips the
  key; the row is never shown again;
- `announce` (bool), `announce_until` (timestamp, nullable);
- `published_at`, `published_by` (user id), `created_at`, `updated_at`.

Columns on `users`:
- `whats_new_seen_at` (timestamp, nullable): when they last opened What's new. Null counts as the account's
  `created_at`, so a new person does not see the whole history as unread.
- `banner_closed_at` (timestamp, nullable): when they last closed a banner (or opened What's new). A banner shows
  only for a note published after it. Timestamps, not note ids, because ids follow load order, not publish order.

New permission `manage_whats_new`, "Manage what's new": "Edit, publish, hide and delete the change notes in
Admin › What's new." Group: Application. The migration gives it to no set; administrators hold it as they hold all.

## Admin › What's new

Endpoint `whatsnew.admin`, in the sidebar's Administration list for holders of `manage_whats_new`, with the drafts
count as its badge ("waiting for approval").

- Tabs Drafts / Published / Hidden, joined to their panel, counts in the labels. Drafts oldest first; Published and
  Hidden newest first.
- One card per note. Closed: status pill, source line (file name, PR, arrival date), title, text, area, audience,
  announce, and the buttons Publish, Edit, Hide. Edit opens the card in place (one open at a time, server-rendered).
- Open card fields, sized by design rule 4: Title (L), text (Text width), Area (S), Who sees it (M), Help topic (M),
  "Announce it on Home" check box with its explanation. Buttons: Publish (reads "Publish and announce" when ticked),
  Save draft, Preview as a user, Hide, and a delete icon button with a confirm step.
- Preview shows the note as it will appear on What's new, in a pop-up, without publishing.
- Published cards add Unpublish (back to Draft) and Stop announcing. Hidden cards have Move to drafts and Delete.
- Editing a published note: the open card shows Save changes, Preview, Unpublish and Stop announcing. Saving keeps it
  published with the same `published_at`, so a correction goes live at once without counting as new. The person
  saving holds `manage_whats_new`, so their save is the approval. Logged as `whats_new_edited`.
- Publishing (from Drafts, including after Unpublish or Hide → Move to drafts) always sets `published_at` to now: a
  note published again counts as new, shows as unread, moves to the current month, and can be announced again.
- Every action is written to the activity log (`whats_new_published`, `whats_new_unpublished`, `whats_new_hidden`,
  `whats_new_deleted`, `whats_new_edited`, `whats_new_announce_stopped`) with area `manage_whats_new` in
  `ACTION_AREAS`.

## What's new page

Endpoint `whatsnew.index`, in the sidebar for every signed-in person, below Help, with the unread count as its badge
("new since your last visit").

- Header and an Area filter (S width).
- "New since your last visit": published notes visible to this person with `published_at` after their
  `whats_new_seen_at`. Then earlier notes grouped by month. 20 months' worth at most; "Show older changes" loads the
  rest by a query string.
- Each entry: area tag, date published, title, paragraphs, "Read more in Help ›" when a topic is set.
- Opening the page sets `whats_new_seen_at` and `banner_closed_at` to now. The count clears.
- Empty state: "Nothing new yet."

## Banner on Home

- On the Trackers home page only, under the header. One banner: the newest published note with `announce` true,
  `announce_until` in the future, visible to this person, and `published_at` after their `banner_closed_at`.
- Text: "New: <title>." plus "See what changed ›" (opens What's new) and a close button (44 px, aria-label "Close
  this announcement"). Closing posts to `whatsnew.close_banner` and returns to Home; no JavaScript needed.
- `announce_until` is set to publish time + 14 days.

## Who sees a note

One function, `can_see(user, note)`, used by the page, the count and the banner:
- `everyone`: all;
- `admin`: administrators;
- `owners` / `editors`: holds that role or higher on at least one tracker (through any route `tracker_roles` counts);
- a permission: `has_permission(user, name)`.

## Help and guide

- A Help section for `manage_whats_new` (how to approve drafts), and a line in the general part saying where What's
  new is.
- `docs/` gets a short "Writing a change note" page; the backlog gets "fail a PR without a change note once CI
  exists" and "email digest of changes once SMTP is set up".
- The first PR adds a change note for itself.

## Decided by the owner

- Approach A with administrator approval per note.
- The mock-up's four screens as drawn, one note at a time.

## My calls (please check)

1. The "PR without a note fails" rule becomes a format test plus a PR template line until CI exists.
2. Loading happens on opening the admin page, each scheduler cycle, and a CLI command, not at app start (app start
   would touch the database in every test).
3. Delete keeps a tombstone so the note does not reload.
4. A new account's unread count starts from when the account was created.
5. Banner lasts 14 days, one at a time, Home only; opening What's new also closes it.
6. Body text is plain text, not Markdown.
7. A new `manage_whats_new` permission rather than tying it to administrators only.
8. The sidebar placement (the app has a sidebar, not the top menu drawn on the mock-up).
9. Editing a published note goes live at once; publishing again (after Unpublish or Hide) counts as new.
10. The Help link points to whole Help sections only, picked from a drop-down of section keys.
11. The banner and unread checks compare publish times, not note ids.

## Left to the builder

Model and template structure, test layout, exact CSS within the existing tokens and design rules, dark theme colours
for the area tags and banner (reuse the feedback status palette where it fits), and screenshots for the guide if the
screenshot check needs them.

## Delivery

One PR on `feat/whats-new`: migration 0024, loader, admin page, What's new page, count, banner, Help, tests.
