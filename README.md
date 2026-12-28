<p align="center"><img src="assets/banner.png" alt="Grab" width="100%"></p>

# Grab

App for downloading videos and everything, with a file converter and compressor built in. Works with YouTube, TikTok, Instagram,
Spotify and basically anything [yt-dlp](https://github.com/yt-dlp/yt-dlp) supports. Windows, Mac, Linux, Android and iPhone.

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

Everything is in [Releases](../../releases).

| | File | Tested? |
| --- | --- | --- |
| Windows | `Grab-...-windows.zip` | yes |
| Mac (M1 and newer) | `Grab-...-mac.zip` | not by a person yet |
| Mac (Intel) | `Grab-...-mac-intel.zip` | not by a person yet |
| Linux | `Grab-...-linux.tar.gz` | not by a person yet |
| Android 10+ | `Grab-...-android.apk` | **not tested on a real phone** |
| iPhone, iOS 15+ | `Grab-...-iphone.ipa` | **not tested on a real phone** |

GitHub builds these, opens each one and runs a quick check on it. If something breaks for you, open an issue.

### Windows

Extract the zip and run `Grab.exe`. Nothing to install. Keep the `_internal` folder next to the exe.

The exe isn't signed, so Windows or your antivirus might warn about it. If you'd rather not trust it, run from source
below, it's the same app.

### Mac

Extract the zip and open Grab. The first time, your Mac blocks it since it's not signed. Go to System Settings > Privacy &
Security, scroll down and click Open Anyway.

If a release has no `-mac.zip`, get the Intel one. It works on newer Macs too, your Mac asks to install Rosetta first.

### Linux

Extract it and run `Grab` in the folder. Made on Ubuntu 22.04, so anything about that new or newer should work.

### YouTube on computers

YouTube needs [Deno](https://deno.com). If you don't have it, Grab shows a button for it. Phones don't need it.

## Android (not tested)

1. Download the `.apk` on your phone and open it.
2. Your phone asks if your browser is allowed to install apps, allow it and go back.
3. If Play Protect warns you, that's because the app isn't from the Play Store. They don't allow YouTube downloaders there.

Files go to Downloads/Grab. You can also hit Share in YouTube or wherever and pick Grab.

- if a new version won't install over the old one, uninstall the old one first
- Google is starting to block apps from developers they haven't checked, some countries already have it. If that happens
  see [their page](https://developer.android.com/developer-verification) for how to allow it

## iPhone (not tested)

Apple doesn't let you just open the file, you put it on with a computer. This is called sideloading and it's free.

1. Download the `.ipa` on your computer.
2. Install [Sideloadly](https://sideloadly.io). On Windows it also needs iTunes and iCloud from Apple's site and not from
   the Microsoft Store, Sideloadly's page has the links.
3. Plug your iPhone in and tap Trust on it.
4. Drag the `.ipa` into Sideloadly, type your Apple ID and click Start. It's used to sign the app, make a spare Apple ID
   if you don't want to use your main one.
5. On the iPhone go to Settings > General > VPN & Device Management, tap your Apple ID and then Trust.
6. Go to Settings > Privacy & Security > Developer Mode and turn it on. The phone restarts.
7. Open Grab.

With a free Apple ID it stops opening after 7 days. Do step 4 again, or let Sideloadly refresh it by itself. Your files stay.
[AltStore](https://altstore.io) works too.

Files go to the Files app > On My iPhone > Grab.

- keep Grab open while it's working, iPhones pause apps you leave
- videos go up to 1080p and music is M4A, there's no FFmpeg on iPhones
- fewer types to convert and compress to, for the same reason

## What phones can't do

- PDF, SVG and HEIC files, and 7Z
- Word, PowerPoint and old Office files to PDF
- use your browser's cookies, so private stuff on Instagram, Facebook etc. won't download

## Run from source

Install [Python 3.10+](https://www.python.org/downloads/) first.

- Windows: tick "Add python.exe to PATH" in the installer, then run `start.bat`
- Mac and Linux: `sh start.sh`

Both install the requirements and update yt-dlp once a day.

To build it yourself, run `build.bat` on Windows (ends up in `dist`) or `bash build.sh` on Mac and Linux (ends up in `out`).
The phone versions have their own `build.sh` in `android` and `ios`. GitHub runs all of them, see
[build.yml](.github/workflows/build.yml), that works in your own fork too.

## Notes

- shortcuts: `Ctrl+V` paste, `Ctrl+O` pick files, `Enter` download/convert/compress, `Esc` clear (`Cmd` on Mac)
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
[comtypes](https://github.com/enthought/comtypes). The phone versions use [Chaquopy](https://chaquo.com/chaquopy/),
[youtubedl-android](https://github.com/yausername/youtubedl-android)'s FFmpeg (GPL) and
[Python-Apple-support](https://github.com/beeware/Python-Apple-support). Site logos are from [Simple Icons](https://simpleicons.org) (CC0)
and are trademarks of their sites. Screenshots show open movies by [Blender Studio](https://studio.blender.org/films/)
(CC BY).
