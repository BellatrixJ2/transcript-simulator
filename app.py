"""Transcript Simulator — plays a transcript as if it were spoken into your microphone
(through a virtual audio cable) and, optionally, the other party through your speakers."""
from __future__ import annotations

import ctypes
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import uuid
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk

import engine
import models
import noise
import player
import theme as th
import tutorial
import updater
from i18n import get_language, set_language, t
from paths import DATA_DIR, FROZEN, USER_DIR, VBCABLE_SCRIPT
from storage import MAX_ITEMS, Store
from version import __version__

APP_NAME = "Transcript Simulator"
UPDATE_CHECK_INTERVAL = 12 * 3600  # automatic check at most twice a day
NOISE_MARK = "🌫"


def route_label(route: str) -> str:
    return t(f"route.{route}")


def route_from_label(label: str) -> str:
    return "speaker" if label == t("route.speaker") else "mic"


def route_labels() -> list[str]:
    return [route_label("mic"), route_label("speaker")]


def fmt_time(seconds: float) -> str:
    s = int(round(seconds))
    return f"{s // 60}:{s % 60:02d}"


def _float(var: tk.Variable, default: float, lo: float, hi: float) -> float:
    try:
        return min(max(float(str(var.get()).replace(",", ".")), lo), hi)
    except (tk.TclError, ValueError):
        return default


