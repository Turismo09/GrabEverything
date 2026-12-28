# "Grab --test" runs this. github does it on every build to see if something's missing

import importlib
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import traceback
import wave

import compress
import convert
import engine

LIBS = ["yt_dlp_ejs", "mutagen", "pillow_heif", "pypdfium2", "resvg_py", "openpyxl", "py7zr", "tkinterdnd2"]


def _files(folder, ffmpeg):
    clip, song = os.path.join(folder, "clip.mp4"), os.path.join(folder, "song.wav")
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=3", "-f", "lavfi", "-i",
                    "sine=d=3", "-c:v", "libx264", "-crf", "12", "-c:a", "aac", clip], check=True, creationflags=convert.NO_WINDOW)
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "sine=d=3", song], check=True, creationflags=convert.NO_WINDOW)
    return clip, song


class Report:
    def __init__(self):
        self.lines, self.bad = [f"Grab {engine.VERSION} {sys.platform} frozen={getattr(sys, 'frozen', False)}"], 0

    def attempt(self, name, work, needed=True):
        try:
            self.lines.append(f"ok    {name} {work() or ''}")
        except Exception as e:
            self.bad += needed
            said = " ".join(str(e).split())[:300]
            self.lines.append(f"{'FAIL' if needed else 'skip'}  {name}: {type(e).__name__}: {said}\n{traceback.format_exc()}")
        print(self.lines[-1], flush=True)

    def write(self, path):
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(self.lines) + f"\nDONE bad={self.bad}\n")
        print(f"GRAB TEST DONE bad={self.bad}", flush=True)
        return 1 if self.bad else 0


def run(make_app):
    report = Report()
    attempt = report.attempt
    for lib in LIBS + (["pikepdf"] if sys.platform != "darwin" or os.uname().machine == "arm64" else []):
        attempt(lib, lambda lib=lib: importlib.import_module(lib) and "")
    ffmpeg = engine.find_ffmpeg()[0]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        clip, song = os.path.join(folder, "clip.mp4"), os.path.join(folder, "song.wav")
        attempt("ffmpeg", lambda: _files(folder, ffmpeg) and "")

        def job(cls, path, kind, **kw):
            info = convert.detect(path, ffmpeg)
            if cls is convert.ConvertJob:
                work = cls(queue.Queue(), [info], kind, ffmpeg, folder)
            else:
                work = cls(queue.Queue(), [info], ffmpeg, folder, kind, **kw)
            work.work()
            return f"{os.path.getsize(work.files[0])} bytes"
        for ext in ("mp3", "gif", "webm"):
            attempt(f"convert to {ext}", lambda ext=ext: job(convert.ConvertJob, clip, ext))
        for codec in ("h264", "h265", "av1", "vp9"):
            attempt(f"compress {codec}", lambda codec=codec: job(compress.CompressJob, clip, codec, ratio=0.5))
        for kind in (m.key for m in compress.ARCHIVE):
            attempt(f"pack {kind}", lambda kind=kind: job(compress.CompressJob, song, kind, level=5))

        def window():
            app = make_app()
            app.after(1500, lambda: app._set_tool("convert"))
            app.after(2500, lambda: app._set_tool("compress"))
            app.after(3500, app._toggle_settings)
            app.after(5000, app.destroy)
            app.mainloop()
            return f"{app.can_drop=}"
        attempt("window", window)
    return report.write("grab-test.txt")


