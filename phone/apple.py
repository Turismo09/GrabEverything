# iphone only. apps can't run other programs there, so no ffmpeg. apple's own video tools do the work (Media.m)

import ctypes
import json
import os
import time

import compress
import convert
import engine
from convert import ConvertError

VIDEO = ["mp4", "mov", "m4v"]
AUDIO = ["m4a", "wav", "aiff", "caf"]
CODECS = {"h264": "avc1", "h265": "hvc1"}
NAMES = {"avc1": "h264", "avc3": "h264", "hvc1": "hevc", "hev1": "hevc", "aac ": "aac", "mp4a": "aac", ".mp3": "mp3"}
OPENS = {"mp4", "mov", "m4v", "3gp", "m4a", "m4r", "mp3", "wav", "aac", "aiff", "caf", "flac", "ac3", "au"}

_probe = _frame = _start = _poll = _cancel = None


def connect(probe, frame, start, poll, cancel):
    # addresses of the functions in Media.m
    global _probe, _frame, _start, _poll, _cancel
    text, number = ctypes.c_char_p, ctypes.c_int
    _probe = ctypes.CFUNCTYPE(number, text, ctypes.c_void_p, number)(probe)
    _frame = ctypes.CFUNCTYPE(number, text, ctypes.c_double, text)(frame)
    _start = ctypes.CFUNCTYPE(number, text)(start)
    _poll = ctypes.CFUNCTYPE(ctypes.c_double, number, ctypes.c_void_p, number)(poll)
    _cancel = ctypes.CFUNCTYPE(None, number)(cancel)


def run(todo, progress=None, check=None):
    # gives back None when it worked, else what went wrong
    if os.path.exists(todo["out"]):
        os.remove(todo["out"])
    job, said = _start(json.dumps(todo).encode()), ctypes.create_string_buffer(400)
    try:
        while True:
            at = _poll(job, said, len(said))
            if at < 0:
                return said.value.decode("utf-8", "replace") or "it didn't work"
            if at >= 2:
                return None
            if progress:
                progress(min(at, 1.0))
            if check:
                check()
            time.sleep(0.15)
    except BaseException:
        _cancel(job)
        raise


# --- downloads

class MergerPP(engine.yt_dlp.postprocessor.common.PostProcessor):
    # takes the place of yt-dlp's ffmpeg one
    available = True

    def can_merge(self):
        return True

    def run(self, info):
        files = info["__files_to_merge"]
        sound = [i for i, f in enumerate(info["requested_formats"]) if f.get("vcodec") == "none"]
        if len(files) != 2 or len(sound) != 1:
            raise ConvertError("Can't put this one together on an iPhone.")
        temp = info["filepath"] + ".merge.mp4"
        error = run({"do": "merge", "video": files[1 - sound[0]], "audio": files[sound[0]], "out": temp})
        if error:
            raise ConvertError(f"Couldn't put the video together. {error}"[:160])
        os.replace(temp, info["filepath"])
        return files, info


def _options(old):
    def build(mode, quality, *args, **kw):
        opts = old(mode, quality, *args, **kw)
        if mode == engine.VIDEO:
            # iphones only play h264 in here, that goes up to 1080p on youtube
            height = engine.TIER_HEIGHT.get(quality)
            opts["format"] = "bv*[vcodec^=avc1][ext=mp4]+ba[ext=m4a]/b[vcodec^=avc1][ext=mp4]/b[ext=mp4]/b"
            opts["format_sort"] = [f"res:{height}" if height else "res", "fps", "proto"]
            opts["merge_output_format"] = "mp4"
        return opts
    return build


def _tiers(old):
    def tiers(info):
        formats = info.get("formats") or []
        plays = [f for f in formats if (f.get("vcodec") or "avc1").startswith(("avc", "h264", "none"))]
        return old({**info, "formats": plays}) or old(info)
    return tiers


class FixupM4aPP(MergerPP):
    # sound from youtube comes in a kind of m4a that some apps can't play
    def run(self, info):
        temp = info["filepath"] + ".fixed.m4a"
        if run({"do": "merge", "audio": info["filepath"], "out": temp}) is None:
            os.replace(temp, info["filepath"])
        return [], info


# --- files

def _targets(old):
    def targets(info):
        # moving pictures from a video or the other way needs ffmpeg
        no = {"video": {"gif", "webp"}, "animation": set(VIDEO)}.get(info.kind, ())
        return [f for f in old(info) if f.ext not in no]
    return targets