def _short(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def _grab_when_visible(win: tk.Toplevel) -> None:
    def grab():
        try:
            win.grab_set()
        except tk.TclError:
            win.after(100, grab)
    win.after(150, grab)


# =========================================================================== editor

class Editor(ctk.CTkToplevel):
    def __init__(self, app: "App", item: dict | None, modal: bool = True):
        super().__init__(app.root, fg_color=th.PANEL)
        th.set_window_icon(self)
        self.app, self.item = app, item
        self.title(t("editor.title_edit") if item else t("editor.title_new"))
        self.geometry("1000x840")
        self.minsize(820, 660)
        self.transient(app.root)
        self.speakers: dict[str, dict] = {k: dict(v) for k, v in (item or {}).get("speakers", {}).items()}
        self.rows: dict[str, tuple[tk.StringVar, tk.StringVar, tk.BooleanVar]] = {}
        self._debounce = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        src = item or {}

        # -- title
        top = self.title_card = th.card(self)
        top.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 8))
        top.grid_columnconfigure(1, weight=1)
        th.label(top, t("editor.name"), "label").grid(row=0, column=0, padx=(16, 10), pady=14)
        self.title_var = tk.StringVar(value=src.get("title", ""))
        th.entry(top, self.title_var).grid(row=0, column=1, sticky="ew", pady=14)
        th.button(top, t("editor.load_file"), self._load_file, "secondary", "sm").grid(row=0, column=2, padx=14)

        # -- transcript
        tc = self.text_card = th.card(self)
        tc.grid(row=1, column=0, sticky="nsew", padx=16, pady=8)
        tc.grid_columnconfigure(0, weight=1)
        tc.grid_rowconfigure(2, weight=1)
        th.label(tc, t("editor.transcript"), "title").grid(row=0, column=0, sticky="w", padx=16, pady=(14, 2))
        th.label(tc, t("editor.hint"), "hint", wraplength=900).grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 8))
        self.text = ctk.CTkTextbox(tc, wrap="word", undo=True, font=th.font(13), fg_color=th.WHITE,
                                   text_color=th.TEXT, border_width=1, border_color=th.FIELD_BORDER, corner_radius=10)
        self.text.grid(row=2, column=0, sticky="nsew", padx=16, pady=(0, 16))
        if item:
            self.text.insert("1.0", item["transcript"])
        self.text.edit_modified(False)
        self.text.bind("<<Modified>>", self._on_modified)

        # -- speakers + background noise
        sc = th.card(self)
        sc.grid(row=2, column=0, sticky="ew", padx=16, pady=8)
        sc.grid_columnconfigure(0, weight=1)
        th.label(sc, t("editor.speakers"), "title").grid(row=0, column=0, sticky="w", padx=16, pady=(14, 6))
        self.spk_grid = ctk.CTkFrame(sc, fg_color="transparent", corner_radius=10)
        self.spk_grid.grid(row=1, column=0, sticky="ew", padx=12)
        th.separator(sc).grid(row=2, column=0, sticky="ew", padx=16, pady=(10, 0))
        nf = self.noise_row = ctk.CTkFrame(sc, fg_color="transparent", corner_radius=10)
        nf.grid(row=3, column=0, sticky="ew", padx=16, pady=(10, 14))
        ncfg = {**noise.DEFAULT_NOISE, **(src.get("noise") or {})}
        self.noise_type_var = tk.StringVar(value=noise.type_label(ncfg["type"]))
        self.noise_level_var = tk.StringVar(value=noise.level_label(int(ncfg["snr"])))
        self.noise_file = ncfg.get("file", "")
        th.label(nf, t("editor.noise"), "label").pack(side="left")
        th.select(nf, self.noise_type_var, [noise.type_label(k) for k in noise.NOISE_TYPES], width=300,
                  command=self._update_noise_file).pack(side="left", padx=(8, 16))
        th.label(nf, t("editor.noise_level"), "label").pack(side="left")
        th.select(nf, self.noise_level_var, [noise.level_label(s) for s in noise.SNR_LEVELS],
                  width=190).pack(side="left", padx=(8, 12))
        th.button(nf, t("editor.preview"), self._preview_noise, "ghost", "sm", width=90).pack(side="left")
        self.noise_file_btn = th.button(nf, t("editor.noise_file"), self._pick_noise_file, "secondary", "sm")
        self.noise_file_lbl = th.label(nf, "", "hint")
        self._update_noise_file()

        # -- playback parameters
        pc = self.playback_card = th.card(self)
        pc.grid(row=3, column=0, sticky="ew", padx=16, pady=8)
        th.label(pc, t("editor.playback"), "title").pack(side="left", padx=(16, 20), pady=14)
        self.speed_var = tk.StringVar(value=str(src.get("speed", 1.0)))
        self.line_gap_var = tk.StringVar(value=str(src.get("line_gap", 0.35)))
        self.turn_gap_var = tk.StringVar(value=str(src.get("turn_gap", 0.8)))
        for key, var in (("editor.speed", self.speed_var), ("editor.line_gap", self.line_gap_var),
                         ("editor.turn_gap", self.turn_gap_var)):
            th.label(pc, t(key), "label").pack(side="left")
            th.entry(pc, var, width=64, justify="center").pack(side="left", padx=(8, 20))

        # -- footer
        ft = ctk.CTkFrame(self, fg_color="transparent")
        ft.grid(row=4, column=0, sticky="ew", padx=16, pady=(8, 16))
        self.save_btn = th.button(ft, t("editor.save"), self._save, "primary", "md")
        self.save_btn.pack(side="right")
        th.button(ft, t("editor.cancel"), self.destroy, "secondary", "md").pack(side="right", padx=10)

        self._refresh_speakers()
        self.after(200, self.text.focus_set)
        if modal:  # the guided tour opens it non-modal so its own card stays clickable
            _grab_when_visible(self)

    # -- transcript input
    def _load_file(self):
        path = filedialog.askopenfilename(parent=self, title=t("editor.pick_file"),
                                          filetypes=[(t("editor.filetype_text"), "*.txt *.md *.vtt *.srt"),
                                                     (t("editor.filetype_all"), "*.*")])
        if not path:
            return
        with open(path, encoding="utf-8", errors="replace") as f:
            content = f.read()
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        if not self.title_var.get().strip():
            self.title_var.set(Path(path).stem)

    def _on_modified(self, _event=None):
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)
        if self._debounce:
            self.after_cancel(self._debounce)
        self._debounce = self.after(500, self._refresh_speakers)

    # -- noise settings
    def _noise_type(self) -> str:
        label = self.noise_type_var.get()
        return next((k for k in noise.NOISE_TYPES if noise.type_label(k) == label), noise.DEFAULT_NOISE["type"])

    def _noise_snr(self) -> int:
        label = self.noise_level_var.get()
        return next((s for s in noise.SNR_LEVELS if noise.level_label(s) == label), noise.DEFAULT_NOISE["snr"])

    def _update_noise_file(self):
        if self._noise_type() == "custom":
            self.noise_file_btn.pack(side="left", padx=(16, 8))
            self.noise_file_lbl.pack(side="left")
            self.noise_file_lbl.configure(text=_short(Path(self.noise_file).name, 28) if self.noise_file else "")
        else:
            self.noise_file_btn.pack_forget()
            self.noise_file_lbl.pack_forget()

    def _pick_noise_file(self):
        path = filedialog.askopenfilename(parent=self, title=t("editor.noise_pick"),
                                          filetypes=[(t("editor.noise_audio"), "*.wav *.flac *.ogg *.mp3"),
                                                     (t("editor.filetype_all"), "*.*")])
        if path:
            self.noise_file = path
            self._update_noise_file()

    def _preview_noise(self):
        if self._noise_type() == "custom" and not self.noise_file:
            messagebox.showwarning(t("editor.noise"), t("editor.noise_file_missing"), parent=self)
            return
        self.app.preview_noise(self._noise_type(), self._noise_snr(), self.noise_file)

    # -- speakers table
    def _collect(self):
        for name, (voice_var, route_var, noise_var) in self.rows.items():
            self.speakers[name] = {"voice": self.app.voice_by_label.get(voice_var.get(), engine.DEFAULT_VOICES[0]),
                                   "route": route_from_label(route_var.get()),
                                   "noise": bool(noise_var.get())}

    def _refresh_speakers(self):
        self._debounce = None
        self._collect()
        names = engine.speakers_in(engine.parse_transcript(self.text.get("1.0", "end-1c")))
        for name in names:
            if name not in self.speakers:
                taken = {cfg["voice"] for n, cfg in self.speakers.items() if n in names}
                voice = next((v for v in engine.DEFAULT_VOICES if v not in taken), engine.DEFAULT_VOICES[0])
                has_mic = any(self.speakers.get(n, {}).get("route") == "mic" for n in names)
                self.speakers[name] = {"voice": voice, "route": "speaker" if has_mic else "mic", "noise": False}

        g = self.spk_grid
        for w in g.winfo_children():
            w.destroy()
        self.rows = {}
        if not names:
            th.label(g, t("editor.no_text"), "subtitle").grid(row=0, column=0, sticky="w", padx=4, pady=4)
            return
        for c, key in enumerate(("editor.col_speaker", "editor.col_voice", "editor.col_channel", "editor.col_noise")):
            th.label(g, t(key), "hint").grid(row=0, column=c, sticky="w", padx=6, pady=(0, 2))
        for r, name in enumerate(names, 1):
            cfg = self.speakers[name]
            voice_var = tk.StringVar(value=engine.voice_label(cfg["voice"]))
            route_var = tk.StringVar(value=route_label(cfg["route"]))
            noise_var = tk.BooleanVar(value=bool(cfg.get("noise")))
            th.label(g, _short(name, 22), "strong").grid(row=r, column=0, sticky="w", padx=6, pady=4)
            th.select(g, voice_var, self.app.voice_labels, width=220).grid(row=r, column=1, padx=6, pady=4)
            th.select(g, route_var, route_labels(), width=160).grid(row=r, column=2, padx=6, pady=4)
            th.checkbox(g, noise_var).grid(row=r, column=3, padx=(10, 6), pady=4, sticky="w")
            th.button(g, t("editor.preview"), lambda v=voice_var: self.app.preview_voice(self.app.voice_by_label.get(v.get())),
                      "ghost", "sm", width=90).grid(row=r, column=4, padx=6, pady=4)
            self.rows[name] = (voice_var, route_var, noise_var)
        if len(names) > 1 and not any(route_from_label(rv.get()) == "speaker" for _, rv, _ in self.rows.values()):
            th.chip(g, t("editor.need_speaker_route"), "warning").grid(
                row=len(names) + 1, column=0, columnspan=5, sticky="w", padx=6, pady=(6, 0))

    # -- save
    def _save(self):
        transcript = self.text.get("1.0", "end-1c").strip()
        segments = engine.parse_transcript(transcript)
        if not any("text" in s for s in segments):
            messagebox.showwarning(t("editor.empty_title"), t("editor.empty"), parent=self)
            return
        self._collect()
        names = engine.speakers_in(segments)
        speakers = {n: self.speakers[n] for n in names}
        noise_cfg = {"type": self._noise_type(), "snr": self._noise_snr(), "file": self.noise_file}
        if noise_cfg["type"] == "custom" and any(s.get("noise") for s in speakers.values()) \
                and not (self.noise_file and Path(self.noise_file).exists()):
            messagebox.showwarning(t("editor.noise"), t("editor.noise_file_missing"), parent=self)
            return
        title = self.title_var.get().strip()
        if not title:
            first = next(s["text"] for s in segments if "text" in s)
            title = _short(first, 40)
        item = dict(self.item or {})
        item.update({
            "id": item.get("id") or uuid.uuid4().hex[:12],
            "created": item.get("created") or time.time(),
            "title": title,
            "transcript": transcript,
            "speakers": speakers,
            "noise": noise_cfg,
            "speed": round(_float(self.speed_var, 1.0, 0.5, 2.0), 2),
            "line_gap": round(_float(self.line_gap_var, 0.35, 0.0, 10.0), 2),
            "turn_gap": round(_float(self.turn_gap_var, 0.8, 0.0, 10.0), 2),
        })
        self.destroy()
        self.app.on_editor_saved(item)


# =========================================================================== main app

