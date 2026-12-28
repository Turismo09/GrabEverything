# makes files smaller. for video, music, pictures, pdf and office files you pick a size and it aims for it,
# everything else gets packed into an archive

import bz2
import gzip
import importlib.util
import io
import lzma
import os
import re
import shutil
import tarfile
import tempfile
import time
import zipfile
from typing import NamedTuple

from PIL import Image, ImageOps, ImageSequence

import convert
from convert import ConvertError, FileJob, _open_image, _tar_time, stem_of
from engine import human_size


class Method(NamedTuple):
    key: str
    name: str
    text: str
    aims: bool = True  # False: nothing gets lost, so you pick how hard it tries and not the size


VIDEO = [
    Method("h264", "H.264", "plays on everything"),
    Method("h265", "H.265 (HEVC)", "looks better at the same size, slower"),
    Method("av1", "AV1", "looks the best, very slow"),
    Method("vp9", "VP9 (WebM)", "for the web"),
    Method("mpeg4", "MPEG-4 (Xvid)", "for old players"),
]
AUDIO = [
    Method("mp3", "MP3", "plays on everything"),
    Method("m4a", "AAC (M4A)", "sounds better than MP3 when small"),
    Method("opus", "Opus", "sounds best when small"),
    Method("ogg", "Vorbis (OGG)", "for games and web"),
    Method("wma", "WMA", "for old Windows stuff"),
    Method("flac", "FLAC", "nothing gets lost, still big", False),
]
IMAGE = [
    Method("jpg", "JPG", "opens everywhere"),
    Method("webp", "WebP", "smaller than JPG"),
    Method("avif", "AVIF", "smallest, newer apps only"),
    Method("heic", "HEIC", "iPhone photos"),
    Method("png", "PNG", "uses fewer colors"),
]
MOVING = [Method("gif", "GIF", "fewer colors and smaller"), Method("webp", "WebP", "much better than GIF")]
ARCHIVE = [
    Method("zip", "ZIP", "opens everywhere", False),
    Method("7z", "7Z (LZMA2)", "smaller than ZIP", False),
    Method("tar.xz", "TAR.XZ", "small, for Linux", False),
    Method("tar.zst", "TAR.ZST (Zstandard)", "very fast", False),
    Method("tar.bz2", "TAR.BZ2", "older, slow", False),
    Method("tar.gz", "TAR.GZ", "older, fast", False),
]
def _have(module):
    try:
        return importlib.util.find_spec(module) is not None
    except ImportError:
        return False


if not _have("py7zr"):  # these two don't exist for every system
    ARCHIVE = [m for m in ARCHIVE if m.key != "7z"]
if not _have("compression.zstd") and not _have("backports.zstd"):
    ARCHIVE = [m for m in ARCHIVE if m.key != "tar.zst"]
AUTO = Method("auto", "Automatic", "keeps the type when it can")
PACKS = {m.key for m in ARCHIVE}
OFFICE = {"docx", "xlsx", "pptx", "odt", "ods", "odp", "epub"}


def leave_out(encoders):
    # same as in convert.py, call that one first
    global VIDEO, AUDIO, IMAGE, MOVING
    VIDEO = [m for m in VIDEO if CODECS[m.key].split()[1] in encoders]
    AUDIO = [m for m in AUDIO if AUDIO_CODECS.get(m.key, m.key) in encoders]
    IMAGE, MOVING = ([m for m in group if m.key not in convert.UNABLE] for group in (IMAGE, MOVING))


def kind_of(info):
    if info.ext in OFFICE and not info.vcodec and zipfile.is_zipfile(info.path):
        return "office"
    if info.problem and info.kind != "pdf":
        return "other"
    if info.kind == "video" and info.duration or info.kind == "audio" and info.duration:
        return info.kind
    if info.kind == "image" and info.ext not in ("ico", "icns", "svg", "dds"):
        return "image"
    if info.kind == "animation" and info.ext in ("gif", "webp"):
        return "animation"
    if info.kind == "pdf" and not info.problem:
        return "pdf"
    return "archive" if info.kind == "archive" else "other"


def _methods(info):
    kind = kind_of(info)
    if kind == "pdf" and not _have("pikepdf"):
        return ARCHIVE
    if kind in ("pdf", "office"):
        return [Method(kind, info.ext.upper(), "shrinks the pictures inside, text stays sharp")] + ARCHIVE
    if kind == "animation":
        return [m for m in MOVING if m.key == "webp" or info.ext == "gif"] + ARCHIVE
    return {"video": VIDEO, "audio": AUDIO, "image": IMAGE}.get(kind, []) + ARCHIVE


def best_method(info):
    kind, keys = kind_of(info), [m.key for m in _methods(info)]
    if kind in ("audio", "image", "animation") and info.ext in keys and info.ext != "flac":
        return info.ext
    if kind == "image" and info.clear:
        return "webp"
    if kind == "archive":
        return "7z" if "7z" in keys and info.ext != "tar.xz" else "tar.xz"
    return keys[0]


