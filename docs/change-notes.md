# Writing a change note

Every PR that changes something people will notice adds one short file in `changes/`. The app loads new files as
drafts; an administrator (or anyone with Manage what's new) edits, publishes, hides or deletes each one in
Admin › What's new. Nobody sees a note until it is published.

## The file

Name it `changes/YYYY-MM-DD-<what-changed>.md`, using lower-case letters, digits and hyphens. The name is the note's
key: never rename a file once it is merged, or it loads again as a new draft.

```
---
title: Teams: the Org chart
area: teams
audience: manage_teams
help: people
announce: suggested
pr: 147
---
"Whole structure" is now called Org chart and has its own button at the top of every team page.
```

| Field | Needed | Values |
|---|---|---|
| `title` | yes | Up to 80 characters. Say what people can now do. |
| `area` | yes | `trackers`, `entries`, `reports`, `teams`, `access`, `lists`, `feedback`, `help`, `email`, `admin`, `general` |
| `audience` | yes | `everyone`, `admin`, `owners` (Owner on a tracker), `editors` (Editor or Owner), or a permission name such as `manage_teams` |
| `help` | no | A Help section: `owner`, `editor`, `viewer`, `people`, `lists`, `trackers`, `application`, `admins` |
| `announce` | no | `suggested` (big change: ticks Announce on Home), `no` (the default), `internal` (behind the scenes: usually hidden) |
| `pr` | no | The PR number; only administrators see it. |

The text after the second `---` is shown exactly as written, up to 1,000 characters. A blank line starts a new
paragraph. No Markdown or HTML. Write for the people using the app: plain words, what changed and what they can do now,
no file names or technical terms.

`tests/test_change_note_files.py` checks every file in `changes/`.

## When to skip it

Changes nobody using the app will notice (tests, refactoring, documentation) need no note. Say why in the PR's
checklist.
