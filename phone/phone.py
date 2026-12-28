# the phone app. same engine as on pc, but the window is a web page this serves to itself

import datetime as dt
import importlib.metadata
import io
import json
import mimetypes
import os
import queue
import re
import secrets
import shutil
import sys
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
if (HERE.parent / "engine.py").is_file():  # on a pc, for testing
    sys.path[:0] = [str(HERE), str(HERE.parent)]

import updater

THUMB = (480, 270)
LANES = {"download": 2, "convert": 1, "compress": 1}


def _bundled():
    try:
        return importlib.metadata.version("yt-dlp")
    except Exception:
        return ""


class Phone:
    def __init__(self, home, out=None, ffmpeg=None, host=None, page=None, apple=False):
        # host is the android side: keep(path) puts a file in Downloads, gone(uri), busy(how many)
        global engine, compress, convert, art, solver
        self.home, self.host = Path(home), host
        self.out = Path(out or self.home / "out")
        self.inbox = self.home / "inbox"
        shutil.rmtree(self.inbox, ignore_errors=True)
        for folder in (self.out, self.inbox):
            folder.mkdir(parents=True, exist_ok=True)
        updater.FROZEN, updater.LIB, updater._bundled = True, self.home / "yt-dlp", _bundled
        updater.use_newest()
        try:  # iphones have no certificates python can use
            import certifi
            os.environ.setdefault("SSL_CERT_FILE", certifi.where())
        except ImportError:
            pass
        import art
        import compress
        import convert
        import engine
        import solver
        engine.SETTINGS_FILE = self.home / "settings.json"
        engine.HISTORY_FILE = self.home / "history.json"
        convert.FileJob.beside = False
        self.ffmpeg, self.where = ffmpeg, host.where() if host else "The Files app > On My iPhone > Grab" if apple else str(self.out)
        if apple:
            import apple as tools
            tools.take_over()
        self._what_works()
        self.page = page or HERE / "page"
        self.settings = engine.load_settings()
        self.events = queue.Queue()
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.version = 1
        self.jobs = {}
        self.rows = {}  # id: what the page shows
        self.found = {}  # id: (url, site, info, thumb)
        self.files = {}  # id: FileInfo
        self.pics = {}  # id: jpeg
        self.busy = 0
        solver.wake = self.touch
        for entry in reversed(engine.load_history()):
            self.rows[entry["id"]] = entry
        threading.Thread(target=self._listen, daemon=True).start()

    def _what_works(self):
        if not self.ffmpeg:
            return
        encoders = convert.ffmpeg_encoders(self.ffmpeg)
        if not encoders:
            print("ffmpeg doesn't start")
            self.ffmpeg = None
            return
        convert.leave_out(encoders)
        compress.leave_out(encoders)

    # --- what the page sees

    def touch(self):
        with self.changed:
            self.version += 1
            self.changed.notify_all()

    def state(self, seen):
        with self.changed:
            if seen == self.version:
                self.changed.wait(25)
            rows = [{k: v for k, v in r.items() if k != "thumb"} | {"pic": bool(r.get("thumb")), "ago": engine.human_when(r.get("when"))}
                    for r in reversed(list(self.rows.values()))]
            return {"v": self.version, "rows": rows, "solve": list(solver.waiting)}

    def about(self):
        return {"app": engine.VERSION, "ytdlp": engine.ytdlp_version(), "lines": art.LINES, "settings": self.settings,
                "ffmpeg": bool(self.ffmpeg), "where": self.where}

    def _jpeg(self, img, size=THUMB):
        img = img.convert("RGB")
        img.thumbnail(size)
        data = io.BytesIO()
        img.save(data, "JPEG", quality=82)
        return data.getvalue()

    # --- links

    def look(self, url):
        url = url.strip()
        if not engine.looks_like_link(url):
            return {"error": "That's not a link."}
        site = engine.detect_platform(url)
        try:
            info, thumb = engine.look_up(url, site, None, self.ffmpeg, solver.RUNTIME)
        except Exception as e:
            return {"error": engine.explain_error(e, solver.RUNTIME)[0]}
        key = uuid.uuid4().hex
        self.found = {key: (url, site, info, thumb)}  # only the last one matters
        self.pics = {k: v for k, v in self.pics.items() if k in self.files}
        if thumb is not None:
            self.pics[key] = self._jpeg(thumb)
        kind, meta = engine.describe(info, site)
        playlist = engine.youtube_playlist_id(url) if site == "youtube" and info["_kind"] == "video" else None
        return {"id": key, "site": site, "siteName": engine.PLATFORMS[site]["name"], "title": info.get("title") or "Untitled",
                "kind": kind, "meta": meta, "pic": thumb is not None, "audioOnly": engine.audio_only(info, site),
                "playlist": f"https://www.youtube.com/playlist?list={playlist}" if playlist else None,
                "modes": {name: self._choices(info, mode) for name, mode in (("Video", engine.VIDEO), ("Audio", engine.AUDIO))}}

    def _choices(self, info, mode):
        values, start = engine.qualities(info, mode, self.settings)
        return {"start": start, "all": [[v, engine.size_text(info, mode, v)] for v in values]}

    def get(self, id, mode, quality):
        if id not in self.found:
            return {"error": "Look it up again."}
        url, site, info, thumb = self.found[id]
        mode = engine.AUDIO if mode == "Audio" else engine.VIDEO
        if not engine.audio_only(info, site):
            self.settings["mode"] = mode
        self.settings["audio_quality" if mode == engine.AUDIO else "video_quality"] = quality
        engine.save_settings(self.settings)
        return self._add(engine.make_job(self.events, url, site, info, thumb, mode, quality, str(self.out),
                                         self.ffmpeg, solver.RUNTIME))

    # --- files

    def upload(self, name, body, size):
        key = uuid.uuid4().hex
        folder = self.inbox / key
        folder.mkdir()
        path = folder / engine.safe_filename(os.path.basename(name))
        with open(path, "wb") as f:
            while size > 0 and (chunk := body.read(min(size, 1 << 20))):
                f.write(chunk)
                size -= len(chunk)
        if size:
            shutil.rmtree(folder, ignore_errors=True)
            return {"error": "The file didn't come through."}
        return {"path": str(path)}

    def _inbox_file(self, path):
        path = Path(path).resolve()
        if self.inbox.resolve() not in path.parents:
            raise ValueError("not from the inbox")
        return str(path)

    def check(self, paths, tool):
        infos = convert.detect_all([self._inbox_file(p) for p in paths], self.ffmpeg)
        good = [i for i in infos if (not i.problem if tool == "convert" else i.size and i.problem != "Couldn't open the file.")]
        if tool == "convert" and good and not convert.common_targets(good):
            good = [i for i in good if i.kind == good[0].kind]
        if not good:
            self._sweep()
            return {"error": infos[0].problem or "The file is empty."}
        keys = [uuid.uuid4().hex for _ in good]
        self.files = {k: v for k, v in self.files.items() if v.tool != tool}
        for key, info in zip(keys, good):
            info.tool = tool
            self.files[key] = info
        first = good[0]
        if first.thumb is not None:
            self.pics[keys[0]] = self._jpeg(first.thumb)
        self._sweep()
        out = {"ids": keys, "pic": first.thumb is not None, "skipped": len(infos) - len(good),
               "title": first.name if len(good) == 1 else f"{first.name} + {len(good) - 1} more",
               "kind": first.label or "File" if len(good) == 1 else f"{len(good)} files",
               "meta": "  ·  ".join(x for x in (first.detail if len(good) == 1 else "", engine.human_size(sum(i.size for i in good))) if x)}
        if tool == "convert":
            out["formats"] = [[f.ext, f.name, f.group] for f in convert.common_targets(good)]
        else:
            methods, start = compress.methods_for(good)
            out["methods"], out["start"] = [[m.key, m.name, m.text, m.aims] for m in methods], start
        return out

    def _infos(self, ids):
        return [self.files[i] for i in ids]

    def search(self, ids, text):
        return [f.ext for f in convert.search(convert.common_targets(self._infos(ids)), text)]

    def plan(self, ids, method, percent, limit, level):
        infos = self._infos(ids)
        return compress.preview(infos, self._method(infos, method), percent, limit, level)._asdict()

    def _method(self, infos, key):
        return next(m for m in compress.methods_for(infos)[0] if m.key == key)

    def convert(self, ids, ext):
        return self._add(convert.ConvertJob(self.events, self._infos(ids), ext, self.ffmpeg, str(self.out)))

    def compress(self, ids, method, percent, limit, level):
        infos = self._infos(ids)
        aim = dict(level=level) if not self._method(infos, method).aims else \
            dict(limit=limit) if limit else dict(ratio=1 - percent / 100)
        return self._add(compress.CompressJob(self.events, infos, self.ffmpeg, str(self.out), method, **aim))

    def _sweep(self):
        # uploads nobody needs anymore
        needed = {i.path for i in self.files.values()}
        for job in self.jobs.values():
            if self.rows.get(job.row, {}).get("state") in ("queued", "running", "failed", "cancelled"):
                needed |= {i.path for i in getattr(job, "infos", [])}
        for folder in self.inbox.iterdir():
            age = time.time() - folder.stat().st_mtime
            if age > 900 and not any(str(p.resolve()) in needed for p in folder.iterdir()):
                shutil.rmtree(folder, ignore_errors=True)

    # --- the list

    def _add(self, job, row=None):
        with self.lock:
            if any(j.key == job.key and self.rows.get(j.row, {}).get("state") in ("queued", "running") for j in self.jobs.values()):
                return {"error": "Already added"}
            job.row = row or uuid.uuid4().hex
            self.jobs[job.id] = job
            thumb = None
            if job.thumb is not None:
                try:
                    thumb = art.to_b64_jpeg(job.thumb)
                except Exception:
                    pass
            self.rows[job.row] = {"id": job.row, "title": job.title, "label": job.label, "site": job.site, "state": "queued",
                                  "noun": job.noun, "thumb": thumb, "text": "Waiting"}
            self._pump()
        self.touch()
        return {"ok": True}

    def _pump(self):
        free = dict(LANES, download=self.settings["parallel"])

        def lane(job):
            return job.site if job.site in free else "download"
        for job in self.jobs.values():
            if job.state == "running":
                free[lane(job)] -= 1
        for job in sorted(self.jobs.values(), key=lambda j: j.id):
            if job.state == "queued" and free[lane(job)] > 0:
                free[lane(job)] -= 1
                self.rows[job.row].update(state="running", text="Starting...")
                job.start()
        busy = sum(j.state in ("queued", "running") for j in self.jobs.values())
        if busy != self.busy:
            self.busy = busy
            if self.host:
                self.host.busy(busy)

    def _listen(self):
        while True:
            _, job_id, kind, data = self.events.get()
            try:
                self._event(self.jobs[job_id], kind, data)
            except Exception:
                import traceback
                traceback.print_exc()
            self.touch()

    def _event(self, job, kind, data):
        row = self.rows[job.row]
        if kind in ("progress", "stage"):
            if data.get("frac") is not None:
                row["frac"] = data["frac"]
            item = f"{data['item'][0]} of {data['item'][1]}" if data.get("item") else None
            if kind == "stage":
                parts = [item, data["text"]]
            else:
                speed = f"{engine.human_size(data['speed'])}/s" if data.get("speed") else None
                left = f"{engine.human_time(data['eta'])} left" if data.get("eta") else None
                parts = [item, f"{data['frac'] * 100:.0f}%" if data.get("frac") is not None else None, speed, left]
            row["text"] = " · ".join(p for p in parts if p)
            return
        if kind == "done":
            files = [f for f in data["files"] if os.path.isfile(f)]
            size = sum(os.path.getsize(f) for f in files)
            kept = [{"name": os.path.basename(f), "path": self._keep(f)} for f in files]
            row.update(state="done", files=kept, count=len(kept), bytes=size, failed=data["failed"],
                       when=dt.datetime.now().isoformat(timespec="seconds"))
            row["text"] = " · ".join(p for p in (
                f"{len(kept)} {job.noun.lower()}s" if len(kept) != 1 else "", engine.human_size(size),
                f"{data['failed']} failed" if data["failed"] else "", getattr(job, "note", "") or "") if p)
            job.state = "done"
        elif kind == "cancelled":
            job.state = "cancelled"
            row.update(state="cancelled", text="Cancelled")
        else:
            job.state = "failed"
            row.update(state="failed", text=engine.explain_error(data, solver.RUNTIME)[0])
        with self.lock:
            self._pump()
        if kind == "done":
            self._remember()

    def _keep(self, path):
        if not self.host:
            return path
        folder = os.path.relpath(os.path.dirname(path), self.out).replace(os.sep, "/")
        kept = self.host.keep(path, "" if folder == "." else folder)
        if kept:
            os.remove(path)
        return kept or path

    def _remember(self):
        done = [r for r in self.rows.values() if r["state"] == "done"]
        engine.save_history(done[::-1])

    def row(self, id, do):
        with self.lock:
            row = self.rows.get(id)
            job = next((j for j in self.jobs.values() if j.row == id), None)
            if not row:
                return {}
            if do == "cancel" and job:
                if job.state == "running":
                    job.cancel.set()
                    row["text"] = "Cancelling..."
                elif job.state == "queued":
                    job.state = "cancelled"
                    row.update(state="cancelled", text="Cancelled")
            elif do == "retry" and job and row["state"] in ("failed", "cancelled"):
                self.jobs.pop(job.id)
                self._add(job.clone(), id)
            elif do == "remove" and row["state"] not in ("queued", "running"):
                self.rows.pop(id)
                if job:
                    self.jobs.pop(job.id)
                self._remember()
        self.touch()
        return {}

    def clear(self):
        for id in [k for k, r in self.rows.items() if r["state"] not in ("queued", "running")]:
            self.row(id, "remove")
        return {}

    def set(self, name, value):
        if name == "parallel" and value in (1, 2, 3):
            self.settings[name] = value
            engine.save_settings(self.settings)
            with self.lock:
                self._pump()
        return {}

    def update(self):
        try:
            text = updater.update(engine.ytdlp_version())[1]
        except Exception as e:
            text = f"Update failed: {str(e)[:120]}"
        return {"text": text.replace("restart Grab", "close Grab and open it again")}

    def answer(self, id, out=None, error=None):
        solver.answer(id, out, error)
        return {}


