# spotify audio is drm'd, so: read the song info from spotify, find it on youtube, tag the mp3

import html as html_lib
import json
import re
import urllib.parse
import urllib.request

import yt_dlp

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

SPOTIFY_ID = re.compile(r"(?:spotify\.com/(?:intl-[\w-]+/)?(?:embed/)?|spotify:)"
                        r"(track|album|playlist|episode|show|artist)[/:]([A-Za-z0-9]{10,})")


def http_get(url, binary=False, timeout=12):
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data, final_url = response.read(), response.geturl()
    return (data if binary else data.decode("utf-8", "replace")), final_url


class QuietLogger:
    def __init__(self):
        self.errors = []

    def debug(self, msg):
        pass

    info = warning = debug

    def error(self, msg):
        self.errors.append(msg)


def parse_link(url):
    match = SPOTIFY_ID.search(url)
    if not match:
        page, final_url = http_get(url)
        match = SPOTIFY_ID.search(final_url) or SPOTIFY_ID.search(page)
    if not match:
        raise LookupError("Not a Spotify link.")
    kind, item_id = match.groups()
    if kind not in ("track", "album", "playlist"):
        raise LookupError("Only songs, albums and playlists.")
    return kind, item_id


def _next_data(page):
    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    return json.loads(match.group(1)) if match else None


def _find_entity(node, need_tracks=False):
    if isinstance(node, dict):
        if need_tracks:
            if isinstance(node.get("trackList"), list) and (node.get("name") or node.get("title")):
                return node
        elif (node.get("name") or node.get("title")) and isinstance(node.get("artists"), list):
            return node
        children = node.values()
    elif isinstance(node, list):
        children = node
    else:
        return None
    for child in children:
        found = _find_entity(child, need_tracks)
        if found:
            return found
    return None


def _largest_image(entity):
    images = (entity.get("coverArt") or {}).get("sources") or (entity.get("visualIdentity") or {}).get("image") or []
    images = [i for i in images if isinstance(i, dict) and i.get("url")]
    if not images:
        return None
    return max(images, key=lambda i: i.get("width") or i.get("maxWidth") or 0)["url"]


def _ms_to_s(duration):
    if isinstance(duration, (int, float)) and duration:
        return duration / 1000 if duration > 10000 else duration
    return None


def _track_from_embed(track_id, meta):
    page, _ = http_get(f"https://open.spotify.com/embed/track/{track_id}")
    data = _next_data(page)
    entity = _find_entity(data) if data else None
    if not entity:
        return
    meta["title"] = meta["title"] or entity.get("name") or entity.get("title")
    artists = [a.get("name") for a in entity.get("artists") or [] if isinstance(a, dict) and a.get("name")]
    meta["artist"] = meta["artist"] or ", ".join(artists) or entity.get("subtitle")
    meta["duration"] = meta["duration"] or _ms_to_s(entity.get("duration"))
    meta["cover_url"] = meta["cover_url"] or _largest_image(entity)


def _track_from_page(track_id, meta):
    page, _ = http_get(f"https://open.spotify.com/track/{track_id}")
    tags = {}
    for tag in re.findall(r"<meta\s[^>]*>", page):
        attrs = dict(re.findall(r'([\w:-]+)="([^"]*)"', tag))
        key = attrs.get("property") or attrs.get("name")
        if key and "content" in attrs:
            tags.setdefault(key, html_lib.unescape(attrs["content"]))
    title = re.search(r"<title>(.*?)</title>", page, re.S)
    found = re.match(r"(.+?) - song(?: and lyrics)? by (.+?) \| Spotify",
                     html_lib.unescape(title.group(1)).strip()) if title else None
    if found:
        meta["title"] = meta["title"] or found.group(1)
        meta["artist"] = meta["artist"] or found.group(2)
    meta["title"] = meta["title"] or tags.get("og:title")
    meta["artist"] = meta["artist"] or tags.get("music:musician_description")
    if not meta["duration"] and (tags.get("music:duration") or "").isdigit():
        meta["duration"] = int(tags["music:duration"])
    meta["cover_url"] = meta["cover_url"] or tags.get("og:image")


def _track_from_oembed(track_id, meta):
    link = urllib.parse.quote(f"https://open.spotify.com/track/{track_id}", safe="")
    data = json.loads(http_get(f"https://open.spotify.com/oembed?url={link}")[0])
    meta["title"] = meta["title"] or data.get("title")
    meta["cover_url"] = meta["cover_url"] or data.get("thumbnail_url")


def lookup_track(track_id, fallback=None):
    meta = {"id": track_id, "title": None, "artist": None, "duration": None, "cover_url": None, "cover": None}
    for source in (_track_from_embed, _track_from_page, _track_from_oembed):
        try:
            source(track_id, meta)
        except Exception:
            pass
        if meta["title"] and meta["artist"] and meta["cover_url"]:
            break
    for key, value in (fallback or {}).items():
        if not meta.get(key):
            meta[key] = value
    if not meta["title"]:
        raise LookupError("Couldn't load that song.")
    if meta["cover_url"] and not meta["cover"]:
        try:
            meta["cover"] = http_get(meta["cover_url"], binary=True)[0]
        except Exception:
            pass
    return meta