def methods_for(infos):
    # the list for the menu, and which one to start on
    if len(infos) == 1:
        return _methods(infos[0]), best_method(infos[0])
    kinds = {kind_of(i) for i in infos}
    if kinds <= {"other", "archive"}:
        return ARCHIVE, "zip"
    same = _methods(infos[0])[:-len(ARCHIVE)] if len(kinds) == 1 and kinds & {"video", "audio", "image"} else []
    return [AUTO] + same + ARCHIVE, "auto"


# --- video

# bits a pixel needs, less than this and a smaller picture looks better (measured it)
NEEDS = {"h264": 0.028, "h265": 0.015, "av1": 0.011, "vp9": 0.016, "mpeg4": 0.055}
CODECS = {
    "h264": "-c:v libx264 -preset medium",
    "h265": "-c:v libx265 -preset fast -x265-params log-level=error:slow-firstpass=0",
    "av1": "-c:v libaom-av1 -cpu-used 8 -row-mt 1 -tiles 2x2",
    "vp9": "-c:v libvpx-vp9 -deadline good -cpu-used 4 -row-mt 1",
    "mpeg4": "-c:v mpeg4 -vtag xvid",
}
# 4k with the normal settings eats 2 gb of ram, these need about half
BIG = {
    "h264": "-c:v libx264 -preset medium -threads 6 -rc-lookahead 15",
    "h265": "-c:v libx265 -preset veryfast -x265-params log-level=error:slow-firstpass=0:frame-threads=1:rc-lookahead=10",
    "av1": "-c:v libaom-av1 -cpu-used 8 -row-mt 1 -tiles 2x2 -lag-in-frames 10 -threads 8",
    "vp9": "-c:v libvpx-vp9 -deadline good -cpu-used 5 -row-mt 1 -threads 8 -tile-columns 2 -lag-in-frames 12",
    "mpeg4": CODECS["mpeg4"],
}


class VideoPlan(NamedTuple):
    video: int  # kbps
    audio: int
    width: int
    height: int
    fps: float
    rough: bool


def plan_video(info, target, codec):
    total = target * 8 / 1000 / info.duration * 0.985
    sound = 0
    if info.acodec:
        sound = next((k for limit, k in ((1500, 128), (600, 96), (280, 64), (140, 48), (80, 32)) if total >= limit), 24)
    video = max(int(total - sound), 30)
    width, height, fps = info.width or 1280, info.height or 720, info.fps or 30
    fits = video * 1000 / NEEDS[codec]  # pixels a second
    if fps > 31 and fits < width * height * fps * 0.6:
        fps /= 2
    scale = min(1, (fits / fps / (width * height)) ** 0.5)
    scale = 1 if scale > 0.9 else max(scale, min(1, 144 / min(width, height)))
    if scale < 1:
        width, height = round(width * scale / 2) * 2, round(height * scale / 2) * 2
    rough = scale < 0.4 or scale < 0.8 and min(width, height) < 300 or video * 1000 < NEEDS[codec] * 0.5 * width * height * fps
    return VideoPlan(video, sound, width, height, fps, rough)


def _sound_args(ext, kbps):
    codec = {"webm": "libopus", "avi": "libmp3lame"}.get(ext, "aac")
    args = ["-c:a", codec, "-b:a", f"{kbps}k"]
    if kbps < 48:
        args += ["-ac", "1"] + ([] if codec == "libopus" else ["-ar", "22050"])
    else:
        args += ["-ac", "2"]
    return args


# --- music

MP3_RATES = (320, 256, 224, 192, 160, 128, 112, 96, 80, 64, 56, 48, 40, 32, 24)
AUDIO_CODECS = {"mp3": "libmp3lame", "m4a": "aac", "opus": "libopus", "ogg": "libvorbis", "wma": "wmav2"}


def audio_rate(target_kbps, ext):
    if ext == "mp3":
        return next((r for r in MP3_RATES if r <= target_kbps), MP3_RATES[-1])
    if ext == "wma":
        return next((r for r in (192, 160, 128, 96, 64, 48, 32) if r <= target_kbps), 32)
    top, low = {"opus": (256, 12), "ogg": (320, 32), "m4a": (320, 24)}[ext]
    return int(min(max(target_kbps, low), top))


# --- pictures: a list of steps from nicest to smallest, then find the first one that fits

LOSSY = [(q, 1.0) for q in (95, 92, 89, 86, 83, 80, 76, 72, 68, 64, 60, 55, 50, 45)] + [
    (q, s) for s in (0.8, 0.65, 0.52, 0.42, 0.33, 0.26, 0.2, 0.15, 0.11, 0.08) for q in (68, 56, 45)]
COLORS = [(0, 1.0), (256, 1.0), (128, 1.0)] + [
    (c, s) for s in (0.8, 0.65, 0.52, 0.42, 0.33, 0.26, 0.2, 0.15, 0.1) for c in (256, 128)] + [(64, 0.1)]
