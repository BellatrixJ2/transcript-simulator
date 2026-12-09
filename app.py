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
from tkinter import font as tkfont

import engine
import models
import noise
import player
import updater
from i18n import LANGUAGES, get_language, set_language, t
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
        return min(max(float(var.get()), lo), hi)
    except (tk.TclError, ValueError):
        return default


# =========================================================================== editor

class Editor(tk.Toplevel):
    def __init__(self, app: "App", item: dict | None):
        super().__init__(app.root)
        self.app, self.item = app, item
        self.title(t("editor.title_edit") if item else t("editor.title_new"))
        self.geometry("960x800")
        self.minsize(760, 600)
        self.transient(app.root)
        self.speakers: dict[str, dict] = {k: dict(v) for k, v in (item or {}).get("speakers", {}).items()}
        self.rows: dict[str, tuple[tk.StringVar, tk.StringVar, tk.BooleanVar]] = {}
        self._debounce = None

        frm = ttk.Frame(self, padding=14)
        frm.pack(fill="both", expand=True)

        top = ttk.Frame(frm)
        top.pack(fill="x")
        ttk.Label(top, text=t("editor.name")).pack(side="left")
        self.title_var = tk.StringVar(value=(item or {}).get("title", ""))
        ttk.Entry(top, textvariable=self.title_var).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(top, text=t("editor.load_file"), command=self._load_file).pack(side="right")

        ttk.Label(frm, text=t("editor.hint"), foreground="#555", wraplength=920, justify="left").pack(fill="x", pady=(10, 6))

        txt = ttk.Frame(frm)
        txt.pack(fill="both", expand=True)
        self.text = tk.Text(txt, wrap="word", undo=True, height=12, font=("Consolas", 10), padx=6, pady=6)
        sb = ttk.Scrollbar(txt, command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        self.text.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        if item:
            self.text.insert("1.0", item["transcript"])
        self.text.edit_modified(False)
        self.text.bind("<<Modified>>", self._on_modified)

        self.spk_frame = ttk.LabelFrame(frm, text=t("editor.speakers"), padding=8)
        self.spk_frame.pack(fill="x", pady=(10, 0))
        self.spk_grid = ttk.Frame(self.spk_frame)
        self.spk_grid.pack(fill="x")

        # background noise settings (shared by all speakers that have the box ticked)
        ncfg = {**noise.DEFAULT_NOISE, **((item or {}).get("noise") or {})}
        nf = ttk.Frame(self.spk_frame)
        nf.pack(fill="x", pady=(8, 0))
        ttk.Separator(self.spk_frame).pack(fill="x", before=nf, pady=(6, 0))
        self.noise_type_var = tk.StringVar(value=noise.type_label(ncfg["type"]))
        self.noise_level_var = tk.StringVar(value=noise.level_label(int(ncfg["snr"])))
        self.noise_file = ncfg.get("file", "")
        ttk.Label(nf, text=t("editor.noise")).pack(side="left")
        type_box = ttk.Combobox(nf, textvariable=self.noise_type_var, state="readonly", width=34,
                                values=[noise.type_label(k) for k in noise.NOISE_TYPES])
        type_box.pack(side="left", padx=(4, 14))
        type_box.bind("<<ComboboxSelected>>", lambda _e: self._update_noise_file())
        ttk.Label(nf, text=t("editor.noise_level")).pack(side="left")
        ttk.Combobox(nf, textvariable=self.noise_level_var, state="readonly", width=20,
                     values=[noise.level_label(s) for s in noise.SNR_LEVELS]).pack(side="left", padx=(4, 14))
        ttk.Button(nf, text=t("editor.preview"), width=9, command=self._preview_noise).pack(side="left")
        self.noise_file_btn = ttk.Button(nf, text=t("editor.noise_file"), command=self._pick_noise_file)
        self.noise_file_lbl = ttk.Label(nf, text="", foreground="#555")
        self._update_noise_file()

        prm = ttk.Frame(frm)
        prm.pack(fill="x", pady=(10, 0))
        src = item or {}
        self.speed_var = tk.DoubleVar(value=src.get("speed", 1.0))
        self.line_gap_var = tk.DoubleVar(value=src.get("line_gap", 0.35))
        self.turn_gap_var = tk.DoubleVar(value=src.get("turn_gap", 0.8))
        for key, var, lo, hi, step in (("editor.speed", self.speed_var, 0.5, 2.0, 0.05),
                                       ("editor.line_gap", self.line_gap_var, 0.0, 10.0, 0.05),
                                       ("editor.turn_gap", self.turn_gap_var, 0.0, 10.0, 0.1)):
            ttk.Label(prm, text=t(key)).pack(side="left")
            ttk.Spinbox(prm, from_=lo, to=hi, increment=step, textvariable=var, width=6).pack(side="left", padx=(4, 18))

        btn = ttk.Frame(frm)
        btn.pack(fill="x", pady=(14, 0))
        ttk.Button(btn, text=t("editor.save"), style="Accent.TButton", command=self._save).pack(side="right")
        ttk.Button(btn, text=t("editor.cancel"), command=self.destroy).pack(side="right", padx=8)

        self._refresh_speakers()
        self.text.focus_set()
        self.grab_set()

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
            self.noise_file_btn.pack(side="left", padx=(14, 6))
            self.noise_file_lbl.pack(side="left")
            self.noise_file_lbl.config(text=Path(self.noise_file).name if self.noise_file else "")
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
            ttk.Label(g, text=t("editor.no_text"), foreground="#777").grid(row=0, column=0, sticky="w")
            return
        for c, key in enumerate(("editor.col_speaker", "editor.col_voice", "editor.col_channel", "editor.col_noise")):
            ttk.Label(g, text=t(key), foreground="#555").grid(row=0, column=c, sticky="w", padx=4)
        for r, name in enumerate(names, 1):
            cfg = self.speakers[name]
            voice_var = tk.StringVar(value=engine.voice_label(cfg["voice"]))
            route_var = tk.StringVar(value=route_label(cfg["route"]))
            noise_var = tk.BooleanVar(value=bool(cfg.get("noise")))
            ttk.Label(g, text=name, font=("Segoe UI", 10, "bold")).grid(row=r, column=0, sticky="w", padx=4, pady=2)
            ttk.Combobox(g, textvariable=voice_var, values=self.app.voice_labels,
                         state="readonly", width=24).grid(row=r, column=1, padx=4, pady=2)
            ttk.Combobox(g, textvariable=route_var, values=route_labels(),
                         state="readonly", width=14).grid(row=r, column=2, padx=4, pady=2)
            ttk.Checkbutton(g, variable=noise_var).grid(row=r, column=3, padx=4, pady=2)
            ttk.Button(g, text=t("editor.preview"), width=9,
                       command=lambda v=voice_var: self.app.preview_voice(self.app.voice_by_label.get(v.get()))
                       ).grid(row=r, column=4, padx=4, pady=2)
            self.rows[name] = (voice_var, route_var, noise_var)
        if len(names) > 1 and not any(route_from_label(rv.get()) == "speaker" for _, rv, _ in self.rows.values()):
            ttk.Label(g, foreground="#a15c00", text=t("editor.need_speaker_route")
                      ).grid(row=len(names) + 1, column=0, columnspan=5, sticky="w", padx=4, pady=(4, 0))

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
            title = first[:40] + ("…" if len(first) > 40 else "")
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
    def __init__(self, root: tk.Tk, store: Store):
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

        root.title(f"{APP_NAME} {__version__}")
        root.geometry("1100x720")
        root.minsize(900, 600)
        self._build_menu()
        self._build()
        self.refresh_devices(rescan=False)
        self.refresh_list(select=self.store.items[0]["id"] if self.store.items else None)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(100, self._poll)
        threading.Thread(target=self._preload_model, daemon=True).start()
        if FROZEN and time.time() - self.store.settings.get("last_update_check", 0) > UPDATE_CHECK_INTERVAL:
            root.after(3000, lambda: self.check_updates(manual=False))

    # ------------------------------------------------------------------ menu / language / update
    def _build_menu(self):
        bar = tk.Menu(self.root)
        langm = tk.Menu(bar, tearoff=False)
        self.lang_var = tk.StringVar(value=get_language())
        for code, name in LANGUAGES.items():
            langm.add_radiobutton(label=name, value=code, variable=self.lang_var,
                                  command=lambda c=code: self.change_language(c))
        helpm = tk.Menu(bar, tearoff=False)
        helpm.add_command(label=t("menu.check_updates"), command=self.check_updates)
        helpm.add_command(label=t("menu.install_cable"), command=self.install_vbcable)
        helpm.add_separator()
        helpm.add_command(label=t("menu.open_data"), command=lambda: os.startfile(DATA_DIR) if DATA_DIR.exists() else None)
        helpm.add_command(label=t("menu.github"), command=lambda: webbrowser.open(updater.RELEASES_PAGE))
        helpm.add_separator()
        helpm.add_command(label=t("menu.about"), command=lambda: messagebox.showinfo(
            t("menu.about"), t("about.text", app=APP_NAME, ver=__version__, data=USER_DIR)))
        bar.add_cascade(label=t("menu.language"), menu=langm)
        bar.add_cascade(label=t("menu.help"), menu=helpm)
        self.root.config(menu=bar)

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
        self.progress.config(mode="indeterminate")
        self.progress.start(15)

        def work():
            proc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(VBCABLE_SCRIPT)],
                creationflags=subprocess.CREATE_NO_WINDOW)
            self.events.put(("vbcable_done", proc.returncode))

        threading.Thread(target=work, daemon=True).start()

    def _on_vbcable_done(self, code: int):
        self.progress.stop()
        self.progress.config(mode="determinate", value=0)
        self.refresh_devices()
        if code == 0:
            self.status_var.set(t("cable.done"))
        elif code == 2:
            self.status_var.set(t("cable.declined"))
        else:
            self.status_var.set(t("cable.failed_status"))
            messagebox.showerror("VB-Cable", t("cable.failed", log=os.path.join(
                os.environ.get("TEMP", ""), "TranscriptSimulator-vbcable.log")))

    # ------------------------------------------------------------------ layout
    def _build(self):
        style = ttk.Style()
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"))
        style.configure("Big.TButton", font=("Segoe UI", 11), padding=(10, 6))
        style.configure("Treeview", rowheight=26)

        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)
        main.columnconfigure(1, weight=1)
        main.rowconfigure(0, weight=1)

        # left: history
        left = ttk.LabelFrame(main, text=t("main.history", n=MAX_ITEMS), padding=8)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.history = tk.Listbox(left, width=34, activestyle="none", exportselection=False,
                                  font=("Segoe UI", 10), borderwidth=1, relief="solid", highlightthickness=0)
        hsb = ttk.Scrollbar(left, command=self.history.yview)
        self.history.configure(yscrollcommand=hsb.set)
        hb = ttk.Frame(left)
        hb.pack(side="bottom", fill="x", pady=(8, 0))
        hsb.pack(side="right", fill="y")
        self.history.pack(side="left", fill="both", expand=True)
        self.history.bind("<<ListboxSelect>>", self._on_history_select)
        self.history.bind("<Double-Button-1>", lambda _e: self.edit_item())
        self.btn_new = ttk.Button(hb, text=t("main.new"), command=self.new_item)
        self.btn_edit = ttk.Button(hb, text=t("main.edit"), command=self.edit_item)
        self.btn_delete = ttk.Button(hb, text=t("main.delete"), command=self.delete_item)
        for b in (self.btn_new, self.btn_edit, self.btn_delete):
            b.pack(side="left", expand=True, fill="x", padx=2)

        # right: details
        right = ttk.LabelFrame(main, text=t("main.details"), padding=8)
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(2, weight=1)
        right.columnconfigure(0, weight=1)
        head = ttk.Frame(right)
        head.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.title_lbl = ttk.Label(head, text="", font=("Segoe UI", 12, "bold"))
        self.title_lbl.pack(side="left")
        self.info_lbl = ttk.Label(head, text="", foreground="#555")
        self.info_lbl.pack(side="right")
        self.route_frame = ttk.Frame(right)
        self.route_frame.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        self.route_boxes: list[ttk.Combobox] = []
        tv = ttk.Frame(right)
        tv.grid(row=2, column=0, sticky="nsew")
        self.tree = ttk.Treeview(tv, columns=("n", "speaker", "route", "text", "dur"), show="headings", selectmode="browse")
        for col, key, width, stretch in (("n", None, 40, False), ("speaker", "main.col_speaker", 120, False),
                                         ("route", "main.col_channel", 140, False), ("text", "main.col_text", 400, True),
                                         ("dur", "main.col_duration", 60, False)):
            self.tree.heading(col, text=t(key) if key else "#", anchor="w")
            self.tree.column(col, width=width, stretch=stretch, anchor="w")
        self.tree.tag_configure("current", background="#d8ecff")
        self.tree.tag_configure("pause", foreground="#888")
        sb = ttk.Scrollbar(tv, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Double-Button-1>", self._on_tree_double)
        self.tree.bind("<Button-1>", self._on_tree_click)
        ttk.Label(right, text=t("main.tip"), foreground="#777").grid(row=3, column=0, sticky="w", pady=(4, 0))

        # devices
        dev = ttk.LabelFrame(main, text=t("devices.title"), padding=8)
        dev.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        dev.columnconfigure(1, weight=1)
        self.dev_vars = {k: tk.StringVar() for k in ("mic", "speaker", "monitor")}
        self.dev_boxes = {}
        for r, key in enumerate(("mic", "speaker", "monitor")):
            ttk.Label(dev, text=t(f"devices.{key}")).grid(row=r, column=0, sticky="w", padx=(0, 10), pady=2)
            box = ttk.Combobox(dev, textvariable=self.dev_vars[key], state="readonly")
            box.grid(row=r, column=1, sticky="ew", pady=2)
            box.bind("<<ComboboxSelected>>", lambda _e: self._save_device_settings())
            self.dev_boxes[key] = box
        ttk.Button(dev, text=t("devices.refresh"), command=self.refresh_devices).grid(row=0, column=2, padx=(8, 0))
        self.cable_warn = ttk.Label(dev, text="", foreground="#b00020")
        self.cable_warn.grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.cable_btn = ttk.Button(dev, text=t("devices.install_cable"), command=self.install_vbcable)
        self.cable_btn.grid(row=3, column=2, padx=(8, 0), pady=(4, 0))

        # transport
        bar = ttk.Frame(main)
        bar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.btn_play = ttk.Button(bar, text=t("main.play"), style="Big.TButton", command=self.play)
        self.btn_pause = ttk.Button(bar, text=t("main.pause"), style="Big.TButton", command=self.toggle_pause)
        self.btn_stop = ttk.Button(bar, text=t("main.stop"), style="Big.TButton", command=self.stop)
        for b in (self.btn_play, self.btn_pause, self.btn_stop):
            b.pack(side="left", padx=(0, 6))
        ttk.Label(bar, text=t("main.delay")).pack(side="left", padx=(16, 4))
        self.delay_var = tk.IntVar(value=int(self.store.settings.get("start_delay", 3)))
        ttk.Spinbox(bar, from_=0, to=60, textvariable=self.delay_var, width=4).pack(side="left")
        self.progress = ttk.Progressbar(bar, length=180, mode="determinate")
        self.progress.pack(side="right")
        self.status_var = tk.StringVar(value=t("status.ready"))
        ttk.Label(bar, textvariable=self.status_var, font=("Segoe UI", 10)).pack(side="right", padx=10)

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
        cable = (next((n for n in names if "cable input" in n.lower()), None)
                 or next((n for n in names if "vb-audio" in n.lower()), None))
        saved = self.store.settings
        wanted = {
            "mic": saved.get("mic_device") or cable or "",
            "speaker": saved.get("speaker_device") or default_name,
            "monitor": saved.get("monitor_device") or "",
        }
        fallback = {"mic": cable or "", "speaker": default_name, "monitor": off}
        for key, box in self.dev_boxes.items():
            values = ([off] if key == "monitor" else []) + names
            box["values"] = values
            # The mic channel never falls back to a real speaker: that would play the
            # "microphone" lines out loud and the test app would hear them as the other party.
            self.dev_vars[key].set(wanted[key] if wanted[key] in values else fallback[key])
        self.cable_warn.config(text="" if cable else t("devices.no_cable"))
        if cable:
            self.cable_btn.grid_remove()
        else:
            self.cable_btn.grid()

    def _save_device_settings(self):
        monitor = self.dev_vars["monitor"].get()
        self.store.settings.update({"mic_device": self.dev_vars["mic"].get(),
                                    "speaker_device": self.dev_vars["speaker"].get(),
                                    "monitor_device": "" if monitor == t("device.off") else monitor})
        self.store.save_settings()

    def _device_index(self, key: str) -> int | None:
        name = self.dev_vars[key].get()
        return next((i for i, n in self.devices if n == name), None)

    # ------------------------------------------------------------------ history / details
    def refresh_list(self, select: str | None = None):
        self.history.config(state="normal")
        self.history.delete(0, "end")
        for item in self.store.items:
            when = datetime.fromtimestamp(item["updated"]).strftime("%d.%m %H:%M")
            mark = "👥" if len(item.get("speakers", {})) > 1 else "🎤"
            self.history.insert("end", f" {mark}  {item['title']}   ·  {when}")
        if select is not None:
            ids = [i["id"] for i in self.store.items]
            if select in ids:
                self.history.selection_clear(0, "end")
                self.history.selection_set(ids.index(select))
                self.history.see(ids.index(select))
        self.selected_id = select if self.store.get(select or "") else None
        self.show_details()

    def _on_history_select(self, _e=None):
        sel = self.history.curselection()
        self.selected_id = self.store.items[sel[0]]["id"] if sel else None
        self.show_details()

    def current_item(self) -> dict | None:
        return self.store.get(self.selected_id) if self.selected_id else None

    # -- channel (route) changes straight from the detail view; no regeneration needed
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
        ttk.Label(self.route_frame, text=t("main.channels"), foreground="#555").pack(side="left", padx=(0, 8))
        for name, cfg in item["speakers"].items():
            label = name + (f" {NOISE_MARK}" if cfg.get("noise") else "")
            ttk.Label(self.route_frame, text=label, font=("Segoe UI", 10, "bold")).pack(side="left")
            var = tk.StringVar(value=route_label(cfg["route"]))
            box = ttk.Combobox(self.route_frame, textvariable=var, values=route_labels(), state="readonly", width=14)
            box.pack(side="left", padx=(4, 16))
            box.bind("<<ComboboxSelected>>", lambda _e, n=name, v=var: self.set_route(n, route_from_label(v.get())))
            self.route_boxes.append(box)

    def show_details(self):
        self.tree.delete(*self.tree.get_children())
        item = self.current_item()
        self._build_route_bar(item)
        if not item:
            self.title_lbl.config(text=t("main.none_selected"))
            self.info_lbl.config(text=t("main.start_hint"), foreground="#555")
            self._update_buttons()
            return
        ready = not engine.needs_generation(item, self.store.item_dir(item["id"]))
        segments = item["segments"] if ready else engine.parse_transcript(item["transcript"])
        lines = sum(1 for s in segments if "text" in s)
        self.title_lbl.config(text=item["title"])
        if ready:
            self.info_lbl.config(text=t("main.ready", lines=lines, dur=fmt_time(engine.total_duration(item))),
                                 foreground="#1b7f3b")
        else:
            self.info_lbl.config(text=t("main.stale", lines=lines), foreground="#a15c00")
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
        self.btn_new.state(["disabled"] if busy else ["!disabled"])
        for b in (self.btn_edit, self.btn_delete):
            b.state(["!disabled"] if has and not busy else ["disabled"])
        self.btn_play.state(["!disabled"] if has and not busy else ["disabled"])
        self.btn_pause.state(["!disabled"] if self.playback else ["disabled"])
        self.btn_stop.state(["!disabled"] if busy else ["disabled"])
        self.history.config(state="disabled" if busy else "normal")
        for box in self.route_boxes:
            box.state(["disabled"] if self.playback else ["!disabled", "readonly"])
        self.btn_pause.config(text=t("main.resume") if self.playback and self.playback.paused else t("main.pause"))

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
        self.progress.config(value=0, maximum=100)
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
        self.store.settings["start_delay"] = delay
        self.store.save_settings()
        self.total = engine.total_duration(item)
        self.progress.config(value=0, maximum=max(self.total, 0.1))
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
        if self.playback is not None and self.playback.is_alive():
            el = self.playback.elapsed
            self.progress.config(value=min(el, self.total))
            if self.playback.paused:
                self.status_var.set(t("status.paused", el=fmt_time(el), total=fmt_time(self.total)))
            elif el > 0 or self._last_kind == "segment":
                self.status_var.set(t("status.playing", el=fmt_time(el), total=fmt_time(self.total)))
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
            self.status_var.set(t("status.stopped") if payload else t("status.finished"))
            if not payload:
                self.progress.config(value=self.progress["maximum"])
            self._update_buttons()
        elif kind == "error":
            messagebox.showerror(t("play.error_title"), payload)
        elif kind == "gen_progress":
            n, total = payload
            self.progress.config(value=n, maximum=total)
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
            self.progress.config(value=0)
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
        self.preview_mixer.close()
        self.root.destroy()


# =========================================================================== download dialogs

class ProgressDialog(tk.Toplevel):
    """Modal progress window running `job(progress, cancel)` in a background thread."""

    def __init__(self, parent, title: str, text: str, job, on_done):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.cancel = threading.Event()
        self.on_done = on_done
        self.result: tuple | None = None
        frm = ttk.Frame(self, padding=18)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text=text, wraplength=440, justify="left").pack(anchor="w")
        self.bar = ttk.Progressbar(frm, length=440, mode="determinate", maximum=1)
        self.bar.pack(pady=(14, 6))
        self.lbl = ttk.Label(frm, text=t("dl.starting"), foreground="#555")
        self.lbl.pack(anchor="w")
        ttk.Button(frm, text=t("dl.cancel"), command=self._cancel).pack(anchor="e", pady=(10, 0))
        self._progress = (0, 0)
        if parent.winfo_viewable():
            self.transient(parent)
        self.grab_set()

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
            self.bar.config(maximum=total, value=done)
            self.lbl.config(text=f"{done / 1e6:,.0f} / {total / 1e6:,.0f} MB  ({done * 100 // total}%)")
        if self.result is None:
            self.after(150, self._tick)
            return
        self.grab_release()
        self.destroy()
        self.on_done(*self.result)

    def _cancel(self):
        self.cancel.set()
        self.lbl.config(text=t("dl.cancelling"))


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


def ensure_models(root: tk.Tk) -> bool:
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
        lines = [f"OK {__version__}", f"phonemes: {phonemes}",
                 f"portaudio: {sounddevice.get_portaudio_version()[1]}", f"noise beds: {beds}"]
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


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        sys.exit(selftest(sys.argv[2]))
    store = Store()
    set_language(store.settings.get("language", "en"))
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on high-DPI screens
    except Exception:
        pass
    root = tk.Tk()
    tkfont.nametofont("TkDefaultFont").configure(family="Segoe UI", size=10)
    tkfont.nametofont("TkTextFont").configure(family="Segoe UI", size=10)
    root.withdraw()
    if not ensure_models(root):
        root.destroy()
        return
    root.deiconify()
    App(root, store)
    root.mainloop()


if __name__ == "__main__":
    main()
