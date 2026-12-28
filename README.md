<p align="center"><img src="assets/banner.png" alt="Grab" width="100%"></p>

# Grab

Desktop app for downloading videos and everything, with a file converter and compressor built in. Works with YouTube, TikTok, Instagram,
Spotify and basically anything [yt-dlp](https://github.com/yt-dlp/yt-dlp) supports.

## Features

- paste a link (or just copy one), pick a quality, download
- MP4 up to 8K, or MP3 at 320/192/128 kbps with cover art
- shows the file size before you download
- download queue, 1-3 at a time
- YouTube playlists, Spotify songs/albums/playlists (matched on YouTube and tagged)
- can use your browser's cookies for Instagram, Facebook, X and Reddit
- tells you when there's a new yt-dlp, one click to update

## Convert files

![converter](assets/convert.png)

Open the Convert tab or drop files on the window. Grab checks what they are, shows the common formats and has a search
for the rest. Do one or a whole bunch at once, they get saved next to the originals.

| From | To |
| --- | --- |
| video | MP4, MOV, MKV, WebM, AVI, GIF and more, or just the audio |
| audio | MP3, WAV, M4A, FLAC, OGG, Opus, ringtones and more |
| pictures (HEIC and SVG too) | JPG, PNG, WebP, PDF, GIF, ICO, AVIF, HEIC and more |
| PDF | Word, JPG, PNG, text, web page |
| Excel, CSV, TSV, JSON | each other, web page |
| subtitles | SRT, VTT, ASS, LRC, text |
| ZIP, TAR | each other |
| Word, PowerPoint, text, old or OpenDocument files | PDF and each other, needs Microsoft Office or LibreOffice installed |

- PDF to Word keeps the text, headings and pictures, not the exact layout
- sheet to PDF needs Office or LibreOffice too
- doesn't do 7z, RAR, RAW camera photos or files with a password

## Compress files

![compressor](assets/compress.png)

Open the Compress tab, drop any file in, then drag the slider or type a size like "under 10 MB". Grab aims for exactly
that size, and tells you if it's going to look rough. Your original stays where it is.

| File | Types |
| --- | --- |
| video | H.264, H.265 (HEVC), AV1, VP9, MPEG-4 |
| audio | MP3, AAC, Opus, Vorbis, WMA, FLAC |
| pictures | JPG, WebP, AVIF, HEIC, PNG, GIF |
| PDF, Word, Excel, PowerPoint | stays the same type, the pictures inside get smaller |
| anything else | ZIP, 7Z, TAR.XZ, TAR.ZST, TAR.BZ2, TAR.GZ |

- H.264 plays everywhere. H.265 looks better at the same size but takes longer, AV1 even more so
- the archive types don't lose anything, so there you pick how hard it tries and not the size
- stuff that's already packed (games, zips, most videos) won't get much smaller as a ZIP or 7Z

![settings](assets/settings.png)

## Download

Get the zip from [Releases](../../releases), extract it and run `Grab.exe`. Nothing to install. Keep the `_internal`
folder next to the exe.

- The exe isn't signed, so Windows or your antivirus might warn about it. If you'd rather not trust it, run from
  source below, it's the same app.
- YouTube needs [Deno](https://deno.com). If you don't have it, Grab shows an "Install Deno" button.

## Run from source

Windows: install [Python 3.10+](https://www.python.org/downloads/) (tick "Add python.exe to PATH"), then run
`start.bat`. It installs the requirements and updates yt-dlp once a day.

Mac/Linux (not tested):

```
pip install -r requirements.txt
python grab.py
```

To build the exe yourself, run `build.bat`. The zip ends up in `dist`.

## Notes

- shortcuts: `Ctrl+V` paste, `Ctrl+O` pick files, `Enter` download/convert/compress, `Esc` clear
- settings and history are saved in `~/.grab_settings.json` and `~/.grab_history.json`
- if a site stops working, update yt-dlp (Settings > Update)
- only download stuff you're allowed to

## Credits

[yt-dlp](https://github.com/yt-dlp/yt-dlp), [FFmpeg](https://ffmpeg.org),
[CustomTkinter](https://github.com/TomSchimansky/CustomTkinter), [Pillow](https://python-pillow.org),
[mutagen](https://github.com/quodlibet/mutagen), [pypdfium2](https://github.com/pypdfium2-team/pypdfium2),
[pillow-heif](https://github.com/bigcat88/pillow_heif), [resvg](https://github.com/linebender/resvg),
[openpyxl](https://openpyxl.readthedocs.io), [pikepdf](https://github.com/pikepdf/pikepdf),
[py7zr](https://github.com/miurahr/py7zr), [tkinterdnd2](https://github.com/Eliav2/tkinterdnd2),
[comtypes](https://github.com/enthought/comtypes). Site logos are from [Simple Icons](https://simpleicons.org) (CC0)
and are trademarks of their sites. Screenshots show open movies by [Blender Studio](https://studio.blender.org/films/)
(CC BY).
