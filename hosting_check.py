"""Verify the public deployment without assuming a specific issue exists."""

import requests


def verify_catalog(base):
    def get(path):
        response = requests.get(base + path, timeout=30)
        response.raise_for_status()
        return response

    get("")
    get("static/site.js")
    catalog = get("api").json()
    assert len(catalog["bodies"]) == 28 and catalog["user"] is None
    featured = catalog["featured_id"]
    if not catalog["issues"]:
        assert featured is None
        print("::notice::Verified empty catalog")
        return
    issues = {item["id"]: item for item in catalog["issues"]}
    issue = issues[featured]
    path = f"issue/{featured}/"
    if not issue["download"]:
        assert requests.get(base + path + "download", timeout=15).status_code == 403
    for size in ("small", "thumb"):
        cover = get(path + "cover?size=" + size)
        expected = "image/webp" if issue["has_cover"] else "image/svg+xml"
        assert cover.headers["Content-Type"].split(";")[0] == expected
        assert "max-age=604800" in cover.headers.get("Cache-Control", "")
    page = get(path + "1")
    thumb = get(path + "1?size=thumb")
    assert page.content.startswith(b"\xff\xd8") and thumb.content.startswith(
        b"\xff\xd8"
    )
    assert "max-age=86400" in page.headers.get("Cache-Control", "")
    print(f"::notice::Verified featured publication {featured}, cover and reader")


if __name__ == "__main__":
    verify_catalog("https://shivshar.pythonanywhere.com/")
