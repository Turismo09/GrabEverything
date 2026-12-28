# file converter: works out what a file is, lists what it can turn into, converts it

import csv
import html
import io
import json
import os
import re
import shutil
import signal
import subprocess
import tarfile
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

from PIL import Image, ImageOps, ImageSequence

from engine import DownloadCancelled, Job, human_time

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TEMP_TAG = ".grab-tmp"


class ConvertError(Exception):
    pass


class Format(NamedTuple):
    ext: str
    group: str
    name: str
    words: str = ""  # extra things you can search for


FORMATS = [Format(*f) for f in (
    ("mp4", "video", "MPEG-4 video", "h264 iphone android whatsapp"),
    ("mov", "video", "QuickTime video", "apple mac iphone"),
    ("mkv", "video", "Matroska video"),
    ("webm", "video", "WebM video", "vp9 browser discord"),
    ("avi", "video", "AVI video", "xvid divx"),
    ("wmv", "video", "Windows Media video", "windows"),
    ("m4v", "video", "iTunes video", "apple"),
    ("mpg", "video", "MPEG-2 video", "mpeg dvd"),
    ("vob", "video", "DVD video", "dvd"),
    ("ts", "video", "MPEG transport stream", "mpegts broadcast"),
    ("m2ts", "video", "Blu-ray video", "mts bluray avchd"),
    ("flv", "video", "Flash video", "flash"),
    ("3gp", "video", "old phone video", "3gpp mobile"),
    ("ogv", "video", "Ogg video", "theora"),
    ("gif", "image", "GIF animation", "animated meme"),
    ("mp3", "audio", "MP3 audio", "music song"),
    ("m4a", "audio", "AAC audio", "apple music itunes"),
    ("wav", "audio", "WAV audio", "wave lossless uncompressed"),
    ("flac", "audio", "FLAC audio", "lossless"),
    ("ogg", "audio", "Ogg Vorbis audio", "vorbis"),
    ("opus", "audio", "Opus audio", "discord whatsapp voice"),
    ("aac", "audio", "raw AAC audio"),
    ("wma", "audio", "Windows Media audio", "windows"),
    ("aiff", "audio", "AIFF audio", "aif apple lossless"),
    ("m4r", "audio", "iPhone ringtone", "ringtone apple"),
    ("ac3", "audio", "Dolby Digital audio", "dolby"),
    ("mp2", "audio", "MPEG layer 2 audio"),
    ("amr", "audio", "phone voice audio", "voice call"),
    ("wv", "audio", "WavPack audio", "wavpack lossless"),
    ("tta", "audio", "True Audio", "lossless"),
    ("caf", "audio", "Core Audio", "apple"),
    ("au", "audio", "Sun audio"),
    ("jpg", "image", "JPEG picture", "jpeg jfif photo"),
    ("png", "image", "PNG picture", "transparent"),
    ("webp", "image", "WebP picture", "google"),
    ("bmp", "image", "bitmap picture", "bitmap windows"),
    ("tiff", "image", "TIFF picture", "tif scan print"),
    ("ico", "image", "Windows icon", "icon favicon"),
    ("icns", "image", "Mac icon", "icon apple"),
    ("heic", "image", "iPhone photo", "heif iphone apple"),
    ("avif", "image", "AVIF picture", "av1"),
    ("jp2", "image", "JPEG 2000 picture", "jpeg2000 j2k"),
    ("tga", "image", "Targa picture", "targa texture"),
    ("dds", "image", "game texture", "texture directx"),
    ("pcx", "image", "old Paintbrush picture"),
    ("ppm", "image", "PPM picture", "netpbm"),
    ("eps", "image", "EPS picture", "postscript print"),
    ("pdf", "document", "PDF document", "adobe print"),
    ("docx", "document", "Word document", "word office"),
    ("doc", "document", "old Word document", "word office"),
    ("odt", "document", "OpenDocument text", "libreoffice"),
    ("rtf", "document", "rich text", "wordpad"),
    ("txt", "document", "plain text", "text notepad"),
    ("html", "document", "web page", "htm web"),
    ("xlsx", "sheet", "Excel sheet", "excel office spreadsheet"),
    ("xls", "sheet", "old Excel sheet", "excel office spreadsheet"),
    ("ods", "sheet", "OpenDocument sheet", "libreoffice spreadsheet"),
    ("csv", "sheet", "comma separated table", "spreadsheet"),
    ("tsv", "sheet", "tab separated table", "spreadsheet"),
    ("json", "sheet", "JSON data", "data code"),
    ("pptx", "slides", "PowerPoint slides", "powerpoint office presentation"),
    ("ppt", "slides", "old PowerPoint slides", "powerpoint office presentation"),
    ("odp", "slides", "OpenDocument slides", "libreoffice presentation"),
    ("srt", "subtitles", "SubRip subtitles", "captions"),
    ("vtt", "subtitles", "web subtitles", "webvtt captions youtube"),
    ("ass", "subtitles", "styled subtitles", "ssa anime captions"),
    ("ttml", "subtitles", "TTML subtitles", "captions"),
    ("lrc", "subtitles", "song lyrics", "lyrics"),
    ("zip", "archive", "ZIP archive", "compressed"),
    ("tar", "archive", "TAR archive", "linux"),
    ("tar.gz", "archive", "gzipped TAR", "tgz linux compressed"),
    ("tar.bz2", "archive", "bzipped TAR", "tbz linux compressed"),
    ("tar.xz", "archive", "xz TAR", "txz linux compressed"),
)]
BY_EXT = {f.ext: f for f in FORMATS}
ALIASES = {"jpeg": "jpg", "jfif": "jpg", "jpe": "jpg", "tif": "tiff", "htm": "html", "mpeg": "mpg", "mts": "m2ts",
           "aif": "aiff", "aifc": "aiff", "heif": "heic", "hif": "heic", "tgz": "tar.gz", "tbz2": "tar.bz2",
           "txz": "tar.xz", "oga": "ogg", "ssa": "ass", "j2k": "jp2", "apng": "png"}

