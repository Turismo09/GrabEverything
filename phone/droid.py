# android only. gets ffmpeg ready and starts the app

import os
import shutil
import stat
import zipfile
from pathlib import Path


def unpack(packed, target):
    # the libraries ffmpeg needs come in a zip, with links in it that zipfile doesn't know about
    target, done = Path(target), Path(target) / ".ok"
    size = str(os.path.getsize(packed))
    if done.is_file() and done.read_text() == size:
        return
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    root = target.resolve()
    with zipfile.ZipFile(packed) as z:
        for item in z.infolist():
            path = target / item.filename
            if root not in [path.resolve(), *path.resolve().parents]:
                raise ValueError("bad path in the zip")
            if item.is_dir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            if stat.S_ISLNK(item.external_attr >> 16):
                os.symlink(z.read(item).decode(), path)
            else:
                with z.open(item) as src, open(path, "wb") as out:
                    shutil.copyfileobj(src, out)
    done.write_text(size)


def start(home, native, page, host):
    # native is the only folder android lets apps run programs from, and they have to be called lib*.so
    ffmpeg = os.path.join(native, "libffmpeg.so")
    try:
        libs = os.path.join(home, "ffmpeg")
        unpack(os.path.join(native, "libffmpeg.zip.so"), libs)
        os.environ["LD_LIBRARY_PATH"] = os.path.join(libs, "usr", "lib")
        os.environ["FONTCONFIG_PATH"] = "/system/etc"
    except Exception:
        import traceback
        traceback.print_exc()
        ffmpeg = None
    import phone
    return phone.start(home, ffmpeg=ffmpeg if ffmpeg and os.path.isfile(ffmpeg) else None, host=host, page=page)
