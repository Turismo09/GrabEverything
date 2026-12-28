# everything that isn't ui: sites, yt-dlp options, jobs, settings

import copy
import datetime as dt
import io
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

import yt_dlp
from PIL import Image
from yt_dlp.utils import DownloadCancelled

import spotify
import updater
from spotify import QuietLogger, http_get

APP_NAME = "Grab"
VERSION = "2.4"

SETTINGS_FILE = Path.home() / ".grab_settings.json"
HISTORY_FILE = Path.home() / ".grab_history.json"
CRASH_LOG = Path.home() / ".grab_crash.log"
HISTORY_LIMIT = 60

VIDEO, AUDIO = "MP4 Video", "MP3 Audio"
MODES = [VIDEO, AUDIO]
# by short side so vertical videos work
TIERS = [(4320, "8K"), (2160, "4K"), (1440, "1440p"), (1080, "1080p"), (720, "720p"),
         (480, "480p"), (360, "360p"), (240, "240p"), (144, "144p")]
TIER_HEIGHT = {label: height for height, label in TIERS}
GENERIC_TIERS = ["Best", "1080p", "720p", "480p", "360p"]  # for playlists
AUDIO_QUALITIES = {"320 kbps": 320, "192 kbps": 192, "128 kbps": 128}
AUDIO_CHOICES = list(AUDIO_QUALITIES)
SOUND = "MP3"  # iphones can't make those, see phone/apple.py
BROWSERS = ["No login", "Firefox", "Edge", "Brave", "Chrome", "Opera"] + (["Safari"] if sys.platform == "darwin" else [])

PLATFORMS = {
    "youtube": dict(name="YouTube", letter="Y", color="#ff3b3b",
                    host=r"(youtube\.com|youtu\.be|youtube-nocookie\.com)"),
    "tiktok": dict(name="TikTok", letter="T", color="#25f4ee", host=r"tiktok\.com"),
    "instagram": dict(name="Instagram", letter="I", color="#e1306c", host=r"instagram\.com", login=True),
    "facebook": dict(name="Facebook", letter="f", color="#1877f2", host=r"(facebook\.com|fb\.watch|fb\.com)",
                     login=True),
    "x": dict(name="X", letter="X", color="#e7e9ea", host=r"(x\.com|twitter\.com)", login=True),
    "reddit": dict(name="Reddit", letter="R", color="#ff4500", host=r"(reddit\.com|redd\.it)", login=True),
    "twitch": dict(name="Twitch", letter="T", color="#9146ff", host=r"twitch\.tv"),
    "vimeo": dict(name="Vimeo", letter="V", color="#1ab7ea", host=r"vimeo\.com"),
    "soundcloud": dict(name="SoundCloud", letter="S", color="#ff7700", host=r"(soundcloud\.com|snd\.sc)",
                       audio_only=True),
    "spotify": dict(name="Spotify", letter="S", color="#1ed760",
                    host=r"(spotify\.com|spotify\.link|spotify\.app\.link)", audio_only=True),
    "pinterest": dict(name="Pinterest", letter="P", color="#e60023", host=r"(pinterest\.[a-z.]+|pin\.it)"),
    "other": dict(name="Web", letter="+", glyph="link", color="#3a4050", host=None, login=True),
}


def detect_platform(url):
    if url.lower().startswith("spotify:"):
        return "spotify"
    try:
        host = urllib.parse.urlparse(url if "://" in url else "https://" + url).hostname or ""
    except ValueError:
        return "other"
    for key, site in PLATFORMS.items():
        if site["host"] and re.search(rf"(^|\.){site['host']}$", host.lower()):
            return key
    return "other"


LINK = re.compile(r"^(https?://\S+|([\w-]+\.)+[a-z]{2,}/\S+|spotify:\w+:\w+)$", re.I)


def looks_like_link(text):
    return bool(text) and bool(LINK.match(text.strip()))


def youtube_playlist_id(url):
    try:
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    except ValueError:
        return None
    list_id = (query.get("list") or [None])[0]
    if list_id and not list_id.startswith(("RD", "UL", "LL")):
        return list_id
    return None


def find_ffmpeg():
    path = shutil.which("ffmpeg")
    if path:
        return path, "system"
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe(), "bundled"
    except Exception:
        return None, None


