#!/bin/sh
# mac and linux. run it with: sh start.sh
cd "$(dirname "$0")" || exit 1

PY=python3
command -v $PY >/dev/null 2>&1 || { echo "Python not found, get it from https://www.python.org/downloads/"; exit 1; }
$PY -c "import tkinter" 2>/dev/null || {
    echo "Python's tkinter is missing."
    echo "Ubuntu/Debian: sudo apt install python3-tk python3-venv"
    echo "Fedora: sudo dnf install python3-tkinter"
    echo "Arch: sudo pacman -S tk"
    echo "Mac with homebrew: brew install python-tk"
    exit 1
}

# its own folder for the libraries, so it doesn't mess with anything else
[ -x .venv/bin/python ] || $PY -m venv .venv || exit 1

# update once a day (delete .updated to force it)
TODAY=$(date +%Y-%m-%d)
if [ "$(cat .updated 2>/dev/null)" != "$TODAY" ]; then
    echo "Updating yt-dlp etc..."
    if .venv/bin/python -m pip install -q -U pip && .venv/bin/python -m pip install -q -U -r requirements.txt; then
        echo "$TODAY" > .updated
    else
        echo "Update failed, starting anyway."
    fi
fi

command -v deno >/dev/null 2>&1 || [ -x "$HOME/.deno/bin/deno" ] || echo "Deno not found, YouTube needs it: https://deno.com"

exec .venv/bin/python grab.py "$@"