# what shows before you search, most wanted first
COMMON = {
    "video": "mp4 mov mkv webm avi gif mp3 m4a wav flac wmv ogg",
    "audio": "mp3 wav m4a flac ogg opus aac wma aiff m4r",
    "image": "jpg png webp pdf gif ico bmp tiff avif heic",
    "animation": "mp4 gif webp webm mov png jpg",
    "pdf": "docx jpg png txt html webp tiff rtf",
    "document": "pdf docx txt rtf odt html doc",
    "sheet": "xlsx csv pdf json tsv html ods xls",
    "slides": "pdf pptx jpg png odp ppt",
    "subtitles": "srt vtt ass txt lrc ttml",
    "archive": "zip tar.gz tar tar.xz tar.bz2",
}
KIND_NAMES = {"video": "video", "audio": "audio", "image": "picture", "animation": "animation", "pdf": "",
              "document": "document", "sheet": "table", "slides": "slides", "subtitles": "subtitles",
              "archive": "archive"}

VIDEO = [f.ext for f in FORMATS if f.group == "video"]
AUDIO = [f.ext for f in FORMATS if f.group == "audio"]
IMAGE = [f.ext for f in FORMATS if f.group == "image"]
RAW_PHOTOS = "cr2 cr3 nef arw dng orf rw2 raf pef srw".split()  # pillow only sees the tiny preview in these


class FileInfo:
    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.name = os.path.basename(path)
        self.size = os.path.getsize(path)
        self.kind = None
        self.ext = ""
        self.detail = ""
        self.problem = None  # why it can't be converted
        self.duration = 0
        self.width = self.height = 0
        self.fps = 0.0
        self.vcodec = self.acodec = None
        self.cover = False
        self.clear = False  # has see-through parts
        self.thumb = None

    @property
    def label(self):
        return f"{self.ext.upper()} {KIND_NAMES.get(self.kind, '')}".strip()


# --- what is it

def _run(cmd, timeout=60):
    return subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, timeout=timeout)


def _own_ext(path):
    name = path.lower()
    for double in ("tar.gz", "tar.bz2", "tar.xz"):
        if name.endswith("." + double):
            return double
    ext = os.path.splitext(name)[1].lstrip(".")
    return ALIASES.get(ext, ext)


def _zip_type(path):
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            for marker, kind, ext in (("word/document.xml", "document", "docx"), ("xl/workbook.xml", "sheet", "xlsx"),
                                      ("ppt/presentation.xml", "slides", "pptx")):
                if marker in names:
                    return kind, ext
            if "mimetype" in names:
                mime = z.read("mimetype")[:100].decode("ascii", "ignore")
                for part, kind, ext in ((".text", "document", "odt"), (".spreadsheet", "sheet", "ods"),
                                        (".presentation", "slides", "odp")):
                    if "opendocument" + part in mime:
                        return kind, ext
                if "epub" in mime:
                    return None, "epub"
    except (zipfile.BadZipFile, OSError, NotImplementedError):
        return None, "zip"
    return "archive", "zip"


def read_text(path, limit=None):
    with open(path, "rb") as f:
        raw = f.read(limit) if limit else f.read()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        if limit and e.start > len(raw) - 4:  # just cut a character in half
            return raw.decode("utf-8-sig", "ignore")
        return raw.decode("cp1252", "replace")


def _text_type(path, own):
    text = read_text(path, 20000)
    start = text.lstrip()[:2000].lower()
    if "<svg" in start:
        return "image", "svg"
    if start.startswith("webvtt"):
        return "subtitles", "vtt"
    if "[script info]" in start:
        return "subtitles", "ass"
    if re.search(r"\d\d:\d\d:\d\d,\d{3} --> ", text):
        return "subtitles", "srt"
    if own == "lrc" and re.search(r"^\[\d+:\d+", text, re.M):
        return "subtitles", "lrc"
    if own in ("csv", "tsv"):
        return "sheet", own
    if own == "json":
        return "sheet", "json"
    if "http://www.w3.org/ns/ttml" in start:
        return None, "ttml"
    if start.startswith(("<!doctype html", "<html")) or own == "html":
        return "document", "html"
    return "document", "txt"


def _probe_media(info, ffmpeg):
    if not ffmpeg:
        return False
    out = _run([ffmpeg, "-hide_banner", "-protocol_whitelist", "file", "-i", info.path]).stderr
    out = out.decode("utf-8", "replace")
    m = re.search(r"Input #0, ([^\n]+?), from", out)
    if not m:
        return False
    families = m.group(1).split(",")
    if families[0].endswith("_pipe") or families[0] in ("image2", "tty"):
        return False
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", out)
    if m:
        info.duration = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    for line in re.findall(r"Stream #0:\d+.*", out.split("At least one output")[0]):
        m = re.search(r"(Video|Audio): (\w+)", line)
        if not m:
            continue
        if m[1] == "Audio":
            info.acodec = info.acodec or m[2]
        elif "attached pic" in line:
            info.cover = True
        elif not info.vcodec:
            info.vcodec = m[2]
            size = re.search(r", (\d{2,5})x(\d{2,5})", line)
            if size:
                info.width, info.height = int(size[1]), int(size[2])
                turned = re.search(r"rotation of (-?\d+)", out)  # phones film sideways
                if turned and abs(int(turned[1])) % 180 in (89, 90, 91):
                    info.width, info.height = info.height, info.width
            fps = re.search(r"([\d.]+) fps", line)
            info.fps = float(fps[1]) if fps else 0.0
    if not info.vcodec and not info.acodec:
        return False
    info.kind = "video" if info.vcodec else "audio"
    own = _own_ext(info.path)
    names = {"matroska": "mkv", "mov": "mp4" if info.vcodec else "m4a", "asf": "wmv" if info.vcodec else "wma",
             "mpegts": "ts", "mpeg": "mpg"}
    real = names.get(families[0], families[0])
    same = {"mkv": {"mkv", "webm", "mka"}, "mp4": {"mp4", "mov", "m4v", "3gp"}, "m4a": {"m4a", "m4r", "m4b", "mp4"},
            "ogg": {"ogg", "opus", "ogv"}, "ts": {"ts", "m2ts"}, "mpg": {"mpg", "vob"}}
    info.ext = own if own in same.get(real, {real}) else real
    if info.acodec == "mp2" and info.ext == "mp3":
        info.ext = "mp2"
    bits = [f"{info.width}x{info.height}"] if info.width else []
    if info.duration:
        bits.append(human_time(info.duration))
    info.detail = " · ".join(bits)
    return True


def _open_image(path):
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    return Image.open(path)


def _svg_image(path):
    try:
        import resvg_py
    except ImportError:
        raise ConvertError("SVG support isn't installed.")
    # at least 1024 wide, small svg icons would come out tiny
    data = bytes(resvg_py.svg_to_bytes(svg_string=read_text(path), width=1024))
    return Image.open(io.BytesIO(data))