def find_js_runtime():
    exe = ".exe" if os.name == "nt" else ""
    for name in ("deno", "node", "bun"):
        path = shutil.which(name)
        if path:
            return name, path
    # fresh deno installs aren't on PATH until you log out/in, and mac apps never see homebrew's
    candidates = [Path.home() / ".deno" / "bin" / f"deno{exe}", Path("/opt/homebrew/bin/deno"), Path("/usr/local/bin/deno")]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "Microsoft" / "WinGet" / "Links" / f"deno{exe}")
        packages = Path(local) / "Microsoft" / "WinGet" / "Packages"
        if packages.is_dir():
            candidates += sorted(packages.glob(f"DenoLand.Deno*/deno{exe}"))
    for candidate in candidates:
        if candidate.is_file():
            return "deno", str(candidate)
    return None, None


def deno_installer():
    # the command that installs deno, or None if it has to be done by hand
    if sys.platform == "win32":
        return ["winget", "install", "-e", "--id", "DenoLand.Deno", "--accept-source-agreements",
                "--accept-package-agreements"]
    brew = shutil.which("brew") or next((b for b in ("/opt/homebrew/bin/brew", "/usr/local/bin/brew") if os.path.isfile(b)), None)
    return [brew, "install", "deno"] if brew else None


def ytdlp_version():
    return yt_dlp.version.__version__


def update_ytdlp():
    if updater.FROZEN:
        try:
            return updater.update(ytdlp_version())
        except Exception as e:
            return False, f"Update failed: {str(e)[:140]}"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        result = subprocess.run([sys.executable, "-m", "pip", "install", "-U", "-q", "yt-dlp[default]"],
                                capture_output=True, text=True, creationflags=flags, timeout=600)
    except Exception as e:
        return False, f"Couldn't run pip: {e}"
    if result.returncode != 0:
        lines = [l for l in (result.stderr or result.stdout or "").splitlines() if l.strip()]
        return False, "Update failed: " + (lines[-1][:140] if lines else "unknown error")
    check = subprocess.run([sys.executable, "-c", "import yt_dlp.version as v; print(v.__version__)"],
                           capture_output=True, text=True, creationflags=flags, timeout=60)
    new = check.stdout.strip()
    if not new or new == ytdlp_version():
        return True, f"Up to date ({ytdlp_version()})"
    return True, f"Updated to {new}, restart Grab"


def safe_filename(name):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", name).strip(" .")
    return (name or "download")[:150]


SRC_TAG = ".grab-src"


def base_options(ffmpeg, js_runtime, browser=None):
    opts = {"quiet": True, "no_warnings": True, "noprogress": True}
    if js_runtime[0]:
        opts["js_runtimes"] = {js_runtime[0]: {"path": js_runtime[1]}}
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
    if browser and browser != "No login":
        opts["cookiesfrombrowser"] = (browser.lower(),)
    return opts


def build_ydl_options(mode, quality, folder, ffmpeg, js_runtime, playlist=False, browser=None,
                      filename=None, extras=True):
    folder = folder.replace("%", "%%")  # % is special in yt-dlp templates
    # temp name so the mp3 can't overwrite an existing file
    tag = SRC_TAG if mode == AUDIO and ffmpeg else ""
    if filename:
        template = os.path.join(folder, safe_filename(filename).replace("%", "%%") + f"{tag}.%(ext)s")
    elif playlist:
        template = os.path.join(folder, "%(playlist_title).80B", f"%(playlist_index)03d - %(title).120B{tag}.%(ext)s")
    else:
        template = os.path.join(folder, f"%(title).150B{tag}.%(ext)s")

    opts = base_options(ffmpeg, js_runtime, browser)
    opts.update({
        "outtmpl": template,
        "noplaylist": not playlist,
        "windowsfilenames": True,
    })
    if playlist:
        opts["ignoreerrors"] = "only_download"

    if mode == AUDIO:
        if ffmpeg:
            opts["format"] = "ba/b"
            opts["postprocessors"] = [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3",
                 "preferredquality": str(AUDIO_QUALITIES.get(quality, 320))},
            ]
            if extras:
                opts["writethumbnail"] = True
                opts["postprocessors"] = [
                    {"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"},
                    *opts["postprocessors"],
                    {"key": "FFmpegMetadata"},
                    {"key": "EmbedThumbnail"},
                ]
        else:
            opts["format"] = "ba[ext=m4a]/ba/b"  # no ffmpeg, keep original audio
    else:
        if ffmpeg:
            height = TIER_HEIGHT.get(quality)
            opts["format"] = "bv*+ba/b"
            # h264/aac so it plays everywhere
            opts["format_sort"] = [f"res:{height}" if height else "res", "fps", "vcodec:h264", "acodec:aac"]
            opts["merge_output_format"] = "mp4"
            if extras:
                opts["postprocessors"] = [{"key": "FFmpegMetadata"}]
        else:
            opts["format"] = "b[ext=mp4]/b"  # no ffmpeg = single file formats only
    return opts


