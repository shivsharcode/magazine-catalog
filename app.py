from collections import OrderedDict
import io, os, re, secrets, sqlite3, threading, time
from pathlib import Path
import click
from flask import Flask, abort, g, request, send_file, render_template
from werkzeug.security import generate_password_hash, check_password_hash
from PIL import Image, ImageOps
from functools import lru_cache
import shutil
import pypdfium2 as pdfium
from pypdfium2.raw import FPDF_ERR_PASSWORD

app = Flask(__name__)
UPLOAD_LIMIT = 52 * 1024**2
# Allow multipart boundaries and field headers in addition to the file limit.
app.config["MAX_CONTENT_LENGTH"] = UPLOAD_LIMIT + 65536
root = Path(app.root_path)
store = Path(os.getenv("CATALOG_DATA", app.instance_path))
store.mkdir(exist_ok=True, parents=True)
bodies = (root / "bodies.txt").read_text().splitlines()
NEWSLETTER = bodies.index("Newsletter")
RESEARCH = bodies.index("Research Publications")
NEWSLETTER_EMAIL = "newsletter@iimamritsar.ac.in"
lock = threading.Lock()


def db():
    if "db" not in g:
        g.db = sqlite3.connect(store / "catalog.db", timeout=15)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close(error):
    if "db" in g:
        g.db.close()


def initialize_catalog():
    db().executescript("""
    CREATE TABLE IF NOT EXISTS users(email TEXT PRIMARY KEY, hash TEXT, body INTEGER);
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,email TEXT REFERENCES users ON DELETE CASCADE,expires INTEGER);
    CREATE TABLE IF NOT EXISTS attempts(email TEXT, at INTEGER);
    CREATE TABLE IF NOT EXISTS issues(id INTEGER PRIMARY KEY,title TEXT,body INTEGER,pages INTEGER,download INTEGER,cover BLOB,pdf BLOB);
    CREATE TABLE IF NOT EXISTS issue_publishers(
        issue INTEGER PRIMARY KEY REFERENCES issues ON DELETE CASCADE,
        email TEXT REFERENCES users(email) ON DELETE SET NULL
    );
    CREATE TABLE IF NOT EXISTS thumbnails(issue INTEGER PRIMARY KEY REFERENCES issues ON DELETE CASCADE, image BLOB NOT NULL);
    CREATE TABLE IF NOT EXISTS small_covers(issue INTEGER PRIMARY KEY REFERENCES issues ON DELETE CASCADE, image BLOB NOT NULL);
    CREATE TABLE IF NOT EXISTS homepage(
        slot INTEGER PRIMARY KEY CHECK(slot=1),
        issue INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE
    );
    -- Keep IDs only, so old links never resolve to a different publication.
    CREATE TABLE IF NOT EXISTS removed_issues(id INTEGER PRIMARY KEY);
    CREATE TRIGGER IF NOT EXISTS reserve_removed_id AFTER DELETE ON issues
    BEGIN
        INSERT INTO removed_issues(id) VALUES(OLD.id);
    END;
    INSERT OR IGNORE INTO issues SELECT 1,'Halcyon',0,12,0,NULL,NULL
        WHERE NOT EXISTS(SELECT 1 FROM removed_issues WHERE id=1);
    """)


with app.app_context():
    initialize_catalog()


