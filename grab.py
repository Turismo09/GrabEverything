# grab - video/audio downloader, yt-dlp + customtkinter

import ctypes
import datetime as dt
import os
import queue
import subprocess
import sys
import tempfile
import threading
import tkinter.font as tkfont
import traceback
import uuid
import webbrowser
from tkinter import filedialog, messagebox

import customtkinter as ctk

import updater

updater.use_newest()  # before engine imports yt_dlp

import art  # noqa: E402
import engine  # noqa: E402
from engine import AUDIO, AUDIO_QUALITIES, BROWSERS, GENERIC_TIERS, PLATFORMS, VIDEO, human_size, human_time  # noqa: E402

BG = "#0d0f14"
SURFACE = "#151821"
SURFACE_2 = "#1c2030"
SURFACE_3 = "#262b3e"
SELECTED = "#3a4160"
BORDER = "#252a3a"
TEXT = "#eceef5"
MUTED = "#8b91a5"
FAINT = "#5d6377"
ACCENT = "#ff4f64"
ACCENT_HOVER = "#e63b51"
GOOD = "#3ddc97"
WARN = "#f5b84a"
WARN_SOFT = "#3a2f17"
BAD = "#ff6b6b"
BAD_SOFT = "#3a1e25"

PAD = 28


class Fonts:
    def __init__(self):
        families = set(tkfont.families())

        def first(*names):
            return next((n for n in names if n in families), None)

        self.body = first("Segoe UI Variable Text", "Segoe UI")
        self.semibold = first("Segoe UI Variable Text Semibold", "Segoe UI Semibold")
        self.display = first("Segoe UI Variable Display", "Segoe UI")
        self.cache = {}

    def __call__(self, size, weight="normal"):
        key = (size, weight)
        if key not in self.cache:
            if weight == "semibold" and self.semibold:
                self.cache[key] = ctk.CTkFont(family=self.semibold, size=size)
            elif weight == "bold":
                self.cache[key] = ctk.CTkFont(family=self.display, size=size, weight="bold")
            else:
                self.cache[key] = ctk.CTkFont(family=self.body, size=size,
                                              weight="bold" if weight == "semibold" else "normal")
        return self.cache[key]


def ellipsize(text, font, width):
    if width <= 20 or font.measure(text) <= width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if font.measure(text[:mid].rstrip() + "…") <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "…"


def wrap_lines(text, font, width, max_lines=2):
    if width <= 20:
        return text
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if not current or font.measure(trial) <= width:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines - 1] + [" ".join(lines[max_lines - 1:])]
    return "\n".join(ellipsize(line, font, width) for line in lines)


def log_crash(text):
    try:
        with open(engine.CRASH_LOG, "a", encoding="utf-8") as f:
            f.write(f"\n--- {dt.datetime.now():%Y-%m-%d %H:%M:%S} · Grab {engine.VERSION}\n{text}")
    except Exception:
        pass
    try:
        sys.stderr.write(text)
    except Exception:
        pass  # pythonw has no console


class HistoryItem:
    def __init__(self, entry):
        self.id = "h-" + entry["id"]
        self.history_id = entry["id"]
        self.title = entry["title"]
        self.label = entry.get("label", "")
        self.site = entry.get("site")
        self.target = entry.get("path")
        self.count = entry.get("count", 1)
        self.bytes = entry.get("bytes")
        self.when = entry.get("when")
        self.failed = entry.get("failed", 0)
        self.thumb = None
        self.thumb_b64 = entry.get("thumb")
        self.noun = entry.get("noun", "Item")
        self.state = "done" if self.target and os.path.exists(self.target) else "missing"


class JobRow(ctk.CTkFrame):
    def __init__(self, app, master, item):
        super().__init__(master, fg_color=SURFACE, corner_radius=14, border_width=1, border_color=BORDER)
        self.app, self.item = app, item
        self.grid_columnconfigure(1, weight=1)

        self.thumb_img = ctk.CTkImage(self._thumb(), size=art.ROW_SIZE)
        ctk.CTkLabel(self, text="", image=self.thumb_img, width=art.ROW_SIZE[0]).grid(
            row=0, column=0, padx=(10, 14), pady=10)

        # fixed size on purpose, otherwise tk gets stuck in a resize loop
        self.mid = ctk.CTkFrame(self, fg_color="transparent", height=56)
        self.mid.grid(row=0, column=1, sticky="ew")
        self.mid.grid_propagate(False)
        self.mid.grid_columnconfigure(0, weight=1)
        self.mid.grid_rowconfigure((0, 4), weight=1)
        self.title_lbl = ctk.CTkLabel(self.mid, text="", font=app.font(14, "semibold"), text_color=TEXT,
                                      anchor="w", height=20)
        self.title_lbl.grid(row=1, column=0, sticky="ew")
        self.status_lbl = ctk.CTkLabel(self.mid, text="", font=app.font(12), text_color=MUTED, anchor="w",
                                       height=18, compound="left")
        self.status_lbl.grid(row=2, column=0, sticky="ew", pady=(1, 0))
        self.bar = ctk.CTkProgressBar(self.mid, height=4, corner_radius=2, progress_color=ACCENT, fg_color=SURFACE_2)
        self.bar.set(0)
        self.bar.grid(row=3, column=0, sticky="ew", pady=(7, 2))
        self.bar_spinning = False

        self.actions = ctk.CTkFrame(self, fg_color="transparent")
        self.actions.grid(row=0, column=2, padx=(10, 10))
        self.status_text = ""
        self.mid.bind("<Configure>", lambda _e: self._fit())
        self.refresh()

    def _thumb(self):
        item = self.item
        img = None
        if getattr(item, "thumb", None) is not None:
            img = art.fit_thumb(item.thumb, art.ROW_SIZE)
        elif getattr(item, "thumb_b64", None):
            img = art.from_b64_jpeg(item.thumb_b64)
        if img is None:
            glyph = "music" if item.site in ("spotify", "soundcloud") or "MP3" in item.label else "video"
            img = art.placeholder(art.ROW_SIZE, SURFACE_2, FAINT, glyph=glyph)
        return img

    def _fit(self):
        width = self.mid.winfo_width() - 4
        self.title_lbl.configure(text=ellipsize(self.item.title, self.app.font(14, "semibold"), width))
        self.status_lbl.configure(text=ellipsize(self.status_text, self.app.font(12), width - 20))

    def _status(self, text, color=MUTED, glyph=None, glyph_color=None):
        self.status_text = f" {text}" if glyph else text
        image = self.app.icon(glyph, glyph_color or color, 13) if glyph else self.app.blank_icon
        self.status_lbl.configure(image=image, text_color=color)  # ctk ignores image=None
        self._fit()

    def _spin(self, on):
        if on and not self.bar_spinning:
            self.bar.configure(mode="indeterminate")
            self.bar.start()
        elif not on and self.bar_spinning:
            self.bar.stop()
            self.bar.configure(mode="determinate")
        self.bar_spinning = on

    def _buttons(self, *specs):
        for child in self.actions.winfo_children():
            child.destroy()
        for glyph, command in specs:
            self.app.icon_button(self.actions, glyph, command).pack(side="left", padx=2)

    def refresh(self):
        item, app = self.item, self.app
        state = item.state
        self._spin(False)
        if state in ("queued", "running"):
            self.bar.grid()
            self.bar.set(getattr(item, "frac", None) or 0)
        else:
            self.bar.grid_remove()

        if state == "queued":
            self._status(f"Waiting · {item.label}", FAINT)
            self._buttons(("close", lambda: app.remove_item(item)))
        elif state == "running":
            self._status(f"Starting · {item.label}", MUTED, "download", ACCENT)
            self._buttons(("close", lambda: app.cancel_job(item)))
        elif state == "done":
            bits = ["Saved", item.label]
            if item.count > 1:
                bits.append(f"{item.count} files")
            if item.bytes:
                bits.append(human_size(item.bytes))
            if item.failed:
                bits.append(f"{item.failed} skipped")
            when = engine.human_when(item.when)
            if when:
                bits.append(when)
            self._status(" · ".join(bits), MUTED, "check", GOOD)
            buttons = []
            if item.target and os.path.isfile(item.target):
                buttons.append(("play", lambda: engine.open_file(item.target)))
            buttons += [("folder", lambda: engine.reveal(item.target, app.settings["folder"])),
                        ("close", lambda: app.remove_item(item))]
            self._buttons(*buttons)
        elif state == "failed":
            self._status(item.error or "Failed", BAD, "error")
            self._buttons(("retry", lambda: app.retry_job(item)), ("close", lambda: app.remove_item(item)))
        elif state == "cancelled":
            self._status(f"Cancelled · {item.label}", FAINT)
            self._buttons(("retry", lambda: app.retry_job(item)), ("close", lambda: app.remove_item(item)))
        elif state == "missing":
            self._status("File missing", FAINT, "warning", WARN)
            self._buttons(("close", lambda: app.remove_item(item)))

    def show_progress(self, p):
        self._spin(False)
        if p["frac"] is not None:
            self.bar.set(max(0.0, min(1.0, p["frac"])))
        parts = []
        if p.get("item"):
            parts.append(f"{self.item.noun} {p['item'][0]} of {p['item'][1]}")
        if p["frac"] is not None:
            parts.append(f"{p['frac'] * 100:.0f}%")
        if p.get("speed"):
            parts.append(f"{human_size(p['speed'])}/s")
        if p.get("eta") is not None:
            parts.append(f"{human_time(p['eta'])} left")
        parts.append(self.item.label)
        self._status(" · ".join(parts), MUTED, "download", ACCENT)

    def show_stage(self, d):
        text = d["text"]
        if d.get("item"):
            text = f"{self.item.noun} {d['item'][0]} of {d['item'][1]} · {text}"
        if d.get("frac") is not None:
            self._spin(False)
            self.bar.set(d["frac"])
        elif not d.get("item"):
            self._spin(True)
        self._status(text, MUTED, "sync", ACCENT)