# screenshots and drawings only have a few colors, so take those away before making it blurry
FLAT = [(0, 1.0), (128, 1.0), (64, 1.0), (32, 1.0), (16, 1.0), (8, 1.0)] + [
    (c, s) for s in (0.75, 0.55, 0.4, 0.3, 0.2, 0.1) for c in (32, 16)]
SOFT = [(0, s) for s in (1.0, 0.9, 0.8, 0.7, 0.6, 0.52, 0.44, 0.37, 0.3, 0.24, 0.18, 0.13, 0.09)]
GIFS = [(256, 1.0), (128, 1.0), (96, 1.0), (64, 1.0), (48, 1.0), (32, 1.0)] + [
    (c, s) for s in (0.85, 0.72, 0.6, 0.5, 0.42, 0.35, 0.28, 0.22, 0.17, 0.12) for c in (64, 32)]
INSIDE = [(94, 1), (91, 1), (88, 1), (84, 1), (80, 1), (75, 1), (70, 1), (65, 1), (62, 0.88), (60, 0.77), (57, 0.67),
          (54, 0.58), (51, 0.5), (48, 0.42), (45, 0.35), (42, 0.29), (38, 0.24), (34, 0.19), (30, 0.15)]


def _resize(img, scale):
    if scale >= 1:
        return img
    size = max(1, round(img.width * scale)), max(1, round(img.height * scale))
    return img.resize(size, Image.Resampling.LANCZOS)


def _soft(img):
    # fades to see-through, those get stripes with fewer colors
    if img.mode != "RGBA":
        return False
    return sum(img.getchannel("A").histogram()[8:248]) > img.width * img.height * 0.08


