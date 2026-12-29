"""Updates the app from a public GitHub repository or a zip file.

The new version is unpacked to a temporary folder and has to pass its own self-test
before any file is replaced. Your data folder is never touched, and the old version
and a copy of the database are kept in data/backups.
"""
import io
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

import sources

HERE = Path(__file__).resolve().parent
KEEP = {"data", ".venv", ".git", "__pycache__"}
MAX_UNPACKED = 50_000_000


def version():
    return (HERE / "VERSION").read_text(encoding="utf-8").strip()


def parse_repo(text):
    """Accepts 'owner/name' or a github.com link. Returns 'owner/name'."""
    m = re.fullmatch(r"(?:https?://(?:www\.)?github\.com/)?([\w.-]+)/([\w.-]+?)(?:\.git)?/?", (text or "").strip())
    if not m:
        raise ValueError("Enter the repository as owner/name, or paste its github.com address")
    return f"{m[1]}/{m[2]}"


def _key(v):
    return [int(n) for n in re.findall(r"\d+", v)]


def check(repo, branch="main"):
    try:
        latest = sources.fetch(f"https://raw.githubusercontent.com/{repo}/{branch}/VERSION").decode().strip()
    except Exception as e:
        raise ValueError(f"Could not read a VERSION file from {repo} ({branch}). "
                         f"The repository must be public. Details: {e}")
    if not re.fullmatch(r"\d+(\.\d+){0,3}", latest):
        raise ValueError("The VERSION file in that repository does not contain a version number")
    return {"current": version(), "latest": latest, "available": _key(latest) > _key(version())}


def download(repo, branch="main"):
    return sources.fetch(f"https://codeload.github.com/{repo}/zip/refs/heads/{branch}", timeout=60)


def unpack(data, into):
    """Unpack a zip safely and return the folder that holds app.py."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("That file is not a zip file")
    if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
        raise ValueError("That zip file is too large to be this app")
    root = Path(into).resolve()
    for i in z.infolist():
        if not (root / i.filename).resolve().is_relative_to(root):
            raise ValueError("That zip file contains an unsafe path")
    z.extractall(root)
    found = [p.parent for p in root.rglob("app.py") if (p.parent / "VERSION").exists()]
    if not found:
        raise ValueError("That zip file does not contain this app (no app.py and VERSION)")
    return min(found, key=lambda p: len(p.parts))


def apply(data, store):
    """Test the new version, back up the old one, then swap the files in."""
    backups = store.folder / "backups"
    backups.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        new = unpack(data, tmp)
        test = subprocess.run([sys.executable, "app.py", "--selftest"], cwd=new, capture_output=True, text=True, timeout=60)
        if test.returncode:
            raise ValueError("The new version failed its self-test, so nothing was changed. "
                             + (test.stderr or test.stdout).strip()[-300:])
        store.backup(backups / f"housefund-{stamp}.db")
        with zipfile.ZipFile(backups / f"app-{version()}-{stamp}.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for p in HERE.rglob("*"):
                rel = p.relative_to(HERE)
                if p.is_file() and rel.parts[0] not in KEEP and "__pycache__" not in rel.parts:
                    z.write(p, rel)
        for p in new.rglob("*"):
            rel = p.relative_to(new)
            if p.is_file() and rel.parts[0] not in KEEP and "__pycache__" not in rel.parts:
                (HERE / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, HERE / rel)
    return version()
