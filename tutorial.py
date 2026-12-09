"""First-run sample transcript and a step-by-step guided tour of the main window.

The sample ships as plain text only; its audio is generated on the user's machine after
installation (while the tour runs), so the installer does not grow.
"""
from __future__ import annotations

import time
import tkinter as tk

import customtkinter as ctk

import noise
import theme as th
from i18n import t
from paths import SAMPLES_DIR

SAMPLE_ID = "sample-doctor-visit"
SAMPLE_FILE = SAMPLES_DIR / "doctor_patient.txt"


def sample_item() -> dict:
    return {
        "id": SAMPLE_ID,
        "created": time.time(),
        "title": t("sample.title"),
        "transcript": SAMPLE_FILE.read_text(encoding="utf-8").strip(),
        "speakers": {"Doctor": {"voice": "am_michael", "route": "mic", "noise": False},
                     "Patient": {"voice": "af_heart", "route": "speaker", "noise": False}},
        "noise": dict(noise.DEFAULT_NOISE),
        "speed": 1.0, "line_gap": 0.35, "turn_gap": 0.8,
    }


# (step key, widget to highlight; None = centred, no highlight). "editor.x" = attribute x of the
# transcript editor, which the tour opens on the sample for those steps and closes afterwards.
STEPS = [
    ("welcome", None),
    ("history", "sidebar_card"),
    ("lines", "tree_frame"),
    ("channels", "route_frame"),
    ("devices", "devices_card"),
    ("play", "transport_card"),
    ("new", "btn_new"),
    ("editor_title", "editor.title_card"),
    ("editor_text", "editor.text_card"),
    ("editor_speakers", "editor.spk_grid"),
    ("editor_noise", "editor.noise_row"),
    ("editor_playback", "editor.playback_card"),
    ("editor_save", "editor.save_btn"),
    ("header", "header_actions"),
    ("done", None),
]


