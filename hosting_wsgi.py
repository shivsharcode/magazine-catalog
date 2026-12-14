# Folio managed WSGI
import fcntl
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import zipfile

home = Path.home()
bundle = home / ".folio-release.zip"
data = home / ".folio-data"
data.mkdir(mode=0o700, exist_ok=True)
with (data / "deploy.lock").open("a") as guard:
    fcntl.flock(guard, fcntl.LOCK_EX)
    with bundle.open("rb") as archive:
        name = hashlib.file_digest(archive, "sha256").hexdigest()[:16]
        project = data / name
        if not project.exists():
            with tempfile.TemporaryDirectory(dir=data) as tmp:
                unpack = Path(tmp) / "release"
                with zipfile.ZipFile(archive) as release:
                    release.extractall(unpack)
                unpack.rename(project)

os.environ["CATALOG_DATA"] = str(data)
os.environ["HTTPS_ONLY"] = "1"
sys.path[:0] = [str(project), str(project / "vendor")]
from app import app as application

if __name__ == "__main__":
    # Run from the owner's PythonAnywhere Bash console only.
    application.cli.main(args=["create-admin", input("Administrator email: ").strip()])
