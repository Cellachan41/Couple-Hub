"""Puts a Couple Hub shortcut, with its logo, on the Windows desktop. It starts start.bat with its window minimised."""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$desk = $env:HUB_DESKTOP
if (-not $desk) { $desk = [Environment]::GetFolderPath('Desktop') }
$path = Join-Path $desk 'Couple Hub.lnk'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
$s.TargetPath = Join-Path $env:HUB_HOME 'start.bat'
$s.WorkingDirectory = $env:HUB_HOME
$s.IconLocation = (Join-Path $env:HUB_HOME 'static\\icon.ico') + ',0'
$s.WindowStyle = 7
$s.Description = 'Start Couple Hub'
$s.Save()
$path
"""


def create(desktop="", home=HERE):
    if sys.platform != "win32":
        raise ValueError("Desktop shortcuts are only available on Windows")
    # Folder names travel as environment variables, so no character in them can be read as a command
    env = {**os.environ, "HUB_HOME": str(home), "HUB_DESKTOP": str(desktop)}
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", SCRIPT], env=env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError("Windows could not create the shortcut")
    if r.returncode:
        raise ValueError("Windows could not create the shortcut")
    return r.stdout.strip()


if __name__ == "__main__":
    print("Created", create())