def account(body):
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    if body == RESEARCH:
        abort(403, "Research Publications is managed by administrators.")
    if (body == NEWSLETTER) != (email == NEWSLETTER_EMAIL):
        abort(400, f"The Newsletter account must use {NEWSLETTER_EMAIL}.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(password) < 10:
        abort(400, "Enter a valid email and at least 10 password characters.")
    try:
        with db():
            db().execute(
                "INSERT INTO users VALUES(?,?,?)",
                (email, generate_password_hash(password), body),
            )
    except sqlite3.IntegrityError:
        abort(409, "This email already has an account.")


@app.cli.command("create-admin")
@click.argument("email")
@click.password_option()
def create_admin(email, password):
    with app.test_request_context(
        method="POST", data=dict(email=email, password=password)
    ):
        account(None)


@app.before_request
def identify():
    if request.method == "POST" and request.headers.get("X-Catalog") != "1":
        abort(403)
    g.token = request.cookies.get("catalog", "")
    g.user = (
        db()
        .execute(
            "SELECT users.* FROM users JOIN sessions USING(email) WHERE token=? AND expires>?",
            (g.token, time.time()),
        )
        .fetchone()
        if g.token
        else None
    )


@app.after_request
def headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    )
    if (
        request.endpoint == "static"
        and request.view_args["filename"]
        in {
            "amritsar-900.webp",
            "amritsar-1560.webp",
            "default-cover.svg",
            "senior-coordinators.webp",
            "junior-coordinators.webp",
        }
        and response.status_code in (200, 304)
    ):
        if request.view_args["filename"].endswith(".webp"):
            response.mimetype = "image/webp"
        response.headers["Cache-Control"] = "public, max-age=2592000"
    elif request.endpoint != "media" or not response.cache_control.private:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(sqlite3.OperationalError)