def _short_side(f):
    w, h = f.get("width"), f.get("height")
    return min(w, h) if w and h else h


def _stream_size(f, duration):
    size = f.get("filesize") or f.get("filesize_approx")
    if not size and f.get("tbr") and duration:
        size = f["tbr"] * 125 * duration  # kbit/s -> bytes
    return size or 0


def _codec_name(vcodec):
    vcodec = (vcodec or "").lower()
    for prefix, name in (("avc", "H.264"), ("h264", "H.264"), ("vp09", "VP9"), ("vp9", "VP9"),
                         ("av01", "AV1"), ("hev", "HEVC"), ("hvc", "HEVC"), ("h265", "HEVC")):
        if vcodec.startswith(prefix):
            return name
    return None


def video_tiers(info):
    formats = info.get("formats") or []
    duration = info.get("duration")
    videos = [f for f in formats if f.get("vcodec") != "none" and _short_side(f)]
    if not videos:
        return []
    audios = [f for f in formats if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")]
    audio = max(audios, key=lambda f: ("mp4a" in (f.get("acodec") or ""), f.get("abr") or f.get("tbr") or 0),
                default=None)

    def rank(f):
        return (_short_side(f), f.get("fps") or 0, _codec_name(f.get("vcodec")) == "H.264",
                bool(f.get("filesize") or f.get("filesize_approx")),
                (f.get("protocol") or "https") in ("https", "http"), f.get("tbr") or 0)

    sides = [_short_side(f) for f in videos]
    tiers = []
    for i, (cap, label) in enumerate(TIERS):
        lower = TIERS[i + 1][0] if i + 1 < len(TIERS) else 0
        top = i == 0
        if not any(lower < s <= cap or (top and s > cap) for s in sides):
            continue
        pick = max((f for f in videos if top or _short_side(f) <= cap), key=rank)
        size = _stream_size(pick, duration)
        if not _has_audio(pick) and audio:
            size += _stream_size(audio, duration)
        tiers.append({"label": label, "size": size or None, "codec": _codec_name(pick.get("vcodec"))})

    big = [t for t in tiers if TIER_HEIGHT[t["label"]] >= 360]
    return (big or tiers[:1])[:6]


def _has_audio(f):
    return f.get("acodec") not in (None, "none")


def audio_size(duration, quality):
    if not duration:
        return None
    return duration * AUDIO_QUALITIES.get(quality, 130) * 125


def describe(info, site):
    # what the little label says, and the grey text under the title
    kind, duration = info["_kind"], info.get("duration")
    if kind == "video":
        views = human_count(info.get("view_count"))
        text = human_time(duration) if duration else ("Live" if info.get("is_live") else "Video")
        meta = [info.get("channel") or info.get("uploader"), f"{views} views" if views else None,
                human_date(info.get("upload_date"))]
    elif kind == "playlist":
        text, meta = f"Playlist · {info['_count']} videos", [info.get("uploader") or info.get("channel")]
    elif kind == "spotify_track":
        text, match = f"Song · {human_time(duration)}" if duration else "Song", info["_match"]
        found = f"YouTube: {match.get('title')}"
        if match.get("duration"):
            found += f" ({human_time(match['duration'])})"
        meta = [info["_spotify"].get("artist"), found]
    else:
        coll = info["_spotify"]
        text, meta = f"{coll['kind'].title()} · {len(coll['tracks'])} songs", [coll.get("owner")]
    return text, "  ·  ".join(m for m in meta if m)


def audio_only(info, site):
    return bool(PLATFORMS[site].get("audio_only") or info["_kind"].startswith("spotify"))


def qualities(info, mode, settings):
    # the choices, and which one to start on
    if mode == AUDIO:
        saved = settings["audio_quality"]
        return AUDIO_CHOICES, saved if saved in AUDIO_CHOICES else AUDIO_CHOICES[0]
    values = [t["label"] for t in info.get("_tiers") or []]
    if values:
        return values, pick_tier(values, settings["video_quality"])
    return GENERIC_TIERS, settings["video_quality"] if settings["video_quality"] in GENERIC_TIERS else "Best"


def size_text(info, mode, quality, ffmpeg=True):
    kind, text = info["_kind"], SOUND if mode == AUDIO else "MP4"
    if kind in ("playlist", "spotify_list"):
        count = info.get("_count") or len((info.get("_spotify") or {}).get("tracks") or [])
        noun = "songs" if kind == "spotify_list" else ("files" if mode == AUDIO else "videos")
        text += f" · {count} {noun}"
    elif mode == AUDIO:
        size = audio_size(info.get("duration"), quality)
        text += f" · about {human_size(size)}" if size else ""
    else:
        tier = next((t for t in info.get("_tiers") or [] if t["label"] == quality), None)
        if tier and tier["size"]:
            text += f" · about {human_size(tier['size'])}"
        if tier and tier["codec"] and tier["codec"] != "H.264":
            text += f" · {tier['codec']}"
    return text if ffmpeg else text + " · no ffmpeg, lower quality"


def make_job(events, url, site, info, thumb, mode, quality, folder, ffmpeg, js_runtime, browser=None):
    kind = info["_kind"]
    about = dict(title=info.get("title") or "Untitled", site=site, thumb=thumb, key=(url, mode, quality))
    fmt = f"{SOUND} · {quality}" if mode == AUDIO else f"MP4 · {quality}"
    if kind == "spotify_track":
        meta = info["_spotify"]
        name = f"{meta['artist']} - {meta['title']}" if meta.get("artist") else meta["title"]
        opts = build_ydl_options(AUDIO, quality, folder, ffmpeg, js_runtime, filename=name, extras=False)
        job = SpotifySongJob(events, meta, info["_yt_url"], opts, label=fmt, **{**about, "title": name})
    elif kind == "spotify_list":
        coll = info["_spotify"]
        job = SpotifyListJob(events, coll, quality, folder, ffmpeg, js_runtime,
                             label=f"{coll['kind'].title()} · {fmt}", **about)
        job.noun = "Song"
    else:
        playlist = kind == "playlist"
        opts = build_ydl_options(mode, quality, folder, ffmpeg, js_runtime, playlist=playlist, browser=browser)
        job = YtdlpJob(events, url, opts, label=f"Playlist · {fmt}" if playlist else fmt, **about)
        job.noun = "Video" if mode == VIDEO else "Item"
    return job


def pick_tier(labels, preferred):
    if not labels:
        return None
    if preferred in labels:
        return preferred
    if preferred == "Best" or preferred not in TIER_HEIGHT:
        return labels[0]
    want = TIER_HEIGHT[preferred]
    for label in labels:
        if TIER_HEIGHT.get(label, 0) <= want:
            return label
    return labels[-1]


def _open_image(data):
    if not data:
        return None
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
        return img
    except Exception:
        return None


def load_thumbnail(info):
    url = info.get("thumbnail")
    if not url and info.get("thumbnails"):
        url = info["thumbnails"][-1].get("url")
    if not url:
        for entry in info.get("entries") or []:
            if entry and (entry.get("thumbnails") or entry.get("thumbnail")):
                return load_thumbnail(entry)
        return None
    return _open_image(http_get(url, binary=True)[0])


def look_up(url, site, browser, ffmpeg, js_runtime):
    if site == "spotify":
        kind, item_id = spotify.parse_link(url)
        if kind == "track":
            meta = spotify.lookup_track(item_id)
            yt_url, match = spotify.find_on_youtube(meta, js_runtime)
            info = {"_kind": "spotify_track", "_spotify": meta, "_yt_url": yt_url, "_match": match,
                    "title": meta["title"], "duration": meta["duration"]}
            return info, _open_image(meta.get("cover"))
        collection = spotify.lookup_collection(kind, item_id)
        info = {"_kind": "spotify_list", "_spotify": collection, "title": collection["name"]}
        return info, _open_image(collection.get("cover"))

    opts = base_options(ffmpeg, js_runtime, browser)
    opts.update({
        "noplaylist": True,
        "extract_flat": "in_playlist",
        "logger": QuietLogger(),
    })
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    if info.get("_type") == "playlist":
        info["_kind"] = "playlist"
        info["_count"] = info.get("playlist_count") or len(info.get("entries") or [])
    else:
        info["_kind"] = "video"
        info["_tiers"] = video_tiers(info)
    try:
        thumb = load_thumbnail(info)
    except Exception:
        thumb = None
    return info, thumb


ANSI = re.compile(r"\x1b\[[0-9;]*m")


def explain_error(err, js_runtime):
    if isinstance(err, LookupError):
        return str(err), False
    msg = ANSI.sub("", str(err)).replace("ERROR: ", "").strip()
    msg = re.sub(r"^\[[\w:]+\] [\w-]+: ", "", msg)  # strip "[youtube] id: "
    low = msg.lower()
    if "unsupported url" in low:
        return "Not a supported link.", False
    if "confirm your age" in low or "age-restricted" in low or "age restricted" in low:
        return "Age-restricted, needs a login.", True
    if "not a bot" in low or "sign in to confirm" in low:
        return "YouTube wants a bot check, try again later.", False
    if not js_runtime[0] and ("format is not available" in low or "no video formats" in low
                              or "challenge" in low or "javascript" in low):
        return "YouTube needs Deno. Get it from deno.com, then restart Grab.", False
    if "format is not available" in low:
        return "No usable format. Try updating yt-dlp in Settings.", False
    if "private video" in low:
        return "Private video.", True
    if "could not copy" in low and "cookie" in low:
        return "Couldn't read the browser cookies. Close the browser and retry.", True
    if "dpapi" in low or "app-bound" in low or ("decrypt" in low and "cookie" in low):
        return "That browser locks its cookies, use Firefox.", True
    if any(s in low for s in ("login required", "log in", "logged-in", "empty media response",
                              "rate-limit", "cookies", "authentication")):
        return "Needs a login. Pick a browser you're logged in with.", True
    if "http error 404" in low:
        return "404, check the link.", False
    if "http error 403" in low:
        return "403 forbidden. Try later or update yt-dlp.", False
    if "unable to download webpage" in low or "getaddrinfo" in low or "timed out" in low:
        return "Couldn't reach the site.", False
    if "no space left" in low:
        return "Disk full.", False
    if "permission denied" in low:
        return "Can't write to that folder.", False
    first_line = msg.splitlines()[0] if msg else "Something went wrong."
    return first_line[:180], False


def human_size(n):
    if not n:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def human_time(seconds):
    if seconds is None:
        return "?"
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def human_count(n):
    if n is None:
        return None
    for limit, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if n >= limit:
            return f"{n / limit:.1f}".rstrip("0").rstrip(".") + suffix
    return str(n)


def human_date(yyyymmdd):
    try:
        return dt.datetime.strptime(yyyymmdd, "%Y%m%d").strftime("%b %Y")
    except (TypeError, ValueError):
        return None


def human_when(iso):
    try:
        when = dt.datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    days = (dt.date.today() - when.date()).days
    if days == 0:
        return "today " + when.strftime("%H:%M")
    if days == 1:
        return "yesterday"
    if days < 7:
        return when.strftime("%A")
    return f"{when.strftime('%b')} {when.day}" + (f", {when.year}" if when.year != dt.date.today().year else "")


def short_path(path, limit=46):
    path = str(path)
    return path if len(path) <= limit else "…" + path[-(limit - 1):]


def reveal(path, folder=None):
    try:
        is_file = bool(path) and os.path.isfile(path)
        target = path if is_file else (path if path and os.path.isdir(path) else folder)
        if sys.platform == "win32":
            if is_file:
                subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
            elif target:
                os.startfile(target)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path] if is_file else ["open", target])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path) if is_file else target])
    except Exception:
        pass


