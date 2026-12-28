# yt-dlp updates for the exe build (there's no pip inside the exe).
# new versions get unpacked into Grab's folder in appdata and go first on sys.path at startup.
# running from source, pip does the updating instead (see engine.update_ytdlp)

import hashlib
import io
import json
import os
import re
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
if sys.platform == "win32":
    DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Grab"
elif sys.platform == "darwin":
    DATA = Path.home() / "Library" / "Application Support" / "Grab"
else:
    DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "Grab"
LIB = DATA / "yt-dlp"
HEADERS = {"User-Agent": "Grab"}


def _key(version):
    return tuple(int(x) for x in re.findall(r"\d+", version))


def _ready():
    if not LIB.is_dir():
        return []
    dirs = [d for d in LIB.iterdir() if d.is_dir() and (d / ".ok").is_file() and (d / "yt_dlp").is_dir()]
    return sorted(dirs, key=lambda d: _key(d.name))


def _bundled():
    # version that came with the exe, written by prebuild.py
    try:
        return (Path(sys._MEIPASS) / "ytdlp.txt").read_text().strip()
    except (AttributeError, OSError):
        return ""


def use_newest():
    # has to run before anything imports yt_dlp
    if not FROZEN or not LIB.is_dir():
        return
    dirs = _ready()
    best = dirs[-1] if dirs and _key(dirs[-1].name) > _key(_bundled()) else None
    if best:
        sys.path.insert(0, str(best))
    for d in LIB.iterdir():  # nothing's loaded from the old ones yet, safe to delete
        if d != best:
            shutil.rmtree(d, ignore_errors=True)


def _get(url, timeout=30):
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=timeout) as r:
        return r.read()


def _wheel(name, version):
    data = json.loads(_get(f"https://pypi.org/pypi/{name}/{version}/json"))
    for f in data["urls"]:
        if f["packagetype"] == "bdist_wheel" and f["filename"].endswith("py3-none-any.whl"):
            raw = _get(f["url"], timeout=120)
            if hashlib.sha256(raw).hexdigest() != f["digests"]["sha256"]:
                raise ValueError(f"{name} download didn't match its checksum")
            return raw
    raise LookupError(f"no wheel for {name} {version}")


def newer(current):
    # only asks pypi for the version number, doesn't download anything
    latest = json.loads(_get("https://pypi.org/pypi/yt-dlp/json"))["info"]["version"]
    return latest if _key(latest) > _key(current) else None


def update(current):
    info = json.loads(_get("https://pypi.org/pypi/yt-dlp/json"))["info"]
    latest = info["version"]
    dirs = _ready()
    if dirs and _key(dirs[-1].name) >= _key(latest) > _key(current):
        return True, f"Updated to {latest}, restart Grab"
    if _key(latest) <= _key(current):
        return True, f"Up to date ({current})"
    # yt-dlp pins the yt-dlp-ejs (youtube js solver) version it needs
    ejs = None
    for req in info.get("requires_dist") or []:
        m = re.match(r"yt-dlp-ejs\s*==\s*([\w.]+)", req)
        if m:
            ejs = m.group(1)
    tmp = LIB / f"{latest}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        zipfile.ZipFile(io.BytesIO(_wheel("yt-dlp", latest))).extractall(tmp)
        if ejs:
            zipfile.ZipFile(io.BytesIO(_wheel("yt-dlp-ejs", ejs))).extractall(tmp)
        (tmp / ".ok").write_text(latest)
        target = LIB / latest
        shutil.rmtree(target, ignore_errors=True)
        tmp.rename(target)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return True, f"Updated to {latest}, restart Grab"