def database_error(e):
    if getattr(e, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL:
        return (
            dict(error="Server storage is full. Contact the site administrator."),
            507,
        )
    app.logger.exception("Database operation failed")
    return dict(error="Database unavailable. Please try again."), 503


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(409)
@app.errorhandler(413)
def error(e):
    if e.code == 413:
        return (
            dict(
                error="The PDF and optional cover together must be 52 MiB or smaller."
            ),
            413,
        )
    return dict(error=e.description), e.code


@app.get("/")
def index():
    photos = {}
    for group in ("Senior", "Junior"):
        photos[group] = None
        for ext in ("webp", "jpg", "png"):
            path = root / "static" / f"{group.lower()}-coordinators.{ext}"
            if path.is_file():
                # Refresh replaced photos even when the previous URL is cached.
                photos[group] = f"/static/{path.name}?v={path.stat().st_mtime_ns}"
                break
    return render_template(
        "index.html", photos=photos, patreon=os.getenv("PATREON_URL")
    )


def publication_permissions(user, issue):
    admin = user["body"] is None
    same_body = user["body"] == issue["body"] and issue["body"] != RESEARCH
    can_edit = admin or same_body
    # Download control stays with the uploader, or the body for untracked issues.
    can_toggle = admin or (
        same_body and (issue["tracked"] is None or user["email"] == issue["owner"])
    )
    return dict(can_edit=can_edit, can_toggle=can_toggle)


@app.get("/api")
def catalog():
    admin = g.user and g.user["body"] is None
    issues = []
    for row in db().execute("""SELECT i.id,i.title,i.body,i.pages,i.download,
            i.id=1 OR i.cover IS NOT NULL AS has_cover,
            p.issue AS tracked,p.email AS owner
            FROM issues i LEFT JOIN issue_publishers p ON p.issue=i.id
            ORDER BY i.id DESC"""):
        item = {key: row[key] for key in ("id", "title", "body", "pages", "download")}
        item["has_cover"] = bool(row["has_cover"])
        if g.user:
            item.update(publication_permissions(g.user, row))
        issues.append(item)
    selection = db().execute("SELECT issue FROM homepage WHERE slot=1").fetchone()
    pinned = selection and any(item["id"] == selection["issue"] for item in issues)
    return dict(
        bodies=bodies,
        newsletter=NEWSLETTER,
        newsletter_email=NEWSLETTER_EMAIL,
        research=RESEARCH,
        issues=issues,
        featured_id=(
            selection["issue"] if pinned else (issues[0]["id"] if issues else None)
        ),
        pinned=bool(admin and pinned),
        user=dict(email=g.user["email"], body=g.user["body"]) if g.user else None,
        accounts=(
            [
                dict(x)
                for x in db().execute(
                    "SELECT email,body FROM users WHERE body IS NOT NULL"
                )
            ]
            if admin
            else []
        ),
    )


@app.post("/login")
def login():
    email = request.form.get("email", "").strip().lower()
    now = time.time()
    with db():
        db().execute("DELETE FROM attempts WHERE at<?", (now - 600,))
        db().execute("DELETE FROM sessions WHERE expires<?", (now,))
        if (
            db()
            .execute("SELECT count(*) FROM attempts WHERE email=?", (email,))
            .fetchone()[0]
            >= 8
        ):
            abort(403, "Too many attempts. Try again in ten minutes.")
        db().execute("INSERT INTO attempts VALUES(?,?)", (email, now))
    user = db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not user or not check_password_hash(
        user["hash"], request.form.get("password", "")
    ):
        abort(403, "Incorrect email or password.")
    token = secrets.token_urlsafe(32)
    with db():
        db().execute("DELETE FROM attempts WHERE email=?", (email,))
        db().execute("INSERT INTO sessions VALUES(?,?,?)", (token, email, now + 28800))
    response = app.json.response(ok=True)
    response.set_cookie(
        "catalog",
        token,
        httponly=True,
        samesite="Lax",
        secure=request.is_secure or os.getenv("HTTPS_ONLY") == "1",
    )
    return response


def file_size(stream):
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(0)
    return size


def prepare_cover(stream):
    try:
        with Image.open(stream, formats=["JPEG", "PNG"]) as cover:
            # JPEG draft decoding downsamples before allocating the full image.
            max_pixels = 64 if cover.format == "JPEG" else 32
            if cover.width * cover.height > max_pixels * 1_000_000:
                abort(
                    400,
                    f"Cover dimensions are {cover.width} × {cover.height}. Resize to {max_pixels} megapixels or less, or omit the cover.",
                )
            if cover.format == "JPEG":
                cover.draft("RGB", (850, 850))
            cover.thumbnail((850, 1200))
            oriented = ImageOps.exif_transpose(cover)
            rgba = oriented.convert("RGBA")
            rgb = Image.new("RGB", rgba.size, "white")
            rgb.paste(rgba, mask=rgba.getchannel("A"))
            return webp(rgb), webp(rgb, "thumb"), webp(rgb, "small")
    except (Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        abort(
            400,
            "The cover could not be read. Choose a valid JPG or PNG, or leave it blank.",
        )


COVER_SIZES = {"small": (240, 340), "thumb": (440, 610)}


def webp(image, size="full"):
    if size in COVER_SIZES:
        image = image.copy()
        image.thumbnail(COVER_SIZES[size], Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, "WEBP", quality={"full": 82, "thumb": 78, "small": 75}[size])
    return out.getvalue()


@lru_cache(maxsize=32)
def legacy_cover(i, size):
    # Older uploads and the bundled issue have JPEG covers. Leave originals intact.
    if i == 1:
        source = root / "halcyon-cover.jpg"
    else:
        row = db().execute("SELECT cover FROM issues WHERE id=?", (i,)).fetchone()
        if not row:
            abort(404)
        source = io.BytesIO(row[0])
    with Image.open(source) as image:
        return webp(image, size)


def publication_title():
    title = request.form.get("title", "").strip()
    if not 1 <= len(title) <= 140:
        abort(400, "Enter a publication name.")
    return title


def publish(body):
    title = publication_title()
    pdf_file = request.files.get("pdf")
    if not pdf_file:
        abort(400, "Choose a PDF to publish.")
    pdf = pdf_file.stream
    length = file_size(pdf)
    cover_file = request.files.get("cover")
    total = length + (file_size(cover_file.stream) if cover_file else 0)
    if total > UPLOAD_LIMIT:
        abort(413)
    cover, preview, small = (
        prepare_cover(cover_file.stream) if cover_file else (None, None, None)
    )
    # Some exporters add a UTF-8 marker or whitespace before the PDF header.
    header = pdf.read(1024).removeprefix(b"\xef\xbb\xbf").lstrip()
    if not header.startswith(b"%PDF-"):
        abort(400, "The publication must be a PDF file.")
    pdf.seek(0)
    try:
        with lock, pdfium.PdfDocument(pdf) as doc:
            pages = len(doc)
    except pdfium.PdfiumError as exc:
        if exc.err_code == FPDF_ERR_PASSWORD:
            abort(400, "The PDF requires a password. Upload an unlocked copy.")
        abort(400, "The PDF could not be opened. Export it again and retry.")
    if not 1 <= pages <= 500:
        abort(400, f"The PDF contains {pages} pages. Choose a PDF with 1–500 pages.")

    # Keep the original PDF byte-for-byte without making large copies in RAM.
    pdf.seek(0)
    row = db().execute(
        """INSERT INTO issues(id,title,body,pages,download,cover,pdf)
           VALUES(1 + MAX(COALESCE((SELECT MAX(id) FROM issues),0),
                          COALESCE((SELECT MAX(id) FROM removed_issues),0)),
                  ?,?,?,?,?,zeroblob(?))""",
        (title, body, pages, int("download" in request.form), cover, length),
    )
    db().execute(
        "INSERT INTO issue_publishers(issue,email) VALUES(?,?)",
        (row.lastrowid, g.user["email"]),
    )
    with db().blobopen("issues", "pdf", row.lastrowid) as blob:
        shutil.copyfileobj(pdf, blob, length=256 * 1024)
    if preview:
        db().execute(
            "INSERT INTO thumbnails(issue, image) VALUES(?,?)", (row.lastrowid, preview)
        )
        db().execute(
            "INSERT INTO small_covers(issue, image) VALUES(?,?)", (row.lastrowid, small)
        )


def serve_cover(i):
    size = request.args.get("size", "full")
    if size not in ("full", "thumb", "small"):
        abort(404)
    item = (
        db()
        .execute(
            """SELECT i.cover IS NULL AS missing,
           CASE ? WHEN 'small' THEN s.image WHEN 'thumb' THEN t.image ELSE i.cover END AS image
           FROM issues i LEFT JOIN thumbnails t ON t.issue=i.id
           LEFT JOIN small_covers s ON s.issue=i.id WHERE i.id=?""",
            (size, i),
        )
        .fetchone()
    )
    if not item:
        abort(404)
    if i != 1 and item["missing"]:
        response = send_file(
            root / "static/default-cover.svg", mimetype="image/svg+xml"
        )
    else:
        data = item["image"]
        if not data or data[8:12] != b"WEBP":
            data = legacy_cover(i, size)
        response = app.response_class(data, mimetype="image/webp")
    response.headers["Cache-Control"] = "private, max-age=604800"
    return response


@app.post("/manage/<action>")
def manage(action):
    u = g.user
    if not u:
        abort(403, "Please sign in again.")
    f = request.form
    body = u["body"]
    with db():
        if action == "logout":
            db().execute("DELETE FROM sessions WHERE token=?", (g.token,))
        elif action == "password":
            if (
                not check_password_hash(u["hash"], f.get("current", ""))
                or len(f.get("password", "")) < 10
            ):
                abort(
                    400,
                    "Check your current password and use at least 10 characters for the new one.",
                )
            db().execute(
                "UPDATE users SET hash=? WHERE email=?",
                (generate_password_hash(f["password"]), u["email"]),
            )
            db().execute(
                "DELETE FROM sessions WHERE email=? AND token!=?", (u["email"], g.token)
            )
        elif (
            action == "create"
            and body is None
            and f.get("body", type=int) in range(len(bodies))
        ):
            account(int(f["body"]))
        elif action == "feature" and body is None:
            choice = f.get("issue")
            if choice == "latest":
                db().execute("DELETE FROM homepage WHERE slot=1")
            elif choice and re.fullmatch(r"[1-9][0-9]{0,17}", choice):
                if (
                    not db()
                    .execute(
                        "INSERT OR REPLACE INTO homepage(slot,issue) SELECT 1,id FROM issues WHERE id=?",
                        (int(choice),),
                    )
                    .rowcount
                ):
                    abort(
                        400, "That publication is unavailable. Refresh and try again."
                    )
            else:
                abort(400, "Select a publication or the latest upload.")
        elif action in ("delete-publication", "rename", "toggle"):
            target = f.get("id", "")
            if not re.fullmatch(r"[1-9][0-9]{0,17}", target):
                abort(400, "Choose a valid publication.")
            # Keep permission checks and the mutation in the same transaction.
            db().execute("BEGIN IMMEDIATE")
            issue = (
                db()
                .execute(
                    """SELECT i.body, p.issue AS tracked, p.email AS owner
                FROM issues i LEFT JOIN issue_publishers p ON p.issue=i.id WHERE i.id=?""",
                    (target,),
                )
                .fetchone()
            )
            if not issue:
                abort(409, "This publication is unavailable. Refresh the dashboard.")
            required = "can_toggle" if action == "toggle" else "can_edit"
            if not publication_permissions(u, issue)[required]:
                abort(403, "You do not have permission to make this change.")
            if action == "delete-publication":
                db().execute("DELETE FROM issues WHERE id=?", (target,))
            elif action == "rename":
                db().execute(
                    "UPDATE issues SET title=? WHERE id=?",
                    (publication_title(), target),
                )
            else:
                db().execute(
                    "UPDATE issues SET download=1-download WHERE id=?", (target,)
                )
        elif action == "remove" and body is None:
            db().execute(
                "DELETE FROM users WHERE email=? AND body IS NOT NULL", (f["email"],)
            )
        elif action == "upload":
            destination = f.get("body", type=int) if body is None else body
            if destination not in range(len(bodies)):
                abort(400, "Choose a student body for this publication.")
            if destination == RESEARCH and body is not None:
                abort(403)
            publish(destination)
        else:
            abort(403)
    if action == "delete-publication":
        clear_issue_cache(int(target))
    return dict(ok=True)


@app.get("/issue/<int:i>/<kind>")
def media(i, kind):
    if kind == "cover":
        return serve_cover(i)
    row = db().execute("SELECT pages,download FROM issues WHERE id=?", (i,)).fetchone()
    if not row:
        abort(404)
    if kind == "download":
        if not row["download"]:
            abort(403)
    elif not kind.isdecimal() or len(kind) > 3 or not 1 <= int(kind) <= row["pages"]:
        abort(404)
    else:
        return page_response(i, int(kind), request.args.get("size", "screen"))
    source = (
        root / "halcyon.pdf"
        if i == 1
        else io.BytesIO(
            db().execute("SELECT pdf FROM issues WHERE id=?", (i,)).fetchone()[0]
        )
    )
    return send_file(source, as_attachment=True, download_name=f"publication-{i}.pdf")


# Issue IDs are never reused and their PDFs are immutable. Keep page images
# separate from the original PDF so revoking downloads always takes effect.


rendered = OrderedDict()
rendered_bytes = 0
CACHE_LIMIT = 24 * 1024**2
SIZES = {"thumb": (300, 70), "screen": (1350, 84), "full": (2200, 90)}


def clear_issue_cache(issue):
    global rendered_bytes
    with lock:
        for key in list(rendered):
            if key[0] == issue:
                rendered_bytes -= len(rendered.pop(key))
        legacy_cover.cache_clear()


def page_response(i, number, size):
    global rendered_bytes
    if size not in SIZES:
        abort(404)
    if i == 1 and size != "full":
        # Prepared once during deployment, even for cold server starts.
        prepared = root / "reader-pages" / f"{number}-{size}.jpg"
        if prepared.is_file():
            return cached_page(prepared.read_bytes())
    key = i, number, size
    with lock:
        data = rendered.get(key)
        if data is None:
            source = (
                root / "halcyon.pdf"
                if i == 1
                else db()
                .execute("SELECT pdf FROM issues WHERE id=?", (i,))
                .fetchone()[0]
            )
            limit, quality = SIZES[size]
            with pdfium.PdfDocument(source) as doc:
                page = doc[number - 1]
                bitmap = page.render(scale=limit / max(page.get_size()))
                out = io.BytesIO()
                bitmap.to_pil().save(out, "JPEG", quality=quality)
                data = out.getvalue()
            rendered[key] = data
            rendered_bytes += len(data)
            while rendered_bytes > CACHE_LIMIT:
                _, evicted = rendered.popitem(last=False)
                rendered_bytes -= len(evicted)
        else:
            rendered.move_to_end(key)
    return cached_page(data)


def cached_page(data):
    response = app.response_class(data, mimetype="image/jpeg")
    response.headers["Cache-Control"] = "private, max-age=86400"
    return response
