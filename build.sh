#!/bin/bash
# builds the app for the system it runs on, tests it and packs it into out/
# github uses this for windows, mac and linux. on your own windows pc use build.bat
cd "$(dirname "$0")" || exit 1

step() {  # the ::error:: line shows up on github's page
    echo "== $1"
    local name=$1; shift
    "$@" > build.log 2>&1 && return
    cat build.log
    echo "::error::$name: $(tail -n 5 build.log | tr '\r\n' '  ' | cut -c1-900)"
    exit 1
}

case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) SYS=mac ;;
    Darwin-*) SYS=mac-intel ;;
    Linux-*) SYS=linux ;;
    *) SYS=windows ;;
esac
case $SYS in
    windows) MORE="--icon build/grab.ico --version-file build/version.txt" ; APP=dist/Grab/Grab.exe ;;
    mac*) MORE="--icon build/grab.icns --osx-bundle-identifier io.github.turismo09.grab" ; APP=dist/Grab.app/Contents/MacOS/Grab ;;
    linux) APP=dist/Grab/Grab ;;
esac

if [ -z "$PY" ]; then
    [ -x .build-venv/bin/python ] || step "venv" python3 -m venv .build-venv
    PY=.build-venv/bin/python
fi
step "libraries" "$PY" -m pip install -U -r requirements.txt pyinstaller
step "icons" "$PY" prebuild.py
VER=$("$PY" prebuild.py | tr -d '\r')
step "build" "$PY" -m PyInstaller --noconfirm --clean --onedir --windowed --noupx --name Grab $MORE \
    --add-data "build/ytdlp.txt:." --hidden-import PIL._tkinter_finder \
    --collect-data customtkinter --collect-all yt_dlp_ejs --collect-all imageio_ffmpeg grab.py

echo "== test"
rm -f grab-test.txt
if [ $SYS = linux ] && [ -z "$DISPLAY" ]; then xvfb-run -a $APP --test; else $APP --test; fi
BAD=$?
[ -f grab-test.txt ] || { echo "::error::the app closed before the test was done (code $BAD)"; exit 1; }
sed -n 's/^FAIL */::error::/p' grab-test.txt
[ $BAD = 0 ] || exit 1

mkdir -p out
case $SYS in
    windows) step "pack" "$PY" -c "import shutil; shutil.make_archive('out/Grab-$VER-windows', 'zip', 'dist', 'Grab')" ;;
    mac*) step "pack" ditto -c -k --keepParent dist/Grab.app "out/Grab-$VER-$SYS.zip" ;;
    linux) step "pack" tar -czf "out/Grab-$VER-linux.tar.gz" -C dist Grab ;;
esac
ls -l out