def _on_white(img):
    img.thumbnail((640, 640))
    return Image.alpha_composite(Image.new("RGBA", img.size, "white"), img).convert("RGB")


def _probe_image(info):
    if _own_ext(info.path) in RAW_PHOTOS:
        info.ext, info.problem = _own_ext(info.path), "RAW camera photos aren't supported."
        return True
    try:
        with _open_image(info.path) as img:
            ext = {"JPEG": "jpg", "MPO": "jpg", "TIFF": "tiff", "JPEG2000": "jp2", "HEIF": "heic"}.get(
                img.format, (img.format or "").lower())
            info.width, info.height = img.size
            animated = getattr(img, "n_frames", 1) > 1 and ext in ("gif", "webp", "png", "avif")
            thumb = ImageOps.exif_transpose(img).convert("RGBA")
            info.clear = thumb.getchannel("A").getextrema()[0] < 255
            info.thumb = _on_white(thumb)
    except Exception:
        return False
    info.kind, info.ext = "animation" if animated else "image", ext
    info.detail = f"{info.width}x{info.height}"
    return True


pdf_lock = threading.Lock()  # pdfium can't do two things at once


def _open_pdf(path):
    try:
        import pypdfium2
    except ImportError:
        raise ConvertError("PDFs only work on a computer.")
    try:
        return pypdfium2.PdfDocument(path)
    except pypdfium2.PdfiumError as e:
        if "password" in str(e).lower():
            raise ConvertError("This PDF has a password.")
        raise ConvertError("This PDF is damaged.")


def _probe_pdf(info):
    info.kind, info.ext = "pdf", "pdf"
    try:
        with pdf_lock:
            pdf = _open_pdf(info.path)
            try:
                pages = len(pdf)
                info.thumb = pdf[0].render(scale=1).to_pil().convert("RGB") if pages else None
            finally:
                pdf.close()
        info.detail = f"{pages} page{'s' if pages != 1 else ''}"
    except ConvertError as e:
        info.problem = str(e)


def detect(path, ffmpeg, frame=True):
    # goes by what's inside the file, the name can lie
    info = FileInfo(path)
    own = _own_ext(path)
    with open(path, "rb") as f:
        head = f.read(4096)
    if not head:
        info.ext, info.problem = own, "The file is empty."
        return info
    if b"%PDF-" in head[:1024]:
        _probe_pdf(info)
    elif head[:4] == b"PK\x03\x04":
        info.kind, info.ext = _zip_type(path)
    elif head[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":  # old office files
        kinds = {"doc": "document", "xls": "sheet", "ppt": "slides"}
        info.ext, info.kind = own, kinds.get(own)
        raw = Path(path).read_bytes()
        # new files keep an EncryptedPackage inside, old powerpoints have a marker
        if "EncryptedPackage".encode("utf-16-le") in raw or b"\x14\0\0\0\xdf\xc4\xd1\xf3" in raw:
            info.kind, info.problem = None, "This file has a password."
    elif head[:5] == b"{\\rtf":
        info.kind, info.ext = "document", "rtf"
    elif head[:2] == b"\x1f\x8b" or head[:3] == b"BZh" or head[:6] == b"\xfd7zXZ\x00" or head[257:262] == b"ustar":
        info.ext = own
        if tarfile.is_tarfile(path):
            packed = {b"\x1f\x8b": "tar.gz", b"BZ": "tar.bz2", b"\xfd7": "tar.xz"}
            info.kind, info.ext = "archive", packed.get(head[:2], "tar")
    elif head[:6] == b"7z\xbc\xaf\x27\x1c" or head[:4] == b"Rar!":
        info.ext, info.problem = own, "7z and RAR archives aren't supported."
    elif head[:4] in (b"%!PS", b"\xc5\xd0\xd3\xc6"):
        info.ext, info.problem = "eps", "Grab can make EPS files but can't open them."
    elif head[:2] == b"MZ":
        info.ext, info.problem = own, "That's a program, it can't be converted."
    elif b"\x00" not in head or head[:2] in (b"\xff\xfe", b"\xfe\xff"):
        if not _probe_image(info) and not (own in VIDEO + AUDIO and _probe_media(info, ffmpeg)):
            info.kind, info.ext = _text_type(path, own)
            if info.ext == "svg":
                try:
                    info.thumb = _on_white(_svg_image(path).convert("RGBA"))
                except Exception:
                    info.kind, info.problem = None, "Couldn't read this SVG."
    elif not _probe_image(info):
        _probe_media(info, ffmpeg)

    if not info.kind and not info.problem:
        info.ext = info.ext or own
        if info.ext in VIDEO + AUDIO + IMAGE:
            info.problem = f"Can't open this {info.ext.upper()}, it looks damaged."
        else:
            info.problem = f"Can't convert {info.ext.upper()} files." if info.ext else "Don't know what this file is."
    if frame and info.kind == "video" and not info.thumb:
        info.thumb = _video_frame(info, ffmpeg)
    if info.kind and not info.problem and not targets(info):
        info.problem = "Needs Microsoft Office or LibreOffice installed."
    return info


def detect_all(paths, ffmpeg):
    def one(n):
        try:
            return detect(paths[n], ffmpeg, frame=n == 0)
        except Exception:
            info = FileInfo.__new__(FileInfo)
            info.path, info.name, info.size = paths[n], os.path.basename(paths[n]), 0
            info.kind, info.ext, info.detail, info.thumb = None, _own_ext(paths[n]), "", None
            info.problem = "Couldn't open the file."
            return info
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(one, range(len(paths))))


def _video_frame(info, ffmpeg):
    try:
        out = _run([ffmpeg, "-v", "error", "-ss", str(min(info.duration * 0.1, 30)), "-i", info.path, "-frames:v", "1",
                    "-vf", "scale=640:-2", "-f", "image2pipe", "-c:v", "png", "-"], timeout=20).stdout
        return Image.open(io.BytesIO(out)).convert("RGB")
    except Exception:
        return None


# --- what can it become

def _has_office(app):
    if os.name != "nt":
        return False
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, f"{app}.Application\\CLSID"))
        return True
    except OSError:
        return False


def find_libreoffice():
    path = shutil.which("soffice")
    if path:
        return path
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        exe = Path(base or "") / "LibreOffice" / "program" / "soffice.exe"
        if base and exe.is_file():
            return str(exe)
    mac = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    return str(mac) if mac.is_file() else None


UNABLE = set()  # types this device can't make, see leave_out


