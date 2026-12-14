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
    raise SystemExit("::error::Set PYTHONANYWHERE_API_TOKEN as a GitHub environment secret")
if not re.fullmatch("[a-zA-Z0-9_-]+", user):
    raise SystemExit("::error::Invalid hosting username")
domain = f"{user.lower()}.pythonanywhere.com"
home = f"/home/{user}"
endpoint = f"https://www.pythonanywhere.com/api/v0/user/{user}/"
site = f"webapps/{domain}/"


def api(method, path, optional=False, **kwargs):
    response = requests.request(
        method, endpoint + path, headers={"Authorization": "Token " + token},
        timeout=100, allow_redirects=False, **kwargs
    )
    if optional and response.status_code == 404:
        return None
    if not 200 <= response.status_code < 300:
        raise SystemExit(f"::error::{method} {path.split('/')[0]} failed with HTTP {response.status_code}")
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
        subprocess.run(["openssl","genrsa","-out",private,"3072"],check=True)
        upload(key_path, private.read_bytes())
    else:
        private.write_bytes(key)
    public = subprocess.check_output(["openssl","pkey","-in",private,"-pubout","-outform","DER"])
    print("::notice::Public encryption key " + base64.b64encode(public).decode())
