"""Run only during explicitly requested hosting maintenance, under deploy.lock."""

import re
import shutil


def prune_releases(data, project):
    if not (project / "app.py").is_file() or project.is_symlink():
        return 0
    required = {"app.py", "bodies.txt", "static", "templates", "vendor"}
    allowed = required | {
        "halcyon.pdf",
        "halcyon-cover.jpg",
        "reader-pages",
        "__pycache__",
    }
    previous = []
    for path in data.iterdir():
        if path == project or not re.fullmatch("[0-9a-f]{16}", path.name):
            continue
        if path.is_symlink() or not path.is_dir():
            continue
        entries = {entry.name for entry in path.iterdir()}
        if not required <= entries <= allowed:
            continue
        if (
            not (path / "templates/index.html").is_file()
            or not (path / "static/site.js").is_file()
        ):
            continue
        if any(
            item.is_symlink() or item.suffix in {".db", ".sqlite", ".sqlite3", ".pem"}
            for item in path.rglob("*")
        ):
            continue
        previous.append(path)
    previous.sort(key=lambda path: path.stat().st_mtime_ns, reverse=True)
    for path in previous[1:]:
        shutil.rmtree(path)
    return len(previous[1:])