class App:
    def __init__(self, root: ctk.CTk, store: Store):
        self.root = root
        self.store = store
        self.engine = engine.Engine()
        self.events: queue.Queue = queue.Queue()
        self.playback: player.Playback | None = None
        self.generating_id: str | None = None
        self.play_after_generation = False
        self.selected_id: str | None = None
        self.voice_names = engine.voice_names()
        self.voice_labels = [engine.voice_label(v) for v in self.voice_names]
        self.voice_by_label = dict(zip(self.voice_labels, self.voice_names))
        self.devices: list[tuple[int, str]] = []
        self.preview_mixer = player.PreviewMixer()
        self.hist_rows: dict[str, ctk.CTkFrame] = {}
        self.total = 0.0

        root.title(f"{APP_NAME} {__version__}")
        root.geometry("1220x800")
        root.minsize(1040, 680)
        root.configure(fg_color=th.PANEL)
        self._build()
        self.refresh_devices(rescan=False)
        self.refresh_list(select=self.store.items[0]["id"] if self.store.items else None)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(100, self._poll)
        threading.Thread(target=self._preload_model, daemon=True).start()
        self.tour: tutorial.Tour | None = None
        root.after(700, self._maybe_onboard)
        if FROZEN and time.time() - self.store.settings.get("last_update_check", 0) > UPDATE_CHECK_INTERVAL:
            root.after(3000, lambda: self.check_updates(manual=False))

    # ------------------------------------------------------------------ first run: sample + tour
    def _maybe_onboard(self):
        if self.store.settings.get("onboarded"):
            return
        if any(i["id"] != tutorial.SAMPLE_ID for i in self.store.items):
            # updating from an older version: don't interrupt, the tour is in the ⋯ menu
            self._mark_onboarded()
            return
        self.start_tour()

    def _mark_onboarded(self):
        self.store.settings["onboarded"] = True
        self.store.save_settings()

    def start_tour(self):
        if self.tour is not None:
            return
        if self.playback is None and self.generating_id is None:
            sample = self.store.get(tutorial.SAMPLE_ID)
            # Re-add the sample if it was deleted — unless that would push out one of the user's transcripts.
            if sample is None and len(self.store.items) < MAX_ITEMS:
                self.store.save_item(tutorial.sample_item())
                sample = self.store.get(tutorial.SAMPLE_ID)
            if sample is not None:
                self.refresh_list(select=sample["id"])
                # The sample ships as text only; its audio is made here, after installation.
                if engine.needs_generation(sample, self.store.item_dir(sample["id"])):
                    self.start_generation(sample["id"])
        self.tour = tutorial.Tour(
            self, on_close=self._tour_closed,
            open_editor=lambda: Editor(self, self.store.get(tutorial.SAMPLE_ID) or self.current_item(), modal=False))
        self.tour.start()

    def _tour_closed(self):
        self.tour = None
        self._mark_onboarded()

    # ------------------------------------------------------------------ layout
    def _build(self):
        self.root.grid_columnconfigure(0, weight=1)
        self.root.grid_rowconfigure(1, weight=1)
        self._build_header()

        body = ctk.CTkFrame(self.root, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=16, pady=(14, 16))
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)
        self._build_sidebar(body)
        self._build_details(body)
        self._build_devices(body)
        self._build_transport(body)

    def _build_header(self):
        head = ctk.CTkFrame(self.root, fg_color=th.WHITE, corner_radius=0, height=64)
        head.grid(row=0, column=0, sticky="ew")
        th.separator(self.root).grid(row=0, column=0, sticky="sew")
        try:
            logo = tk.PhotoImage(file=str(th.LOGO_FILE))
            if self.root.winfo_fpixels("1i") / 96.0 < 1.25:
                logo = logo.subsample(2)
            self._logo = logo
            tk.Label(head, image=logo, bg=th.WHITE, bd=0).pack(side="left", padx=(18, 10), pady=10)
        except tk.TclError:
            pass
        names = ctk.CTkFrame(head, fg_color="transparent")
        names.pack(side="left", pady=10)
        th.label(names, APP_NAME, "title").pack(anchor="w")
        th.label(names, t("app.subtitle"), "hint").pack(anchor="w")
        th.chip(head, f"v{__version__}", "neutral").pack(side="left", padx=12)

        self.header_actions = ctk.CTkFrame(head, fg_color="transparent", corner_radius=14)
        self.header_actions.pack(side="right", padx=(0, 12), pady=6)
        self.more_btn = th.button(self.header_actions, "", self._show_more_menu, "icon", "md", icon="more")
        self.more_btn.pack(side="right", padx=(6, 6), pady=4)
        th.button(self.header_actions, "", self.check_updates, "icon", "md", icon="refresh").pack(side="right", padx=6)
        langs = ctk.CTkFrame(self.header_actions, fg_color=th.TINT, corner_radius=12, border_width=1,
                             border_color=th.FIELD_BORDER)
        langs.pack(side="right", padx=(6, 6))
        for code in ("en", "tr"):
            active = code == get_language()
            b = th.button(langs, code.upper(), lambda c=code: self.change_language(c), "ghost", "sm", width=44)
            b.configure(fg_color=th.WHITE if active else "transparent", text_color=th.VIOLET_DEEP if active else th.MUTED)
            b.pack(side="left", padx=3, pady=3)

        self.more_menu = th.style_menu(tk.Menu(self.root, tearoff=False))
        self.more_menu.add_command(label=t("menu.check_updates"), command=self.check_updates)
        self.more_menu.add_command(label=t("menu.install_cable"), command=self.install_vbcable)
        self.more_menu.add_separator()
        self.more_menu.add_command(label=t("menu.open_data"),
                                   command=lambda: os.startfile(DATA_DIR) if DATA_DIR.exists() else None)
        self.more_menu.add_command(label=t("menu.github"), command=lambda: webbrowser.open(updater.RELEASES_PAGE))
        self.more_menu.add_command(label=t("menu.tutorial"), command=self.start_tour)
        self.more_menu.add_separator()
        self.more_menu.add_command(label=t("menu.about"), command=lambda: messagebox.showinfo(
            t("menu.about"), t("about.text", app=APP_NAME, ver=__version__, data=USER_DIR)))

    def _show_more_menu(self):
        b = self.more_btn
        self.more_menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height() + 4)

    def _build_sidebar(self, body):
        side = self.sidebar_card = th.card(body, width=320)
        side.grid(row=0, column=0, rowspan=3, sticky="nsw", padx=(0, 14))
        side.grid_propagate(False)
        side.grid_columnconfigure(0, weight=1)
        side.grid_rowconfigure(1, weight=1)
        hd = ctk.CTkFrame(side, fg_color="transparent")
        hd.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        th.label(hd, t("main.history"), "title").pack(side="left")
        self.count_chip = th.chip(hd, "", "neutral")
        self.count_chip.pack(side="right")
        self.hist_list = ctk.CTkScrollableFrame(side, fg_color="transparent", scrollbar_button_color=th.PANEL_BORDER,
                                                scrollbar_button_hover_color=th.HOVER_BORDER)
        self.hist_list.grid(row=1, column=0, sticky="nsew", padx=(8, 4))
        self.hist_empty = th.label(self.hist_list, t("main.empty_history"), "subtitle", justify="center", anchor="center")
        bf = ctk.CTkFrame(side, fg_color="transparent")
        bf.grid(row=2, column=0, sticky="ew", padx=14, pady=14)
        bf.grid_columnconfigure(0, weight=1)
        self.btn_new = th.button(bf, t("main.new"), self.new_item, "primary", "md")
        self.btn_new.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.btn_edit = th.button(bf, t("main.edit"), self.edit_item, "secondary", "md", width=96)
        self.btn_edit.grid(row=0, column=1, padx=(0, 6))
        self.btn_delete = th.button(bf, "", self.delete_item, "danger", "md", icon="delete")
        self.btn_delete.grid(row=0, column=2)

    def _build_details(self, body):
        det = th.card(body)
        det.grid(row=0, column=1, sticky="nsew")
        det.grid_columnconfigure(0, weight=1)
        det.grid_rowconfigure(2, weight=1)
        head = ctk.CTkFrame(det, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 4))
        head.grid_columnconfigure(1, weight=1)
        th.tile(head, "doc", 36).grid(row=0, column=0, rowspan=2, padx=(0, 12))
        self.title_lbl = th.label(head, "", "title")
        self.title_lbl.grid(row=0, column=1, sticky="w")
        self.info_lbl = th.label(head, "", "subtitle")
        self.info_lbl.grid(row=1, column=1, sticky="w")
        self.ready_chip = th.chip(head, "", "neutral")
        self.ready_chip.grid(row=0, column=2, rowspan=2, sticky="e")
        self.route_frame = ctk.CTkFrame(det, fg_color="transparent", corner_radius=10)
        self.route_frame.grid(row=1, column=0, sticky="ew", padx=18, pady=(6, 8))
        self.route_boxes: list[ctk.CTkComboBox] = []
        tv = self.tree_frame = ctk.CTkFrame(det, fg_color=th.WHITE, corner_radius=10, border_width=1,
                                            border_color=th.HAIRLINE)
        tv.grid(row=2, column=0, sticky="nsew", padx=18)
        tv.grid_columnconfigure(0, weight=1)
        tv.grid_rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(tv, columns=("n", "speaker", "route", "text", "dur"), show="headings",
                                 selectmode="browse", style="Buddy.Treeview")
        for col, key, width, stretch in (("n", None, 44, False), ("speaker", "main.col_speaker", 130, False),
                                         ("route", "main.col_channel", 160, False), ("text", "main.col_text", 400, True),
                                         ("dur", "main.col_duration", 70, False)):
            self.tree.heading(col, text=t(key) if key else "#", anchor="w")
            self.tree.column(col, width=width, stretch=stretch, anchor="w")
        self.tree.tag_configure("current", background=th.LIVE_ROW, foreground=th.TEAL_DEEP)
        self.tree.tag_configure("pause", foreground=th.MUTED)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=(1, 0), pady=1)
        sb = th.scrollbar(tv, self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns", padx=(0, 2), pady=4)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<Double-Button-1>", self._on_tree_double)
        self.tree.bind("<Button-1>", self._on_tree_click)
        th.label(det, t("main.tip"), "hint").grid(row=3, column=0, sticky="w", padx=18, pady=(8, 14))

    def _build_devices(self, body):
        dev = self.devices_card = th.card(body)
        dev.grid(row=1, column=1, sticky="ew", pady=(14, 0))
        dev.grid_columnconfigure(1, weight=1)
        hd = ctk.CTkFrame(dev, fg_color="transparent")
        hd.grid(row=0, column=0, columnspan=2, sticky="ew", padx=18, pady=(14, 6))
        th.tile(hd, "speaker", 30).pack(side="left", padx=(0, 10))
        th.label(hd, t("devices.title"), "title").pack(side="left")
        th.button(hd, t("devices.refresh"), self.refresh_devices, "secondary", "sm").pack(side="right")
        self.dev_vars = {k: tk.StringVar() for k in ("mic", "speaker", "monitor")}
        self.dev_boxes: dict[str, ctk.CTkComboBox] = {}
        for r, key in enumerate(("mic", "speaker", "monitor"), 1):
            cell = ctk.CTkFrame(dev, fg_color="transparent")
            cell.grid(row=r, column=0, sticky="w", padx=(18, 14), pady=4)
            th.label(cell, t(f"devices.{key}"), "label").pack(anchor="w")
            th.label(cell, t(f"devices.{key}_hint"), "hint").pack(anchor="w")
            box = th.select(dev, self.dev_vars[key], [], width=300, command=self._save_device_settings)
            box.grid(row=r, column=1, sticky="ew", padx=(0, 18), pady=4)
            self.dev_boxes[key] = box
        self.notice = ctk.CTkFrame(dev, fg_color=th.NOTICE_BG, corner_radius=10, border_width=1,
                                   border_color=th.NOTICE_BORDER)
        self.notice.grid(row=4, column=0, columnspan=2, sticky="ew", padx=18, pady=(8, 14))
        self.notice.grid_columnconfigure(0, weight=1)
        th.label(self.notice, t("devices.no_cable"), "body", text_color=th.NOTICE_TEXT,
                 wraplength=560).grid(row=0, column=0, sticky="w", padx=12, pady=10)
        th.button(self.notice, t("devices.install_cable"), self.install_vbcable, "primary", "sm").grid(
            row=0, column=1, padx=12, pady=10)
        self.dev_pad = ctk.CTkFrame(dev, fg_color="transparent", height=10)
        self.dev_pad.grid(row=5, column=0)

    def _build_transport(self, body):
        bar = self.transport_card = th.card(body)
        bar.grid(row=2, column=1, sticky="ew", pady=(14, 0))
        self.btn_play = th.button(bar, t("main.play"), self.play, "primary", "lg", width=130)
        self.btn_pause = th.button(bar, t("main.pause"), self.toggle_pause, "secondary", "lg", width=130)
        self.btn_stop = th.button(bar, t("main.stop"), self.stop, "danger", "lg", width=120)
        self.btn_play.pack(side="left", padx=(16, 8), pady=14)
        self.btn_pause.pack(side="left", padx=(0, 8), pady=14)
        self.btn_stop.pack(side="left", pady=14)
        th.label(bar, t("main.delay"), "label").pack(side="left", padx=(22, 8))
        self.delay_var = tk.StringVar(value=str(int(self.store.settings.get("start_delay", 3))))
        th.entry(bar, self.delay_var, width=52, justify="center").pack(side="left")

        right = ctk.CTkFrame(bar, fg_color="transparent")
        right.pack(side="right", padx=18, pady=10)
        top = ctk.CTkFrame(right, fg_color="transparent")
        top.pack(anchor="e")
        self.live_dot = ctk.CTkFrame(top, width=8, height=8, corner_radius=4, fg_color=th.SUCCESS)
        self.status_var = tk.StringVar(value=t("status.ready"))
        self.status_lbl = ctk.CTkLabel(top, textvariable=self.status_var, font=th.font(12, "semibold"),
                                       text_color=th.INK_SOFT)
        self.status_lbl.pack(side="left")
        self.timer_chip = th.chip(top, "", "teal", width=112)
        self.progress = th.progress(right, width=260)
        self.progress.pack(anchor="e", pady=(8, 0))

    def _set_progress(self, fraction: float):
        self.progress.set(max(0.0, min(1.0, fraction)))

    def _set_live(self, live: bool, timer: str = ""):
        if live:
            self.live_dot.pack(side="left", padx=(0, 8), before=self.status_lbl)
        else:
            self.live_dot.pack_forget()
        if timer:
            self.timer_chip.configure(text=f"  {timer}  ")
            self.timer_chip.pack(side="left", padx=(10, 0))
        else:
            self.timer_chip.pack_forget()

    # ------------------------------------------------------------------ language / update
    def change_language(self, code: str):
        if code == self.store.settings.get("language", "en"):
            return
        self.store.settings["language"] = code
        self.store.save_settings()
        set_language(code)  # so the question below is already in the new language
        if messagebox.askyesno(t("lang.restart_title"), t("lang.restart")):
            self.restart()

    def restart(self):
        args = [sys.executable] if FROZEN else [sys.executable, os.path.abspath(__file__)]
        subprocess.Popen(args, close_fds=True)
        self.on_close()

    def check_updates(self, manual: bool = True):
        if manual:
            self.status_var.set(t("update.checking"))

        def work():
            try:
                self.events.put(("update_info", (updater.check_latest(), manual)))
            except Exception as e:
                self.events.put(("update_error", (str(e), manual)))

        threading.Thread(target=work, daemon=True).start()

    def _on_update_info(self, info: dict | None, manual: bool):
        self.store.settings["last_update_check"] = time.time()
        self.store.save_settings()
        if info is None:
            if manual:
                self.status_var.set(t("status.ready"))
                messagebox.showinfo(t("update.latest_title"), t("update.latest", ver=__version__))
            return
        notes = info["notes"][:1200] + ("…" if len(info["notes"]) > 1200 else "")
        if not messagebox.askyesno(t("update.available_title"),
                                   t("update.available", new=info["version"], cur=__version__, notes=notes)):
            if manual:
                self.status_var.set(t("status.ready"))
            return
        if not FROZEN:
            webbrowser.open(info["page"])  # running from source: nothing to install
            return
        if self.playback or self.generating_id:
            self.stop()
        UpdateDialog(self, info)

    # ------------------------------------------------------------------ VB-Cable
    def install_vbcable(self):
        if not VBCABLE_SCRIPT.exists():
            messagebox.showerror("VB-Cable", t("cable.script_missing", path=VBCABLE_SCRIPT))
            return
        if not messagebox.askyesno("VB-Audio Virtual Cable", t("cable.confirm")):
            return
        self.status_var.set(t("cable.installing"))
        self.progress.configure(mode="indeterminate")
        self.progress.start()

        def work():
            proc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(VBCABLE_SCRIPT)],
                creationflags=subprocess.CREATE_NO_WINDOW)
            self.events.put(("vbcable_done", proc.returncode))

        threading.Thread(target=work, daemon=True).start()

    def _on_vbcable_done(self, code: int):
        self.progress.stop()
        self.progress.configure(mode="determinate")
        self._set_progress(0)
        self.refresh_devices()
        if code == 0:
            self.status_var.set(t("cable.done"))
        elif code == 2:
            self.status_var.set(t("cable.declined"))
        else:
            self.status_var.set(t("cable.failed_status"))
            messagebox.showerror("VB-Cable", t("cable.failed", log=os.path.join(
                os.environ.get("TEMP", ""), "TranscriptSimulator-vbcable.log")))

    # ------------------------------------------------------------------ devices
    def refresh_devices(self, rescan: bool = True):
        if rescan and self.playback is None:
            try:
                self.preview_mixer.close()  # streams must be closed before PortAudio restarts
                player.reinit_devices()
            except Exception:
                pass
        try:
            self.devices, default = player.output_devices()
        except Exception as e:
            self.devices, default = [], None
            messagebox.showerror(t("devices.error_title"), t("devices.error", err=e))
        off = t("device.off")
        names = [n for _, n in self.devices]
        real = [n for n in names if "vb-audio" not in n.lower()]  # physical outputs only
        default_name = next((n for i, n in self.devices if i == default), "")
        if default_name not in real:  # Windows default may itself be the cable
            default_name = real[0] if real else ""
        # The cable's playback side: renamed to "Virtual Microphone" by our installer, "CABLE Input"
        # by default; never the extra 16-channel endpoint.
        vb = [n for n in names if "vb-audio" in n.lower() and "16" not in n]
        cable = (next((n for n in vb if n.lower().startswith("virtual microphone")), None)
                 or next((n for n in vb if "cable input" in n.lower()), None)
                 or (vb[0] if vb else None))
        saved = self.store.settings
        wanted = {
            "mic": saved.get("mic_device") or cable or "",
            "speaker": saved.get("speaker_device") or default_name,
            "monitor": saved.get("monitor_device") or "",
        }
        fallback = {"mic": cable or "", "speaker": default_name, "monitor": off}
        for key, box in self.dev_boxes.items():
            values = ([off] if key == "monitor" else []) + names
            box.configure(values=values)
            # The mic channel never falls back to a real speaker: that would play the
            # "microphone" lines out loud and the test app would hear them as the other party.
            self.dev_vars[key].set(wanted[key] if wanted[key] in values else fallback[key])
        if cable:
            self.notice.grid_remove()
            self.dev_pad.grid()
        else:
            self.notice.grid()
            self.dev_pad.grid_remove()

    def _save_device_settings(self):
        monitor = self.dev_vars["monitor"].get()
        self.store.settings.update({"mic_device": self.dev_vars["mic"].get(),
                                    "speaker_device": self.dev_vars["speaker"].get(),
                                    "monitor_device": "" if monitor == t("device.off") else monitor})
        self.store.save_settings()

    def _device_index(self, key: str) -> int | None:
        name = self.dev_vars[key].get()
        return next((i for i, n in self.devices if n == name), None)

    # ------------------------------------------------------------------ history
    def refresh_list(self, select: str | None = None):
        for w in self.hist_list.winfo_children():
            if w is not self.hist_empty:
                w.destroy()
        self.hist_rows = {}
        self.selected_id = select if self.store.get(select or "") else None
        for item in self.store.items:
            self.hist_rows[item["id"]] = self._history_row(item)
        if self.store.items:
            self.hist_empty.pack_forget()
        else:
            self.hist_empty.pack(fill="x", pady=40)
        self.count_chip.configure(text=f"  {t('main.history_count', n=len(self.store.items), max=MAX_ITEMS)}  ")
        self.show_details()

    def _history_row(self, item: dict) -> ctk.CTkFrame:
        selected = item["id"] == self.selected_id
        row = ctk.CTkFrame(self.hist_list, corner_radius=12)
        row.pack(fill="x", pady=4, padx=(4, 6))
        row.grid_columnconfigure(1, weight=1)
        multi = len(item.get("speakers", {})) > 1
        lines = sum(1 for s in (item.get("segments") or engine.parse_transcript(item["transcript"])) if "text" in s)
        when = datetime.fromtimestamp(item["updated"]).strftime("%d.%m.%Y %H:%M")
        tile = th.tile(row, "people" if multi else "mic", 32)
        tile.grid(row=0, column=0, rowspan=2, padx=(10, 10), pady=10)
        title = th.label(row, _short(item["title"], 28), "strong")
        title.grid(row=0, column=1, sticky="w", pady=(9, 0), padx=(0, 10))
        sub = th.label(row, f"{when}  ·  {t('main.lines', n=lines)}", "hint")
        sub.grid(row=1, column=1, sticky="w", pady=(0, 9), padx=(0, 10))
        for w in (row, tile, title, sub):
            w.bind("<Button-1>", lambda _e, i=item["id"]: self._select(i))
            w.bind("<Double-Button-1>", lambda _e: self.edit_item())
            w.bind("<Enter>", lambda _e, r=row, i=item["id"]: self._paint_row(r, i, hover=True))
            w.bind("<Leave>", lambda _e, r=row, i=item["id"]: self._paint_row(r, i))
        self._paint_row(row, item["id"])
        return row

    def _paint_row(self, row: ctk.CTkFrame, item_id: str, hover: bool = False):
        if item_id == self.selected_id:
            row.configure(fg_color=th.TINT, border_width=2, border_color=th.FOCUS)
        else:
            row.configure(fg_color=th.WHITE, border_width=1, border_color=th.HOVER_BORDER if hover else th.BUBBLE_BORDER)

    def _select(self, item_id: str):
        if self.playback is not None or self.generating_id is not None or item_id == self.selected_id:
            return
        previous, self.selected_id = self.selected_id, item_id
        for i in (previous, item_id):
            if i in self.hist_rows:
                self._paint_row(self.hist_rows[i], i)
        self.show_details()

    def current_item(self) -> dict | None:
        return self.store.get(self.selected_id) if self.selected_id else None

    # ------------------------------------------------------------------ details
    def set_route(self, speaker: str, route: str):
        item = self.current_item()
        if not item or self.playback is not None or speaker not in item["speakers"]:
            return
        if item["speakers"][speaker]["route"] != route:
            item["speakers"][speaker]["route"] = route
            self.store.save_item(item, bump=False)
            self.status_var.set(t("status.route_changed", speaker=speaker, route=route_label(route)))
        self.show_details()

    def _on_tree_click(self, event):
        if self.tree.identify_region(event.x, event.y) != "cell" or self.tree.identify_column(event.x) != "#3":
            return None
        row = self.tree.identify_row(event.y)
        item = self.current_item()
        if not row or not item or self.playback is not None:
            return None
        speaker = self.tree.set(row, "speaker")
        if speaker in item["speakers"]:
            cur = item["speakers"][speaker]["route"]
            self.set_route(speaker, "speaker" if cur == "mic" else "mic")
            return "break"
        return None

    def _on_tree_double(self, event):
        if self.tree.identify_column(event.x) == "#3":
            return  # channel cell: single click already toggled it
        self.play(from_selected=True)

    def _build_route_bar(self, item: dict | None):
        for w in self.route_frame.winfo_children():
            w.destroy()
        self.route_boxes = []
        if not item or not item.get("speakers"):
            return
        th.label(self.route_frame, t("main.channels"), "label").pack(side="left", padx=(0, 10))
        for name, cfg in item["speakers"].items():
            text = _short(name, 18) + (f" {NOISE_MARK}" if cfg.get("noise") else "")
            th.label(self.route_frame, text, "strong").pack(side="left")
            var = tk.StringVar(value=route_label(cfg["route"]))
            box = th.select(self.route_frame, var, route_labels(), width=150,
                            command=lambda n=name, v=var: self.set_route(n, route_from_label(v.get())))
            box.pack(side="left", padx=(8, 18))
            self.route_boxes.append(box)

    def show_details(self):
        self.tree.delete(*self.tree.get_children())
        item = self.current_item()
        self._build_route_bar(item)
        if not item:
            self.title_lbl.configure(text=t("main.none_selected"))
            self.info_lbl.configure(text=t("main.start_hint"))
            self.ready_chip.grid_remove()
            self._update_buttons()
            return
        ready = not engine.needs_generation(item, self.store.item_dir(item["id"]))
        segments = item["segments"] if ready else engine.parse_transcript(item["transcript"])
        lines = sum(1 for s in segments if "text" in s)
        self.title_lbl.configure(text=_short(item["title"], 60))
        self.ready_chip.grid()
        if ready:
            self.info_lbl.configure(text=t("main.ready", lines=lines, dur=fmt_time(engine.total_duration(item))))
            th.set_chip(self.ready_chip, "✓ " + t("main.ready_chip"), "success")
        else:
            self.info_lbl.configure(text=t("main.stale", lines=lines))
            th.set_chip(self.ready_chip, t("main.stale_chip"), "warning")
        for i, s in enumerate(segments):
            if "pause" in s:
                self.tree.insert("", "end", iid=str(i), values=(i + 1, "", "", t("main.pause_row", s=f"{s['pause']:g}"), ""),
                                 tags=("pause",))
            else:
                cfg = item["speakers"].get(s["speaker"], {})
                channel = route_label(cfg.get("route", "mic")) + (f" · {NOISE_MARK}" if cfg.get("noise") else "")
                dur = f"{s['duration']:.1f}s" if ready else ""
                self.tree.insert("", "end", iid=str(i), values=(i + 1, s["speaker"], channel, s["text"], dur))
        self._update_buttons()

    def _highlight(self, index: int | None):
        for iid in self.tree.tag_has("current"):
            tags = [x for x in self.tree.item(iid, "tags") if x != "current"]
            self.tree.item(iid, tags=tags)
        if index is not None and self.tree.exists(str(index)):
            iid = str(index)
            self.tree.item(iid, tags=list(self.tree.item(iid, "tags")) + ["current"])
            self.tree.see(iid)

    def _update_buttons(self):
        busy = self.playback is not None or self.generating_id is not None
        has = self.current_item() is not None
        th.set_enabled(self.btn_new, not busy)
        th.set_enabled(self.btn_edit, has and not busy)
        th.set_enabled(self.btn_delete, has and not busy)
        th.set_enabled(self.btn_play, has and not busy)
        th.set_enabled(self.btn_pause, self.playback is not None)
        th.set_enabled(self.btn_stop, busy)
        for box in self.route_boxes:
            box.configure(state="disabled" if self.playback else "readonly")
        self.btn_pause.configure(text=t("main.resume") if self.playback and self.playback.paused else t("main.pause"))

    # ------------------------------------------------------------------ editing
    def new_item(self):
        Editor(self, None)

    def edit_item(self):
        item = self.current_item()
        if item and self.playback is None and self.generating_id is None:
            Editor(self, item)

    def delete_item(self):
        item = self.current_item()
        if item and messagebox.askyesno(t("main.delete_title"), t("main.delete_q", title=item["title"])):
            self.store.delete(item["id"])
            self.refresh_list(select=self.store.items[0]["id"] if self.store.items else None)

    def on_editor_saved(self, item: dict):
        removed = self.store.save_item(item)
        self.refresh_list(select=item["id"])
        if removed:
            self.status_var.set(t("main.pruned", title=removed[0]["title"]))
        self.start_generation(item["id"])

    # ------------------------------------------------------------------ generation
    def _preload_model(self):
        try:
            self.engine.load()
        except Exception as e:
            self.events.put(("model_error", str(e)))

    def start_generation(self, item_id: str, then_play: bool = False):
        item = self.store.get(item_id)
        if not item:
            return
        self.generating_id = item_id
        self.play_after_generation = then_play
        self.cancel_gen = threading.Event()
        self.status_var.set(t("status.generating"))
        self._set_progress(0)
        self._update_buttons()

        def work():
            try:
                updated = self.engine.generate(
                    item, self.store.item_dir(item_id),
                    progress=lambda n, total: self.events.put(("gen_progress", (n, total))), cancel=self.cancel_gen)
                self.events.put(("gen_done", updated))
            except engine.Cancelled:
                self.events.put(("gen_cancelled", None))
            except Exception as e:
                self.events.put(("gen_error", str(e)))

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------ playback
    def play(self, from_selected: bool = False):
        item = self.current_item()
        if not item or self.playback is not None or self.generating_id is not None:
            return
        if engine.needs_generation(item, self.store.item_dir(item["id"])):
            self.start_generation(item["id"], then_play=True)
            return
        start = 0
        if from_selected and self.tree.selection():
            start = int(self.tree.selection()[0])
        devices = {"mic": self._device_index("mic"), "speaker": self._device_index("speaker"),
                   "monitor": self._device_index("monitor")}
        routes_used = {item["speakers"].get(s["speaker"], {}).get("route", "mic")
                       for s in item["segments"][start:] if "text" in s}
        if "mic" in routes_used and devices["mic"] is None:
            messagebox.showwarning(t("play.no_mic_title"), t("play.no_mic"))
            return
        if "speaker" in routes_used and devices["speaker"] is None:
            messagebox.showwarning(t("play.no_speaker_title"), t("play.no_speaker"))
            return
        if {"mic", "speaker"} <= routes_used and devices["mic"] == devices["speaker"]:
            if not messagebox.askyesno(t("play.same_title"), t("play.same")):
                return
        delay = int(_float(self.delay_var, 3, 0, 60))
        self.delay_var.set(str(delay))
        self.store.settings["start_delay"] = delay
        self.store.save_settings()
        self.total = engine.total_duration(item)
        self._set_progress(0)
        self.playback = player.Playback(item, self.store.item_dir(item["id"]), devices, delay, self.events, start)
        self.playback.start()
        self._update_buttons()

    def toggle_pause(self):
        if self.playback:
            self.playback.toggle_pause()
            self._update_buttons()

    def stop(self):
        if self.playback:
            self.playback.stop()
        elif self.generating_id:
            self.cancel_gen.set()

    # ------------------------------------------------------------------ event loop
    def _poll(self):
        try:
            while True:
                kind, payload = self.events.get_nowait()
                self._handle(kind, payload)
        except queue.Empty:
            pass
        except tk.TclError:  # window is being destroyed
            return
        if self.playback is not None and self.playback.is_alive():
            el = self.playback.elapsed
            self._set_progress(el / self.total if self.total else 0)
            timer = f"{fmt_time(el)} / {fmt_time(self.total)}"
            if self.playback.paused:
                self.status_var.set(t("status.paused_short"))
                self._set_live(False, timer)
            elif el > 0 or self._last_kind == "segment":
                self.status_var.set(t("status.playing_short"))
                self._set_live(True, timer)
        self.root.after(100, self._poll)

    _last_kind = ""

    def _handle(self, kind: str, payload):
        self._last_kind = kind
        if kind == "countdown":
            self.status_var.set(t("status.countdown", n=payload))
        elif kind == "segment":
            self._highlight(payload)
        elif kind == "finished":
            self.playback = None
            self._highlight(None)
            self._set_live(False)
            self.status_var.set(t("status.stopped") if payload else t("status.finished"))
            if not payload:
                self._set_progress(1)
            self._update_buttons()
        elif kind == "error":
            messagebox.showerror(t("play.error_title"), payload)
        elif kind == "gen_progress":
            n, total = payload
            self._set_progress(n / total if total else 0)
            self.status_var.set(t("status.generating_n", n=n, total=total))
        elif kind == "gen_done":
            self.store.save_item(payload, bump=False)
            self.generating_id = None
            self.status_var.set(t("status.generated"))
            self.refresh_list(select=payload["id"])
            if self.play_after_generation and self.selected_id == payload["id"]:
                self.play()
        elif kind == "gen_cancelled":
            self.generating_id = None
            self.status_var.set(t("status.gen_cancelled"))
            self._set_progress(0)
            self.show_details()
        elif kind == "gen_error":
            self.generating_id = None
            self.status_var.set(t("status.gen_failed"))
            self.show_details()
            messagebox.showerror(t("gen.error_title"), payload)
        elif kind == "model_error":
            messagebox.showerror(t("model.error_title"), payload)
        elif kind == "update_info":
            self._on_update_info(*payload)
        elif kind == "update_error":
            msg, manual = payload
            if manual:
                self.status_var.set(t("update.check_failed_status"))
                messagebox.showerror(t("update.title"), t("update.check_failed", err=msg))
        elif kind == "vbcable_done":
            self._on_vbcable_done(payload)
        elif kind == "preview":
            try:
                self.preview_mixer.play(*payload)
            except Exception as e:
                messagebox.showerror(t("play.error_title"), str(e))

    # ------------------------------------------------------------------ previews
    def _preview_device(self) -> int | None:
        device = self._device_index("monitor")
        return device if device is not None else self._device_index("speaker")

    def _play_preview(self, make_audio):
        """Audio is made in a worker thread; the device is driven from the UI thread only."""
        device = self._preview_device()

        def work():
            try:
                self.events.put(("preview", (make_audio(), device)))
            except Exception as e:
                self.events.put(("error", str(e)))

        threading.Thread(target=work, daemon=True).start()

    def preview_voice(self, voice: str | None):
        if voice:
            self._play_preview(lambda: self.engine.synth(engine.PREVIEW_TEXT, voice))

    def preview_noise(self, kind: str, snr: int, custom_file: str = ""):
        self._play_preview(lambda: noise.preview(kind, snr, custom_file))

    def on_close(self):
        if self.playback:
            self.playback.stop()
            self.playback.join(timeout=1)
        if self.generating_id:
            self.cancel_gen.set()
        if self.tour is not None:
            self.tour.on_close = None  # closing the app mid-tour doesn't count as having seen it
            self.tour.finish()
        self.preview_mixer.close()
        self.root.destroy()


