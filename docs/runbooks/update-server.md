# Updating the production server

The production server runs the app as the systemd service `tracker`: gunicorn from the virtual environment
`/opt/tracker/venv`, the code in `/opt/tracker/app`. Run every step on each update, in this order. Skipping step 2
took the site down on 27 November 2026, when a release added a library (`nh3`) the server did not have.

1. **Get the new code** into `/opt/tracker/app` (for example `sudo -u <service user> git pull origin main` there).
2. **Install the libraries** with the app's own pip, never the system `pip` or `apt`:

   ```bash
   sudo /opt/tracker/venv/bin/pip install -r /opt/tracker/app/requirements.txt
   ```

   If the server cannot reach the internet, download the wheels on a machine that can
   (`pip download -r requirements.txt --only-binary=:all: --platform manylinux2014_x86_64 --python-version 3.11 -d wheels`),
   copy the `wheels` folder over and install with `pip install --no-index --find-links wheels -r requirements.txt`.
3. **Apply the database migrations** with the service's environment. `systemctl cat tracker` shows its `User=` and
   `EnvironmentFile=`:

   ```bash
   sudo -u <service user> bash -c 'set -a; . <environment file>; set +a; cd /opt/tracker/app && /opt/tracker/venv/bin/alembic upgrade head'
   ```

   If this stops with an error, do not restart: the running app still works on the old code and the old schema.

   Then **load the release's change notes** as drafts for Admin › What's new (it lists any file it could not read;
   those can be fixed in a later release):

   ```bash
   sudo -u <service user> bash -c 'set -a; . <environment file>; set +a; cd /opt/tracker/app && /opt/tracker/venv/bin/flask --app "tracker.app:create_app()" load-changes'
   ```
   Since the security fixes of December 2026 the app checks the mail server's certificate. If the mail server is an
   internal relay whose certificate the server does not trust, set `SMTP_CA_FILE` in the service's environment file
   to the path of the issuing authority's certificate (PEM) before restarting, or emails will fail.
4. **Restart and check**:

   ```bash
   sudo systemctl restart tracker
   systemctl status tracker --no-pager
   journalctl -u tracker -n 30 --no-pager
   ```

   `alembic current` (with the environment as in step 3) should name the newest file in `migrations/versions`.

   After an update that touches email, send a test from a tracker's Email tab (or Administration › Email settings ›
   Feedback › Send a test) and check it arrives.