def leave_out(encoders):
    # phones come with less than a pc. encoders: the ones ffmpeg has
    from PIL import features
    for args in (VIDEO_ARGS, AUDIO_ARGS) if encoders else ():
        for ext, line in args.items():
            if any(c not in encoders for c in re.findall(r"-c:[va] (\w+)", line)):
                UNABLE.add(ext)
    try:
        import pillow_heif  # noqa: F401
    except ImportError:
        UNABLE.add("heic")
    UNABLE.update(ext for ext, name in (("avif", "avif"), ("webp", "webp"), ("jp2", "jpg_2000")) if not features.check(name))


def ffmpeg_encoders(ffmpeg):
    out = _run([ffmpeg, "-hide_banner", "-encoders"]).stdout.decode("utf-8", "replace")
    return set(re.findall(r"^ [VAS][\w.]{5} (\S+)", out, re.M))


def targets(info):
    if info.problem or not info.kind:
        return []
    kind = info.kind
    if kind == "video":
        out = VIDEO + ["gif", "webp"] + (AUDIO if info.acodec else [])
    elif kind == "audio":
        out = AUDIO
    elif kind == "image":
        out = IMAGE + ["pdf"]
    elif kind == "animation":
        out = IMAGE + ["pdf"] + (VIDEO if info.ext == "gif" else [])
    elif kind == "pdf":
        out = ["jpg", "png", "webp", "tiff", "bmp", "txt", "docx", "html"]
        if _has_office("Word") or find_libreoffice():
            out += ["doc", "rtf", "odt"]
    elif kind == "document":
        office = _has_office("Word") or find_libreoffice()
        out = ["pdf", "docx", "doc", "odt", "rtf", "txt", "html"] if office else []
    elif kind == "sheet":
        office = _has_office("Excel") or find_libreoffice()
        plain = ["xlsx", "csv", "tsv", "json", "html"]
        out = (plain if info.ext not in ("xls", "ods") else ["xlsx", "csv"] if office else []) + (
            ["pdf", "xls", "ods"] if office else [])
    elif kind == "slides":
        office = _has_office("PowerPoint")
        out = ["pdf", "pptx", "ppt", "odp"] if office or find_libreoffice() else []
        out += ["jpg", "png"] if office else []
    elif kind == "subtitles":
        out = ["srt", "vtt", "ass", "ttml", "lrc", "txt"]
    else:
        out = ["zip", "tar", "tar.gz", "tar.bz2", "tar.xz"]
    return [BY_EXT[e] for e in dict.fromkeys(out) if e != info.ext and e not in UNABLE]


def common_targets(infos):
    # what all of them can become, popular ones first. files that already are that type don't count
    able = [{f.ext for f in targets(i)} | {i.ext} for i in infos]
    shared = [f for f in FORMATS if all(f.ext in a for a in able) and any(f.ext != i.ext for i in infos)]
    order = COMMON[infos[0].kind].split()
    return sorted(shared, key=lambda f: order.index(f.ext) if f.ext in order else 99)


def search(formats, text):
    text = text.lower().strip().lstrip(".")
    text = ALIASES.get(text, text)
    if not text:
        return formats

    def rank(f):
        if f.ext == text:
            return 0
        if f.ext.startswith(text):
            return 1
        if text in f.ext:
            return 2
        if any(w.startswith(text) for w in f"{f.name} {f.words} {f.group}".lower().split()):
            return 3
        return 4 if text in f"{f.name} {f.words}".lower() else 9
    found = [(rank(f), n, f) for n, f in enumerate(formats)]
    return [f for r, _, f in sorted(found, key=lambda x: x[:2]) if r < 9]


# --- media, through ffmpeg

H264 = "-c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p -c:a aac -b:a 192k"
VIDEO_ARGS = {
    "mp4": H264 + " -movflags +faststart", "m4v": H264 + " -movflags +faststart -f mp4", "mov": H264, "mkv": H264,
    "ts": H264, "m2ts": H264, "flv": H264 + " -ar 44100 -ac 2", "3gp": H264 + " -profile:v baseline -ar 44100",
    "webm": "-c:v libvpx-vp9 -crf 32 -b:v 0 -deadline good -cpu-used 5 -row-mt 1 -pix_fmt yuv420p -c:a libopus -b:a 160k",
    "avi": "-c:v mpeg4 -vtag xvid -q:v 3 -c:a libmp3lame -b:a 192k -ac 2",
    "wmv": "-c:v wmv2 -q:v 3 -c:a wmav2 -b:a 192k -ar 44100 -ac 2",
    "mpg": "-c:v mpeg2video -q:v 3 -c:a mp2 -b:a 192k -ar 44100 -ac 2",
    "vob": "-c:v mpeg2video -q:v 3 -c:a ac3 -b:a 192k -ar 48000 -f vob",
    "ogv": "-c:v libtheora -q:v 7 -c:a libvorbis -q:a 5",
}
AUDIO_ARGS = {
    "mp3": "-c:a libmp3lame -b:a 320k -id3v2_version 3", "m4a": "-c:a aac -b:a 256k", "wav": "-c:a pcm_s16le",
    "flac": "-c:a flac", "ogg": "-c:a libvorbis -q:a 6", "opus": "-c:a libopus -b:a 160k", "aac": "-c:a aac -b:a 256k",
    "wma": "-c:a wmav2 -b:a 192k -ar 44100 -ac 2", "aiff": "-c:a pcm_s16be", "m4r": "-c:a aac -b:a 256k -f ipod",
    "ac3": "-c:a ac3 -b:a 384k -ar 48000", "mp2": "-c:a mp2 -b:a 256k -ar 44100 -ac 2",
    "amr": "-c:a libopencore_amrnb -b:a 12.2k -ar 8000 -ac 1", "wv": "-af asetnsamples=4096:p=0 -c:a wavpack", "tta": "-c:a tta",
    "caf": "-c:a pcm_s16le", "au": "-c:a pcm_s16be",
}
COPY_OK = {"mp4", "mov", "mkv", "m4v", "ts"}  # same streams, new container: instant and no quality loss
MPEG_RATES = {23.98, 24, 25, 29.97, 30, 50, 59.94, 60}