# =========================================================================== download dialogs

class ProgressDialog(ctk.CTkToplevel):
    """Modal progress window running `job(progress, cancel)` in a background thread."""

    def __init__(self, parent, title: str, text: str, job, on_done):
        super().__init__(parent, fg_color=th.PANEL)
        th.set_window_icon(self)
        self.title(title)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.cancel = threading.Event()
        self.on_done = on_done
        self.result: tuple | None = None
        box = th.card(self)
        box.pack(fill="both", expand=True, padx=16, pady=16)
        th.label(box, text, "strong", wraplength=420).pack(anchor="w", padx=18, pady=(16, 0))
        self.bar = th.progress(box, width=420)
        self.bar.pack(padx=18, pady=(14, 6))
        self.lbl = th.label(box, t("dl.starting"), "hint")
        self.lbl.pack(anchor="w", padx=18)
        th.button(box, t("dl.cancel"), self._cancel, "secondary", "sm").pack(anchor="e", padx=18, pady=(10, 16))
        self._progress = (0, 0)
        if parent.winfo_viewable():
            self.transient(parent)
        _grab_when_visible(self)

        def run():
            try:
                self.result = ("ok", job(lambda d, total: setattr(self, "_progress", (d, total)), self.cancel))
            except models.DownloadCancelled:
                self.result = ("cancelled", None)
            except Exception as e:
                self.result = ("error", str(e))

        threading.Thread(target=run, daemon=True).start()
        self.after(150, self._tick)

    def _tick(self):
        done, total = self._progress
        if total:
            self.bar.set(done / total)
            self.lbl.configure(text=f"{done / 1e6:,.0f} / {total / 1e6:,.0f} MB  ({done * 100 // total}%)")
        if self.result is None:
            self.after(150, self._tick)
            return
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
        self.on_done(*self.result)

    def _cancel(self):
        self.cancel.set()
        self.lbl.configure(text=t("dl.cancelling"))


