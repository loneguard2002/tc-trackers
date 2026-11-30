# Trackers of up to two years

Status: draft for approval, 30 November 2026.

## Intent

Some projects run longer than a year. A tracker can today span at most 52 weeks (first to last week-ending). It
should be able to span up to 104 weeks (two years), and its pages, reports and emails should stay readable at that
length.

## Goals

- A tracker can be created, or extended from Settings, to any length up to 104 weeks.
- The "Status at a glance" chart stays readable at any length, on the page, in the PDF and PNG, and in the email.
- The Targets page stays easy to use for planning the weeks ahead on a long tracker.
- Later (step 2): Import workbook takes workbooks of up to 104 weeks.

## Non-goals

- No change to how the figures are worked out (forecast, moving average, plan, countdown). They already work for any
  number of weeks.
- No limit beyond two years.
- No year switch or tabs on any page.

## Anti-goals

- A 52-week tracker must look and behave as it does today, apart from the year headings on the Targets page.
- Nothing may silently cut a long tracker short.

## Constraints

- The database refuses a span over 357 days (`ck_trackers_span_52_weeks`); raising it needs a migration.
- Strict CSP and the existing chart stack (ECharts on the page, matplotlib for the image) stay.
- Existing trackers need no data change; their owners extend them from Settings.

## Approaches considered

- **Glance chart labels.** (a) Keep labelling every week: unreadable at 104 weeks. (b) Every second week always:
  52 labels at 104 weeks still do not fit the email's ~600px. (c) **Chosen:** labels by length, one rule for the
  page and the image, as below. The owner confirmed month labels are enough on long trackers.
- **Targets page.** (a) Leave it: works, but the weeks still being planned sit below a long scroll. (b) Tabs or a
  year switch: rejected, because Fill and Spread work across the whole plan and tabs would hide weeks they change.
  (c) **Chosen:** year headings and folding finished months. The owner confirmed the page is used to plan the weeks
  ahead.
- **Import workbook.** (a) Keep 52 weeks with a warning. (b) **Chosen, as step 2:** read up to 104 weeks.

## Step 1: the limit, the glance chart, the Targets page

### The limit

- 104 weeks: the last week-ending at most 103 weeks after the first.
- `engine/weeks.py`: the constant (`MAX_WEEKS_IN_YEAR = 51`) becomes a 103-week limit, and the error text says
  "104 weeks".
- Migration: replace `ck_trackers_span_52_weeks` (≤ 357 days) with a 104-week check (≤ 721 days); the model follows.
  Downgrade restores the old check and fails if a tracker is longer (it says which).
- The New tracker and Settings checks (`tracker-new.js`, `settings.js`, `trackers/forms.py`) and every help text
  that says "at most 52 weeks" say "at most 104 weeks (2 years)". Import texts stay at 52 until step 2.

### 1. The "Status at a glance" chart

One rule, defined once, which the page chart (`report-charts.js`) and the image (`report/charts.py`) both follow, by
the number of weeks the chart covers:

| Weeks shown | Labels |
|---|---|
| up to about 30 | as today: every week's day number, the month under the first week of each month |
| about 30 to 60 | every second week's day number, with the month names |
| over 60 | the month only, on its first week ending; the year on January and on the first label |

A tick mark stays on every week. The cut-over points are the builder's to tune against screenshots of the page, the
PDF and the email; the owner sees those screenshots before merge. On the page, pointing at a week still shows its
date.

### 2. The Targets page

- Year headings ("2026", "2027") above the month cards, each with the year's planned total. The same headings show on
  a 52-week tracker that crosses a year.
- Months whose every week has passed fold into one line, "Show N finished months", which opens them in place. The
  current month and the months ahead stay open.
- A folded month opens by itself when it holds an unsaved change or an error, so nothing to fix is hidden.
- Fill and Spread keep working across every week, folded or not.

### 3. The weekly bar chart

No change planned: the bars are about half as wide at 104 weeks. It is in the screenshot check, and changes only if it
reads badly.

## Step 2: Import workbook up to 104 weeks

- The Weekly Tracker sheet in the template grows from 52 rows (5 to 56) to 104 rows (5 to 108); the stored template
  file is rebuilt (`flask build-import-template`) and its instructions say "at most 104 weeks".
- The cap on the last report date rises to 103 weeks after the first.
- The importer reads only the rows the Settings dates cover, so anything below the weeks in an older workbook (a
  totals row, say) is never read as a week. Existing 52-row workbooks import as today.
- Until step 2 ships, import behaves exactly as today.

## Tests

- Weeks: 104 weeks accepted, 105 refused, in the engine, the forms (server) and the database check.
- Glance labels: a 20-, 52- and 104-week tracker give the expected labels in the image; the page chart in a browser
  test at the same lengths; no overlapping labels.
- Targets: year headings and totals; finished months folded and opened; an error in a folded month opens it; Fill and
  Spread reach folded weeks.
- Step 2: a 52-row and a 104-row workbook import; a 52-row workbook with a totals row below the weeks imports.

## Left to the builder

- The exact cut-over points for the chart labels (against screenshots).
- Wording of the fold line and the year totals, in the page's existing style.
- Checking every other view that lists all weeks (week pickers, Entries, PDF) at 104 weeks, and fixing anything that
  reads badly within this design.