def media_commands(info, ext):
    # tries them in order, the next one is for when the one before fails
    if ext == "gif":
        return ["-filter_complex [0:v]fps=12,scale='min(480,iw)':-2:flags=lanczos,split[a][b];"
                "[a]palettegen[p];[b][p]paletteuse -an".split(" ")]
    if ext == "webp":
        return ["-vf fps=15,scale='min(640,iw)':-2 -c:v libwebp_anim -q:v 70 -loop 0 -an".split(" ")]
    if ext in AUDIO_ARGS:
        plain = ["-map", "0:a:0", *AUDIO_ARGS[ext].split()]
        if info.cover and ext in ("mp3", "m4a", "flac"):
            return [["-map", "0:v:0", "-c:v", "copy", "-disposition:v:0", "attached_pic", *plain], plain]
        return [plain]
    streams = ["-map", "0:v:0", "-map", "0:a:0?"]
    encode = [*streams, "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", *VIDEO_ARGS[ext].split()]
    if ext in ("mpg", "vob") and info.fps not in MPEG_RATES:
        encode += ["-r", "30"]
    if ext in COPY_OK and info.vcodec in ("h264", "hevc") and info.acodec in ("aac", "mp3", "ac3", None):
        return [[*streams, "-c", "copy", *(["-f", "mp4"] if ext == "m4v" else [])], encode]
    return [encode]


# --- pictures

NO_ALPHA = {"jpg", "bmp", "pcx", "ppm", "eps", "pdf"}
PIL_NAMES = {"jpg": "JPEG", "jp2": "JPEG2000", "heic": "HEIF"}
PIL_ARGS = {"jpg": dict(quality=93, subsampling=0), "webp": dict(quality=90), "avif": dict(quality=80),
            "heic": dict(quality=85), "tiff": dict(compression="tiff_lzw"), "pdf": dict(resolution=150)}


def _fix_mode(img, ext):
    if img.mode.startswith("I"):  # 16 bit gray
        img = img.convert("I").point(lambda v: v * (1 / 256)).convert("L")
    if img.mode in ("P", "PA", "LA", "La", "RGBa") or "transparency" in img.info:
        img = img.convert("RGBA")
    if ext in NO_ALPHA and img.mode == "RGBA":
        flat = Image.new("RGB", img.size, "white")
        flat.paste(img, mask=img.getchannel("A"))
        return flat
    return img if img.mode in ("RGB", "RGBA") else img.convert("RGB")


def save_image(img, out, ext):
    fmt = PIL_NAMES.get(ext, ext.upper())
    args = dict(PIL_ARGS.get(ext, {}))
    if ext in ("jpg", "png", "webp", "tiff", "avif") and img.info.get("icc_profile") and img.mode != "CMYK":
        args["icc_profile"] = img.info["icc_profile"]
    frames = getattr(img, "n_frames", 1)
    if frames > 1 and ext in ("gif", "webp", "avif", "tiff", "pdf"):
        every = [_fix_mode(f.copy(), ext) for f in ImageSequence.Iterator(img)]
        if len({f.mode for f in every}) > 1:
            every = [f.convert("RGBA") for f in every]
        if ext in ("gif", "webp", "avif"):
            args.update(duration=[f.info.get("duration", 100) for f in ImageSequence.Iterator(img)], loop=0)
        every[0].save(out, fmt, save_all=True, append_images=every[1:], **args)
        return
    img = _fix_mode(ImageOps.exif_transpose(img), ext)
    if ext in ("ico", "icns"):  # icons are square
        side = max(img.size)
        square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        square.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
        big = 256 if ext == "ico" else 1024
        img = square.resize((big, big), Image.Resampling.LANCZOS)
        if ext == "ico":
            args["sizes"] = [(s, s) for s in (16, 24, 32, 48, 64, 128, 256)]
    img.save(out, fmt, **args)


# --- tables

def _number(text):
    # leaves things like 007 and phone numbers alone
    if re.fullmatch(r"-?(0|[1-9]\d{0,14})", text):
        return int(text)
    if re.fullmatch(r"-?(0|[1-9]\d{0,14})\.\d+", text):
        return float(text)
    return text


def read_sheets(path, ext):
    if ext == "xlsx":
        import openpyxl
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            return [(s.title, [list(r) for r in s.iter_rows(values_only=True)]) for s in book.worksheets]
        finally:
            book.close()
    if ext == "json":
        try:
            data = json.loads(read_text(path))
        except ValueError:
            raise ConvertError("This JSON file has errors in it.")
        if isinstance(data, dict):
            lists = [v for v in data.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
            data = lists[0] if len(lists) == 1 else [{"key": k, "value": v} for k, v in data.items()]
        if not isinstance(data, list):
            data = [data]
        if data and all(isinstance(r, dict) for r in data):
            cols = list(dict.fromkeys(k for r in data for k in r))
            rows = [cols] + [[r.get(c) for c in cols] for r in data]
        else:
            rows = [r if isinstance(r, list) else [r] for r in data]
        return [("Sheet1", [[json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for v in r]
                            for r in rows])]
    text = read_text(path)
    delim = "\t"
    if ext == "csv":
        try:
            delim = csv.Sniffer().sniff(text[:8000], ",;\t|").delimiter
        except csv.Error:
            delim = ","
    return [("Sheet1", [[_number(v) for v in r] for r in csv.reader(io.StringIO(text), delimiter=delim)])]


def _plain(value):
    return "" if value is None else value.isoformat() if hasattr(value, "isoformat") else value


def write_sheet(rows, out, ext):
    if ext in ("csv", "tsv"):
        with open(out, "w", encoding="utf-8-sig", newline="") as f:  # with a BOM, so excel gets the letters right
            csv.writer(f, delimiter="," if ext == "csv" else "\t").writerows([_plain(v) for v in r] for r in rows)
    elif ext == "json":
        rows = [r for r in rows if any(v is not None for v in r)]
        head = [str(v) if v is not None else f"column{n}" for n, v in enumerate(rows[0], 1)] if rows else []
        data = [dict(zip(head, map(lambda v: None if v is None else _plain(v), r))) for r in rows[1:]]
        Path(out).write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")
    else:
        lines = ['<!doctype html>\n<meta charset="utf-8">\n<table border="1">']
        for n, r in enumerate(rows):
            tag = "td" if n else "th"
            lines.append("<tr>" + "".join(f"<{tag}>{html.escape(str(_plain(v)))}</{tag}>" for v in r) + "</tr>")
        Path(out).write_text("\n".join(lines + ["</table>\n"]), "utf-8")


def write_xlsx(sheets, out):
    import openpyxl
    from openpyxl.cell import WriteOnlyCell
    book = openpyxl.Workbook(write_only=True)
    for title, rows in sheets:
        sheet = book.create_sheet(re.sub(r"[\\/*?:\[\]]", "_", title)[:31])
        for row in rows:
            cells = []
            for v in row:
                cell = WriteOnlyCell(sheet, value=v)
                if isinstance(v, str):
                    cell.data_type = "s"  # text starting with = stays text, not a formula
                cells.append(cell)
            sheet.append(cells)
    book.save(out)


# --- office

WORD = {"pdf": 17, "docx": 16, "doc": 0, "rtf": 6, "txt": 7, "html": 10, "odt": 23}
EXCEL = {"xlsx": 51, "xls": 56, "ods": 60, "csv": 62}
POWERPOINT = {"pdf": 32, "pptx": 24, "ppt": 1, "odp": 35, "jpg": 17, "png": 18}
office_lock = threading.Lock()
OFFICE_LIMIT = 300


def _process_id(app, app_name):
    import ctypes
    from ctypes import wintypes
    if app_name == "PowerPoint":  # no window while hidden, but there's only ever one of it
        out = _run(["tasklist", "/fi", "imagename eq POWERPNT.EXE", "/fo", "csv", "/nh"]).stdout.decode("ascii", "ignore")
        found = re.findall(r'(?i)"powerpnt\.exe","(\d+)"', out)
        return int(found[0]) if len(found) == 1 else None
    user32 = ctypes.windll.user32
    if app_name == "Word":  # doesn't tell its window, so name it and look for that
        app.Caption = name = f"grab {time.time_ns()}"
        user32.FindWindowW.restype = wintypes.HWND
        window = user32.FindWindowW("OpusApp", name)
    else:
        window = app.Hwnd
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(pid))
    return pid.value