class Tour:
    """Coach-mark tour: highlights a widget with a violet outline and shows a card next to it."""

    def __init__(self, app, on_close=None, open_editor=None):
        self.app, self.root, self.on_close = app, app.root, on_close
        self.open_editor = open_editor  # () -> a non-modal Editor on the sample
        self.editor = None
        self.index = 0
        self._highlighted = None
        self._saved_border: dict = {}
        self._place_job = None

        self.win = tk.Toplevel(self.root, bg=th.FOCUS)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.transient(self.root)
        body = ctk.CTkFrame(self.win, fg_color=th.WHITE, corner_radius=0)
        body.pack(fill="both", expand=True, padx=2, pady=2)
        self.step_chip = th.chip(body, "", "neutral")
        self.step_chip.pack(anchor="w", padx=18, pady=(16, 6))
        self.title = th.label(body, "", "title", wraplength=380)
        self.title.pack(anchor="w", fill="x", padx=18)
        self.text = th.label(body, "", "body", wraplength=380)
        self.text.pack(anchor="w", fill="x", padx=18, pady=(6, 14))
        bar = ctk.CTkFrame(body, fg_color="transparent")
        bar.pack(fill="x", padx=14, pady=(0, 14))
        self.skip_btn = th.button(bar, t("tour.skip"), self.finish, "ghost", "sm")
        self.skip_btn.pack(side="left")
        self.next_btn = th.button(bar, t("tour.next"), self.next, "primary", "sm", width=96)
        self.next_btn.pack(side="right")
        self.back_btn = th.button(bar, t("tour.back"), self.back, "secondary", "sm", width=80)
        self.back_btn.pack(side="right", padx=8)

        for seq, fn in (("<Right>", self.next), ("<Return>", self.next), ("<Left>", self.back), ("<Escape>", self.finish)):
            self.win.bind(seq, lambda _e, f=fn: f())
            self.root.bind(seq, lambda _e, f=fn: f(), add="+")
        self._root_binds = ("<Right>", "<Return>", "<Left>", "<Escape>")
        self.root.bind("<Configure>", self._schedule_place, add="+")
        self.root.bind("<Unmap>", lambda _e: self.win.withdraw(), add="+")
        self.root.bind("<Map>", self._schedule_place, add="+")

    # ------------------------------------------------------------------ navigation
    def start(self):
        self.show(0)

    def next(self):
        if self.index + 1 < len(STEPS):
            self.show(self.index + 1)
        else:
            self.finish()

    def back(self):
        if self.index > 0:
            self.show(self.index - 1)

    def finish(self):
        self._unhighlight()
        self._close_editor()
        for seq in self._root_binds:
            self.root.unbind(seq)
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if self.on_close:
            self.on_close()

    def show(self, index: int):
        self.index = index
        key, target = STEPS[index]
        sample = self.app.store.get(SAMPLE_ID)
        self.step_chip.configure(text=f"  {t('tour.step', n=index + 1, total=len(STEPS))}  ")
        self.title.configure(text=t(f"tour.{key}.title"))
        self.text.configure(text=t(f"tour.{key}.body", sample=sample["title"] if sample else t("sample.title")))
        last = index == len(STEPS) - 1
        self.next_btn.configure(text=t("tour.finish") if last else t("tour.next"))
        th.set_enabled(self.back_btn, index > 0)
        if last:
            self.skip_btn.pack_forget()
        elif not self.skip_btn.winfo_ismapped():
            self.skip_btn.pack(side="left")
        self._unhighlight()
        in_editor = bool(target and target.startswith("editor."))
        if in_editor and not self._editor_alive():
            self._open_editor()
            # let the editor lay itself out before measuring where its parts are
            self.win.withdraw()
            self.root.after(450, lambda: self._finish_show(target))
            return
        if not in_editor:
            self._close_editor()
        self._finish_show(target)

    def _finish_show(self, target):
        widget = None
        if target and target.startswith("editor."):
            if self._editor_alive():
                widget = getattr(self.editor, target.split(".", 1)[1], None)
        elif target:
            widget = getattr(self.app, target, None)
        if widget is not None:
            self._highlight(widget)
        owner = self.editor if (target or "").startswith("editor.") and self._editor_alive() else self.root
        self.win.wm_transient(owner)
        self._place()
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    # ------------------------------------------------------------------ editor
    def _editor_alive(self) -> bool:
        try:
            return self.editor is not None and bool(self.editor.winfo_exists())
        except tk.TclError:
            return False

    def _open_editor(self):
        if self.open_editor is None:
            return
        self.editor = self.open_editor()
        for seq, fn in (("<Right>", self.next), ("<Left>", self.back), ("<Escape>", self.finish)):
            self.editor.bind(seq, lambda _e, f=fn: f(), add="+")
        self.editor.bind("<Configure>", self._schedule_place, add="+")

    def _close_editor(self):
        if self._editor_alive():
            self.editor.destroy()  # nothing is saved: the tour only shows the editor
        self.editor = None

    # ------------------------------------------------------------------ highlight
    def _highlight(self, widget):
        try:
            self._saved_border = {"border_width": widget.cget("border_width"),
                                  "border_color": widget.cget("border_color")}
            widget.configure(border_width=2, border_color=th.FOCUS)
            self._highlighted = widget
        except (ValueError, tk.TclError, AttributeError):
            self._highlighted = None

    def _unhighlight(self):
        if self._highlighted is not None:
            try:
                self._highlighted.configure(**self._saved_border)
            except tk.TclError:
                pass
        self._highlighted = None

    # ------------------------------------------------------------------ placement
    def _schedule_place(self, _event=None):
        if self._place_job:
            self.root.after_cancel(self._place_job)
        self._place_job = self.root.after(60, self._place)

    def _place(self):
        self._place_job = None
        try:
            if not self.win.winfo_exists() or self.root.state() == "iconic":
                return
        except tk.TclError:
            return
        self.win.update_idletasks()
        bw, bh = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        # keep the card inside the window that holds the highlighted part (main window or editor)
        frame = self._highlighted.winfo_toplevel() if self._highlighted is not None else self.root
        rx, ry = frame.winfo_rootx(), frame.winfo_rooty()
        rw, rh = frame.winfo_width(), frame.winfo_height()
        gap = 14
        target = self._highlighted
        if target is None:
            x, y = rx + (rw - bw) // 2, ry + (rh - bh) // 2
        else:
            tx, ty, tw, tht = target.winfo_rootx(), target.winfo_rooty(), target.winfo_width(), target.winfo_height()
            candidates = [
                (tx + tw + gap, ty),                     # right of target
                (tx - bw - gap, ty),                     # left
                (tx, ty + tht + gap),                    # below
                (tx, ty - bh - gap),                     # above
                (tx + tw - bw - gap, ty + gap),          # inside, top-right corner (large targets)
            ]
            fits = lambda p: rx <= p[0] and p[0] + bw <= rx + rw and ry <= p[1] and p[1] + bh <= ry + rh
            x, y = next((p for p in candidates if fits(p)), candidates[-1])
            x = min(max(x, rx + 8), rx + rw - bw - 8)
            y = min(max(y, ry + 8), ry + rh - bh - 8)
        self.win.geometry(f"+{int(x)}+{int(y)}")
