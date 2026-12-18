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
        if method == "POST" and path.startswith("files/path"):
            reason = response.content.lower()
            if any(term in reason for term in (b"quota", b"disk", b"space", b"storage")):
                raise SystemExit("::error::Hosting storage limit reached during upload")
            if b"permission" in reason:
                raise SystemExit("::error::Hosting file write permission denied")
        raise SystemExit(
            f"::error::{method} {path.split('/')[0]} failed with HTTP {response.status_code}"
        )
    return response


def read(path):
    r = api("GET", "files/path" + path, optional=True)
    return None if r is None else r.content


def upload(path, content):
    print(f"::notice::Uploading {Path(path).name} ({len(content)} bytes)")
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
    for name in ("app.py", "bodies.txt", "halcyon.pdf", "halcyon-cover.jpg"):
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
if existing and os.getenv("PRUNE_RELEASES") == "true":
    # Run once against the currently active bundle before replacing it.
    from textwrap import indent

    original = read(wsgi)
    hook = 'os.environ["CATALOG_DATA"] = str(data)'
    source = original.decode()
    if source != Path("hosting_wsgi.py").read_text() or source.count(hook) != 1:
        raise SystemExit("::error::Unexpected WSGI configuration; cleanup skipped")
    # Bootstrap a full account by reclaiming only checksum-identical copies
    # of the bundled PDF in releases predating publisher tracking.
    current = hashlib.sha256(read(home + "/.folio-release.zip")).hexdigest()[:16]
    print("::notice::Read active bundle checksum")
    folder = home + "/.folio-data/"
    for endpoint_path in ("files/path" + folder, "files/tree/" + folder.lstrip("/"), "files/tree/?path=" + folder, "files/tree/"):
        resp = requests.get(endpoint + endpoint_path, headers={"Authorization": "Token " + token}, timeout=90, allow_redirects=False)
        names = set(re.findall(r'(?<![a-zA-Z0-9])([a-f0-9]{16})(?=[/"\s])', resp.text)) if resp.ok else set()
        print(f"::notice::Directory query HTTP {resp.status_code}, {len(names)} candidate directories")
        if current in names:
            break
    print(f"::notice::Found {len(names)} Folio release directories")
    if current not in names:
        raise SystemExit("::error::Could not identify active release; skipped cleanup")
    saved = 0
    for name in sorted(names - {current}):
        prefix = folder + name + "/"
        code = read(prefix + "app.py")
        if not code or b"issue_publishers" in code or b"halcyon.pdf" not in code:
            continue
        copy = prefix + "halcyon.pdf"
        if read(copy) == Path("halcyon.pdf").read_bytes():
            api("DELETE", "files/path" + copy)
            saved += 1
            if saved == 4:
                break
    print(f"::notice::Reclaimed {saved} verified duplicate bundled PDFs")
    receipt = ".prune-" + os.urandom(10).hex()
    cleanup = Path("release_cleanup.py").read_text()
    cleanup += f'''
receipt = data / "{receipt}"
if not receipt.exists():
    receipt.write_text(str(prune_releases(data, project)))
'''
    temporary = source.replace(hook, indent(cleanup, "    ") + "\n" + hook)
    compile(temporary, "maintenance", "exec")
    upload(wsgi, temporary.encode())
    try:
        api("POST", site + "reload/")
        for _ in range(12):
            requests.get(f"https://{domain}/", timeout=30).raise_for_status()
            result = read(home + "/.folio-data/" + receipt)
            if result and result.isdigit():
                print(f"::notice::Removed {int(result)} obsolete releases")
                break
            time.sleep(2)
        else:
            raise SystemExit("::error::Could not confirm release cleanup")
    finally:
        upload(wsgi, original)

upload(home + "/.folio-release.zip", Path("release.zip").read_bytes())
if not existing:
    api("POST", "webapps/", data={"domain_name": domain, "python_version": "python312"})
upload(wsgi, Path("hosting_wsgi.py").read_bytes())
api("PATCH", site, data={"force_https": "true"})
api("POST", site + "reload/")
from hosting_check import verify_catalog

base = f"https://{domain}/"
for attempt in range(12):
    try:
        for asset in (
            "static/site.js",
            "static/style.css",
            "static/book.js",
            "static/default-cover.svg",
            "static/amritsar-900.webp",
            "static/amritsar-1560.webp",
            "static/senior-coordinators.webp",
            "static/junior-coordinators.webp",
        ):
            response = requests.get(base + asset, timeout=15)
            if response.content != Path(asset).read_bytes():
                raise ValueError("Old assets are still being served")
            if asset.endswith(".webp"):
                assert response.headers.get("Content-Type", "").startswith("image/webp")
                assert "max-age=2592000" in response.headers.get("Cache-Control", "")
                print(f"::notice::Verified {asset} cache and {len(response.content)} bytes")
        print("::notice::Live assets match this release")
        verify_catalog(base)
        print(f"::notice::Verified live catalog {base}")
        break
    except (requests.RequestException, ValueError, KeyError, AssertionError):
        time.sleep(5)
else:
    raise SystemExit(
        "::error::Site verification failed. Check PythonAnywhere web error log."
    )