def _watch_office(pid, finished, cancel, stuck):
    # office can get stuck on a popup nobody sees
    end = time.monotonic() + OFFICE_LIMIT
    while not finished.wait(0.3):
        if cancel.is_set() or time.monotonic() > end:
            stuck.set()
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
            return


def office_convert(app_name, src, out, ext, cancel):
    import comtypes
    import comtypes.client
    # a made up password: files that need one fail right away instead of waiting on a hidden popup
    bad_password = "grab"
    comtypes.CoInitialize()
    app = doc = None
    finished, stuck = threading.Event(), threading.Event()
    try:
        with office_lock:
            app = comtypes.client.CreateObject(f"{app_name}.Application", dynamic=True)
            old_alerts, old_security = app.DisplayAlerts, app.AutomationSecurity
            # word and excel always start a new one, powerpoint hands over the one you have open. never close that
            ours = app_name != "PowerPoint" or not app.Visible
            if ours:
                pid = _process_id(app, app_name)
                if pid:
                    threading.Thread(target=_watch_office, args=(pid, finished, cancel, stuck), daemon=True).start()
            try:
                app.AutomationSecurity = 3  # no macros
                if app_name == "Word":
                    app.Visible = False
                    app.DisplayAlerts = 0
                    args = [src, False, True, False, bad_password]
                    if _own_ext(src) in ("txt", "md", "log"):
                        args += ["", False, "", "", 0, 65001, False, False, 0, True]
                    doc = app.Documents.Open(*args)
                    if ext == "txt":
                        doc.SaveAs2(out, 7, False, "", False, "", False, False, False, False, False, 65001)
                    else:
                        doc.SaveAs2(out, WORD[ext])
                elif app_name == "Excel":
                    app.Visible = False
                    app.DisplayAlerts = False
                    doc = app.Workbooks.Open(src, 0, True, 5, bad_password)
                    if ext == "pdf":
                        doc.ExportAsFixedFormat(0, out)
                    else:
                        doc.SaveAs(out, EXCEL[ext])
                else:
                    app.DisplayAlerts = 1
                    doc = app.Presentations.Open(src, True, False, False)
                    doc.SaveAs(out, POWERPOINT[ext])
            finally:
                try:
                    if doc is not None:
                        doc.Close() if app_name == "PowerPoint" else doc.Close(False)
                except (comtypes.COMError, OSError, AttributeError):
                    pass
                try:
                    if not ours:
                        app.DisplayAlerts, app.AutomationSecurity = old_alerts, old_security
                    elif app_name == "Word":
                        app.Quit(0)
                    else:
                        app.Quit()
                except (comtypes.COMError, OSError, AttributeError):
                    pass
    except (comtypes.COMError, OSError, AttributeError) as e:
        if stuck.is_set():
            raise ConvertError(f"{app_name} got stuck on this file.")
        text = str((e.details or [""])[0] or e.text or "") if isinstance(e, comtypes.COMError) else ""
        raise ConvertError("This file has a password." if "password" in text.lower() else
                           f"{app_name} couldn't open it, it might have a password." if doc is None else
                           f"{app_name} couldn't convert it.")
    finally:
        finished.set()
        app = doc = None
        comtypes.CoUninitialize()


def libreoffice_convert(src, out, ext):
    with tempfile.TemporaryDirectory() as tmp:
        _run([find_libreoffice(), f"-env:UserInstallation={(Path(tmp) / 'profile').as_uri()}", "--headless",
              "--norestore", "--convert-to", ext, "--outdir", tmp, src], timeout=300)
        made = Path(tmp) / f"{Path(src).stem}.{ext}"
        if not made.is_file():
            raise ConvertError("LibreOffice couldn't convert it.")
        shutil.move(made, out)


# --- the job

def free_path(folder, stem, ext=""):
    dot = f".{ext}" if ext else ""
    path, n = os.path.join(folder, stem + dot), 2
    while os.path.exists(path):
        path, n = os.path.join(folder, f"{stem} ({n}){dot}"), n + 1
    return path


def _can_write(folder):
    try:
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


name_lock = threading.Lock()


def stem_of(info):
    name = info.name
    own = _own_ext(name)
    return name[:-len(own) - 1] if own.startswith("tar.") and name.lower().endswith(own) else os.path.splitext(name)[0]