def lookup_collection(kind, item_id):
    page, _ = http_get(f"https://open.spotify.com/embed/{kind}/{item_id}")
    data = _next_data(page)
    entity = _find_entity(data, need_tracks=True) if data else None
    if not entity:
        raise LookupError(f"Couldn't load that {kind}, is it public?")
    tracks = []
    for item in entity.get("trackList") or []:
        uri = item.get("uri") or ""
        if not uri.startswith("spotify:track:") or item.get("isPlayable") is False:
            continue
        tracks.append({
            "id": uri.rsplit(":", 1)[-1],
            "title": html_lib.unescape(item.get("title") or ""),
            "artist": html_lib.unescape(item.get("subtitle") or "").replace(" ", " "),
            "duration": _ms_to_s(item.get("duration")),
        })
    if not tracks:
        raise LookupError(f"No songs found in that {kind}.")
    collection = {
        "kind": kind,
        "id": item_id,
        "name": html_lib.unescape(entity.get("name") or entity.get("title") or kind.title()),
        "owner": html_lib.unescape(entity.get("subtitle") or ""),
        "cover_url": _largest_image(entity),
        "cover": None,
        "tracks": tracks,
    }
    if collection["cover_url"]:
        try:
            collection["cover"] = http_get(collection["cover_url"], binary=True)[0]
        except Exception:
            pass
    return collection


SKIP_WORDS = ("live", "cover", "remix", "sped up", "slowed", "nightcore", "8d", "karaoke", "instrumental",
              "reaction", "reverb", "bass boosted", "1 hour", "loop", "acoustic", "tutorial")


def _norm(text):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (text or "").lower())).strip()


def match_score(entry, meta):
    title, channel = _norm(entry.get("title")), _norm(entry.get("channel") or entry.get("uploader"))
    wanted = _norm(meta["title"])
    base = _norm(re.split(r" [-(\[]", meta["title"])[0]) or wanted  # "Song (feat. X) - Remastered" -> "song"
    artist = _norm((meta.get("artist") or "").split(",")[0])
    score = 0
    if base and base in title:
        score += 3
    if artist and (artist in title or artist in channel):
        score += 2
    if (entry.get("channel") or entry.get("uploader") or "").lower().endswith(" - topic"):
        score += 3  # official audio uploads
    if "official audio" in title:
        score += 2
    if "official video" in title or "music video" in title:
        score -= 1
    for word in SKIP_WORDS:
        if re.search(rf"\b{word}\b", title) and not re.search(rf"\b{word}\b", wanted):
            score -= 4
    if meta.get("duration") and entry.get("duration"):
        diff = abs(entry["duration"] - meta["duration"])
        score += 4 if diff <= 2 else 2 if diff <= 6 else 0 if diff <= 15 else -3
    return score


def find_on_youtube(meta, js_runtime):
    query = f"{meta['artist']} - {meta['title']}" if meta.get("artist") else meta["title"]
    opts = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist", "logger": QuietLogger()}
    if js_runtime[0]:
        opts["js_runtimes"] = {js_runtime[0]: {"path": js_runtime[1]}}
    with yt_dlp.YoutubeDL(opts) as ydl:
        result = ydl.extract_info(f"ytsearch8:{query}", download=False)
    entries = [e for e in (result or {}).get("entries") or [] if e and e.get("id")]
    if not entries:
        raise LookupError("Not found on YouTube.")
    _, best = max(enumerate(entries), key=lambda pair: (match_score(pair[1], meta), -pair[0]))
    return f"https://www.youtube.com/watch?v={best['id']}", best


def _tag_m4a(path, meta, album, track_number):
    from mutagen.mp4 import MP4, MP4Cover
    song = MP4(path)
    for key, value in (("\xa9nam", meta["title"]), ("\xa9ART", meta.get("artist")), ("\xa9alb", album)):
        if value:
            song[key] = [value]
    if track_number:
        song["trkn"] = [(track_number, 0)]
    if meta.get("cover"):
        png = meta["cover"][:4] == b"\x89PNG"
        song["covr"] = [MP4Cover(meta["cover"], MP4Cover.FORMAT_PNG if png else MP4Cover.FORMAT_JPEG)]
    song.save()


def tag_mp3(path, meta, album=None, track_number=None):
    if path and path.lower().endswith(".m4a"):  # no ffmpeg, so it never became an mp3
        return _tag_m4a(path, meta, album, track_number)
    if not path or not path.lower().endswith(".mp3"):
        return
    from mutagen.id3 import APIC, ID3, TALB, TIT2, TPE1, TRCK, ID3NoHeaderError
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        tags = ID3()
    tags.delall("TIT2")
    tags.add(TIT2(encoding=3, text=meta["title"]))
    if meta.get("artist"):
        tags.delall("TPE1")
        tags.add(TPE1(encoding=3, text=meta["artist"]))
    if album:
        tags.delall("TALB")
        tags.add(TALB(encoding=3, text=album))
    if track_number:
        tags.delall("TRCK")
        tags.add(TRCK(encoding=3, text=str(track_number)))
    if meta.get("cover"):
        tags.delall("APIC")
        mime = "image/png" if meta["cover"][:4] == b"\x89PNG" else "image/jpeg"
        tags.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=meta["cover"]))
    tags.save(path, v2_version=3)
