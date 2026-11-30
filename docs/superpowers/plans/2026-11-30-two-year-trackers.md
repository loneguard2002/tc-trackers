# Trackers of up to two years: step 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Trackers can span up to 104 weeks, and the "Status at a glance" chart and the Targets page stay readable at that length.

**Architecture:** The week limit lives in `engine/weeks.py`, a database check, and the two form scripts; all move to 104 weeks. The glance chart's x-axis labels follow one rule, written once in Python (the image) and mirrored in `report-charts.js` (the page) with the same thresholds and the same test cases. The Targets page groups month cards under year headings and folds each year's finished months into a `<details>` element (no JavaScript needed to read it; `targets.js` opens it when something inside needs attention).

**Tech Stack:** Flask, Jinja2 (StrictUndefined), SQLAlchemy 2, Alembic, PostgreSQL, matplotlib (report images), ECharts (page charts), vanilla JS under a strict CSP (no inline styles or scripts), pytest with pytest-xdist and Playwright.

**Spec:** `docs/superpowers/specs/2026-11-30-two-year-trackers-design.md` (step 1 only; step 2, Import workbook, is a later plan).

## Global Constraints

- The limit: the last week-ending at most **103 weeks after the first** (104 weeks in all); 105 weeks is refused everywhere.
- User-facing limit text: **"at most 104 weeks (2 years)"**. Import texts keep "52 weeks" until step 2.
- Import behaviour does not change in step 1: `importer/workbook.py` still caps a workbook at 52 weeks.
- A 52-week tracker looks and behaves as today, apart from the Targets page year headings.
- Strict CSP: no inline `style=` or `<script>`; new CSS goes in `tracker/static/tracker.css`.
- Tests: run only the files for the changed areas, with `-n 4` (database and browser tests skip without xdist) and the project's `TEST_DATABASE_URL`. Stream progress while they run.
- Commits: identity `Alex Krovina <alex.krovina@tradition.ch>`, trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. No force-push.

## Review Focus

1. **Submitting the Targets form with an invalid value in a folded month.** The browser's own validation cannot focus a field inside a closed `<details>`, so Save silently does nothing. Expected: the fold opens and the field is focused. Test in Task 4.
2. **Notes panel "Edit" on a week in a folded month.** Expected: the fold opens and the note opens, as for any other week. Test in Task 4.
3. **A glance chart longer than the tracker** (the forecast or a target lands far past the last week, so the axis spans 150+ weeks). Expected: still no crowded labels in the image. Covered by the quarterly tier in Task 2.
4. **Downgrading the migration while a tracker is longer than 52 weeks.** Expected: refused with a message naming the trackers, nothing changed. Test in Task 1.
5. **The New tracker week strip on a phone at 104 weeks.** Expected: no sideways scroll and every week still visible. Test in Task 1.

---

### Task 1: The 104-week limit

**Files:**
- Modify: `tracker/engine/weeks.py:8,29,39` (constant, error text)
- Modify: `tracker/models.py:246` (check constraint)
- Create: `migrations/versions/0023_two_year_trackers.py`
- Modify: `tracker/trackers/forms.py:77` (error text)
- Modify: `tracker/static/tracker-new.js:106`, `tracker/static/settings.js:112` (limit and text)
- Modify: `tracker/templates/trackers/_field_parts.html:69` (help text)
- Modify: `tracker/static/tracker.css:1806` (week strip gap on long trackers)
- Test: `tests/engine/test_weeks.py`, `tests/test_trackers_forms.py`, `tests/test_trackers.py`, `tests/test_migration_0023.py` (new), `tests/test_new_tracker_steps_browser.py`, `tests/test_importer*.py` (existing import cap)

