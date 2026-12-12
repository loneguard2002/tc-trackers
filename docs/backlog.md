# Backlog

Work agreed but not yet scheduled. Each item needs a short spec before it is built.

## 1. Users, groups and permissions as in the capacity app

Requested 26 Oct 2026. Bring the capacity app's access model (`Documents\GitHub\capacity`, `capacity_app/auth.py` and the schema in `capacity_app/db.py`) into the tracker.

What the capacity app has:

- **Roles with editable permissions.** A `roles` table (system roles Admin, Manager and Viewer, plus custom roles) and a `role_permissions` matrix of named permissions, such as `manage_access`, `manage_team_groups` and `export_data`, managed in the application by anyone with `manage_role_permissions`.
- **Scoped access grants.** A `user_access` table that grants a user view, edit or approve rights at a scope: global, a group, or a single item (a region, location or team).
- **Groups.** `team_groups` and `team_group_members` bundle teams, so one grant covers every team in the group.
- **Sign-in.** Local accounts and Microsoft Entra single sign-on. A first Entra sign-in creates the user with a default role (`SSO_DEFAULT_ROLE`), pending approval.

What the tracker has today: an administrator flag, one role per tracker (owner, editor or viewer) in `tracker_roles`, and local plus Entra sign-in with administrator approval of new single sign-on users.

Scope to settle in the spec:

- Tracker groups (the equivalent of team groups) and grants at global, group and single-tracker scope.
- Whether the owner, editor and viewer roles map onto permission sets, and how existing `tracker_roles` rows migrate.
- An Access screen for roles, permissions and grants, with every change written to the audit log.
- The default role for a first Entra sign-in, and whether approval stays mandatory.

## 2. Deferred from the first release (ruling R30)

- A retried email can show newer figures than the PDF stored with the first attempt.
- Stored PDFs cannot be downloaded from the application.
- A Chromium failure during a manual send shows an error page instead of a message.
- The Render starter plan may run short of memory while Chromium renders a PDF.
- Package versions in `requirements.txt` are not pinned.
- The remaining minor review points are listed in the plan ledger (`.superpowers/sdd/2026-10-20-generic-progress-tracker/progress.md`).

## 3. Small interface changes

- **Email page preview** (`mail/settings.html`, `.email-layout` and `.mail-frame .email-preview` in `tracker.css`): make the preview column about 20% wider than it is now, and make the preview as tall as the email template box beside it, so that both end at the same line instead of the preview stopping at a fixed 560px.
- **Report email header** (`mail/email_body.html`, `mail/compose.py`): give the weekly report email the same header as the access emails (the Tradition logo attached inline beside "Progress Tracker" on the navy band), so every Progress Tracker email looks the same. Deferred on 18 Nov 2026 from the sign-in and approval work (`docs/superpowers/specs/2026-11-18-signin-and-approval-design.md`).
- **Card headings on a person's Access page** (`admin/user_access.html`, Administration › Users › a person's Access): while taking the guide's pictures on 1 Dec 2026, the card headings looked like dark text on a dark header band and could not be read. Not yet confirmed. Check the page in the light and dark themes and fix the heading colour if the problem is real; then refresh the `admin-make-admin` guide picture if the change reaches it.

## 4. Missing tests

- **Browser name detection for feedback** (`tracker/feedback/views.py`, `describe_browser`): only "Edge on Windows" is tested. Add a parametrised test for Opera, Firefox, Chrome (including CriOS), Safari, the iOS, Android, macOS and Linux systems, a browser with no recognised system (name only) and an unrecognised agent (empty). Found in the feedback test review on 25 Nov 2026.
- **Download limit test depends on speed** (`tests/test_export_limits.py`, `test_ten_downloads_a_minute_then_the_next_is_refused`): the ten downloads must finish inside the one-minute window. On a busy machine (for example `pytest -n 6` next to the browser tests) they take longer, the window moves on and the eleventh download is allowed, so the test fails. It passes on its own. Freeze the clock inside the test so it no longer depends on speed. Found on 1 Dec 2026 during the user guide build.
- **Weekly update test depends on today's date** (`tests/test_entries.py`, `test_past_updates_list_only_weeks_that_have_started`): from 12 Dec 2026 it fails on main too, because the tracker's weeks are fixed while "today" moves on and a 17th week has started. Patch the views' `date` to a fixed day, as #153 did for the Settings test. Found on 12 Dec 2026 during the security fixes.

## 5. User guide follow-ups

Left over from the in-app user guide (`docs/superpowers/specs/2026-11-30-user-guide-design.md`, pull requests #152 and #156).

- **Run the checks in GitLab CI/CD.** The guide's layout check is a local check today (`pytest -m guide`). Once the code is on Tradition's GitLab Community Edition, add a `.gitlab-ci.yml` with a Postgres service and Playwright Chromium, register a runner with Docker, and turn on "Pipelines must succeed" so a merge request with out-of-date screenshots cannot merge. Take the reference screenshots on the runner, and decide whether the rest of the test suite runs there too.
- **Picture for "Switch the view if you prefer"** (`tests/guide_sample.py`, `tracker/guide/content.py`): the step shows the whole Status at a glance view, while the New and Classic switch only appears in the next step's toolbar picture. Crop the picture so it includes the switch, or swap the two steps' pictures.
- **Fixed wait for the report chart** (`tests/test_guide_screenshots.py`): the two report screenshots wait a fixed 4 seconds for the chart to draw. Wait for the chart's finished state instead, which saves about 8 seconds per check run.
- **PDF download as an icon** (`tracker/templates/guide/index.html`): on the Help page, show "Download as a one-page PDF" as a download icon (with the words as its accessible name and tooltip) instead of a text link.

## 6. What's new follow-ups

Agreed with the What's new design (1 Dec 2026, `docs/superpowers/specs/2026-12-01-whats-new-design.md`):

- Fail a PR that changes screens without a change note in `changes/`, once CI exists (GitLab CI). Until then the PR template carries a reminder.
- Email a short digest of newly published changes, once SMTP is set up.

## 7. Security review of 1 December 2026, second batch

The first batch (findings 1, 2, 4, 6, 7, 8, 12, 14, 15, 16 and 17) is fixed in `fix/security-review-batch-1`; 9 and 10 were already fixed. Each of these needs a ruling first. The finding files are in the owner's Mythos folder (`tc-trackers-findings.zip`).

- **3. Passwords set by a delegated user manager survive promotion.** Making an account an administrator, or a holder of a permission set, does not change a password a non-administrator set for it. Ruling needed: refuse the promotion until an administrator resets the password, or reset it as part of the promotion.
- **5. Stand-in account guard bypassed by granting access first.** A holder of Manage users and Manage teams can give an ordinary account access, then reset its password. Fix: refuse a non-administrator's password reset for an account they have given a role or team place (the mirror of `vouched_refusal`), and extend `raises_own_access` to accounts the actor vouched for.
- **13. Removing members from a team that holds permission sets.** Adding is administrator-only; removing, and deleting such a team, are not. Fix: the same `team_holds_sets` refusal in the remove branch of `update_member` and in `delete_team`.
- **11. Anyone can lock a named local account out of password sign-in.** Five wrong passwords block the account for everyone. Fix: key the account limit on the email and the source address together, with a higher limit per account alone as a backstop.
- **2, remainder. Unencrypted delivery to a relay that offers no encryption.** With authentication "none", a server that does not offer STARTTLS still gets the report in clear text, so an attacker who strips the offer reads it. Ruling needed: require encryption unless a setting allows a plain relay.
- **9 and 10.** Already fixed; mark them resolved in Claude Security.