def probe_media(info, _ffmpeg):
    said = ctypes.create_string_buffer(2000)
    if convert._own_ext(info.path) not in OPENS or not _probe(info.path.encode(), said, len(said)):
        return False
    got = json.loads(said.value)
    video, audio = got.get("video"), got.get("audio")
    if not video and not audio:
        return False
    info.duration, info.ext, info.kind = got["duration"], convert._own_ext(info.path), "video" if video else "audio"
    info.acodec = NAMES.get(audio, audio)
    bits = []
    if video:
        info.vcodec, info.fps = NAMES.get(video, video), got["fps"]
        info.width, info.height = got["width"], got["height"]
        bits.append(f"{info.width}x{info.height}")
    info.detail = " · ".join(bits + ([engine.human_time(info.duration)] if info.duration else []))
    return True


def video_frame(info, _ffmpeg):
    path = info.path + ".frame.jpg"
    try:
        if not _frame(info.path.encode(), min(info.duration * 0.1, 30), path.encode()):
            return None
        with convert.Image.open(path) as img:
            return img.convert("RGB")
    except Exception:
        return None
    finally:
        if os.path.exists(path):
            os.remove(path)


def _encode(job, tmp, ext, video=None, sound=None, lo=0.0, hi=1.0):
    todo = {"do": "encode", "src": job.info.path, "out": tmp, "type": ext, "video": video, "audio": sound}
    return run(todo, lambda at: job._progress(lo + (hi - lo) * at), job.check_cancel)


def convert_media(job, tmp):
    info, ext = job.info, job.ext
    video = None
    if ext in VIDEO:
        size = info.width * info.height
        video = {"codec": "avc1", "width": info.width, "height": info.height, "fps": info.fps,
                 "kbps": int(min(max(size * (info.fps or 30) * 0.11 / 1000, 800), 60000))}
    error = _encode(job, tmp, ext, video, {"kbps": 192} if info.acodec else None)
    if error:
        raise ConvertError(f"Couldn't convert it. {error}"[:160])


def compress_video(job, tmp, target, codec):
    info, plan = job.info, compress.plan_video(job.info, target, codec)
    rate, sound = int(plan.video * 0.95), {"kbps": plan.audio} if info.acodec else None
    for turn in range(3):
        error = _encode(job, tmp, os.path.splitext(tmp)[1][1:], {
            "codec": CODECS[codec], "width": plan.width, "height": plan.height, "fps": plan.fps, "kbps": rate}, sound)
        if error:
            raise ConvertError(f"Couldn't compress it. {error}"[:160])
        size = os.path.getsize(tmp)
        if size <= (target if job.limit else target * 1.03) or rate <= 40:
            return
        rate = max(int(min(rate - (size - target) * 8 / 1000 / info.duration * 1.1, rate * 0.95)), 40)


def compress_audio(job, tmp, target, ext):
    room = target * 8 / 1000 / job.info.duration * 0.97
    for _ in range(4):
        rate = max(int(room), 32)
        error = _encode(job, tmp, ext, None, {"kbps": rate})
        if error:
            raise ConvertError(f"Couldn't compress it. {error}"[:160])
        if os.path.getsize(tmp) <= target or rate == 32:
            return
        room = min(rate - (os.path.getsize(tmp) - target) * 8 / 1000 / job.info.duration, rate * 0.93)


def take_over():
    inside = engine.yt_dlp.YoutubeDL.__init__.__globals__
    inside["FFmpegMergerPP"], inside["FFmpegFixupM4aPP"] = MergerPP, FixupM4aPP
    engine.build_ydl_options = _options(engine.build_ydl_options)
    engine.video_tiers = _tiers(engine.video_tiers)
    engine.SOUND, engine.AUDIO_CHOICES = "M4A", ["Best"]
    convert._probe_media, convert._video_frame = probe_media, video_frame
    convert.ConvertJob._ffmpeg = convert_media
    compress.CompressJob._video, compress.CompressJob._audio = compress_video, compress_audio
    convert.leave_out(None)
    compress.VIDEO = [m for m in compress.VIDEO if m.key in CODECS]
    compress.AUDIO = [m for m in compress.AUDIO if m.key == "m4a"]
    compress.IMAGE, compress.MOVING = ([m for m in group if m.key not in convert.UNABLE] for group in (compress.IMAGE, compress.MOVING))
    convert.UNABLE.update(set(convert.VIDEO + convert.AUDIO) - set(VIDEO + AUDIO))
    convert.targets = _targets(convert.targets)


def begin(home, out, *functions):
    connect(*functions)
    import phone
    return phone.start(home, out=out, apple=True)
