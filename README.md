<p align="center"><img src="assets/banner.png" alt="Grab" width="100%"></p>

# Grab

Desktop app for downloading videos and everything. Works with YouTube, TikTok, Instagram, Spotify and basically
anything [yt-dlp](https://github.com/yt-dlp/yt-dlp) supports.

## Features

- paste a link (or just copy one), pick a quality, download
- MP4 up to 8K, or MP3 at 320/192/128 kbps with cover art
- shows the file size before you download
- download queue, 1-3 at a time
- YouTube playlists, Spotify songs/albums/playlists (matched on YouTube and tagged)
- can use your browser's cookies for Instagram, Facebook, X and Reddit
- yt-dlp updates itself once a day

![settings](assets/settings.png)

## Download

Get `Grab.exe` from [Releases](../../releases) and run it. Nothing to install.

- Windows may say "Windows protected your PC" because the exe isn't signed. Click More info > Run anyway.
- YouTube needs [Deno](https://deno.com). If you don't have it, Grab shows an "Install Deno" button.

## Run from source

Windows: install [Python 3.10+](https://www.python.org/downloads/) (tick "Add python.exe to PATH"), then run
`start.bat`. It installs the requirements and updates yt-dlp once a day.

Mac/Linux (not tested):

```
pip install -r requirements.txt
python grab.py
```

To build the exe yourself, run `build.bat`. It makes `dist\Grab.exe`.

## Notes

- shortcuts: `Ctrl+V` paste, `Enter` download, `Esc` clear
- settings and history are saved in `~/.grab_settings.json` and `~/.grab_history.json`
- if a site stops working, update yt-dlp (Settings > Update)
- only download stuff you're allowed to

## Credits

[yt-dlp](https://github.com/yt-dlp/yt-dlp), [FFmpeg](https://ffmpeg.org),
[CustomTkinter](https://github.com/TomSchimansky/CustomTkinter), [Pillow](https://python-pillow.org),
[mutagen](https://github.com/quodlibet/mutagen). Site logos are from [Simple Icons](https://simpleicons.org) (CC0)
and are trademarks of their sites. Screenshots show open movies by [Blender Studio](https://studio.blender.org/films/)
(CC BY).
