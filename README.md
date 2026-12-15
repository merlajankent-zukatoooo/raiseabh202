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