CALLS = {"look", "get", "check", "search", "plan", "convert", "compress", "row", "clear", "set", "update", "answer"}
CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-src 'self'; "
       "frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
# youtube's code runs in here. no network, no access to the rest of the page
BOX_CSP = "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' blob:; worker-src blob:"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    phone = key = None

    def log_message(self, *args):
        pass

    def _send(self, data, kind="application/json", code=200, csp=CSP, keep=False):
        if not isinstance(data, bytes):
            data = (data if isinstance(data, str) else json.dumps(data)).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy", csp)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "max-age=86400" if keep else "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _path(self):
        # every address starts with a random key, so other apps on the phone can't get in
        url = urllib.parse.urlsplit(self.path)
        parts = url.path.strip("/").split("/")
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost") or not secrets.compare_digest(parts[0].encode(), self.key.encode()):
            return None, None
        return parts[1:], dict(urllib.parse.parse_qsl(url.query))

    def do_GET(self):
        try:
            self._get()
        except (BrokenPipeError, ConnectionError):
            pass
        except Exception as e:
            self._send({"error": str(e)}, code=500)

    def _get(self):
        parts, query = self._path()
        phone = self.phone
        if parts is None:
            return self._send("no", "text/plain", 404)
        what, rest = (parts[0] if parts else "") or "index.html", parts[1:]
        if what == "state":
            return self._send(phone.state(int(query.get("v", 0))))
        if what == "about":
            return self._send(phone.about())
        if what == "solve" and int(rest[0]) in solver.waiting:
            return self._send(solver.waiting[int(rest[0])][0], "text/plain; charset=utf-8")
        if what == "pic" and rest[0] in phone.pics:
            return self._send(phone.pics[rest[0]], "image/jpeg", keep=True)
        if what == "rowpic" and phone.rows.get(rest[0], {}).get("thumb"):
            import base64
            return self._send(base64.b64decode(phone.rows[rest[0]]["thumb"]), "image/jpeg", keep=True)
        if what == "site" and rest[0] in engine.PLATFORMS:
            site = engine.PLATFORMS[rest[0]]
            data = io.BytesIO()
            art.badge(site["color"], site.get("letter"), site.get("glyph"), 96, site=rest[0]).save(data, "PNG")
            return self._send(data.getvalue(), "image/png", keep=True)
        if what == "logo.png":
            data = io.BytesIO()
            art.logo(192).save(data, "PNG")
            return self._send(data.getvalue(), "image/png", keep=True)
        if re.fullmatch(r"[a-z]+\.(html|css|js)", what) and not rest:
            kind = mimetypes.guess_type(what)[0] or "text/plain"
            return self._send((Path(phone.page) / what).read_bytes(), f"{kind}; charset=utf-8", csp=BOX_CSP if what == "box.html" else CSP)
        self._send("no", "text/plain", 404)

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        try:
            parts, query = self._path()
            if parts and parts[0] == "upload":
                return self._send(self.phone.upload(query.get("name", "file"), self.rfile, size))
            body = self.rfile.read(size)
            if not parts or parts[0] not in CALLS:
                return self._send("no", "text/plain", 404)
            self._send(getattr(self.phone, parts[0])(**json.loads(body or b"{}")))
        except (BrokenPipeError, ConnectionError):
            pass
        except Exception as e:
            self.close_connection = True
            self._send({"error": str(e) or type(e).__name__}, code=500)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


_phone = _server = None


def start(home, out=None, ffmpeg=None, host=None, page=None, port=0, apple=False):
    # gives back the address to open
    global _phone, _server
    if _phone is None:
        _phone = Phone(home, out, ffmpeg, host, page, apple)
        Handler.phone, Handler.key = _phone, secrets.token_urlsafe(24)
    if _server is None:
        _server = Server(("127.0.0.1", port), Handler)
        threading.Thread(target=_server.serve_forever, args=(0.2,), daemon=True).start()
    return f"http://127.0.0.1:{_server.server_port}/{Handler.key}/"


def restart():
    # iphones close the connection while the app sleeps. same address again, so the page just goes on
    global _server
    old, port = _server, _server.server_port
    old.shutdown()
    old.server_close()
    _server = None
    start(None, port=port)
    _phone.touch()


if __name__ == "__main__":
    folder = sys.argv[1] if len(sys.argv) > 1 else str(Path.home() / ".grab-phone")
    import engine as _e
    print(start(folder, ffmpeg=_e.find_ffmpeg()[0], port=8765), flush=True)
    threading.Event().wait()