**Interfaces:**
- Produces: `MAX_WEEKS = 104` and `max_last_week_ending(first: date) -> date` returning `first + timedelta(weeks=MAX_WEEKS - 1)` in `tracker/engine/weeks.py`. `MAX_WEEKS_IN_YEAR` is removed; `importer/workbook.py` keeps its own hard-coded `min(51, ...)` and must not start using `MAX_WEEKS`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/engine/test_weeks.py (replace test_week_endings_52_max and test_max_last_week_ending_is_51_weeks_after_first)
def test_week_endings_104_max():
    first = date(2026, 1, 2)
    assert len(week_endings(first, max_last_week_ending(first))) == 104
    with pytest.raises(ValueError, match="104-week limit"):
        week_endings(first, first + timedelta(weeks=104))

def test_max_last_week_ending_is_103_weeks_after_first():
    assert max_last_week_ending(date(2026, 1, 2)) == date(2026, 1, 2) + timedelta(weeks=103)

# tests/test_trackers_forms.py (replace test_last_week_beyond_52_rejected)
def test_two_years_accepted_and_longer_rejected():
    _, ok = validate_tracker_form(tracker_form(last_week_ending="2028-08-25"))   # first 4 Sep 2026 + 103 weeks
    assert ok == []
    _, errors = validate_tracker_form(tracker_form(last_week_ending="2028-09-01"))  # 104 weeks after
    assert any("at most 104 weeks (2 years)" in e for e in errors)

# tests/test_trackers.py (replace test_last_week_beyond_52_rejected)
def test_last_week_beyond_two_years_rejected(client, logged_in_admin, db, labels_form):
    response = post(client, "/trackers/new", {**SETTINGS, **labels_form, "last_week_ending": "2028-09-01"})
    assert response.status_code == 400 and b"104 weeks (2 years)" in response.data
    assert db.scalars(select(Tracker)).first() is None

def test_a_two_year_tracker_is_created(client, logged_in_admin, db, labels_form):
    post(client, "/trackers/new", {**SETTINGS, **labels_form, "last_week_ending": "2028-08-25"})
    assert db.scalars(select(Tracker)).one().last_week_ending == date(2028, 8, 25)
