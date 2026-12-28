# gets the ffmpeg the android app needs, run this before gradle
# it's made to sit next to that project's python and shares some libraries with it, so those get picked out too

import hashlib
import io
import stat
import struct
import sys
import urllib.request
import zipfile
from pathlib import Path

URL = "https://repo1.maven.org/maven2/io/github/junkfood02/youtubedl-android/{0}/0.18.1/{0}-0.18.1.aar"
PARTS = {"ffmpeg": ("ffmpeg", "0a87ffa6cf912b0fe76c1a99b9107f543ee2f247935fae2c71f0822eb7bc5f49"),
         "library": ("python", "579b5fb480892b1abc2b218c2089699d52759cc8d7ba256bf876453f0365faef")}
# every phone has these
SYSTEM = {f"lib{x}.so" for x in ("c", "m", "dl", "log", "z", "android", "EGL", "GLESv1_CM", "GLESv2", "GLESv3", "OpenSLES", "mediandk",
                                 "camera2ndk", "vulkan", "jnigraphics", "nativewindow", "aaudio")}


def needs(data):
    # names of the libraries a 64 bit program or library wants
    if data[:4] != b"\x7fELF":
        return []
    start, = struct.unpack_from("<Q", data, 32)
    size, count = struct.unpack_from("<HH", data, 54)
    parts = [struct.unpack_from("<IIQQQQQQ", data, start + i * size) for i in range(count)]
    tags = []
    for kind, _, offset, _, _, length, *_ in parts:
        if kind == 2:
            tags = [struct.unpack_from("<qQ", data, offset + i) for i in range(0, length, 16)]
    if (0, 0) in tags:
        tags = tags[:tags.index((0, 0))]
    names = next((value for tag, value in tags if tag == 5), None)
    if names is None:
        return []
    names = next(names - at + offset for kind, _, offset, at, _, length, *_ in parts if kind == 1 and at <= names < at + length)
    found = [names + value for tag, value in tags if tag == 1]
    return [data[at:data.index(b"\0", at)].decode() for at in found]


class Libs:
    def __init__(self, packed):
        self.zip = zipfile.ZipFile(io.BytesIO(packed))
        self.items = {i.filename.rsplit("/", 1)[-1]: i for i in self.zip.infolist() if ".so" in i.filename and i.filename.count("/") == 2}

    def get(self, name):
        for _ in range(9):  # follows links
            item = self.items.get(name)
            if item is None:
                return None
            data = self.zip.read(item)
            if not stat.S_ISLNK(item.external_attr >> 16):
                return data
            name = data.decode().rsplit("/", 1)[-1]


def pick(program, places):
    got, missing, todo = {}, {}, [("ffmpeg", n) for n in needs(program)]
    while todo:
        who, name = todo.pop()
        if name in got or name in missing:
            continue
        data = next(filter(None, (p.get(name) for p in places)), None)
        if data:
            got[name] = data
            todo += [(name, n) for n in needs(data)]
        elif name not in SYSTEM:
            missing[name] = who
    return got, missing


def main(folder):
    packs = {}
    for part, (_, want) in PARTS.items():
        with urllib.request.urlopen(URL.format(part), timeout=60) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != want:
            sys.exit(f"::error::{part} isn't the file it should be")
        packs[part] = zipfile.ZipFile(io.BytesIO(data))
    for abi in ("arm64-v8a", "x86_64"):  # phones, github's test phone
        program = packs["ffmpeg"].read(f"jni/{abi}/libffmpeg.so")
        got, missing = pick(program, [Libs(packs[part].read(f"jni/{abi}/lib{name}.zip.so")) for part, (name, _) in PARTS.items()])
        out = folder / abi
        out.mkdir(parents=True, exist_ok=True)
        (out / "libffmpeg.so").write_bytes(program)
        with zipfile.ZipFile(out / "libffmpeg.zip.so", "w", zipfile.ZIP_DEFLATED) as z:
            for name in sorted(got):
                z.writestr(zipfile.ZipInfo(f"usr/lib/{name}"), got[name], zipfile.ZIP_DEFLATED)
        print(abi, len(got), "libraries,", (out / "libffmpeg.zip.so").stat().st_size // 1000, "KB", flush=True)
        for name, who in missing.items():
            print(f"::error::{abi}: {who} needs {name}")


if __name__ == "__main__":
    main(Path(__file__).parent / "app" / "src" / "main" / "jniLibs")
