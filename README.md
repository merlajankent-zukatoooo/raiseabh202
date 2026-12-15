# RAISE ABH

The portal at `index.html` opens the Administrative workspace in `index (4).html` and the Technical workspace in `technical.html`. Older standalone pages remain available for compatibility.

## Running locally

For password-protected access, use Python 3.10+ and set a unique username and strong password. In Bash, from the repository root, run

```bash
read -r -p "Username " RAISE_USERNAME
read -rs -p "Password " RAISE_PASSWORD
echo
export RAISE_USERNAME RAISE_PASSWORD
python3 server.py
```

Open `http://127.0.0.1:8000/`. Stop any previous server on that port first. Sessions expire after eight hours or a server restart. Signing out invalidates the current server session. Open workspaces check the session on focus and once a minute while online.

For a static demonstration, run `python3 -m http.server 8000 --bind 127.0.0.1`. Static hosting, including GitHub Pages, uses public demo credentials and provides no access control. Never put sensitive records there.

The optional server gates HTML access with one shared account. Profile switching inside the Administrative workspace remains a demo feature. The server does not enforce individual roles, encrypt local records, or synchronize data. Use separate trusted browser profiles. External binding requires a certificate chain and private key via `RAISE_TLS_CERT` and `RAISE_TLS_KEY`, plus `--public-host` and `--host`. Keep keys outside the repository. This development server is not a production deployment.

## Protecting records

- Browser storage belongs to a specific browser profile, scheme, hostname and port. Changing any of these may show an empty workspace. Return to the original origin to export before migrating.
- Export **both** workspaces separately from Settings. Protect the downloaded files. Sign-out leaves browser records intact.
- Administrative v2 backups include IndexedDB documents. Restore replaces workspace records, updates documents with matching IDs and retains other files. Older v1 backups restore records only. Keep a separate backup before restoring and leave the tab open until it completes.
- Edit in one tab at a time. If a stale save is rejected, copy unsaved edits, reload and reconcile them. Simultaneous writes across tabs and interrupted restores across storage systems cannot be guaranteed atomic.
- If Administrative storage is unreadable, saving is locked. Sign in as an administrator and download the original data for recovery. Avoid clearing site data.
- Review flagged financial statuses against source records. Existing totals remain unchanged. Earlier imports that already converted ambiguous values to No require manual comparison with the source.

## Regression tests

Install the Python Playwright package and Chromium, then run from the repository root.

```bash
python3 -m pip install playwright
python3 -m playwright install chromium
python3 -m unittest discover -s tests -v
```

Tests use temporary browser contexts and local servers. They prefer an installed system Chromium when available.

## Shared project schedule

Open both portals under the same site in the same browser profile. Administrative activities and travel orders appear in the Technical calendar. Technical events, deadlines, fieldwork, open partner follow-ups, verified outputs and trips appear in the Administrative planner. Linked activities are also searchable in the Administrative project activity tracker. Choose **Open Admin** or **Open Technical** to change the source record.

Changes appear across open tabs. Entries stay in their originating workspace, including for backup and recovery. A planned trip and an official travel order are separate records even if their dates match. Sharing does not approve requests or create attendance, payroll or finance entries. Separate browsers and devices do not sync.

## Supabase team calendar

The optional team calendar uses a **dedicated Supabase project for one RAISE ABH team**. It stays disabled while `supabase-config.js` has empty settings. Existing browser records and the separate portal logins continue to work. The demo password has no database privileges.

1. Create or select a project at https://supabase.com/dashboard. In SQL Editor, run [supabase/setup.sql](supabase/setup.sql) as the project owner. It creates two tables and enables row-level security. Keep the Data API enabled for the public schema.
2. In Authentication, disable public signups for this team and create or invite each user. Each needs an email address and a password. Approve an existing account by running the SQL below in SQL Editor, substituting the individual's email. Confirm exactly one row was returned for a new member.

   ```sql
   insert into public.abh_members (user_id)
   select id from auth.users where lower(email) = lower('member@example.org')
   on conflict do nothing returning user_id;
   ```

3. From Connect or Project Settings copy the Project URL (https://PROJECTREF.supabase.co) and **publishable** key (sb_publishable_…) into the two empty strings in `supabase-config.js`. Commit only public configuration. Never add a secret key, service role, database password, or access token. The HTML and both JS files must be served from the same directory.
4. Open either portal and expand **Team calendar**. Connect with the approved email and password. On GitHub Pages, enter the approved email and password directly on the portal home page to connect both workspaces. The short-lived access token stays in sessionStorage in this tab until sign-out or expiry. Passwords and refresh tokens are not saved. The optional Python server still requires its separate site login.
5. Test with two approved users in separate browser profiles. Share a non-sensitive test event on one and click **Refresh** on the other. Check both calendars. The other member should see a read-only Team entry. Unpublish from the owner account and refresh to confirm removal.

**Sharing scope.** Viewing downloads team schedules without uploading local records. Share schedule publishes all scheduling summaries from the current portal on this browser, then syncs changes while connected and sharing. The Technical schedule includes verified outputs, events, workplan deadlines, partner follow-ups, fieldwork and trips. Administrative sharing covers activities and travel orders. Check titles, people, venues and other schedule fields for sensitive information before sharing. All approved members can view every published schedule. Payroll, finance, private notes, supporting files, attendance and approval workflows stay local. Export both local backups separately.

**Ownership.** Each member publishes from one browser profile per portal. Other devices can view that schedule. To move publication, back up the source device, unpublish that portal's schedule, restore the backup on the new device and share again. Unpublishing removes the cloud copy only. Disconnect stops synchronization and keeps the last published snapshot. Changes made offline are not sent until you share again. While connected the page checks for changes every 30 seconds. A conflict or network error pauses sharing. Refresh, review and share again. The database rejects anonymous access and writes to another member's schedule. Removing a membership also removes that member's published snapshots.
