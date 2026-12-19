# Folio · IIM Amritsar

Python 3.12 with Flask, SQLite and PDFium. The directory includes the original 26 student bodies plus Newsletter and Research Publications. Their order in bodies.txt determines permanent numeric IDs. Append new entries without reordering existing ones and update the category ranges and icons in static/site.js.

## Start a fresh copy

From the project directory on Linux or macOS run

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/flask create-admin your-email@example.org
.venv/bin/flask run --port 8000
```

Use your own email and a unique password of at least 10 characters. Visit http://localhost:8000 on the machine running Flask. Use Publisher login, then Create account to assign a student body to an email. Give the publisher the initial password securely. They can change it under Profile & password. Removing an account ends its sessions and leaves issues intact.

Admins can publish under any student body and manage every publication. Only admins can publish research papers. To activate Newsletter, select Newsletter under Create account and set the initial password for newsletter@iimamritsar.ac.in.

Any active publisher account for a student body can rename and delete that body's issues, including older issues and uploads by an admin or a previous coordinator. For new uploads, only the original uploading account and admins can change download permissions. For older issues without an uploader record, the student body retains download controls.

The included June 2023 Halcyon issue starts in read-only mode. An Alumni Committee account can enable PDF downloads. Readers can always capture displayed pages. Bookmarks stay in the current browser.

Public listings show 12 issues per page. The browser searches all issue metadata and renders only the current page of cards. Page numbers and search terms are stored in the URL fragment. The featured issue remains separate from the grid.

At normal zoom, the reader loads up to 10 pages ahead, one page or two-page spread at a time. It waits for each set to decode before requesting the next. Preloading pauses when the tab is hidden, thumbnails are open, or the browser reports Data Saver mode. Closing the reader clears its in-memory page buffer.

JPG and PNG uploads produce a WebP cover and two WebP previews (up to 240 × 340 and 440 × 610). Older JPEG covers are converted on demand and cached in memory. Issues without an uploaded cover share one SVG. Cover compression leaves the PDF and reader pages unchanged.

The About us page uses static/senior-coordinators.webp and static/junior-coordinators.webp (also accepts .jpg or .png). Until these files are supplied the page shows placeholders. Set PATREON_URL to the full Patreon link to enable Support us in the footer.

Run tests with `.venv/bin/python -m unittest -v`. Tests use temporary storage.

## Storage and hosting

Keep instance/ private and persistent. CATALOG_DATA can point at another private, writable directory. Back up catalog.db including uploads. Keep halcyon.pdf outside static/. Never expose the repository root as a static directory. The workspace's local accounts are for development only and are excluded from the source archive.

For a future HTTPS deployment use a fresh database and set HTTPS_ONLY=1. Run a WSGI server such as `.venv/bin/gunicorn --bind 0.0.0.0:8000 app:app` behind a TLS proxy with request limits and rate limiting. Allow up to 52 MiB per upload. Review publication rights, storage quotas and PDF processing isolation before public launch.

The Amritsar illustration was generated for this project. Icons are from Lucide. DM Sans and Source Serif 4 are bundled locally. Licenses are included in static/.

## PythonAnywhere deployment

The main branch uses GitHub Actions and the GitHub environment named `.env`. Configure PYTHONANYWHERE_USERNAME as an environment variable and PYTHONANYWHERE_API_TOKEN as an environment secret. The public repository stores Halcyon encrypted. For local development, provide the original halcyon.pdf in the project root.

After deployment, open a PythonAnywhere Bash console and run

```sh
python3.12 /var/www/shivshar_pythonanywhere_com_wsgi.py
```

Enter the desired administrator email and a unique password at the prompts. The database is in ~/.folio-data/catalog.db. Back up that database and ~/.folio-private.pem securely. The file halcyon.key in Git contains only an encrypted content key. Each new release is extracted into its own directory under ~/.folio-data. Monitor storage usage and remove obsolete release directories as needed.