class UpdateDialog:
    def __init__(self, app: App, info: dict):
        self.app = app
        ProgressDialog(app.root, t("update.title"), t("update.downloading", app=APP_NAME, ver=info["version"]),
                       lambda progress, cancel: updater.download(info, progress, cancel), self._done)

    def _done(self, status: str, payload):
        if status == "ok":
            try:
                updater.launch_installer(payload)
            except Exception as e:
                messagebox.showerror(t("update.title"), str(e))
                return
            self.app.on_close()  # the installer replaces the files and restarts the app
        elif status == "error":
            messagebox.showerror(t("update.title"), t("update.download_failed", err=payload))
            self.app.status_var.set(t("update.failed_status"))
        else:
            self.app.status_var.set(t("update.cancelled"))


def ensure_models(root) -> bool:
    """First run: download the TTS model (~340 MB). Returns False if the user gives up."""
    if not models.missing():
        return True
    size = sum(s for _, s, _ in models.missing()) / 1e6
    if not messagebox.askokcancel(APP_NAME, t("model.first_run", size=f"{size:,.0f}")):
        return False
    outcome = {}
    dlg = ProgressDialog(root, APP_NAME, t("model.downloading"),
                         lambda progress, cancel: models.download_missing(progress, cancel),
                         lambda status, payload: outcome.update(status=status, payload=payload))
    root.wait_window(dlg)
    if outcome.get("status") == "ok":
        return True
    if outcome.get("status") == "error":
        messagebox.showerror(APP_NAME, t("model.download_failed", err=outcome["payload"]))
    return False