def open_file(path):
    try:
        if sys.platform == "win32":
            os.startfile(path)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])
    except Exception:
        pass


def load_settings():
    settings = {
        "folder": str(Path.home() / "Downloads"),
        "mode": VIDEO,
        "video_quality": "Best",
        "audio_quality": "320 kbps",
        "browser": BROWSERS[0],
        "parallel": 2,
        "watch_clipboard": True,
    }
    try:
        settings.update(json.loads(SETTINGS_FILE.read_text("utf-8")))
    except Exception:
        pass
    if not os.path.isdir(settings["folder"]):
        settings["folder"] = str(Path.home())
    if settings["mode"] not in MODES:
        settings["mode"] = VIDEO
    if settings["video_quality"] not in ["Best", *TIER_HEIGHT]:
        settings["video_quality"] = "Best"
    if settings["audio_quality"] not in AUDIO_QUALITIES:
        settings["audio_quality"] = "320 kbps"
    if settings["browser"] not in BROWSERS:
        settings["browser"] = BROWSERS[0]
    if settings["parallel"] not in (1, 2, 3):
        settings["parallel"] = 2
    settings["watch_clipboard"] = bool(settings["watch_clipboard"])
    return settings


def _write_json(path, data):
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), "utf-8")
        os.replace(tmp, path)
    except Exception:
        pass


