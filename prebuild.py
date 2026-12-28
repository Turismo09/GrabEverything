# makes the icons, version info and yt-dlp version file for the builds
from pathlib import Path

import art
import engine

out = Path("build")
out.mkdir(exist_ok=True)
art.write_ico(str(out / "grab.ico"))
art.write_icns(str(out / "grab.icns"))
(out / "ytdlp.txt").write_text(engine.ytdlp_version())

nums = tuple(int(x) for x in engine.VERSION.split("."))
nums = (nums + (0, 0, 0, 0))[:4]
(out / "version.txt").write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,
                    subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('FileDescription', 'Grab - video and music downloader'),
      StringStruct('FileVersion', '{engine.VERSION}'),
      StringStruct('InternalName', 'Grab'),
      StringStruct('OriginalFilename', 'Grab.exe'),
      StringStruct('ProductName', 'Grab'),
      StringStruct('ProductVersion', '{engine.VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""", "utf-8")
print(engine.VERSION)
