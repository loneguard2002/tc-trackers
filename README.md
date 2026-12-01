# Progress Tracker

A generic Flask and Postgres application for tracking progress against defined targets, with reports, email and scheduled jobs.

## Local setup

1. Install Postgres in WSL: `sudo apt install postgresql`, then create a `tracker_test` database (and a `tracker` database for development).
2. Create the environment: `python -m venv .venv && .venv/bin/pip install -r requirements.txt`, then `playwright install chromium` for PDF and PNG rendering.
3. Set environment variables (for example in an untracked `.env`):
   - `FLASK_SECRET_KEY` (at least 32 characters), `DATABASE_URL`, `APP_URL`
   - `SESSION_COOKIE_SECURE` (`true` by default; set `false` for plain HTTP locally)
   - Optional SSO, enabled only when all three are set: `SSO_TENANT_ID`, `SSO_CLIENT_ID`, `SSO_CLIENT_SECRET`
   - Email: `SMTP_PASSWORD` or `SMTP_CLIENT_SECRET`, as the chosen SMTP authentication requires
   - `TEST_DATABASE_URL=postgresql+psycopg://<user>@localhost/tracker_test` for the tests
4. Apply the migrations: `alembic upgrade head`. Alembic stops with an error when neither `DATABASE_URL` nor `TEST_DATABASE_URL` is set.
5. Create an administrator: `flask --app "tracker.app:create_app()" create-admin EMAIL`. A forgotten local password is reset with `flask --app "tracker.app:create_app()" reset-password EMAIL`.
6. Run the web application with `flask --app "tracker.app:create_app()" run` and, in a second terminal, the scheduler with `flask --app "tracker.app:create_app()" run-scheduler` (`--once` runs a single cycle).

## Tests

- `pytest` runs the suite; database tests are skipped when Postgres is unreachable. For the full run, set `TEST_DATABASE_URL` to a reachable Postgres.
- `pytest -m db` runs the database tests only.
- `pytest -n 6` runs the suite in six parallel processes (pytest-xdist): about 4½ minutes for the full suite here, against about 18 minutes in one process; more processes gained nothing. Each process uses its own database, named after `TEST_DATABASE_URL` with `_gw0`, `_gw1`, … added, and creates it on first use, so the database user needs the right to create databases. A run without `-n` uses `TEST_DATABASE_URL` itself. The extra databases are emptied after every test and kept between runs; drop them with `dropdb tracker_test_gw0` (and so on) when no longer wanted.
- `alembic check` (against a real database) confirms that the models and migrations agree.
- Golden workbook test: open the v2_27 workbook in Excel, save it, then run `python tools/capture_workbook_golden.py PATH tests/fixtures/tc_win11_golden.json`. The test skips while the fixture is absent.

The CI workflow is kept in `ci/github-ci.yml`; after cloning, move it to `.github/workflows/ci.yml`.

## Guide screenshots

The Help page shows screenshots of the app, in `tracker/static/guide/`: one for each Getting started, Owner, Editor and Viewer step that needs one, and one for each administrator step, which the Help page shows only to people who hold that step's permission (the files themselves are public, like the rest of `tracker/static/`). They are taken in a browser from made-up sample data (`tests/guide_sample.py`: the "Office cabling refresh" tracker, two small ones so Home shows a Green and a Red card, Sample people at example.com, two teams, a permission set, two feedback requests, some activity and example email server settings), with the clock frozen on 14 October 2026 so the dates never change. No real people, trackers, addresses or settings appear in them; the only real name is the app's own help text on the email server form, which suggests smtp.office365.com as an example. The Sign-in protection picture shows nobody blocked, because blocks are timed by the database clock, which the frozen time does not hold still.

- `pytest -m guide` is the check: it takes each picture again and fails with "Guide screenshots are out of date" when a pictured screen's layout has changed. It compares the new picture with the saved one in 32-pixel squares and fails when any square has changed by more than a sliver: a block, button, badge, column or line of text that moved, grew, went or swapped places, or a picture more than 4 pixels wider or taller. Lighter edits are caught too, such as a changed heading or a removed chart legend. Softer letter edges from different font smoothing do not count, and neither do pale backgrounds and borders on their own: a box that moves is caught by the text inside it.
- `GUIDE_SCREENSHOTS=update pytest -m guide` takes the pictures again and saves them over the old ones.
- With 29 pictures the check takes about two and a half minutes.

Any change that touches templates, styles or the pictured screens runs the check; when it fails, refresh the pictures, look at them, and commit the new PNGs with the change. The check needs Postgres and Playwright's Chromium, as the other browser tests do.

## Front-end libraries

The live report page draws its charts with Apache ECharts 6.1.0 (Apache-2.0). It is stored in `tracker/static/vendor/` with its licence files, because the Content Security Policy allows scripts from the application only. To update it, run `npm pack echarts@<version>`, copy the `dist` file and the licence into `tracker/static/vendor/`, and change the version in the file name and in `report/page.html`. The PDF, PNG and email keep the matplotlib charts.

## Importing the existing workbook

Sign in as an administrator and open `/import`, or run `flask --app "tracker.app:create_app()" import-workbook PATH --name NAME --weekday N [--owner EMAIL]`. The import reports a reconciliation check; `--accept-mismatch` imports regardless.

## Deployment

`render.yaml` defines the web service and the scheduler worker. Its variables are all entered in the Render dashboard; the `SSO_*` variables and whichever of `SMTP_PASSWORD` or `SMTP_CLIENT_SECRET` is unused are optional and may be left blank when Render prompts for them. The demo runs on Render with a Supabase database: `DATABASE_URL` is the Supabase session pooler connection string (port 5432, `postgresql+psycopg://` prefix; not the transaction pooler on port 6543), and no Render Postgres database is created. The one migration path is from Supabase to a Postgres server hosted by Tradition. See `docs/runbooks/deploy-render.md` for setup and operations, and `docs/runbooks/supabase-to-postgres.md` for the data move.

Operational notes:

- If the scheduler worker is down for more than 24 hours past a tracker's send time, that week's automatic send is skipped; send it manually from the tracker's email page.
- A crash mid-send can leave a `report_sends` row with status `sending` that blocks that week's scheduled send. Check with `SELECT id, tracker_id, week_ending FROM report_sends WHERE status = 'sending' AND created_at < now() - interval '15 minutes';`, mark the row `failed`, then send manually. The age condition avoids matching a send that is legitimately in progress, because the `sending` row is committed before the PDF and SMTP work begins. The runbook has the full steps.