def save_settings(settings):
    _write_json(SETTINGS_FILE, settings)


def load_history():
    try:
        items = json.loads(HISTORY_FILE.read_text("utf-8"))
        return [i for i in items if isinstance(i, dict) and i.get("id") and i.get("title")]
    except Exception:
        return []


def save_history(items):
    _write_json(HISTORY_FILE, items[:HISTORY_LIMIT])


def _clean_name(path):
    if not path or SRC_TAG not in os.path.basename(path) or not os.path.exists(path):
        return path
    folder, name = os.path.split(path)
    stem, ext = os.path.splitext(name.replace(SRC_TAG, ""))
    target, n = os.path.join(folder, stem + ext), 2
    while os.path.exists(target):
        target, n = os.path.join(folder, f"{stem} ({n}){ext}"), n + 1
    os.replace(path, target)
    return target


class _Run:
    INTERMEDIATE = re.compile(r"\.f[\w-]+\.\w+$")
    STAGES = {
        "Merger": "Merging...",
        "ExtractAudio": "Converting...",
        "EmbedThumbnail": "Adding cover...",
        "Metadata": "Tagging...",
    }

    def __init__(self, job, lo, hi, item):
        self.job, self.lo, self.hi, self.item = job, lo, hi, item
        self.final_path = None
        self.saved = []

    def progress(self, d):
        job = self.job
        job.check_cancel()
        info = d.get("info_dict") or {}
        if d.get("tmpfilename"):
            job.leftovers.add(d["tmpfilename"])
        if d["status"] == "finished" and d.get("filename") and self.INTERMEDIATE.search(d["filename"]):
            job.leftovers.add(d["filename"])
        if d["status"] != "downloading":
            return
        now = time.monotonic()
        if now - job.last_emit < 0.15:  # throttle
            return
        job.last_emit = now

        done = d.get("downloaded_bytes") or 0
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        frac = done / total if total else None

        # video + audio come as 2 streams, blend into one bar
        streams = info.get("requested_formats") or []
        if len(streams) > 1 and frac is not None:
            ids = [s.get("format_id") for s in streams]
            index = ids.index(info.get("format_id")) if info.get("format_id") in ids else 0
            sizes = [s.get("filesize") or s.get("filesize_approx") or 0 for s in streams]
            if all(sizes):
                frac = (sum(sizes[:index]) + frac * sizes[index]) / sum(sizes)
            else:
                frac = (index + frac) / len(streams)

        item = self.item
        index, count = info.get("playlist_index"), info.get("n_entries") or info.get("playlist_count")
        if item is None and index and count:
            item = (index, count)
            if frac is not None:
                frac = min(1.0, ((index - 1) + frac) / count)

        job.emit("progress", {
            "frac": self.lo + (self.hi - self.lo) * frac if frac is not None else None,
            "speed": d.get("speed"),
            "eta": d.get("eta") if not item else None,
            "item": item,
        })

    def postprocess(self, d):
        name = d.get("postprocessor", "")
        if d["status"] == "started":
            label = self.STAGES.get(name)
            if label:
                self.job.emit("stage", {"text": label, "item": self.item})
        elif d["status"] == "finished":
            path = (d.get("info_dict") or {}).get("filepath")
            if path:
                self.final_path = path
                if name == "MoveFiles":
                    self.saved.append(path)