def run_phone():
    # the phone version, github runs it in an emulator
    import phone
    import solver
    from PIL import Image
    app, report = phone._phone, Report()
    attempt = report.attempt
    folder = app.inbox / "test"
    folder.mkdir(exist_ok=True)
    picture, song, clip = folder / "picture.png", folder / "song.wav", folder / "clip.mp4"
    Image.linear_gradient("L").resize((900, 600)).convert("RGB").save(picture)
    with wave.open(str(song), "wb") as w:
        w.setparams((1, 2, 44100, 0, "NONE", ""))
        w.writeframes(bytes(range(256)) * 700)
    given = app.home / "test-clip.mp4"
    asked, get = [], phone.Handler._get

    def _get(self):
        asked.append(self.path.split("/", 2)[-1])
        get(self)

    def solve():
        try:
            return solver.run("console.log(JSON.stringify([1, 2, 3].map(x => x * 2)))")
        except Exception as e:
            raise RuntimeError(f"{e} The page asked for: {' '.join(asked[-15:]) or 'nothing'}")
    phone.Handler._get = _get
    attempt("solver", solve)
    attempt("https", lambda: f"{len(engine.http_get('https://pypi.org/pypi/yt-dlp/json', binary=True)[0])} bytes")
    if given.is_file():
        shutil.copy(given, clip)
    elif app.ffmpeg:
        attempt("ffmpeg", lambda: subprocess.run([app.ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=3", "-f", "lavfi", "-i",
                                                  "sine=d=3", "-c:v", "libx264", "-crf", "12", "-c:a", "aac", str(clip)], check=True) and "")
    parts = [app.home / "test-video.mp4", app.home / "test-audio.m4a"]
    if parts[0].is_file():  # only on iphones
        import apple
        joined = str(folder / "joined.mp4")

        def join():
            error = apple.run({"do": "merge", "video": str(parts[0]), "audio": str(parts[1]), "out": joined})
            if error:
                raise RuntimeError(error)
            info = convert.detect(joined, None)
            assert info.vcodec and info.acodec and info.duration > 3, vars(info)
            return info.detail
        attempt("join video and sound", join)
    print("left out:", sorted(convert.UNABLE), "video:", [m.key for m in compress.VIDEO], "audio:", [m.key for m in compress.AUDIO], flush=True)

    def job(path, tool, kind, **aim):
        got = app.check([str(path)], tool)
        if "error" in got:
            raise RuntimeError(got["error"])
        infos = app._infos(got["ids"])
        work = convert.ConvertJob(queue.Queue(), infos, kind, app.ffmpeg, str(app.out)) if tool == "convert" else \
            compress.CompressJob(queue.Queue(), infos, app.ffmpeg, str(app.out), kind, **aim)
        work.work()
        size = os.path.getsize(work.files[0])
        kept = app._keep(work.files[0])
        return f"{size} bytes, {json.dumps(kept)}"
    attempt("picture to pdf", lambda: job(picture, "convert", "pdf"))
    attempt("picture to jpg", lambda: job(picture, "convert", "jpg"))
    for kind in [m.key for m in compress.ARCHIVE]:
        attempt(f"pack {kind}", lambda kind=kind: job(song, "compress", kind, level=5))
    if clip.is_file():
        can = {f.ext for f in convert.targets(convert.detect(str(clip), app.ffmpeg))}
        for ext in [e for e in ("mp3", "m4a", "gif", "webm", "mov") if e in can]:
            attempt(f"video to {ext}", lambda ext=ext: job(clip, "convert", ext))
        for codec in [m.key for m in compress.VIDEO]:
            attempt(f"compress {codec}", lambda codec=codec: job(clip, "compress", codec, ratio=0.5))
    else:
        attempt("video", lambda: 1 / 0)

    def download():
        got = app.look("https://www.youtube.com/watch?v=jNQXAC9IVRw")
        if "error" in got:
            raise RuntimeError(got["error"])
        url, site, info, thumb = app.found[got["id"]]
        work = engine.make_job(queue.Queue(), url, site, info, thumb, engine.VIDEO, "Best", str(app.out), app.ffmpeg, solver.RUNTIME)
        work.work()
        return f"{os.path.basename(work.files[0])} {os.path.getsize(work.files[0])} bytes"
    attempt("youtube", download, needed=False)  # youtube blocks most servers
    return report.write(str(app.home / "test.txt"))