class FileJob(Job):
    # one job for one file or a whole batch. convert and compress both build on this
    noun = "File"
    doing = "Converting..."
    beside = True  # save next to the original

    def __init__(self, events, infos, ffmpeg, spare_folder, **about):
        first = infos[0]
        super().__init__(events, title=first.name if len(infos) == 1 else f"{first.name} + {len(infos) - 1} more",
                         thumb=first.thumb, **about)
        self.infos, self.ffmpeg = infos, ffmpeg
        self.spare_folder = spare_folder  # for when the file's own folder is read only
        self.info, self.at, self.folder = first, 0, None

    def work(self):
        for self.at, self.info in enumerate(self.infos):
            self.check_cancel()
            try:
                self._one()
            except DownloadCancelled:
                raise
            except Exception:
                if self.at == len(self.infos) - 1 and not self.files:
                    raise
                self.failed += 1

    def _progress(self, frac):
        now = time.monotonic()
        if now - self.last_emit < 0.1 and frac < 1:
            return
        self.last_emit = now
        total = len(self.infos)
        self.emit("progress", {"frac": (self.at + frac) / total, "item": (self.at + 1, total) if total > 1 else None})

    def _name(self, info):
        raise NotImplementedError  # what the new file is called: (name, ext)

    def _make(self, tmp, stem):
        raise NotImplementedError  # writes tmp, or returns a list of files it made itself

    def _one(self):
        info = self.info
        if not os.path.isfile(info.path):
            raise ConvertError("The original file is gone.")
        if len(self.infos) == 1:
            self.emit("stage", {"text": self.doing})
        else:
            self._progress(0)
        own = os.path.dirname(info.path)
        self.folder = os.path.abspath(own if self.beside and _can_write(own) else self.spare_folder)  # office wants backslashes
        stem, ext = self._name(info)
        # written under a temp name first, so a half finished file never looks done
        tmp = free_path(self.folder, f"{stem}{TEMP_TAG}{self.id}", ext)
        self.leftovers = {tmp}
        try:
            made = self._make(tmp, stem)
            self.check_cancel()
            if made:
                self.files += made
                return
            if not os.path.isfile(tmp) or not os.path.getsize(tmp):
                raise ConvertError("Nothing came out, the file might be damaged.")
            with name_lock:
                final = free_path(self.folder, stem, ext)
                os.rename(tmp, final)
            self.files.append(final)
        finally:
            if os.path.isfile(tmp):
                os.remove(tmp)

    def run_ffmpeg(self, args, out, start=0.0, end=1.0, cwd=None, before=()):
        # gives back None when it worked, else what ffmpeg said
        if not self.ffmpeg:
            raise ConvertError("ffmpeg is missing.")
        cmd = [self.ffmpeg, "-y", "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe", *before,
               "-i", self.info.path, *args, "-stats_period", "0.25", "-progress", "pipe:1", out]
        with tempfile.TemporaryFile() as log:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=log, stdin=subprocess.DEVNULL, cwd=cwd,
                                    creationflags=NO_WINDOW)
            try:
                for line in proc.stdout:
                    self.check_cancel()
                    m = re.match(rb"out_time_us=(\d+)", line)
                    if m and self.info.duration:
                        self._progress(start + (end - start) * min(int(m[1]) / 1e6 / self.info.duration, 1.0))
                if proc.wait() == 0 and (out == os.devnull or os.path.isfile(out) and os.path.getsize(out)):
                    return None
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                proc.stdout.close()
            log.seek(0)
            lines = log.read().decode("utf-8", "replace").strip().splitlines()
        if any("No space left" in line for line in lines):
            raise ConvertError("Disk full.")
        if not lines or any("Cannot allocate memory" in line or "malloc" in line for line in lines):
            raise ConvertError("Not enough memory. Close some stuff and try again.")
        return re.sub(r"^(\[[^\]]*\] )+", "", lines[0])