class App(ctk.CTk):
    def __init__(self):
        super().__init__(fg_color=BG)
        self.title(engine.APP_NAME)
        self.geometry("1000x790")
        self.minsize(900, 700)
        self._set_icon()
        self.font = Fonts()
        self._icons = {}
        self.blank_icon = ctk.CTkImage(art.blank(), size=(1, 13))

        self.settings = engine.load_settings()
        self.ffmpeg, self.ffmpeg_kind = engine.find_ffmpeg()
        self.js_runtime = engine.find_js_runtime()
        self.events = queue.Queue()

        self.site = None
        self.info = None
        self.thumb_raw = None
        self.fetch_token = 0  # drops stale lookups
        self.fetch_job = None
        self.fetched_url = ""
        self.failed_url = ""
        self.playlist_id = None
        self.view = None

        self.items = {}
        self.rows = {}
        self.history = engine.load_history()

        self.page = "main"
        self.row_gap = 8
        self._last_clip = None
        self._clip_job = None
        self._go_reset = None

        self._build()
        self._load_history_rows()
        self._show_view("empty")
        self._bind_keys()
        self.after(80, self._poll_events)
        self.after(500, self._check_clipboard)
        self.after(3000, self._auto_update)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _set_icon(self):
        try:
            path = os.path.join(tempfile.gettempdir(), f"grab_icon_{engine.VERSION}.ico")
            if not os.path.exists(path):
                art.write_ico(path)
            self.iconbitmap(path)
        except Exception:
            pass

    def report_callback_exception(self, exc, val, tb):
        log_crash("".join(traceback.format_exception(exc, val, tb)))

    def icon(self, name, color=MUTED, size=16):
        key = (name, color, size)
        if key not in self._icons:
            img = art.icon(name, color, size)
            self._icons[key] = ctk.CTkImage(img, size=(size, size)) if img else None
        return self._icons[key]

    FALLBACK = {"close": "✕", "retry": "↻", "play": "▶", "folder": "Open", "settings": "⚙", "back": "←"}

    def icon_button(self, parent, glyph, command, size=32, color=MUTED, icon_size=15):
        image = self.icon(glyph, color, icon_size)
        return ctk.CTkButton(parent, text="" if image else self.FALLBACK.get(glyph, glyph), image=image,
                             width=size, height=size, corner_radius=8, fg_color="transparent",
                             hover_color=SURFACE_3, text_color=color, font=self.font(13), command=command)

    def _card(self, parent, **kw):
        return ctk.CTkFrame(parent, fg_color=SURFACE, corner_radius=16, border_width=1, border_color=BORDER, **kw)

    def _button(self, parent, text, command, glyph=None, primary=False, **kw):
        style = dict(height=36, corner_radius=10, font=self.font(13, "semibold"), compound="left")
        style.update(dict(fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="white", border_width=0) if primary
                     else dict(fg_color=SURFACE_2, hover_color=SURFACE_3, text_color=TEXT, border_width=1,
                               border_color=BORDER))
        style.update(kw)
        image = self.icon(glyph, "white" if primary else TEXT, 15) if glyph else None
        return ctk.CTkButton(parent, text=text, image=image, command=command, **style)

    def _link_button(self, parent, text, command, color=MUTED, **kw):
        return ctk.CTkButton(parent, text=text, command=command, fg_color="transparent", hover_color=SURFACE_2,
                             text_color=color, height=28, corner_radius=8, font=self.font(12, "semibold"),
                             width=10, **kw)

    def _chip(self, parent):
        return ctk.CTkLabel(parent, text="", fg_color=SURFACE_2, corner_radius=7, height=24, compound="left",
                            font=self.font(12, "semibold"), text_color=TEXT, padx=8)

    def _set_site_chip(self, chip, site_key):
        site = PLATFORMS[site_key]
        chip.configure(text=f"  {site['name']}", image=self.chip_badges[site_key])

    def _segmented(self, parent, values, command):
        return ctk.CTkSegmentedButton(
            parent, values=values, command=command, height=34, corner_radius=9, font=self.font(13, "semibold"),
            fg_color=SURFACE_2, selected_color=SELECTED, selected_hover_color=SELECTED, unselected_color=SURFACE_2,
            unselected_hover_color=SURFACE_3, text_color=TEXT, text_color_disabled=FAINT)

    def _menu(self, parent, values, command, width=160):
        return ctk.CTkOptionMenu(
            parent, values=values, command=command, width=width, height=34, corner_radius=9, fg_color=SURFACE_2,
            button_color=SURFACE_2, button_hover_color=SURFACE_3, dropdown_fg_color=SURFACE_2,
            dropdown_hover_color=SURFACE_3, dropdown_text_color=TEXT, text_color=TEXT, font=self.font(13),
            dropdown_font=self.font(13))

    def _build(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.site_badges = {key: ctk.CTkImage(art.badge(s["color"], s["letter"], s.get("glyph"), site=key), size=(34, 34))
                            for key, s in PLATFORMS.items()}
        self.site_badges[None] = ctk.CTkImage(art.badge(SURFACE_2, glyph="link", ink=MUTED), size=(34, 34))
        self.chip_badges = {key: ctk.CTkImage(art.badge(s["color"], s["letter"], s.get("glyph"), site=key), size=(16, 16))
                            for key, s in PLATFORMS.items()}
        self.placeholder_img = ctk.CTkImage(art.placeholder(art.PREVIEW_SIZE, SURFACE_2, SURFACE_3),
                                            size=art.PREVIEW_SIZE)

        self._build_header()
        self.page_main = ctk.CTkFrame(self, fg_color="transparent")
        self.page_settings = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0,
                                                    scrollbar_button_color=SURFACE_2,
                                                    scrollbar_button_hover_color=SURFACE_3)
        self._build_main(self.page_main)
        self._build_settings(self.page_settings)
        self._autohide_scrollbar(self.page_settings)
        self.page_main.grid(row=1, column=0, sticky="nsew", padx=PAD, pady=(18, 18))

    def _build_header(self):
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=PAD, pady=(22, 0))
        head.grid_columnconfigure(1, weight=1)
        self.logo_img = ctk.CTkImage(art.logo(126), size=(42, 42))
        ctk.CTkLabel(head, text="", image=self.logo_img).grid(row=0, column=0, padx=(0, 12))
        ctk.CTkLabel(head, text=engine.APP_NAME, font=self.font(22, "bold"), text_color=TEXT,
                     anchor="w").grid(row=0, column=1, sticky="w")

        right = ctk.CTkFrame(head, fg_color="transparent")
        right.grid(row=0, column=2, sticky="e")
        self.deno_pill = None
        pills = []
        if not self.ffmpeg:
            pills.append(("ffmpeg missing", self._toggle_settings))
        if not self.js_runtime[0]:
            pills.append(("Install Deno", self._install_deno))
        for text, command in pills:
            pill = ctk.CTkButton(right, text=f" {text}", image=self.icon("warning", WARN, 14), compound="left",
                                 height=32, corner_radius=16, fg_color=WARN_SOFT, hover_color=BAD_SOFT,
                                 text_color=WARN, font=self.font(12, "semibold"), width=10, command=command)
            pill.pack(side="left", padx=(0, 8))
            if command == self._install_deno:
                self.deno_pill = pill
        self.settings_btn = self._button(right, "Settings", self._toggle_settings, glyph="settings", width=112)
        self.settings_btn.pack(side="left")

    def _build_main(self, page):
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(3, weight=1)

        # link bar
        bar = self._card(page)
        bar.grid(row=0, column=0, sticky="ew")
        bar.grid_columnconfigure(1, weight=1)
        self.site_lbl = ctk.CTkLabel(bar, text="", image=self.site_badges[None], width=34)
        self.site_lbl.grid(row=0, column=0, padx=(14, 4), pady=12)
        self.url_entry = ctk.CTkEntry(
            bar, height=40, border_width=0, corner_radius=8, fg_color=SURFACE, text_color=TEXT,
            placeholder_text="Paste a link",
            placeholder_text_color=FAINT, font=self.font(15))
        self.url_entry.grid(row=0, column=1, sticky="ew", padx=6)
        self.clear_btn = self.icon_button(bar, "close", self._clear_link)
        self.clear_btn.grid(row=0, column=2, padx=(0, 4))
        self.clear_btn.grid_remove()
        self.paste_btn = self._button(bar, "Paste", self._paste, glyph="paste", width=104, height=40)
        self.paste_btn.grid(row=0, column=3, padx=(4, 12), pady=12)

        # preview: empty / loading / error / info
        self.preview = self._card(page, height=228)
        self.preview.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        self.preview.grid_propagate(False)
        self.preview.grid_columnconfigure(0, weight=1)
        self.preview.grid_rowconfigure(0, weight=1)
        self.views = {}
        for name in ("empty", "loading", "error", "info"):
            view = ctk.CTkFrame(self.preview, fg_color="transparent")
            view.grid(row=0, column=0, sticky="nsew", padx=18, pady=16)
            view.grid_remove()
            self.views[name] = view
        self._build_empty_view(self.views["empty"])
        self._build_loading_view(self.views["loading"])
        self._build_error_view(self.views["error"])
        self._build_info_view(self.views["info"])

        # downloads
        head = ctk.CTkFrame(page, fg_color="transparent")
        head.grid(row=2, column=0, sticky="ew", pady=(22, 8))
        head.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(head, text="Downloads", font=self.font(16, "semibold"), text_color=TEXT).grid(
            row=0, column=0, sticky="w", padx=(4, 0))
        self.count_lbl = ctk.CTkLabel(head, text="", font=self.font(12, "semibold"), text_color=MUTED,
                                      fg_color=SURFACE_2, corner_radius=9, height=22, padx=8)
        self.count_lbl.grid(row=0, column=1, sticky="w", padx=10)
        self.clear_done_btn = self._link_button(head, "Clear finished", self._clear_finished)
        self.clear_done_btn.grid(row=0, column=2, padx=(0, 4))
        self._link_button(head, " Open folder", lambda: engine.reveal(None, self.settings["folder"]),
                          image=self.icon("folder", MUTED, 14), compound="left").grid(row=0, column=3)

        self.list = ctk.CTkScrollableFrame(page, fg_color="transparent", corner_radius=0,
                                           scrollbar_button_color=SURFACE_2, scrollbar_button_hover_color=SURFACE_3)
        self.list.grid(row=3, column=0, sticky="nsew")
        self._autohide_scrollbar(self.list, on_change=self._on_list_scrollbar)
        self.list_empty = ctk.CTkFrame(self.list, fg_color="transparent")
        ctk.CTkLabel(self.list_empty, text="", image=self.icon("download", FAINT, 26)).pack(pady=(26, 6))
        ctk.CTkLabel(self.list_empty, text="Nothing downloaded yet", font=self.font(14, "semibold"),
                     text_color=MUTED).pack()

        # footer
        foot = ctk.CTkFrame(page, fg_color="transparent")
        foot.grid(row=4, column=0, sticky="ew", pady=(10, 0))
        foot.grid_columnconfigure(3, weight=1)
        ctk.CTkLabel(foot, text="", image=self.icon("folder", FAINT, 14)).grid(row=0, column=0, padx=(4, 6))
        ctk.CTkLabel(foot, text="Saving to", font=self.font(12), text_color=FAINT).grid(row=0, column=1)
        self.folder_link = self._link_button(foot, "", self._choose_folder, color=MUTED, anchor="w")
        self.folder_link.grid(row=0, column=2, sticky="w", padx=(2, 0))
        self.login_chip = self._link_button(foot, "", self._toggle_settings, color=MUTED,
                                            image=self.icon("lock", MUTED, 13), compound="left")
        self.login_chip.grid(row=0, column=4, padx=(0, 10))
        ctk.CTkLabel(foot, text="Ctrl+V paste · Enter download · Esc clear", font=self.font(12),
                     text_color=FAINT).grid(row=0, column=5, padx=(0, 4))
        self._refresh_footer()

    def _build_empty_view(self, view):
        box = ctk.CTkFrame(view, fg_color="transparent")
        box.place(relx=0.5, rely=0.5, anchor="center")
        icons = ctk.CTkFrame(box, fg_color="transparent")
        icons.pack()
        self.empty_badges = []
        for key, site in PLATFORMS.items():
            if key == "other":
                continue
            img = ctk.CTkImage(art.badge(site["color"], site["letter"], site=key), size=(28, 28))
            self.empty_badges.append(img)
            ctk.CTkLabel(icons, text="", image=img, width=28).pack(side="left", padx=4)
        ctk.CTkLabel(box, text="Paste a link", font=self.font(18, "semibold"),
                     text_color=TEXT).pack(pady=(16, 2))
        ctk.CTkLabel(box, text="+ 1000 other sites", font=self.font(13), text_color=MUTED).pack()

    def _build_loading_view(self, view):
        view.grid_columnconfigure(1, weight=1)
        view.grid_rowconfigure(0, weight=1)
        ctk.CTkLabel(view, text="", image=self.placeholder_img).grid(row=0, column=0, padx=(0, 22))
        col = ctk.CTkFrame(view, fg_color="transparent")
        col.grid(row=0, column=1, sticky="w")
        self.loading_chip = self._chip(col)
        self.loading_chip.pack(anchor="w")
        ctk.CTkLabel(col, text="Loading...", font=self.font(18, "semibold"), text_color=TEXT,
                     anchor="w").pack(anchor="w", pady=(10, 2))
        self.loading_hint = ctk.CTkLabel(col, text="", font=self.font(13), text_color=MUTED, anchor="w",
                                         justify="left", wraplength=480)
        self.loading_hint.pack(anchor="w")
        self.loading_bar = ctk.CTkProgressBar(col, mode="indeterminate", height=4, width=260, corner_radius=2,
                                              progress_color=ACCENT, fg_color=SURFACE_2)
        self.loading_bar.pack(anchor="w", pady=(16, 0))

    def _build_error_view(self, view):
        view.grid_columnconfigure(1, weight=1)
        view.grid_rowconfigure(0, weight=1)
        self.error_mark = ctk.CTkImage(art.icon_circle("error", BAD, BAD_SOFT), size=(64, 64))
        ctk.CTkLabel(view, text="", image=self.error_mark).grid(row=0, column=0, padx=(10, 22))
        col = ctk.CTkFrame(view, fg_color="transparent")
        col.grid(row=0, column=1, sticky="w")
        ctk.CTkLabel(col, text="Couldn't load this link", font=self.font(18, "semibold"), text_color=TEXT,
                     anchor="w").pack(anchor="w")
        self.error_msg = ctk.CTkLabel(col, text="", font=self.font(13), text_color=BAD, anchor="w",
                                      justify="left", wraplength=600)
        self.error_msg.pack(anchor="w", pady=(4, 0))
        actions = ctk.CTkFrame(col, fg_color="transparent")
        actions.pack(anchor="w", pady=(16, 0))
        self.login_box = ctk.CTkFrame(actions, fg_color="transparent")
        self.login_box.pack(side="left", padx=(0, 12))
        ctk.CTkLabel(self.login_box, text="Use my login from", font=self.font(13), text_color=MUTED).pack(
            side="left", padx=(0, 10))
        self.error_login_menu = self._menu(self.login_box, BROWSERS, self._on_browser, width=140)
        self.error_login_menu.pack(side="left")
        self._button(actions, "Try again", lambda: self._fetch_now(force=True), glyph="retry").pack(side="left")

    def _build_info_view(self, view):
        view.grid_columnconfigure(1, weight=1)
        view.grid_rowconfigure(0, weight=1)
        self.thumb_lbl = ctk.CTkLabel(view, text="", image=self.placeholder_img)
        self.thumb_lbl.grid(row=0, column=0, padx=(0, 22))

        col = self.info_col = ctk.CTkFrame(view, fg_color="transparent", width=300, height=190)
        col.grid(row=0, column=1, sticky="nsew")
        col.grid_propagate(False)  # fixed size, same tk resize loop as JobRow
        col.grid_columnconfigure(0, weight=1)
        col.grid_rowconfigure(3, weight=1)

        chips = ctk.CTkFrame(col, fg_color="transparent")
        chips.grid(row=0, column=0, sticky="w")
        self.chip_site = self._chip(chips)
        self.chip_site.pack(side="left")
        self.chip_kind = self._chip(chips)
        self.chip_kind.pack(side="left", padx=(6, 0))

        self.title_lbl = ctk.CTkLabel(col, text="", font=self.font(17, "semibold"), text_color=TEXT, anchor="w",
                                      justify="left")
        self.title_lbl.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        self.meta_lbl = ctk.CTkLabel(col, text="", font=self.font(13), text_color=MUTED, anchor="w", height=20)
        self.meta_lbl.grid(row=2, column=0, sticky="ew", pady=(2, 0))

        options = ctk.CTkFrame(col, fg_color="transparent")
        options.grid(row=4, column=0, sticky="w")
        self.mode_seg = self._segmented(options, ["Video", "Audio"], self._on_mode)
        self.mode_seg.pack(side="left")
        self.quality_seg = self._segmented(options, ["Best"], self._on_quality)
        self.quality_seg.pack(side="left", padx=(10, 0))

        action = ctk.CTkFrame(col, fg_color="transparent")
        action.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        action.grid_columnconfigure(2, weight=1)
        self.size_lbl = ctk.CTkLabel(action, text="", font=self.font(13), text_color=MUTED, anchor="w")
        self.size_lbl.grid(row=0, column=0, sticky="w", padx=(2, 0))
        self.playlist_btn = self._link_button(action, " Get whole playlist", self._open_playlist, color=ACCENT,
                                              image=self.icon("list", ACCENT, 14), compound="left")
        self.playlist_btn.grid(row=0, column=1, sticky="w", padx=(10, 0))
        self.go_btn = ctk.CTkButton(action, text="Download", image=self.icon("download", "white", 16),
                                    compound="left", width=160, height=42, corner_radius=11, fg_color=ACCENT,
                                    hover_color=ACCENT_HOVER, text_color="white", font=self.font(15, "semibold"),
                                    command=self._start_download)
        self.go_btn.grid(row=0, column=3, sticky="e")
        col.bind("<Configure>", lambda _e: self._fit_info_text())

    def _build_settings(self, page):
        page.grid_columnconfigure(0, weight=1)
        top = ctk.CTkFrame(page, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        self._button(top, "Back", self._toggle_settings, glyph="back", width=90).pack(side="left")
        ctk.CTkLabel(top, text="Settings", font=self.font(20, "bold"), text_color=TEXT).pack(side="left", padx=16)

        def section(row, title):
            card = self._card(page)
            card.grid(row=row, column=0, sticky="ew", pady=(0, 14))
            card.grid_columnconfigure(1, weight=1)
            ctk.CTkLabel(card, text=title, font=self.font(15, "semibold"), text_color=TEXT).grid(
                row=0, column=0, columnspan=3, sticky="w", padx=20, pady=(16, 6))
            return card

        def label(card, row, text):
            ctk.CTkLabel(card, text=text, font=self.font(13), text_color=MUTED, width=150, anchor="w").grid(
                row=row, column=0, sticky="nw", padx=(20, 10), pady=(10, 10))
            box = ctk.CTkFrame(card, fg_color="transparent")
            box.grid(row=row, column=1, columnspan=2, sticky="ew", padx=(0, 20), pady=6)
            return box

        hint = dict(font=self.font(12), text_color=FAINT, anchor="w", justify="left", wraplength=560)

        card = section(1, "Downloads")
        box = label(card, 1, "Save to")
        box.grid_columnconfigure(0, weight=1)
        self.settings_folder = ctk.CTkLabel(box, text="", font=self.font(13), text_color=TEXT, anchor="w",
                                            fg_color=SURFACE_2, corner_radius=9, height=34, padx=12)
        self.settings_folder.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self._button(box, "Change", self._choose_folder, width=110, height=34).grid(row=0, column=1)

        box = label(card, 2, "Parallel downloads")
        self.parallel_seg = self._segmented(box, ["1", "2", "3"], self._on_parallel)
        self.parallel_seg.pack(side="left")

        box = label(card, 3, "Clipboard")
        self.clip_switch = ctk.CTkSwitch(box, text="Auto-load copied links",
                                         command=self._on_clip_switch, font=self.font(13), text_color=TEXT,
                                         progress_color=ACCENT, button_color=TEXT, button_hover_color="white",
                                         fg_color=SURFACE_3)
        self.clip_switch.pack(side="left", pady=4)

        card = section(2, "Logins")
        box = label(card, 1, "Log in with")
        self.settings_login_menu = self._menu(box, BROWSERS, self._on_browser, width=150)
        self.settings_login_menu.pack(anchor="w")
        ctk.CTkLabel(box, text="Uses your browser's cookies, only for Instagram, Facebook, X and Reddit. "
                               "Chrome/Edge lock theirs while open, Firefox doesn't.",
                     **hint).pack(anchor="w", pady=(8, 4))

        card = section(3, "About")
        box = label(card, 1, "yt-dlp")
        ctk.CTkLabel(box, text=f"Version {engine.ytdlp_version()}", font=self.font(13), text_color=TEXT).pack(
            side="left")
        self.update_btn = self._button(box, "Update", self._update_ytdlp, glyph="sync", width=100, height=32)
        self.update_btn.pack(side="left", padx=14)
        self.update_lbl = ctk.CTkLabel(box, text="", **hint)
        self.update_lbl.pack(side="left")

        def status(row, name, ok, text):
            box = label(card, row, name)
            icon = self.icon("check" if ok else "warning", GOOD if ok else WARN, 14)
            lbl = ctk.CTkLabel(box, text=f" {text}", image=icon, compound="left", font=self.font(13),
                               text_color=TEXT if ok else WARN, anchor="w")
            lbl.pack(side="left")
            return lbl

        ffmpeg_text = {"system": "Installed", "bundled": "Bundled"}.get(
            self.ffmpeg_kind, "Missing, run start.bat")
        status(2, "ffmpeg", bool(self.ffmpeg), ffmpeg_text)
        js = self.js_runtime[0]
        self.js_status = status(3, "JavaScript", bool(js), f"{js.capitalize()} found" if js else
                                "Deno missing (YouTube needs it)")

        box = label(card, 4, "History")
        self._button(box, "Clear history", self._clear_finished, glyph="trash", height=32).pack(side="left")
        ctk.CTkLabel(box, text=f"Grab {engine.VERSION}", **hint).pack(side="right")

    def _sync_settings_page(self):
        self.settings_folder.configure(text=engine.short_path(self.settings["folder"], 70))
        self.parallel_seg.set(str(self.settings["parallel"]))
        self.clip_switch.select() if self.settings["watch_clipboard"] else self.clip_switch.deselect()
        self.settings_login_menu.set(self.settings["browser"])

    def _toggle_settings(self):
        if self.page == "main":
            self._sync_settings_page()
            self.page_main.grid_remove()
            self.page_settings.grid(row=1, column=0, sticky="nsew", padx=PAD, pady=(18, 18))
            self.settings_btn.configure(state="disabled")
            self.page = "settings"
        else:
            self.page_settings.grid_remove()
            self.page_main.grid()
            self.settings_btn.configure(state="normal")
            self.page = "main"

    def _refresh_footer(self):
        self.folder_link.configure(text=engine.short_path(self.settings["folder"], 60))
        browser = self.settings["browser"]
        if browser == "No login":
            self.login_chip.grid_remove()
        else:
            self.login_chip.configure(text=f" {browser} login")
            self.login_chip.grid()

    def _autohide_scrollbar(self, frame, on_change=None):
        state = {"shown": True}

        def check():
            try:
                need = frame.winfo_reqheight() > frame._parent_canvas.winfo_height() + 2
                if need != state["shown"]:
                    state["shown"] = need
                    frame._scrollbar.grid() if need else frame._scrollbar.grid_remove()
                    if not need:
                        frame._parent_canvas.yview_moveto(0)
                    if on_change:
                        on_change(need)
            except Exception:
                pass

        frame.bind("<Configure>", lambda _e: self.after_idle(check), add="+")
        frame._parent_canvas.bind("<Configure>", lambda _e: self.after_idle(check), add="+")

    def _on_list_scrollbar(self, shown):
        self.row_gap = 8 if shown else 0
        for row in self.rows.values():
            row.pack_configure(padx=(0, self.row_gap))

    def _show_view(self, name):
        for key, view in self.views.items():
            view.grid() if key == name else view.grid_remove()
        self.loading_bar.start() if name == "loading" else self.loading_bar.stop()
        self.view = name

    def _show_error(self, message, login=False):
        self.error_msg.configure(text=message)
        if login:
            self.error_login_menu.set(self.settings["browser"])
            self.login_box.pack(side="left", padx=(0, 12))
        else:
            self.login_box.pack_forget()
        self._show_view("error")

    def _fit_info_text(self):
        width = self.info_col.winfo_width() - 8
        if width < 60 or not self.info:
            return
        self.title_lbl.configure(text=wrap_lines(self.info_title, self.font(17, "semibold"), width, 2))
        self.meta_lbl.configure(text=ellipsize(self.info_meta, self.font(13), width))

    def _flash_go(self, text, glyph="check"):
        if self._go_reset:
            self.after_cancel(self._go_reset)
        self.go_btn.configure(text=text, image=self.icon(glyph, "white", 16))
        self._go_reset = self.after(1500, lambda: self.go_btn.configure(
            text="Download", image=self.icon("download", "white", 16)))

    def _update_title(self):
        running = [i for i in self.items.values() if i.state == "running"]
        if not running:
            self.title(engine.APP_NAME)
            return
        known = [j.frac for j in running if getattr(j, "frac", None) is not None]
        percent = f"{sum(known) / len(known) * 100:.0f}% · " if known else ""
        self.title(f"{percent}{len(running)} downloading · {engine.APP_NAME}")

    def _read_clipboard(self):
        try:
            return self.clipboard_get().strip()
        except Exception:
            return ""

    def _set_entry(self, text):
        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, text)
        self._on_entry_changed()

    def _on_entry_changed(self):
        text = self.url_entry.get().strip()
        self.clear_btn.grid() if text else self.clear_btn.grid_remove()
        site = engine.detect_platform(text) if engine.looks_like_link(text) else None
        self.site_lbl.configure(image=self.site_badges[site])

    def _paste(self):
        text = self._read_clipboard()
        if not text:
            self.paste_btn.configure(text="Empty")
            self.after(1200, lambda: self.paste_btn.configure(text="Paste"))
            return
        self._last_clip = text
        self._set_entry(text)
        self._fetch_now()

    def _clear_link(self):
        if self.page != "main":
            return
        self.fetch_token += 1
        if self.fetch_job:
            self.after_cancel(self.fetch_job)
            self.fetch_job = None
        self.url_entry.delete(0, "end")
        self.focus_set()  # placeholder only shows when not focused
        getattr(self.url_entry, "_activate_placeholder", lambda: None)()
        self.fetched_url = self.failed_url = ""
        self.info = self.site = self.thumb_raw = None
        self._on_entry_changed()
        self._show_view("empty")

    def _on_key(self, event):
        self._on_entry_changed()
        if event.keysym in ("Return", "Escape", "Control_L", "Control_R"):
            return
        if self.fetch_job:
            self.after_cancel(self.fetch_job)
        self.fetch_job = self.after(700, self._fetch_now)

    def _on_enter(self, _event=None):
        url = self.url_entry.get().strip()
        if url and url == self.fetched_url and self.info:
            self._start_download()
        else:
            self._fetch_now(force=True)
        return "break"

    def _on_ctrl_v(self, _event=None):
        if self.page != "main":
            return None
        focus = self.focus_get()
        if focus is not None and str(focus).startswith(str(self.url_entry)):
            self.after(30, self._fetch_now)
            return None
        self._paste()
        return "break"

    def _on_focus_in(self, _event=None):
        if self._clip_job is None:
            self._clip_job = self.after(150, self._check_clipboard)

    def _check_clipboard(self):
        self._clip_job = None
        if not self.settings["watch_clipboard"] or self.page != "main":
            return
        text = self._read_clipboard()
        if not text or text == self._last_clip:
            return
        self._last_clip = text
        if engine.looks_like_link(text) and text != self.url_entry.get().strip():
            self._set_entry(text)
            self._fetch_now()

    def _fetch_now(self, force=False):
        self.fetch_job = None
        url = self.url_entry.get().strip()
        if not url or (url == self.fetched_url and not force):
            return
        if not engine.looks_like_link(url):
            self.fetched_url, self.info = "", None
            self._show_error("That's not a link.")
            return
        self.site = engine.detect_platform(url)
        self.fetched_url = url
        self.fetch_token += 1
        self.info = None
        self._set_site_chip(self.loading_chip, self.site)
        self.loading_hint.configure(text="Finding it on YouTube..." if self.site == "spotify" else "")
        self._show_view("loading")
        args = (url, self.fetch_token, self.site, self._browser_for(self.site))
        threading.Thread(target=self._fetch_worker, args=args, daemon=True).start()

    def _browser_for(self, site):
        return self.settings["browser"] if PLATFORMS[site].get("login") else None

    def _fetch_worker(self, url, token, site, browser):
        try:
            info, thumb = engine.look_up(url, site, browser, self.ffmpeg, self.js_runtime)
            self.events.put(("fetch", token, info, thumb, None))
        except Exception as e:
            self.events.put(("fetch", token, None, None, engine.explain_error(e, self.js_runtime)))

    def _on_fetched(self, token, info, thumb, error):
        if token != self.fetch_token:
            return
        if error:
            message, needs_login = error
            self.failed_url, self.fetched_url = self.fetched_url, ""
            self._show_error(message, login=needs_login and PLATFORMS[self.site].get("login"))
            return
        self.failed_url = ""
        self.info, self.thumb_raw = info, thumb
        self._show_info()

    def _open_playlist(self):
        if self.playlist_id:
            self._set_entry(f"https://www.youtube.com/playlist?list={self.playlist_id}")
            self._fetch_now()

    def _show_info(self):
        info, site_key = self.info, self.site
        site, kind = PLATFORMS[site_key], info["_kind"]

        img = art.fit_thumb(self.thumb_raw, art.PREVIEW_SIZE) if self.thumb_raw is not None else None
        self.thumb_img = ctk.CTkImage(img, size=art.PREVIEW_SIZE) if img else self.placeholder_img
        self.thumb_lbl.configure(image=self.thumb_img)
        self._set_site_chip(self.chip_site, site_key)

        duration = info.get("duration")
        meta = []
        if kind == "video":
            kind_text = human_time(duration) if duration else ("Live" if info.get("is_live") else "Video")
            views = engine.human_count(info.get("view_count"))
            meta = [info.get("channel") or info.get("uploader"), f"{views} views" if views else None,
                    engine.human_date(info.get("upload_date"))]
        elif kind == "playlist":
            kind_text = f"Playlist · {info['_count']} videos"
            meta = [info.get("uploader") or info.get("channel")]
        elif kind == "spotify_track":
            kind_text = f"Song · {human_time(duration)}" if duration else "Song"
            match = info["_match"]
            found = f"YouTube: {match.get('title')}"
            if match.get("duration"):
                found += f" ({human_time(match['duration'])})"
            meta = [info["_spotify"].get("artist"), found]
        else:
            coll = info["_spotify"]
            kind_text = f"{coll['kind'].title()} · {len(coll['tracks'])} songs"
            meta = [coll.get("owner")]
        self.chip_kind.configure(text=kind_text)
        self.info_title = info.get("title") or "Untitled"
        self.info_meta = "  ·  ".join(m for m in meta if m)

        audio_only = site.get("audio_only") or kind.startswith("spotify")
        mode = AUDIO if audio_only else self.settings["mode"]
        self.mode_seg.configure(state="normal")
        self.mode_seg.set("Audio" if mode == AUDIO else "Video")
        self.mode_seg.configure(state="disabled" if audio_only else "normal")
        self._refresh_quality()

        self.playlist_id = engine.youtube_playlist_id(self.fetched_url) if site_key == "youtube" and kind == "video" else None
        self.playlist_btn.grid() if self.playlist_id else self.playlist_btn.grid_remove()
        self.go_btn.configure(text="Download", image=self.icon("download", "white", 16))
        self._show_view("info")
        self._fit_info_text()

    def _mode(self):
        return AUDIO if self.mode_seg.get() == "Audio" else VIDEO

    def _refresh_quality(self):
        if self._mode() == AUDIO:
            values, current = list(AUDIO_QUALITIES), self.settings["audio_quality"]
        else:
            tiers = self.info.get("_tiers") or []
            if tiers:
                values = [t["label"] for t in tiers]
                current = engine.pick_tier(values, self.settings["video_quality"])
            else:
                values = GENERIC_TIERS
                current = self.settings["video_quality"] if self.settings["video_quality"] in values else "Best"
        self.quality_seg.configure(values=values)
        self.quality_seg.set(current)
        self._refresh_size()

    def _refresh_size(self):
        info, kind = self.info, self.info["_kind"]
        mode, quality = self._mode(), self.quality_seg.get()
        fmt = "MP3" if mode == AUDIO else "MP4"
        if kind in ("playlist", "spotify_list"):
            count = info.get("_count") or len((info.get("_spotify") or {}).get("tracks") or [])
            noun = "songs" if kind == "spotify_list" else ("files" if mode == AUDIO else "videos")
            text = f"{fmt} · {count} {noun}"
        elif mode == AUDIO:
            size = engine.audio_size(info.get("duration"), quality)
            text = fmt + (f" · about {human_size(size)}" if size else "")
        else:
            tier = next((t for t in info.get("_tiers") or [] if t["label"] == quality), None)
            text = fmt
            if tier and tier["size"]:
                text += f" · about {human_size(tier['size'])}"
            if tier and tier["codec"] and tier["codec"] != "H.264":
                text += f" · {tier['codec']}"
        if not self.ffmpeg:
            text += " · no ffmpeg, lower quality"
        self.size_lbl.configure(text=text)

    def _on_mode(self, value):
        self.settings["mode"] = AUDIO if value == "Audio" else VIDEO
        engine.save_settings(self.settings)
        self._refresh_quality()

    def _on_quality(self, value):
        self.settings["audio_quality" if self._mode() == AUDIO else "video_quality"] = value
        engine.save_settings(self.settings)
        self._refresh_size()

    def _start_download(self):
        if not self.info or self.view != "info":
            return
        info, kind = self.info, self.info["_kind"]
        mode, quality, folder = self._mode(), self.quality_seg.get(), self.settings["folder"]
        key = (self.fetched_url, mode, quality)
        if any(getattr(i, "key", None) == key and i.state in ("queued", "running") for i in self.items.values()):
            self._flash_go("Already added", "info")
            return
        common = dict(title=info.get("title") or "Untitled", site=self.site, thumb=self.thumb_raw, key=key)
        fmt = f"MP3 · {quality}" if mode == AUDIO else f"MP4 · {quality}"

        if kind == "spotify_track":
            meta = info["_spotify"]
            name = f"{meta['artist']} - {meta['title']}" if meta.get("artist") else meta["title"]
            opts = engine.build_ydl_options(AUDIO, quality, folder, self.ffmpeg, self.js_runtime,
                                            filename=name, extras=False)
            common["title"] = name
            job = engine.SpotifySongJob(self.events, meta, info["_yt_url"], opts, label=fmt, **common)
        elif kind == "spotify_list":
            coll = info["_spotify"]
            job = engine.SpotifyListJob(self.events, coll, quality, folder, self.ffmpeg, self.js_runtime,
                                        label=f"{coll['kind'].title()} · {fmt}", **common)
            job.noun = "Song"
        else:
            playlist = kind == "playlist"
            opts = engine.build_ydl_options(mode, quality, folder, self.ffmpeg, self.js_runtime,
                                            playlist=playlist, browser=self._browser_for(self.site))
            job = engine.YtdlpJob(self.events, self.fetched_url, opts,
                                  label=f"Playlist · {fmt}" if playlist else fmt, **common)
            job.noun = "Video" if mode == VIDEO else "Item"
        if not hasattr(job, "noun"):
            job.noun = "Item"
        self._add_job(job)
        self._flash_go("Added")

    def _add_row(self, item, top):
        row = JobRow(self, self.list, item)
        packed = [w for w in self.list.pack_slaves() if isinstance(w, JobRow)]
        if top and packed:
            row.pack(fill="x", pady=(0, 8), padx=(0, self.row_gap), before=packed[0])
        else:
            row.pack(fill="x", pady=(0, 8), padx=(0, self.row_gap))
        self.items[item.id] = item
        self.rows[item.id] = row

    def _add_job(self, job):
        self._add_row(job, top=True)
        self.list._parent_canvas.yview_moveto(0)
        self._pump()
        self._refresh_list_chrome()

    def _load_history_rows(self):
        for entry in self.history:
            self._add_row(HistoryItem(entry), top=False)
        self._refresh_list_chrome()

    def _pump(self):
        running = sum(1 for i in self.items.values() if i.state == "running")
        waiting = sorted((i for i in self.items.values() if i.state == "queued"), key=lambda j: j.id)
        for job in waiting:
            if running >= self.settings["parallel"]:
                break
            job.start()
            running += 1
            self.rows[job.id].refresh()
        self._update_title()

    def _refresh_list_chrome(self):
        total = len(self.items)
        active = sum(1 for i in self.items.values() if i.state in ("queued", "running"))
        if total:
            self.count_lbl.configure(text=f"{active} active" if active else str(total))
            self.count_lbl.grid()
            self.list_empty.pack_forget()
        else:
            self.count_lbl.grid_remove()
            self.list_empty.pack(fill="x")
        finished = any(i.state not in ("queued", "running") for i in self.items.values())
        self.clear_done_btn.configure(state="normal" if finished else "disabled")
        self._update_title()

    def _on_job_event(self, job_id, kind, data):
        job, row = self.items.get(job_id), self.rows.get(job_id)
        if job is None or row is None:
            return
        if kind == "progress":
            job.frac = data["frac"]
            row.show_progress(data)
        elif kind == "stage":
            if data.get("frac") is not None:
                job.frac = data["frac"]
            row.show_stage(data)
        elif kind == "done":
            job.state = "done"
            job.files, job.failed = data["files"], data["failed"]
            job.count = len(job.files)
            job.target = job.files[0] if job.count == 1 else (os.path.dirname(job.files[0]) if job.files else None)
            job.bytes = sum(os.path.getsize(f) for f in job.files if os.path.isfile(f))
            job.when = dt.datetime.now().isoformat(timespec="seconds")
            self._remember(job)
            row.refresh()
            self._flash_taskbar()
        elif kind == "cancelled":
            job.state = "cancelled"
            row.refresh()
        elif kind == "error":
            job.state = "failed"
            job.error = engine.explain_error(data, self.js_runtime)[0]
            row.refresh()
        if kind in ("done", "cancelled", "error"):
            self._pump()
            self._refresh_list_chrome()
        else:
            self._update_title()

    def _remember(self, job):
        entry = {"id": uuid.uuid4().hex, "title": job.title, "label": job.label, "site": job.site,
                 "path": job.target, "count": job.count, "bytes": job.bytes, "when": job.when,
                 "failed": job.failed, "noun": job.noun, "thumb": None}
        if job.thumb is not None:
            try:
                entry["thumb"] = art.to_b64_jpeg(job.thumb)
            except Exception:
                pass
        job.history_id = entry["id"]
        self.history.insert(0, entry)
        del self.history[engine.HISTORY_LIMIT:]
        engine.save_history(self.history)

    def cancel_job(self, job):
        if job.state == "running":
            job.cancel.set()
            self.rows[job.id].show_stage({"text": "Cancelling..."})

    def remove_item(self, item):
        if item.state == "running":
            return
        self.rows.pop(item.id).destroy()
        self.items.pop(item.id, None)
        if getattr(item, "history_id", None):
            self.history = [h for h in self.history if h["id"] != item.history_id]
            engine.save_history(self.history)
        self._refresh_list_chrome()

    def retry_job(self, job):
        new = job.clone()
        new.frac = None
        row = self.rows.pop(job.id)
        self.items.pop(job.id, None)
        row.item = new
        self.items[new.id], self.rows[new.id] = new, row
        row.refresh()
        self._pump()
        self._refresh_list_chrome()

    def _clear_finished(self):
        for item in list(self.items.values()):
            if item.state not in ("queued", "running"):
                self.rows.pop(item.id).destroy()
                self.items.pop(item.id, None)
        self.history = []
        engine.save_history(self.history)
        self._refresh_list_chrome()

    def _flash_taskbar(self):
        if sys.platform != "win32":
            return
        try:
            if self.focus_get() is not None:
                return
        except Exception:
            pass
        try:
            class FLASHWINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("hwnd", ctypes.c_void_p), ("dwFlags", ctypes.c_uint),
                            ("uCount", ctypes.c_uint), ("dwTimeout", ctypes.c_uint)]
            user32 = ctypes.windll.user32
            user32.GetParent.restype = ctypes.c_void_p
            hwnd = user32.GetParent(self.winfo_id())
            info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x3 | 0xC, 0, 0)  # FLASHW_ALL | FLASHW_TIMERNOFG
            user32.FlashWindowEx(ctypes.byref(info))
        except Exception:
            pass

    def _choose_folder(self):
        folder = filedialog.askdirectory(initialdir=self.settings["folder"], title="Download folder")
        if folder:
            self.settings["folder"] = os.path.normpath(folder)
            engine.save_settings(self.settings)
            self._refresh_footer()
            self.settings_folder.configure(text=engine.short_path(self.settings["folder"], 70))

    def _on_browser(self, value):
        self.settings["browser"] = value
        engine.save_settings(self.settings)
        self.error_login_menu.set(value)
        self.settings_login_menu.set(value)
        self._refresh_footer()
        if self.failed_url and self.page == "main":
            self._set_entry(self.failed_url)
            self._fetch_now(force=True)

    def _on_parallel(self, value):
        self.settings["parallel"] = int(value)
        engine.save_settings(self.settings)
        self._pump()

    def _on_clip_switch(self):
        self.settings["watch_clipboard"] = bool(self.clip_switch.get())
        engine.save_settings(self.settings)

    def _update_ytdlp(self):
        self.update_btn.configure(state="disabled", text="Updating...")
        self.update_lbl.configure(text="", text_color=MUTED)

        def work():
            self.events.put(("update",) + engine.update_ytdlp())
        threading.Thread(target=work, daemon=True).start()

    def _auto_update(self):
        # the exe has no start.bat doing this, so check once a day
        today = dt.date.today().isoformat()
        if not updater.FROZEN or self.settings.get("ytdlp_checked") == today:
            return
        self.settings["ytdlp_checked"] = today
        engine.save_settings(self.settings)

        def work():
            self.events.put(("auto_update",) + engine.update_ytdlp())
        threading.Thread(target=work, daemon=True).start()

    def _install_deno(self):
        if not messagebox.askyesno("Install Deno", "YouTube needs Deno for most formats.\n"
                                   "Install it now with winget?", parent=self):
            return
        if self.deno_pill:
            self.deno_pill.configure(text=" Installing Deno...", state="disabled")

        def work():
            try:
                subprocess.run(["winget", "install", "-e", "--id", "DenoLand.Deno", "--accept-source-agreements",
                                "--accept-package-agreements"],
                               creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
            except OSError:
                self.events.put(("deno", None))
                return
            self.events.put(("deno", engine.find_js_runtime()))
        threading.Thread(target=work, daemon=True).start()

    def _on_deno_installed(self, runtime):
        if runtime and runtime[0]:
            self.js_runtime = runtime
            if self.deno_pill:
                self.deno_pill.destroy()
                self.deno_pill = None
            self.js_status.configure(text=f" {runtime[0].capitalize()} found", text_color=TEXT,
                                     image=self.icon("check", GOOD, 14))
            return
        if self.deno_pill:
            self.deno_pill.configure(text=" Install Deno", state="normal")
        if runtime is None and messagebox.askyesno(  # no winget
                "Install Deno", "winget isn't available. Open the Deno download page?", parent=self):
            webbrowser.open("https://docs.deno.com/runtime/getting_started/installation/")

    def _bind_keys(self):
        self.url_entry.bind("<KeyRelease>", self._on_key)
        self.url_entry.bind("<Return>", self._on_enter)
        self.bind("<Control-v>", self._on_ctrl_v)
        self.bind("<Control-V>", self._on_ctrl_v)
        self.bind("<Escape>", lambda _e: self._clear_link() if self.page == "main" else self._toggle_settings())
        self.bind("<FocusIn>", self._on_focus_in)

    def _poll_events(self):
        try:
            for _ in range(200):  # cap per tick so the ui doesn't hang
                event = self.events.get_nowait()
                if event[0] == "fetch":
                    self._on_fetched(*event[1:])
                elif event[0] == "job":
                    self._on_job_event(*event[1:])
                elif event[0] == "update":
                    ok, message = event[1:]
                    self.update_btn.configure(state="normal", text="Update")
                    self.update_lbl.configure(text=message, text_color=GOOD if ok else BAD)
                elif event[0] == "auto_update":
                    ok, message = event[1:]
                    if ok and message.startswith("Updated"):
                        self.update_lbl.configure(text=message, text_color=GOOD)
                elif event[0] == "deno":
                    self._on_deno_installed(event[1])
        except queue.Empty:
            pass
        self.after(80, self._poll_events)

    def _on_close(self):
        running = [i for i in self.items.values() if i.state == "running"]
        if running and not messagebox.askyesno(
                "Quit Grab?", f"{len(running)} download{'s' if len(running) > 1 else ''} still running. Quit anyway?",
                parent=self):
            return
        engine.save_settings(self.settings)
        for job in running:
            job.cancel.set()
        if running:
            self.withdraw()
            self.after(800, self.destroy)
        else:
            self.destroy()


def main():
    # pythonw and the exe have no console: give stray prints somewhere to go
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    if sys.platform == "win32":
        try:  # own taskbar icon instead of python's
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Grab.Downloader")
        except Exception:
            pass
    ctk.set_appearance_mode("dark")
    try:
        App().mainloop()
    except Exception:
        log_crash(traceback.format_exc())
        try:
            messagebox.showerror("Grab", f"Grab crashed. Log saved to:\n{engine.CRASH_LOG}")
        except Exception:
            pass


if __name__ == "__main__":
    main()
