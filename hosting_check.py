"""Verify the public deployment without credentials."""
import requests

base = "https://shivshar.pythonanywhere.com/"
for route in ("", "api", "issue/1/1", "static/site.js", "issue/1/cover"):
    response = requests.get(base + route, timeout=30)
    response.raise_for_status()
    if route == "api":
        catalog = response.json()
        assert len(catalog["bodies"]) == 26
        assert catalog["user"] is None
        issue = next(item for item in catalog["issues"] if item["id"] == 1)
        if not issue["download"]:
            assert requests.get(base + "issue/1/download", timeout=15).status_code == 403
            print("::notice::Read-only PDF restriction verified")
    if route.startswith("issue/"):
        assert response.content.startswith(b"\xff\xd8")
    print(f"::notice::{route} HTTP {response.status_code}, {len(response.content)} bytes")