```

`tests/test_migration_0023.py`, in the style of `tests/test_migration_0020.py` (downgrade, act, upgrade to head in `finally`):
- `test_the_database_takes_two_years_and_refuses_more`: at head, a tracker made with `tracker_factory` spanning 721 days commits; changing its `last_week_ending` to a 728-day span and committing raises `IntegrityError` naming `ck_trackers_span_104_weeks`.
- `test_downgrade_is_refused_while_a_tracker_is_longer_than_52_weeks`: with a tracker (`tracker_factory`) named "Long rollout" spanning 721 days, `command.downgrade(alembic_config(), "0022")` raises, the message contains "Long rollout", and the constraint is still `ck_trackers_span_104_weeks`.
- `test_downgrade_restores_the_52_week_check`: with no long tracker, downgrading to 0022 leaves `ck_trackers_span_52_weeks` in place.

Import cap (in the existing importer test file): `test_import_still_stops_at_52_weeks`: a workbook whose last report date is 80 weeks after the first imports with `last_week_ending == first_week_ending + 51 weeks`.

Phone strip (`tests/test_new_tracker_steps_browser.py`): `test_the_weeks_strip_fits_a_phone_at_two_years`: at 390px, step 3 with first 4 Sep 2026 and last 25 Aug 2028 shows "104 weeks" in the summary, 104 `.wizard-week` boxes each at least 1px wide, and `document.documentElement.scrollWidth <= window.innerWidth`.

- [ ] **Step 2: Run them and confirm they fail** (the limit is still 52 weeks; `test_import_still_stops_at_52_weeks` and the phone test may already pass and stay as guards).

Run: `pytest -n 4 -v tests/engine/test_weeks.py tests/test_trackers_forms.py tests/test_trackers.py -k "104 or 103 or two_year or beyond" tests/test_migration_0023.py`
Expected: FAIL on the 104-week assertions and on the missing constraint.

- [ ] **Step 3: Implement**

- `weeks.py`: `MAX_WEEKS = 104`; `max_last_week_ending` uses `MAX_WEEKS - 1`; the error reads `f"last ({last}) is beyond the {MAX_WEEKS}-week limit from first ({first})"`.
- `models.py:246`: `CheckConstraint("last_week_ending - first_week_ending <= 721", name="span_104_weeks")`.
- `0023_two_year_trackers.py` (revises `0022`): upgrade drops `ck_trackers_span_52_weeks` and creates `op.f("ck_trackers_span_104_weeks")` with `last_week_ending - first_week_ending <= 721`. Downgrade first selects tracker names with a span over 357 days; if any, it raises `RuntimeError("Cannot go back to 52 weeks: these trackers are longer: " + ", ".join(names))`; otherwise it swaps the checks back.
- `forms.py:77`: `"The last week-ending must be at most 104 weeks (2 years) after the first."` (drop the `({exc})` suffix).
- `tracker-new.js:106` and `settings.js:112`: `103 * 7 * DAY`, with the messages "The last week-ending must be at most 104 weeks (2 years) after the first." and "The last week-ending must be no more than 104 weeks (2 years) after the first.".
- `_field_parts.html:69`: help text "On the week-ending day, at most 104 weeks (2 years) after the first."
- Week strip: `tracker-new.js` adds class `is-long` to `[data-weeks-bar]` when `span.count > 52`; `tracker.css`: `.wizard-weeks-bar.is-long { gap: 1px; }`.

- [ ] **Step 4: Run the tests and confirm they pass**, plus `tests/test_migration_matches_models.py`, `tests/test_new_tracker_steps.py`, `tests/test_settings_browser.py` and the importer tests.

Expected: all PASS.

- [ ] **Step 5: Commit** `feat: trackers can run up to 104 weeks (2 years)`

---

### Task 2: Glance chart labels in the image

**Files:**
- Modify: `tracker/report/charts.py:182-184` (`_day_label` replaced), `:300-306` (tick labels)
- Test: `tests/test_report.py`

**Interfaces:**
- Produces: `glance_tick_labels(low: date, high: date) -> list[str]` in `tracker/report/charts.py`. It returns one string per week ending from `low` to `high` inclusive (step 7 days), `""` for a week without a label. Constants `GLANCE_EVERY_WEEK_MAX = 30`, `GLANCE_EVERY_SECOND_MAX = 60` and `GLANCE_MONTHLY_MAX = 130` live beside it. Task 3 mirrors these names and values in JS.

The rule (`n` = number of weeks from `low` to `high`; "new month" = the first label, or a week whose month differs from the previous **week** for the monthly tiers and from the previous **labelled** week for the day tiers):

| `n` | Label on a week |
|---|---|
| ≤ 30 | every week: `"4"`; on a new month `"4\nSep"` (today's output) |
| 31 to 60 | weeks at even index from `low` only, same text as above |
| 61 to 130 | the first week of each month only: `"Sep"`; `"Sep\n2026"` on the first label and on January |
| over 130 | as 61 to 130, but only for January, April, July and October |

- [ ] **Step 1: Write the failing test**

```python
def test_glance_tick_labels_by_length():
    from tracker.report.charts import glance_tick_labels

    low = date(2026, 9, 4)  # a Friday
    short = glance_tick_labels(low, low + timedelta(weeks=19))  # 20 weeks
    assert short[:5] == ["4\nSep", "11", "18", "25", "2\nOct"] and len(short) == 20
    year = glance_tick_labels(low, low + timedelta(weeks=51))  # 52 weeks
    assert year[:6] == ["4\nSep", "", "18", "", "2\nOct", ""] and all(year[i] == "" for i in range(1, 52, 2))
    two = glance_tick_labels(low, low + timedelta(weeks=103))  # 104 weeks
    labelled = [t for t in two if t]
    assert labelled[:5] == ["Sep\n2026", "Oct", "Nov", "Dec", "Jan\n2027"] and len(labelled) == 24
    long = glance_tick_labels(low, low + timedelta(weeks=159))  # 160 weeks: quarters only
    assert [t for t in long if t][:3] == ["Sep\n2026", "Jan\n2027", "Apr"]
