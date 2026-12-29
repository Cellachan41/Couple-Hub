#!/bin/sh
# Mac and Linux version of start.bat
cd "$(dirname "$0")" || exit 1
[ -x .venv/bin/python ] || python3 -m venv .venv || exit 1
exec .venv/bin/python run.py "$@"
