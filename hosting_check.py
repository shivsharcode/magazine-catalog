"""Run on GitHub Actions. Never print provider responses or credentials."""

import os
import re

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


for route in ("", "api", "issue/1/1", "static/site.js"):
    try:
        response = requests.get(f"https://{domain}/{route}", timeout=15)
        print(
            f"::notice::{route} HTTP {response.status_code}, {len(response.content)} bytes"
        )
    except requests.RequestException as exc:
        print(f"::notice::{route} {type(exc).__name__}")
log = read(f"/var/log/{domain}.error.log") or b""
for line in dict.fromkeys(log.decode(errors="replace").splitlines()[-50:]):
    match = re.search(r"([A-Za-z]+Error: [A-Za-z0-9 /_.',:()-]{1,180})", line)
    if match and token not in line:
        print("::notice::" + match.group(1))
