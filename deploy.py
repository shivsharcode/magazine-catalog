"""Run on GitHub Actions. Never print provider responses or credentials."""

import base64
import os
import re
import subprocess
import tempfile
from pathlib import Path

import requests

user = os.environ["PA_USER"]
token = os.environ["PA_TOKEN"]
if not token:
    raise SystemExit(
        "::error::Set PYTHONANYWHERE_API_TOKEN as a GitHub environment secret"
    )
if not re.fullmatch("[a-zA-Z0-9_-]+", user):
    raise SystemExit("::error::Invalid hosting username")
domain = f"{user.lower()}.pythonanywhere.com"
home = f"/home/{user}"
endpoint = f"https://www.pythonanywhere.com/api/v0/user/{user}/"
site = f"webapps/{domain}/"


def api(method, path, optional=False, **kwargs):
    response = requests.request(
        method,
        endpoint + path,
        headers={"Authorization": "Token " + token},
        timeout=100,
        allow_redirects=False,
        **kwargs,
    )
    if optional and response.status_code == 404:
        return None
    if not 200 <= response.status_code < 300:
        raise SystemExit(
            f"::error::{method} {path.split('/')[0]} failed with HTTP {response.status_code}"
        )
    return response


def read(path):
    r = api("GET", "files/path" + path, optional=True)
    return None if r is None else r.content


def upload(path, content):
    api("POST", "files/path" + path, files={"content": (Path(path).name, content)})


apps = api("GET", "webapps/").json()
print(f"::notice::Website https://{domain}/")
wsgi = "/var/www/" + domain.replace(".", "_") + "_wsgi.py"
existing = any(app["domain_name"] == domain for app in apps)
marker = b"# Folio managed WSGI"
if existing and not (read(wsgi) or b"").startswith(marker):
    raise SystemExit("::error::Existing unrelated site left untouched")

key_path = home + "/.folio-private.pem"
key = read(key_path)
with tempfile.TemporaryDirectory() as tmp:
    private = Path(tmp) / "key.pem"
    if key is None:
        subprocess.run(["openssl", "genrsa", "-out", private, "3072"], check=True)
        upload(key_path, private.read_bytes())
    else:
        private.write_bytes(key)
    public = subprocess.check_output(
        ["openssl", "pkey", "-in", private, "-pubout", "-outform", "DER"]
    )
    # The first run provisions only the private key. The public key can
    # then be used to seal the issue locally without publishing the PDF.
    if not Path("halcyon.enc").exists():
        print("::notice::Public encryption key " + base64.b64encode(public).decode())
        print("::notice::Ready to receive encrypted issue")
        raise SystemExit(0)
    password = subprocess.check_output(
        [
            "openssl",
            "pkeyutl",
            "-decrypt",
            "-inkey",
            private,
            "-pkeyopt",
            "rsa_padding_mode:oaep",
            "-pkeyopt",
            "rsa_oaep_md:sha256",
            "-in",
            "halcyon.key",
        ]
    )
    subprocess.run(
        [
            "openssl",
            "enc",
            "-d",
            "-aes-256-cbc",
            "-pbkdf2",
            "-iter",
            "200000",
            "-pass",
            "stdin",
            "-in",
            "halcyon.enc",
            "-out",
            "halcyon.pdf",
        ],
        input=password,
        check=True,
    )

import hashlib
import sys
import time
import zipfile

if (
    hashlib.sha256(Path("halcyon.pdf").read_bytes()).hexdigest()
    != "96687f73168d80645affeac9d91a05eb8f1977cc72d4368e016f36ceb38bf060"
):
    raise SystemExit("::error::Publication checksum mismatch")
subprocess.run([sys.executable, "-m", "unittest", "-v"], check=True)
with zipfile.ZipFile("release.zip", "w", zipfile.ZIP_DEFLATED) as archive:
    for name in ("app.py", "bodies.txt", "halcyon.pdf"):
        archive.write(name)
    # Ship lightweight reader images without putting them in public Git.
    from app import app

    with app.test_client() as client:
        for number in range(1, 13):
            for size in ("thumb", "screen"):
                page = client.get(f"/issue/1/{number}?size={size}")
                assert page.status_code == 200 and page.mimetype == "image/jpeg"
                archive.writestr(f"reader-pages/{number}-{size}.jpg", page.data)
    for directory in ("vendor", "static", "templates"):
        for path in Path(directory).rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                archive.write(path)
upload(home + "/.folio-release.zip", Path("release.zip").read_bytes())
if not existing:
    api("POST", "webapps/", data={"domain_name": domain, "python_version": "python312"})
upload(wsgi, Path("hosting_wsgi.py").read_bytes())
api("PATCH", site, data={"force_https": "true"})
api("POST", site + "reload/")
for attempt in range(12):
    try:
        r = requests.get(f"https://{domain}/api", timeout=12)
        if r.ok and len(r.json()["bodies"]) == 26:
            page = requests.get(f"https://{domain}/issue/1/1", timeout=20)
            if (
                page.ok
                and page.content.startswith(b"\xff\xd8")
                and "max-age=86400" in page.headers.get("Cache-Control", "")
            ):
                script = requests.get(f"https://{domain}/static/site.js", timeout=15)
                style = requests.get(f"https://{domain}/static/style.css", timeout=15)
                if (
                    script.content != Path("static/site.js").read_bytes()
                    or style.content != Path("static/style.css").read_bytes()
                    or "featured_id" not in r.json()
                ):
                    time.sleep(5)
                    continue
                print("::notice::Live JavaScript and CSS match this release")
                featured = r.json()["featured_id"]
                assert featured in {issue["id"] for issue in r.json()["issues"]}
                print(
                    f"::notice::Verified homepage selection for publication {featured}"
                )
                cover = requests.get(
                    f"https://{domain}/issue/1/cover?size=thumb", timeout=15
                )
                assert cover.ok and cover.content[8:12] == b"WEBP"
                assert "max-age=604800" in cover.headers.get("Cache-Control", "")
                generic = requests.get(
                    f"https://{domain}/static/default-cover.svg", timeout=15
                )
                assert generic.ok and b"<svg" in generic.content
                print(
                    f"::notice::Verified publication form, default cover and {len(cover.content)} byte WebP thumbnail"
                )
                assert requests.get(f"https://{domain}/static/book.js", timeout=15).ok
                thumb = requests.get(
                    f"https://{domain}/issue/1/1?size=thumb", timeout=15
                )
                assert (
                    thumb.ok
                    and thumb.content.startswith(b"\xff\xd8")
                    and len(thumb.content) < len(page.content)
                )
                print(
                    f"::notice::Reader verified, cover {len(page.content)} bytes, thumbnail {len(thumb.content)} bytes"
                )
                assert requests.get(f"https://{domain}/", timeout=15).ok
                print(f"::notice::Verified live catalog and reader https://{domain}/")
                break
    except (requests.RequestException, ValueError, KeyError):
        pass
    time.sleep(5)
else:
    raise SystemExit(
        "::error::Site verification failed. Check PythonAnywhere web error log."
    )