class Job:
    # events: ("job", id, kind, data). kind = progress/stage/done/cancelled/error. ui owns state

    noun = "Item"
    _ids = itertools.count(1)

    def __init__(self, events, *, title, label, site, thumb=None, key=None):
        self.id = next(Job._ids)
        self.events = events
        self.title, self.label, self.site = title, label, site
        self.thumb = thumb
        self.key = key  # for the duplicate check
        self.state = "queued"
        self.error = None
        self.cancel = threading.Event()
        self.files = []
        self.failed = 0
        self.leftovers = set()
        self.last_emit = 0.0
        self.history_id = None

    def start(self):
        self.state = "running"
        threading.Thread(target=self._main, daemon=True).start()

    def clone(self):
        new = copy.copy(self)
        new.id = next(Job._ids)
        new.state, new.error, new.failed, new.history_id = "queued", None, 0, None
        new.cancel, new.files, new.leftovers, new.last_emit = threading.Event(), [], set(), 0.0
        return new

    def emit(self, kind, data=None):
        self.events.put(("job", self.id, kind, data))

    def check_cancel(self):
        if self.cancel.is_set():
            raise DownloadCancelled("Cancelled")

    def work(self):
        raise NotImplementedError

    def _main(self):
        try:
            self.work()
            self.emit("done", {"files": [f for f in self.files if f], "failed": self.failed})
        except DownloadCancelled:
            for path in self.leftovers:
                try:
                    if os.path.exists(path):
                        os.remove(path)
                except OSError:
                    pass
            self.emit("cancelled")
        except Exception as e:
            self.emit("error", e)

    def download(self, url, opts, lo=0.0, hi=1.0, item=None):
        run = _Run(self, lo, hi, item)
        logger = QuietLogger()
        full = dict(opts, logger=logger, progress_hooks=[run.progress], postprocessor_hooks=[run.postprocess])
        with yt_dlp.YoutubeDL(full) as ydl:
            info = ydl.extract_info(url, download=True)
        if not run.saved and not run.final_path and info:
            downloads = info.get("requested_downloads") or [{}]
            run.final_path = downloads[0].get("filepath")
        files = [_clean_name(p) for p in (run.saved or [run.final_path]) if p]
        failed = len(logger.errors) if opts.get("ignoreerrors") else 0
        if not files and logger.errors:
            raise RuntimeError(logger.errors[0])
        return files, failed


