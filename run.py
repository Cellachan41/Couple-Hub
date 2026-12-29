"""Starts the app, and starts it again after an update. Called by start.bat and start.sh."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESTART = 42


def install():
    """Fetch the PDF reader if this version needs it. The app still runs without it."""
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                    "-r", str(HERE / "requirements.txt")])


try:
    import pypdf  # noqa: F401
except ImportError:
    install()

args = sys.argv[1:]
try:
    while (code := subprocess.run([sys.executable, str(HERE / "app.py"), *args]).returncode) == RESTART:
        install()
        if "--no-browser" not in args:
            args.append("--no-browser")  # the page is already open
except KeyboardInterrupt:
    code = 0
sys.exit(code)