class ConvertJob(FileJob):
    def __init__(self, events, infos, ext, ffmpeg, spare_folder):
        infos = [i for i in infos if i.ext != ext]
        first = infos[0]
        same = len({i.ext for i in infos}) == 1
        super().__init__(events, infos, ffmpeg, spare_folder, site="convert",
                         label=f"{first.ext.upper()} to {ext.upper()}" if same else f"To {ext.upper()}",
                         key=(tuple(i.path for i in infos), ext))
        self.ext = ext

    def _name(self, info):
        return stem_of(info), self.ext

    def _make(self, tmp, stem):
        info, ext, kind = self.info, self.ext, self.info.kind
        if kind in ("video", "audio") or (kind == "animation" and ext in VIDEO):
            return self._ffmpeg(tmp)
        if kind in ("image", "animation"):
            with (_svg_image(info.path) if info.ext == "svg" else _open_image(info.path)) as img:
                return save_image(img, tmp, ext)
        if kind == "subtitles":
            return self._subtitles(tmp)
        if kind == "archive":
            return self._archive(tmp)
        if kind == "pdf":
            return self._pdf(tmp, stem)
        if kind == "sheet" and info.ext not in ("xls", "ods") and ext in ("xlsx", "csv", "tsv", "json", "html"):
            return self._sheet(tmp, stem)
        return self._office(tmp, stem)

    def _pages(self, tmp, stem, names, save):
        # several files come out: they get their own folder
        if len(names) == 1:
            save(0, tmp)
            return None
        folder = free_path(self.folder, stem)
        os.makedirs(folder)
        files = []
        try:
            for n, name in enumerate(names):
                self.check_cancel()
                path = free_path(folder, re.sub(r'[\\/:*?"<>|]', "_", name), self.ext)
                files.append(path)
                save(n, path)
                self._progress((n + 1) / len(names))
            return files
        except BaseException:
            for path in files:
                if os.path.exists(path):
                    os.remove(path)
            if not os.listdir(folder):
                os.rmdir(folder)
            raise

    def _ffmpeg(self, tmp):
        error = ""
        for args in media_commands(self.info, self.ext):
            error = self.run_ffmpeg(args, tmp)
            if error is None:
                return
        raise ConvertError(f"Couldn't convert it. {error}"[:160].strip())

    def _pdf(self, tmp, stem):
        with pdf_lock:
            pdf = _open_pdf(self.info.path)
            try:
                if self.ext == "txt":
                    text = "\n\n".join(page.get_textpage().get_text_bounded() for page in pdf)
                    if not text.strip():
                        raise ConvertError("No text in this PDF, it's probably scanned pictures.")
                    Path(tmp).write_text(text.replace("\r\n", "\n"), "utf-8")
                    return None
                if self.ext in WORD:
                    return self._pdf_to_doc(pdf, tmp, stem)

                def save(n, path):
                    save_image(pdf[n].render(scale=200 / 72).to_pil(), path, self.ext)
                return self._pages(tmp, stem, [f"{stem} {n + 1:03d}" for n in range(len(pdf))], save)
            finally:
                pdf.close()

    def _pdf_to_doc(self, pdf, tmp, stem):
        import pdfdoc

        def on_page(n):
            self.check_cancel()
            self._progress(n / len(pdf))
        pages = pdfdoc.read_blocks(pdf, on_page)
        if self.ext == "html":
            pdfdoc.write_html(pages, tmp, stem)
        elif self.ext == "docx":
            pdfdoc.write_docx(pages, tmp)
        else:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                middle = os.path.join(folder, f"{stem}.docx")
                pdfdoc.write_docx(pages, middle)
                self._office_or_libre("Word", middle, tmp)

    def _office_or_libre(self, app, src, out):
        if len(self.infos) == 1:
            self.emit("stage", {"text": f"Converting with {app}..." if _has_office(app) else "Converting..."})
        if not _has_office(app):
            libreoffice_convert(src, out, self.ext)
            return self.check_cancel()
        # office leaves junk behind when it gets stopped, so it works in a temp folder
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            made = os.path.join(folder, os.path.basename(out))
            try:
                office_convert(app, src, made, self.ext, self.cancel)
            except ConvertError:
                self.check_cancel()
                raise
            self.check_cancel()
            for name in os.listdir(folder):  # html comes with a folder of pictures
                if not name.startswith("~$"):
                    shutil.move(os.path.join(folder, name), os.path.join(os.path.dirname(out), name))

    def _sheet(self, tmp, stem):
        sheets = read_sheets(self.info.path, self.info.ext)
        sheets = [s for s in sheets if any(any(v is not None for v in r) for r in s[1])]
        if not sheets:
            raise ConvertError("The table is empty.")
        if self.ext == "xlsx":
            return write_xlsx(sheets, tmp)
        return self._pages(tmp, stem, [s[0] for s in sheets],
                           lambda n, path: write_sheet(sheets[n][1], path, self.ext))

    def _subtitles(self, tmp):
        text = read_text(self.info.path)
        with tempfile.TemporaryDirectory() as folder:
            src = os.path.join(folder, f"in.{self.info.ext}")
            Path(src).write_text(text, "utf-8", newline="\n")
            if self.ext != "txt":
                done = _run([self.ffmpeg, "-y", "-v", "error", "-i", src, tmp])
                if done.returncode:
                    raise ConvertError("These subtitles have errors in them.")
                return
            srt = os.path.join(folder, "out.srt")
            _run([self.ffmpeg, "-y", "-v", "error", "-i", src, srt])
            blocks = re.split(r"\n\s*\n", Path(srt).read_text("utf-8").strip())
            lines = [line for b in blocks for line in b.splitlines()[2:]]
            Path(tmp).write_text(re.sub(r"<[^>]+>|\{\\[^}]*\}", "", "\n".join(lines)) + "\n", "utf-8")

    def _archive(self, tmp):
        # copied straight from one archive to the other, nothing gets unpacked to disk
        src = self.info.path
        old = zipfile.ZipFile(src) if self.info.ext == "zip" else tarfile.open(src)
        mode = {"tar": "w", "tar.gz": "w:gz", "tar.bz2": "w:bz2", "tar.xz": "w:xz"}
        new = zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) if self.ext == "zip" else tarfile.open(tmp, mode[self.ext])
        with old, new:
            from_zip = isinstance(old, zipfile.ZipFile)
            members = old.infolist() if from_zip else old.getmembers()
            for n, m in enumerate(members):
                self.check_cancel()
                if from_zip:
                    if m.flag_bits & 1:
                        raise ConvertError("This ZIP has a password.")
                    name, is_dir, size = m.filename, m.is_dir(), m.file_size
                    stamp = m.date_time
                else:
                    if not (m.isfile() or m.isdir()):
                        continue
                    name, is_dir, size = m.name, m.isdir(), m.size
                    stamp = _tar_time(m.mtime)
                self._copy_member(old, m, new, name.rstrip("/"), is_dir, size, stamp)
                self._progress((n + 1) / len(members))

    def _copy_member(self, old, member, new, name, is_dir, size, stamp):
        data = None if is_dir else (old.open(member) if isinstance(old, zipfile.ZipFile) else old.extractfile(member))
        try:
            if isinstance(new, zipfile.ZipFile):
                entry = zipfile.ZipInfo(name + ("/" if is_dir else ""), stamp)
                entry.compress_type = zipfile.ZIP_DEFLATED
                if is_dir:
                    new.writestr(entry, b"")
                    return
                with new.open(entry, "w", force_zip64=size > 2 ** 31) as f:
                    shutil.copyfileobj(data, f, 1024 * 256)
                return
            entry = tarfile.TarInfo(name)
            entry.mtime = int(time.mktime((*stamp, 0, 0, -1)))
            if is_dir:
                entry.type, entry.mode = tarfile.DIRTYPE, 0o755
                new.addfile(entry)
            else:
                entry.size = size
                new.addfile(entry, data)
        finally:
            if data:
                data.close()

    def _office(self, tmp, stem):
        info, ext = self.info, self.ext
        app = {"sheet": "Excel", "slides": "PowerPoint"}.get(info.kind, "Word")
        src = info.path
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            if info.kind == "sheet" and info.ext in ("json", "csv", "tsv"):  # excel guesses these wrong
                src = os.path.join(folder, "table.xlsx")
                write_xlsx(read_sheets(info.path, info.ext), src)
            if app == "PowerPoint" and ext in ("jpg", "png"):
                shots = os.path.join(folder, "slides")
                self._office_or_libre(app, src, shots)
                made = sorted(Path(shots).glob("*"), key=lambda p: int(re.search(r"\d+", p.stem)[0]))
                return self._pages(tmp, stem, [f"{stem} {n + 1:03d}" for n in range(len(made))],
                                   lambda n, path: shutil.copy(made[n], path))
            if ext != "html":
                return self._office_or_libre(app, src, tmp)
            # word's html comes with a folder of pictures, put them inside the page
            page = os.path.join(folder, "page.html")
            self._office_or_libre(app, src, page)
            Path(tmp).write_text(_inline_images(page), "utf-8")


def _tar_time(stamp):
    return max(time.localtime(max(stamp, 0))[:6], (1980, 1, 1, 0, 0, 0))


def _inline_images(page):
    import base64
    import mimetypes
    import urllib.parse
    text = read_text(page)
    text = re.sub(r"charset=[\w-]+", "charset=utf-8", text, count=1)

    def swap(m):
        path = os.path.join(os.path.dirname(page), urllib.parse.unquote(m[1]))
        if not os.path.isfile(path):
            return m[0]
        data = base64.b64encode(Path(path).read_bytes()).decode()
        return f'src="data:{mimetypes.guess_type(path)[0] or "image/png"};base64,{data}"'
    return re.sub(r'src="([^":]+)"', swap, text)