class YtdlpJob(Job):
    def __init__(self, events, url, opts, **kw):
        super().__init__(events, **kw)
        self.url, self.opts = url, opts

    def work(self):
        self.files, self.failed = self.download(self.url, self.opts)


class SpotifySongJob(Job):
    def __init__(self, events, meta, yt_url, opts, **kw):
        super().__init__(events, **kw)
        self.meta, self.yt_url, self.opts = meta, yt_url, opts

    def work(self):
        self.files, _ = self.download(self.yt_url, self.opts)
        if self.files:
            self.emit("stage", {"text": "Tagging..."})
            try:
                spotify.tag_mp3(self.files[0], self.meta)
            except Exception:
                pass


class SpotifyListJob(Job):
    def __init__(self, events, collection, quality, folder, ffmpeg, js_runtime, **kw):
        super().__init__(events, **kw)
        self.collection, self.quality, self.folder = collection, quality, folder
        self.ffmpeg, self.js_runtime = ffmpeg, js_runtime

    def work(self):
        coll = self.collection
        folder = os.path.join(self.folder, safe_filename(coll["name"]))
        is_album = coll["kind"] == "album"
        tracks = coll["tracks"]
        n, last_error = len(tracks), None
        for i, track in enumerate(tracks):
            self.check_cancel()
            item = (i + 1, n)
            self.emit("stage", {"text": "Searching YouTube...", "item": item, "frac": i / n})
            try:
                fallback = {k: track[k] for k in ("title", "artist", "duration")}
                meta = spotify.lookup_track(track["id"], fallback=fallback)
                if not meta.get("cover"):
                    meta["cover"] = coll.get("cover")
                yt_url, _ = spotify.find_on_youtube(meta, self.js_runtime)
                self.check_cancel()
                name = f"{meta['artist']} - {meta['title']}" if meta.get("artist") else meta["title"]
                opts = build_ydl_options(AUDIO, self.quality, folder, self.ffmpeg, self.js_runtime,
                                         filename=f"{i + 1:02d} - {name}", extras=False)
                files, _ = self.download(yt_url, opts, lo=i / n, hi=(i + 1) / n, item=item)
                for path in files:
                    try:
                        spotify.tag_mp3(path, meta, album=coll["name"] if is_album else None,
                                        track_number=i + 1 if is_album else None)
                    except Exception:
                        pass
                self.files += files
            except DownloadCancelled:
                raise
            except Exception as e:
                self.failed += 1
                last_error = e
        if not self.files:
            raise last_error or RuntimeError("No songs downloaded.")