def selftest(out_path: str) -> int:
    """Used by the build: checks that the frozen app can import its native parts and phonemize."""
    try:
        import sounddevice
        import soundfile  # noqa: F401
        from kokoro_onnx.tokenizer import Tokenizer
        phonemes = Tokenizer().phonemize("Good morning, how are you feeling today?", "en-us")
        assert phonemes.strip(), "empty phonemes"
        beds = {k: round(float(abs(noise.load(k)).max()), 2) for k in noise.NOISE_TYPES if k != "custom"}
        th.load_fonts()
        root = ctk.CTk()
        th.init(root)
        fonts_ok = th.FONT == "Inter"
        root.destroy()
        assert th.ICON_FILE.exists() and th.LOGO_FILE.exists(), "icon assets missing"
        assert tutorial.Image is not None, "Pillow missing: the tour backdrop would not be blurred"
        assert tutorial.SAMPLE_FILE.exists(), "sample transcript missing"
        lines = [f"OK {__version__}", f"phonemes: {phonemes}",
                 f"portaudio: {sounddevice.get_portaudio_version()[1]}", f"noise beds: {beds}",
                 f"ui: customtkinter {ctk.__version__}, font Inter={fonts_ok}"]
        if not models.missing():
            audio = engine.Engine().synth("Self test.", "af_heart")
            lines.append(f"tts: {len(audio) / engine.SAMPLE_RATE:.2f}s")
        code = 0
    except Exception:
        import traceback
        lines, code = ["FAIL", traceback.format_exc()], 1
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return code


