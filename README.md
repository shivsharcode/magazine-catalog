# Folio · IIM Amritsar

Python 3.12 with Flask, SQLite and PDFium. The directory includes all 26 named entries in the supplied list. Their order in bodies.txt determines permanent numeric IDs. Append new entries without reordering existing ones and update the category ranges and icons in static/site.js.

## Start a fresh copy

From the project directory on Linux or macOS run

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/flask create-admin your-email@example.org
.venv/bin/flask run --port 8000
```

Use your own email and a unique password of at least 10 characters. Visit http://localhost:8000 on the machine running Flask. Use Publisher login, then Create account to assign a student body to an email. Give the publisher the initial password securely. They can change it under Profile & password. Removing an account ends its sessions and leaves issues intact.

The included June 2023 Halcyon issue starts in read-only mode. An Alumni Committee account can enable PDF downloads. Readers can always capture displayed pages. Bookmarks stay in the current browser.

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