def _bits_of(img, tile=256, across=3):
    # a few pieces from all over a big picture, quick to test on
    if img.width * img.height <= (tile * across) ** 2 * 1.5:
        return img
    cols, rows = min(across, max(img.width // tile, 1)), min(across, max(img.height // tile, 1))
    out = Image.new(img.mode, (cols * tile, rows * tile))
    for x in range(cols):
        for y in range(rows):
            left = (img.width - tile) * (x + 1) // (cols + 1) // 16 * 16
            top = (img.height - tile) * (y + 1) // (rows + 1) // 16 * 16
            out.paste(img.crop((left, top, left + tile, top + tile)), (x * tile, y * tile))
    return out


def _fewer_colors(img, colors):
    if img.mode == "RGBA" and img.getchannel("A").getextrema()[0] == 255:
        img = img.convert("RGB")
    if img.mode == "RGBA":
        return img.quantize(colors, method=Image.Quantize.FASTOCTREE)
    img = img.convert("RGB")
    # this one keeps small bright spots, the default turns them brown. a small copy is enough to pick from
    few = img.resize((max(img.width * 600 // max(img.size), 1), max(img.height * 600 // max(img.size), 1)),
                     Image.Resampling.NEAREST) if max(img.size) > 600 else img
    palette = few.quantize(colors, method=Image.Quantize.MAXCOVERAGE, kmeans=2)
    flat = colors <= 64 or img.getcolors(4000)
    return img.quantize(palette=palette, dither=Image.Dither.NONE if flat else Image.Dither.FLOYDSTEINBERG)


def encode(frames, ext, step, extra=None, durations=None):
    level, scale = step
    frames = [_resize(f, scale) for f in frames]
    buf = io.BytesIO()
    if ext == "png":
        img = _fewer_colors(frames[0], level) if level else frames[0]
        img.save(buf, "PNG", optimize=True, **(extra or {}))
        return buf.getvalue()
    args = {"jpg": dict(optimize=True, progressive=True), "webp": dict(method=4),
            "heic": dict(enc_params={"preset": "veryfast"}), "avif": dict(speed=7)}[ext]
    if len(frames) > 1:
        args.update(save_all=True, append_images=frames[1:], duration=durations, loop=0)
    fmt = {"jpg": "JPEG", "heic": "HEIF"}.get(ext, ext.upper())
    frames[0].save(buf, fmt, quality=level, **args, **(extra or {}))
    return buf.getvalue()


# --- the job

class CompressJob(FileJob):
    doing = "Compressing..."

    def __init__(self, events, infos, ffmpeg, spare_folder, method, ratio=None, limit=None, level=6):
        aim = f"under {limit / 1e6:g} MB" if limit else f"{100 - ratio * 100:.0f}% smaller" if ratio else ""
        name = next((m.name for m in VIDEO + AUDIO + IMAGE + MOVING + ARCHIVE if m.key == method), infos[0].ext.upper())
        lossless = method in PACKS or method == "flac"
        super().__init__(events, infos, ffmpeg, spare_folder, site="compress",
                         label=name if lossless else f"{'Aiming for' if ratio else 'Aiming'} {aim}",
                         key=("compress", tuple(i.path for i in infos), method, ratio, limit, level))
        self.method, self.ratio, self.limit, self.level = method, ratio, limit, level
        self.before = self.after = 0
        self.missed = False

    def clone(self):
        new = super().clone()
        new.before = new.after = 0
        new.missed = False
        return new

    def work(self):
        if self.method in PACKS and len(self.infos) > 1:
            self._pack_together()
        else:
            if self.limit:
                self.infos = [i for i in self.infos if i.size > self.limit] or self.infos
            super().work()
        if self.before:
            saved = (1 - self.after / self.before) * 100
            self.label = f"{min(saved, 99):.0f}% smaller" + (", that's the most it can do" if self.missed else "")

    def _picked(self, info):
        return best_method(info) if self.method == "auto" else self.method

    def _name(self, info):
        method, stem = self._picked(info), stem_of(info)
        if method in PACKS:
            return (f"{stem}-compressed" if info.ext == method else stem), method
        if method in CODECS:
            keep = {"h264": ("mp4", "mov", "mkv", "m4v"), "h265": ("mp4", "mov", "mkv", "m4v"), "av1": ("mp4", "mkv")}
            ext = {"vp9": "webm", "mpeg4": "avi"}.get(method) or (info.ext if info.ext in keep[method] else "mp4")
        else:
            ext = info.ext if method in ("pdf", "office") else method
        return f"{stem}-compressed", ext

    def _make(self, tmp, stem):
        info = self.info
        method, kind = self._picked(info), kind_of(info)
        target = int(self.limit * 0.995 if self.limit else info.size * (self.ratio or 0.5))
        if self.limit and info.size <= self.limit:
            raise ConvertError("Already under that size.")
        if method in PACKS:
            self._pack(tmp, method)
        elif method in CODECS:
            self._video(tmp, target, method)
        elif kind == "audio":
            self._audio(tmp, target, method)
        elif kind == "animation" and method == "gif":
            self._gif(tmp, target)
        elif kind in ("image", "animation"):
            self._image(tmp, target, method)
        elif method == "pdf":
            self._pdf(tmp, target)
        else:
            self._office(tmp, target)
        self.check_cancel()
        size = os.path.getsize(tmp)
        if size > info.size * 0.99:
            raise ConvertError("Can't get it any smaller, it's already compressed.")
        if method not in PACKS and method != "flac" and size > target * 1.05:
            self.missed = True
        self.before += info.size
        self.after += size

    # video and music: work out the bitrate, then correct it if it came out too big

    def _video(self, tmp, target, codec):
        info, ext = self.info, os.path.splitext(tmp)[1][1:]
        plan = plan_video(info, target, codec)
        filters = f"scale={plan.width // 2 * 2}:{plan.height // 2 * 2}"
        if plan.fps < (info.fps or 30):
            filters = f"fps={plan.fps:.3f},{filters}"
        big = info.width * info.height > 2.5e6
        base = ["-map", "0:v:0", "-vf", filters, *(BIG if big else CODECS)[codec].split(), "-pix_fmt", "yuv420p"]
        before = ("-threads", "2") if big else ()
        tail = ["-tag:v", "hvc1"] if codec == "h265" and ext != "mkv" else []
        tail += ["-movflags", "+faststart"] if ext in ("mp4", "mov", "m4v") else []
        tail += ["-f", "mp4"] if ext == "m4v" else []
        sound = ["-map", "0:a:0", *_sound_args(ext, plan.audio)] if info.acodec else []
        first = {"av1": 0.15, "vp9": 0.25}.get(codec, 0.35)
        # subtitles come along if the type stays the same
        subs = ["-map", "0:s?", "-c:s", "copy"] if ext == info.ext else []
        rate = plan.video if codec == "h264" else int(plan.video * 0.97)  # the others come out a bit big
        enough = target if self.limit else target * 1.03
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:  # the pass logs go here
            error = self.run_ffmpeg([*base, "-b:v", f"{rate}k", "-pass", "1", "-passlogfile", "log", "-an", "-f", "null"],
                                    os.devnull, 0, first, folder, before)
            for _ in range(4):
                if error is None:
                    error = self.run_ffmpeg([*base, "-b:v", f"{rate}k", "-pass", "2", "-passlogfile", "log", *sound, *subs, *tail],
                                            tmp, first, 1, folder, before)
                    if error is not None and subs:
                        subs, error = [], None  # some odd kind, go without
                        continue
                if error is not None:
                    raise ConvertError(f"Couldn't compress it. {error}"[:160].strip())
                size = os.path.getsize(tmp)
                if size <= enough or rate <= 20:
                    return
                extra = (size - target) * 8 / 1000 / info.duration
                rate = max(int(min(rate - extra * 1.1, rate * 0.97)), 20)

    def _audio(self, tmp, target, ext):
        info = self.info
        if ext == "flac":
            error = self.run_ffmpeg(["-map", "0:a:0", "-c:a", "flac", "-compression_level", str(round(self.level * 12 / 9))], tmp)
            if error is not None:
                raise ConvertError(f"Couldn't compress it. {error}"[:160].strip())
            return
        room, cover, last = target * 8 / 1000 / info.duration * 0.985, info.cover and ext in ("mp3", "m4a"), None
        for _ in range(6):
            rate = audio_rate(room, ext)
            if rate == last and not cover:
                return
            if rate == last:  # can't go lower, the cover has to go
                cover = False
            args = ["-map", "0:a:0", "-c:a", AUDIO_CODECS[ext], "-b:a", f"{rate}k"]
            if ext == "wma":
                args += ["-ar", "44100" if rate > 32 else "22050", "-ac", "2" if rate > 48 else "1"]
            elif rate < 64:
                args += ["-ac", "1"] + ([] if ext == "opus" else ["-ar", "22050"])
            else:
                args += ["-ac", "2"]
            if cover:
                args += ["-map", "0:v:0", "-c:v", "copy", "-disposition:v:0", "attached_pic"]
            error = self.run_ffmpeg(args, tmp)
            if error is not None and cover:
                cover, last = False, None
                continue
            if error is not None:
                raise ConvertError(f"Couldn't compress it. {error}"[:160].strip())
            size = os.path.getsize(tmp)
            if size <= target:
                return
            last = rate
            room = min(rate - (size - target) * 8 / 1000 / info.duration, rate * 0.98)

    # pictures

    def _fit(self, steps, guess, make, target):
        # guess is quick and rough, make is the real thing. every real try makes the guess better
        sizes, low, high = {}, 0, len(steps) - 1
        factor, best = 1.0, None
        for turn in range(8):
            a, b = low, high
            while a < b:
                mid = (a + b) // 2
                if mid not in sizes:
                    self.check_cancel()
                    sizes[mid] = guess(steps[mid])
                if sizes[mid] * factor <= target:
                    b = mid
                else:
                    a = mid + 1
            if turn > 1:  # the guess keeps missing, go halfway
                a = (low + high) // 2
            self.check_cancel()
            data = make(steps[a])
            self._progress(min(0.3 + turn * 0.15, 0.95))
            if len(data) <= target:
                best, high = data, a - 1
                if len(data) > target * 0.85 or turn > 3:
                    break
            else:
                low = a + 1
            if low > high:
                break
            factor = len(data) / (sizes.get(a) or guess(steps[a]))
        return best if best is not None else data

    def _image(self, tmp, target, ext):
        with _open_image(self.info.path) as img:
            extra = {}
            if img.info.get("icc_profile") and img.mode != "CMYK":
                extra["icc_profile"] = img.info["icc_profile"]
            exif = img.getexif()
            exif.pop(0x112, None)  # gets turned upright below
            exif = exif.tobytes()
            if 8 < len(exif) < target * 0.05:
                extra["exif"] = exif
            durations = None
            if getattr(img, "n_frames", 1) > 1 and ext == "webp":
                frames = [f.convert("RGBA") for f in ImageSequence.Iterator(img)]
                durations = [f.info.get("duration", 100) for f in ImageSequence.Iterator(img)]
            else:
                frames = [_ready(ImageOps.exif_transpose(img), ext)]
        few = [_bits_of(f) for f in frames[:8]]
        times = frames[0].width * frames[0].height * len(frames) / (few[0].width * few[0].height * len(few))
        steps = LOSSY if ext != "png" else SOFT if _soft(frames[0]) else \
            FLAT if frames[0].convert("RGB").getcolors(4000) else COLORS
        data = self._fit(steps, lambda step: len(encode(few, ext, step, None, durations and durations[:8])) * times,
                         lambda step: encode(frames, ext, step, extra, durations), target)
        with open(tmp, "wb") as f:
            f.write(data)

    def _gif(self, tmp, target):
        # keep the size as long as possible, colors go first
        low, high, at = 0, len(GIFS) - 1, 3
        while True:
            colors, scale = GIFS[at]
            error = self.run_ffmpeg(["-filter_complex", f"[0:v]scale=max(2\\,trunc(iw*{scale})):-1:flags=lanczos,split[a][b];"
                                     f"[a]palettegen=max_colors={colors}:stats_mode=diff[p];"
                                     "[b][p]paletteuse=dither=none:diff_mode=rectangle"], tmp)
            if error is not None:
                raise ConvertError(f"Couldn't compress it. {error}"[:160].strip())
            if os.path.getsize(tmp) <= target:
                high = at
                if low == high:
                    return
            elif at == len(GIFS) - 1:
                return
            else:
                low = at + 1
            at = (low + high) // 2

    # pdf and office: only the pictures inside get smaller

    def _pick_step(self, pictures, total, room, shrink):
        # tries the biggest pictures first and guesses the rest from those
        sample = sorted(pictures, key=lambda p: -p[1])[:6]
        old = sum(size for _, size in sample) or 1

        def fits(step):
            new = 0
            for key, size in sample:
                self.check_cancel()
                data = shrink(key, step)
                new += min(len(data) if data else size, size)
            return new / old * total <= room
        low, high = 0, len(INSIDE) - 1
        while low < high:
            mid = (low + high) // 2
            if fits(INSIDE[mid]):
                high = mid
            else:
                low = mid + 1
        return low

    def _shrink_all(self, pictures, room, shrink):
        total = sum(size for _, size in pictures)
        if not pictures or total <= room:
            return {}
        k = self._pick_step(pictures, total, room, shrink)
        while True:
            done, left = {}, 0
            for n, (key, size) in enumerate(pictures):
                self.check_cancel()
                data = shrink(key, INSIDE[k])
                if data and len(data) < size:
                    done[key] = data
                left += len(done.get(key, b"")) or size
                self._progress(0.1 + 0.85 * (n + 1) / len(pictures))
            if left <= room * 1.02 or k == len(INSIDE) - 1:
                return done
            k += 1

    def _pdf(self, tmp, target):
        import pikepdf
        pikepdf.settings.set_flate_compression_level(9)
        save = dict(compress_streams=True, recompress_flate=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)
        try:
            pdf = pikepdf.open(self.info.path)
        except pikepdf.PasswordError:
            raise ConvertError("This PDF has a password.")
        except pikepdf.PdfError:
            raise ConvertError("This PDF is damaged.")
        with pdf:
            pictures, objects, masks = [], {}, set()
            for obj in pdf.objects:
                if isinstance(obj, pikepdf.Stream) and obj.get("/Subtype") == "/Image" and "/SMask" in obj:
                    masks.add(obj.SMask.objgen)
            for obj in pdf.objects:
                if not isinstance(obj, pikepdf.Stream) or obj.get("/Subtype") != "/Image" or obj.objgen in masks:
                    continue
                # black and white scans are tiny already, and odd color tricks would break
                if obj.get("/ImageMask") or int(obj.get("/BitsPerComponent", 8)) == 1 or "/Decode" in obj or "/Mask" in obj:
                    continue
                if min(int(obj.get("/Width", 0)), int(obj.get("/Height", 0))) >= 32:
                    objects[obj.objgen] = obj
                    pictures.append((obj.objgen, len(obj.read_raw_bytes())))
            pdf.remove_unreferenced_resources()
            pdf.save(tmp, **save)
            size = os.path.getsize(tmp)
            if size <= target or not pictures:
                return

            def shrink(key, step):
                quality, scale = step
                try:
                    img = pikepdf.PdfImage(objects[key]).as_pil_image()
                    if img.mode == "CMYK":
                        return None
                    img = img.convert("L" if img.mode in ("1", "L") else "RGB")
                except Exception:
                    return None  # some rare kind, leave it be
                img = _resize(img, max(scale, min(1, 100 / min(img.size))))
                buf = io.BytesIO()
                img.save(buf, "JPEG", quality=quality, optimize=True)
                return buf.getvalue()
            done = self._shrink_all(pictures, target - (size - sum(s for _, s in pictures)), shrink)
            for key, data in done.items():
                obj = objects[key]
                with Image.open(io.BytesIO(data)) as img:
                    width, height, gray = img.width, img.height, img.mode == "L"
                obj.write(data, filter=pikepdf.Name.DCTDecode)
                obj.Width, obj.Height, obj.BitsPerComponent = width, height, 8
                obj.ColorSpace = pikepdf.Name.DeviceGray if gray else pikepdf.Name.DeviceRGB
            pdf.save(tmp, **save)

    def _office(self, tmp, target):
        with zipfile.ZipFile(self.info.path) as old:
            members = old.infolist()
            pictures = [(m.filename, m.compress_size) for m in members
                        if re.search(r"\.(png|jpe?g)$", m.filename, re.I) and m.compress_size > 2000]

            def shrink(key, step):
                quality, scale = step
                try:
                    data = old.read(key)
                    with Image.open(io.BytesIO(data)) as img:
                        kind = {"JPEG": "jpg", "PNG": "png"}[img.format]
                        if img.mode == "CMYK" or getattr(img, "n_frames", 1) > 1:
                            return None
                        img = _ready(ImageOps.exif_transpose(img), kind)
                    scale = max(scale, min(1, 100 / min(img.size)))
                    colors = 0 if quality > 90 or _soft(img) else 256 if quality >= 60 else 128
                    return encode([img], kind, (quality if kind == "jpg" else colors, scale))
                except (OSError, KeyError, ValueError):
                    return None
            rest = sum(m.compress_size for m in members) - sum(s for _, s in pictures)
            done = self._shrink_all(pictures, target - rest * 0.97 - 120 * len(members), shrink)
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as new:
                for m in members:
                    self.check_cancel()
                    entry = zipfile.ZipInfo(m.filename, m.date_time)
                    # these have to stay as they are or the file won't open
                    entry.compress_type = zipfile.ZIP_STORED if m.filename == "mimetype" else zipfile.ZIP_DEFLATED
                    entry.external_attr = m.external_attr
                    new.writestr(entry, done.get(m.filename) or old.read(m))

    # archives

    def _pack_together(self):
        first = self.infos[0]
        for info in self.infos:
            if not os.path.isfile(info.path):
                raise ConvertError(f"{info.name} is gone.")
        self.emit("stage", {"text": self.doing})
        folder = self.beside and os.path.basename(os.path.dirname(first.path)) or "files"
        every, self.infos = self.infos, self.infos[:1]
        try:
            self._name = lambda info: (folder, self.method)
            self._make = lambda tmp, stem: self._pack_files(tmp, every)
            self.info, self.at = first, 0
            self._one()
        finally:
            self.infos = every
            del self._name, self._make

    def _pack_files(self, tmp, infos):
        names, items = set(), []
        for info in infos:
            name, n = info.name, 2
            while name.lower() in names:
                stem, ext = os.path.splitext(info.name)
                name, n = f"{stem} ({n}){ext}", n + 1
            names.add(name.lower())
            stamp = _tar_time(os.path.getmtime(info.path))
            items.append((name, False, info.size, stamp, info.path))
        self._write_pack(tmp, self.method, items)
        self.before, self.after = sum(i.size for i in infos), os.path.getsize(tmp)

    def _pack(self, tmp, method):
        info = self.info
        if info.kind != "archive":
            stamp = _tar_time(os.path.getmtime(info.path))
            return self._write_pack(tmp, method, [(info.name, False, info.size, stamp, info.path)])
        if info.ext == "zip":
            with zipfile.ZipFile(info.path) as old:
                if any(m.flag_bits & 1 for m in old.infolist()):
                    raise ConvertError("This ZIP has a password.")
                return self._write_pack(tmp, method, [
                    (m.filename.rstrip("/"), m.is_dir(), m.file_size, m.date_time, lambda m=m: old.open(m)) for m in old.infolist()])
        if method.startswith("tar"):  # same tar, just squeezed differently
            opener = {"tar": open, "tar.gz": gzip.open, "tar.bz2": bz2.open, "tar.xz": lzma.open}[info.ext]
            with open(info.path, "rb") as raw, (raw if info.ext == "tar" else opener(raw)) as src, \
                    self._squeezer(tmp, method) as out:
                self._copy(src, out, lambda n: raw.tell() / max(info.size, 1))
            return None
        with tarfile.open(info.path) as old:
            return self._write_pack(tmp, method, [
                (m.name, m.isdir(), m.size, _tar_time(m.mtime), lambda m=m: old.extractfile(m))
                for m in old.getmembers() if m.isfile() or m.isdir()])

    def _squeezer(self, path, method):
        level = self.level
        if method == "tar.zst":
            try:
                from compression import zstd  # python 3.14 and up
            except ImportError:
                from backports import zstd
            return zstd.open(path, "wb", level=[1, 3, 5, 7, 10, 12, 15, 17, 19][level - 1])
        if method == "tar.gz":
            return gzip.open(path, "wb", compresslevel=level)
        return bz2.open(path, "wb", compresslevel=level) if method == "tar.bz2" else lzma.open(path, "wb", preset=level)

    def _copy(self, src, out, frac):
        done = 0
        while block := src.read(1 << 18):
            self.check_cancel()
            out.write(block)
            done += len(block)
            self._progress(min(frac(done), 1.0))

    def _write_pack(self, tmp, method, items):
        # items: name, is it a folder, size, date, and the path or how to open it
        total, before = sum(i[2] for i in items) or 1, 0

        def part(size, start):
            return lambda n: (start + min(n, size)) / total
        if method == "zip":
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=self.level) as new:
                for name, is_dir, size, stamp, opener in items:
                    entry = zipfile.ZipInfo(name + ("/" if is_dir else ""), stamp)
                    entry.compress_type = zipfile.ZIP_DEFLATED
                    entry.compress_level = self.level
                    if is_dir:
                        new.writestr(entry, b"")
                        continue
                    with _open(opener) as src, new.open(entry, "w", force_zip64=size > 2 ** 31) as out:
                        self._copy(src, out, part(size, before))
                    before += size
        elif method == "7z":
            self._write_7z(tmp, items, total)
        else:
            with self._squeezer(tmp, method) as out, tarfile.open(fileobj=out, mode="w|") as new:
                for name, is_dir, size, stamp, opener in items:
                    entry = tarfile.TarInfo(name)
                    entry.mtime = int(time.mktime((*stamp, 0, 0, -1)))
                    if is_dir:
                        entry.type, entry.mode = tarfile.DIRTYPE, 0o755
                        new.addfile(entry)
                        continue
                    entry.size = size
                    with _open(opener) as src:
                        new.addfile(entry, _Watched(src, self, part(size, before)))
                    before += size

    def _write_7z(self, tmp, items, total):
        import py7zr
        from py7zr.callbacks import ArchiveCallback
        job, state = self, {"done": 0}

        class Watch(ArchiveCallback):
            def report_start_preparation(self):
                pass

            def report_start(self, name, size):
                pass

            def report_update(self, size):
                job.check_cancel()
                state["done"] += int(size)
                job._progress(min(state["done"] / total, 1.0))

            def report_end(self, name, size):
                job.check_cancel()

            def report_warning(self, message):
                pass

            def report_postprocess(self):
                pass
        # 7z wants real files, so whatever sits inside another archive gets unpacked first
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, \
                py7zr.SevenZipFile(tmp, "w", filters=[{"id": py7zr.FILTER_LZMA2, "preset": self.level}]) as new:
            for n, (name, is_dir, size, stamp, opener) in enumerate(items):
                self.check_cancel()
                path = opener if isinstance(opener, str) else os.path.join(folder, str(n))
                if is_dir:
                    os.mkdir(path)
                elif path != opener:
                    with opener() as src, open(path, "wb") as f:
                        shutil.copyfileobj(src, f, 1 << 18)
                    when = time.mktime((*stamp, 0, 0, -1))
                    os.utime(path, (when, when))
                new.write(path, name, callback=Watch())
                if path != opener and not is_dir:
                    os.remove(path)


def _open(opener):
    return open(opener, "rb") if isinstance(opener, str) else opener()


class _Watched(io.BufferedIOBase):
    # passes reads through, keeping an eye on progress and cancel
    def __init__(self, src, job, frac):
        self.src, self.job, self.frac, self.got = src, job, frac, 0

    def readable(self):
        return True

    def seekable(self):
        return self.src.seekable()

    def seek(self, *args):
        return self.src.seek(*args)

    def tell(self):
        return self.src.tell()

    def read(self, n=-1):
        self.job.check_cancel()
        data = self.src.read(n)
        self.got += len(data)
        self.job._progress(min(self.frac(self.got), 1.0))
        return data


def _ready(img, ext):
    from convert import _fix_mode
    return _fix_mode(img, ext)


# --- what the window shows before you press the button

def note(info, method, target):
    # what comes out, and whether it will look or sound bad
    if method in CODECS:
        plan = plan_video(info, target, method)
        smaller = plan.width < info.width
        return f"{plan.width}x{plan.height}" if smaller else "same resolution", plan.rough
    if method in AUDIO_CODECS and kind_of(info) == "audio":
        rate = audio_rate(target * 8 / 1000 / info.duration * 0.985, method)
        return f"about {rate} kbps", rate < 64
    return "", False


def lowest(info, method):
    # smaller than this isn't possible, in bytes
    if method in CODECS:
        return int((30 + (24 if info.acodec else 0)) * 1000 / 8 * info.duration * 1.02)
    if method in AUDIO_CODECS and kind_of(info) == "audio":
        return int(audio_rate(0, method) * 1000 / 8 * info.duration * 1.02)
    return 0


class Preview(NamedTuple):
    size: str
    saved: str
    note: str
    careful: bool = False
    ok: bool = True
    at: float = None  # where the slider goes


def preview(infos, method, percent, limit, level):
    total = sum(i.size for i in infos)
    if not method.aims:
        speed = "Fastest" if level == 1 else "Smallest" if level == 9 else f"Level {level} of 9"
        packed = {"video", "audio", "image", "animation", "pdf", "office"}
        text = "Nothing gets lost" + (", all in one file" if len(infos) > 1 else "")
        if method.key in PACKS and all(kind_of(i) in packed and i.ext not in ("wav", "bmp") for i in infos):
            text += ", but it won't shrink much"
        return Preview(human_size(total), speed, text, at=level)
    if limit == 0:
        return Preview(human_size(total), "", "Type a size, like 10", ok=False)

    def aim(info):
        want = min(limit, info.size) if limit else info.size * (1 - percent / 100)
        key = best_method(info) if method.key == "auto" else method.key
        return max(int(want), min(lowest(info, key), info.size)), int(want)
    targets = [aim(i) for i in infos]
    after = sum(t for t, _ in targets)
    saved = round((1 - after / total) * 100)
    at = min(max(saved if limit else percent, 10), 95)
    if limit and all(i.size <= limit for i in infos):
        return Preview(human_size(total), "", "Already under that", ok=False, at=at)
    sizes, saved = f"{human_size(total)}  →  {human_size(after)}", f"{saved}% smaller"
    if any(t > want for t, want in targets):
        return Preview(sizes, saved, "Can't go lower than this", True, at=at)
    if len(infos) > 1:
        return Preview(sizes, saved, f"{len(infos)} files, each on its own", at=at)
    text, rough = note(infos[0], method.key, targets[0][0])
    text = f"{text}, will be rough" if rough else f"{method.text} · {text}" if text else method.text
    return Preview(sizes, saved, text, rough, at=at)