def _show(root) -> None:
    """Bring the main window up. Must run after mainloop() has started: on Windows, CTk's first
    mainloop() hides the window to recolour the title bar and never re-shows it if withdraw()
    was ever called before — which left v1.2.0 running with an invisible window."""
    try:
        root.deiconify()
        root.lift()
        root.focus_force()
    except tk.TclError:
        pass


def _ui_check(root, out_path: str) -> None:
    """Build check: is the main window really on screen a few seconds after start?"""
    root.update_idletasks()
    visible = bool(root.winfo_viewable()) and root.state() == "normal"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(f"{'OK' if visible else 'FAIL'} visible={visible} state={root.state()} {__version__}")
    root.destroy()


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        sys.exit(selftest(sys.argv[2]))
    ui_check = sys.argv[2] if len(sys.argv) >= 3 and sys.argv[1] == "--ui-check" else None
    store = Store()
    set_language(store.settings.get("language", "en"))
    try:  # own taskbar group/icon instead of python.exe's when run from source
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Ceiba.TranscriptSimulator")
    except Exception:
        pass
    th.load_fonts()
    root = ctk.CTk()
    th.init(root)
    th.set_window_icon(root)
    if models.missing():
        if ui_check:  # needs the model; the build machine may not have it
            Path(ui_check).write_text("SKIP no model", encoding="utf-8")
            root.destroy()
            return
        root.withdraw()  # only the download dialog is shown until the model is there
        if not ensure_models(root):
            root.destroy()
            return
    App(root, store)
    root.after(50, lambda: _show(root))
    if ui_check:
        root.after(4000, lambda: _ui_check(root, ui_check))
    root.mainloop()


if __name__ == "__main__":
    main()