```

Note the 160-week case: the first label is always kept (Sep 2026), then only the quarter months follow.

- [ ] **Step 2: Run it and confirm it fails** (`ImportError: cannot import name 'glance_tick_labels'`).

Run: `pytest -v tests/test_report.py -k glance_tick_labels`

- [ ] **Step 3: Implement `glance_tick_labels`**, and in `remaining_glance_chart` set `ax.set_xticks(weeks, glance_tick_labels(low, high), fontsize=7)`. Remove `_day_label`.

- [ ] **Step 4: Run** `pytest -n 4 -v tests/test_report.py tests/test_report_dashboard.py tests/test_render.py`. Expected: all PASS (the existing glance picture tests keep passing for their short trackers).

- [ ] **Step 5: Commit** `feat: the glance image labels weeks, every second week or months by length`

---

### Task 3: Glance chart labels on the page

**Files:**
- Modify: `tracker/static/report-charts.js:166-173` (`weekTick`), `:397` (its call)
- Test: `tests/test_report_page_browser.py`

**Interfaces:**
- Consumes: the rule and the constant names and values from Task 2 (`GLANCE_EVERY_WEEK_MAX = 30`, `GLANCE_EVERY_SECOND_MAX = 60`, `GLANCE_MONTHLY_MAX = 130`), with a comment in each file naming the other.
- Produces: `weekTick(low, high)` returning an ECharts `axisLabel.formatter` that gives the same strings as `glance_tick_labels` for the week at `value`.

- [ ] **Step 1: Write the failing browser test** `test_glance_chart_labels_months_on_a_two_year_tracker`: seed a tracker from 4 Sep 2026 to 25 Aug 2028 with a target per week and two weeks of entries, open the glance view, and read the labels with `page.evaluate` (the formatter applied to every week from the option's `xAxis.min` to `max`). Assert the labelled ones start `["Sep\n2026", "Oct", "Nov", "Dec", "Jan\n2027"]` and number 24, and that `host.locator("svg text", has_text=re.compile(r"^\d+$"))` has count 0 (no day numbers). The existing `test_glance_chart_marks_the_report_week_and_every_week` keeps checking the short tracker (day numbers, "Sep").

- [ ] **Step 2: Run it and confirm it fails** (day numbers are drawn).

Run: `pytest -n 2 -v tests/test_report_page_browser.py -k glance`

- [ ] **Step 3: Implement `weekTick(low, high)`** with the rule from Task 2; keep `hideOverlap: true` as a safety net.

- [ ] **Step 4: Run** `pytest -n 4 -v tests/test_report_page_browser.py`. Expected: all PASS.

- [ ] **Step 5: Commit** `feat: the glance chart on the page follows the same label rule`

---

### Task 4: Targets page: year headings and folded finished months

**Files:**
- Modify: `tracker/entries/views.py:554-580` (`_render_targets` passes the grouping)
- Modify: `tracker/templates/entries/targets.html:66-108` (years, folds; month headings become `h4`)
- Modify: `tracker/static/targets.js` (`rowsAndMonths` year totals; opening folds)
- Modify: `tracker/static/tracker.css:569-573` (year heading, fold line)
- Test: `tests/test_entries.py`, `tests/test_inputs_targets_browser.py`

**Interfaces:**
- Produces: `target_years(weeks: list[date], today: date) -> list[TargetYear]` in `tracker/entries/views.py`, where
  `TargetYear(NamedTuple): year: int; finished: list[list[date]]; open: list[list[date]]`. Each inner list is one month's weeks, in order. A month is finished when its last week ending is before `today`.
- The template renders each year as `<section class="target-year" aria-labelledby="year-YYYY">` with `<h3 id="year-YYYY">YYYY <span data-year-total="YYYY"></span></h3>`. When `finished` is not empty it is followed by `<details class="target-finished" data-finished-fold>` with `<summary>Show N finished month(s)</summary>`, which holds those month cards; then the open month cards. The details element gets `open` when the page is re-rendered after a refused save (`status != 200`).
- `targets.js`: year totals read "N planned in YYYY". A helper `openFold(el)` sets `open` on `el.closest("[data-finished-fold]")`. It is called (a) for any input marked `is-changed` on load and on input; (b) from an `invalid` listener on the form (capture phase) before the browser focuses the field; (c) by the Notes panel's Edit before it opens a week's note.

- [ ] **Step 1: Write the failing tests**

Server (`tests/test_entries.py`), with a tracker from 4 Sep 2026 to 25 Aug 2028 and `date.today()` patched to 30 Nov 2026 in `tracker.entries.views` (as `test_weekly_update_opens_on_the_week_ending_day` does):
- `test_targets_page_groups_months_under_years`: headings `year-2026`, `year-2027`, `year-2028` in order; `data-year-total="2027"` present; the month headings are `h4`.
- `test_finished_months_fold_and_open_after_a_refused_save`: one `data-finished-fold`, inside the 2026 section, summary "Show 3 finished months" (September, October and November: 27 November is before 30 November), and it holds `id="target-2026-11-27"`; `id="target-2026-12-04"` is outside it. After a POST with an invalid value (status 400), the fold has `open`.
- `test_a_52_week_tracker_shows_no_fold_before_it_starts`: with today before the first week, no `data-finished-fold` and the year heading present.

`target_years` unit test: `test_target_years_splits_finished_and_open_months` on the dates above.

Browser (`tests/test_inputs_targets_browser.py`, a two-year tracker with today patched as above or with weeks before today):
- `test_an_invalid_value_in_a_folded_month_opens_it_on_save`: set an invalid value in a finished week via `page.evaluate` (fold closed), click Save; the fold is open and that input is focused.
- `test_the_notes_panel_edit_opens_a_folded_month`: a note on a finished week; Notes → Edit; the fold is open and the note textarea is visible.
- `test_year_totals_follow_the_inputs`: typing 5 in an open 2027 week changes `[data-year-total="2027"]` to "… planned in 2027".

- [ ] **Step 2: Run them and confirm they fail.**

Run: `pytest -n 4 -v tests/test_entries.py tests/test_inputs_targets_browser.py -k "years or fold or year_totals or target_years"`

- [ ] **Step 3: Implement** `target_years`, the template, `targets.js` and the CSS. The year heading spans the full grid width above its month cards; the fold's summary is styled as a quiet full-width row in the page's existing link-button style.

- [ ] **Step 4: Run** `pytest -n 4 -v tests/test_entries.py tests/test_inputs_targets_browser.py tests/test_target_history.py`. Expected: all PASS, including the existing Spread, Fill, Notes and phone tests.

- [ ] **Step 5: Commit** `feat: Targets page groups months by year and folds finished months`

---

### Task 5: Screenshot check (and the weekly bar chart)

**Files:**
- Test: `tests/test_two_year_screens_browser.py` (new; screenshots only when `TWO_YEAR_SHOTS` names a folder, as `ACTIVITY_SHOTS` does in `tests/test_activity_overview_browser.py`)

- [ ] **Step 1: Write `test_long_trackers_read_well`**, parametrised on 20, 52 and 104 weeks: open the glance view, the classic report (weekly bar chart) and the Targets page at 1280px and 390px; assert no sideways scroll; when `TWO_YEAR_SHOTS` is set, save full-page screenshots, the glance PNG (`/trackers/<id>/report/...png` as the report toolbar links it), the PDF, and the report email's chart image.

- [ ] **Step 2: Run it with `TWO_YEAR_SHOTS` set** and look at every image. The weekly bar chart and the email chart change only if they read badly at 104 weeks; any change stays within the spec and gets its own test.

- [ ] **Step 3: Show the owner the screenshots** before the branch merges; tune the Task 2 and 3 thresholds together if needed.

- [ ] **Step 4: Commit** `test: long trackers read well on screen, in the PDF and in the email`
