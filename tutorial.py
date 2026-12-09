"""First-run sample transcript and a step-by-step guided tour of the main window and editor.

While the tour runs, the window is covered by a blurred, darkened copy of itself with a "hole"
over the part being explained, so only that part is in focus. The hole is click-through only on
steps that ask the user to click something there; everywhere else clicks are blocked.

The sample ships as plain text only; its audio is generated on the user's machine after
installation (while the tour runs), so the installer does not grow.
"""
from __future__ import annotations

import ctypes
import time
import tkinter as tk
from ctypes import wintypes

import customtkinter as ctk

import diag
import noise
import theme as th
from i18n import t
from paths import SAMPLES_DIR

try:  # blurred backdrop; without Pillow the tour falls back to a plain dark one
    from PIL import Image, ImageDraw, ImageFilter, ImageTk
except Exception:  # pragma: no cover
    Image = None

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


# (step key, widget to focus or None, action) — "editor.x" is attribute x of the transcript editor,
# which the tour shows on the sample. action = the focused button the user is asked to click.
STEPS = [
    ("welcome", None, None),
    ("history", "sidebar_card", None),
    ("lines", "tree_frame", None),
    ("channels", "route_frame", None),
    ("devices", "devices_card", None),
    ("play", "transport_card", None),
    ("new", "btn_edit", "click"),
    ("editor_title", "editor.title_card", None),
    ("editor_text", "editor.text_card", None),
    ("editor_speakers", "editor.spk_grid", None),
    ("editor_noise", "editor.noise_row", None),
    ("editor_playback", "editor.playback_card", None),
    ("editor_save", "editor.save_btn", None),
    ("header", "header_actions", None),
    ("done", None, None),
]

# ---------------------------------------------------------------- Win32 helpers
# Private DLL objects with full prototypes: handles are pointer-sized (no 32-bit truncation), and
# the prototypes don't leak into ctypes.windll, which customtkinter uses with its own conventions.
_u, _g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
_H = ctypes.c_void_p
for _name, _res, _args in (
    ("SetWindowLongPtrW", ctypes.c_ssize_t, [_H, ctypes.c_int, ctypes.c_ssize_t]),
    ("GetWindowLongPtrW", ctypes.c_ssize_t, [_H, ctypes.c_int]),
    ("GetClientRect", wintypes.BOOL, [_H, ctypes.POINTER(wintypes.RECT)]),
    ("ClientToScreen", wintypes.BOOL, [_H, ctypes.POINTER(wintypes.POINT)]),
    ("GetWindowDC", _H, [_H]),
    ("ReleaseDC", ctypes.c_int, [_H, _H]),
    ("PrintWindow", wintypes.BOOL, [_H, _H, wintypes.UINT]),
):
    getattr(_u, _name).restype, getattr(_u, _name).argtypes = _res, _args
for _name, _res, _args in (
    ("CreateCompatibleDC", _H, [_H]),
    ("CreateCompatibleBitmap", _H, [_H, ctypes.c_int, ctypes.c_int]),
    ("SelectObject", _H, [_H, _H]),
    ("DeleteObject", wintypes.BOOL, [_H]),
    ("DeleteDC", wintypes.BOOL, [_H]),
    ("GetDIBits", ctypes.c_int, [_H, _H, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]),
):
    getattr(_g, _name).restype, getattr(_g, _name).argtypes = _res, _args
GWLP_HWNDPARENT, GWL_EXSTYLE, WS_EX_NOACTIVATE = -8, -20, 0x08000000


def _hwnd(win: tk.Misc) -> int:
    """The real top-level HWND of a Tk toplevel (wm frame)."""
    return int(win.wm_frame(), 16)


def _set_owner(win: tk.Misc, owner: tk.Misc) -> None:
    """Owned windows always stay above their owner (Tk's transient() doesn't hold for borderless windows)."""
    try:
        _u.SetWindowLongPtrW(_hwnd(win), GWLP_HWNDPARENT, _hwnd(owner))
    except Exception:
        pass


def _no_activate(win: tk.Misc) -> None:
    """Clicking the window neither activates it nor raises it above the tour card."""
    try:
        h = _hwnd(win)
        _u.SetWindowLongPtrW(h, GWL_EXSTYLE, _u.GetWindowLongPtrW(h, GWL_EXSTYLE) | WS_EX_NOACTIVATE)
    except Exception:
        pass


def _client_rect(win: tk.Misc) -> tuple[int, int, int, int]:
    h = _hwnd(win)
    r = wintypes.RECT()
    _u.GetClientRect(h, ctypes.byref(r))
    p = wintypes.POINT(0, 0)
    _u.ClientToScreen(h, ctypes.byref(p))
    return p.x, p.y, r.right, r.bottom


def _snapshot(win: tk.Misc):
    """Image of the window's own client area (PrintWindow: never other apps, never the screen)."""
    h = _hwnd(win)
    _, _, w, ht = _client_rect(win)
    if w <= 0 or ht <= 0:
        return None
    dc = _u.GetWindowDC(h)
    if not dc:
        return None
    mdc = _g.CreateCompatibleDC(dc)
    bmp = _g.CreateCompatibleBitmap(dc, w, ht)
    try:
        if not mdc or not bmp:
            return None
        old = _g.SelectObject(mdc, bmp)
        _u.PrintWindow(h, mdc, 3)  # PW_CLIENTONLY | PW_RENDERFULLCONTENT
        _g.SelectObject(mdc, old)  # a bitmap can't be deleted while selected into a DC (that leaked it)
        hdr = (ctypes.c_byte * 44)()  # BITMAPINFO: header + one colour entry
        ctypes.c_int32.from_buffer(hdr, 0).value = 40
        ctypes.c_int32.from_buffer(hdr, 4).value = w
        ctypes.c_int32.from_buffer(hdr, 8).value = -ht
        ctypes.c_int16.from_buffer(hdr, 12).value = 1
        ctypes.c_int16.from_buffer(hdr, 14).value = 32
        buf = ctypes.create_string_buffer(w * ht * 4)
        if _g.GetDIBits(mdc, bmp, 0, ht, buf, hdr, 0) != ht:
            return None
    finally:
        if bmp:
            _g.DeleteObject(bmp)
        if mdc:
            _g.DeleteDC(mdc)
        _u.ReleaseDC(h, dc)
    return Image.frombuffer("RGBA", (w, ht), buf, "raw", "BGRA", 0, 1).convert("RGB")


def _rgb(hex_color: str) -> tuple[int, int, int]:
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


class Backdrop:
    """Blurred, darkened cover over one window, made of 4 pieces around an optional hole."""

    PAD = 6

    def __init__(self, frame: tk.Misc, on_click):
        self.frame = frame
        self.hole: tuple[int, int, int, int] | None = None  # client coords
        self.click_through = False
        self.pieces = []
        for _ in range(4):
            w = tk.Toplevel(frame, bg=th.INK)
            w.withdraw()
            w.overrideredirect(True)
            lbl = tk.Label(w, bd=0, bg=th.INK)
            lbl.pack(fill="both", expand=True)
            for widget in (w, lbl):
                widget.bind("<Button-1>", lambda _e: on_click())
            self.pieces.append((w, lbl))
        # Sits over the hole when it must not be clickable; almost invisible but still catches clicks.
        self.blocker = tk.Toplevel(frame, bg="black")
        self.blocker.withdraw()
        self.blocker.overrideredirect(True)
        self.blocker.attributes("-alpha", 0.01)
        self.blocker.bind("<Button-1>", lambda _e: on_click())
        self._images = []
        self.visible = False
        self.blur_ok = True

    def set_hole(self, widget: tk.Misc | None, click_through: bool) -> None:
        self.click_through = click_through
        if widget is None:
            self.hole = None
            return
        cx, cy, cw, ch = _client_rect(self.frame)
        x = max(0, widget.winfo_rootx() - cx - self.PAD)
        y = max(0, widget.winfo_rooty() - cy - self.PAD)
        w = min(cw - x, widget.winfo_width() + 2 * self.PAD)
        h = min(ch - y, widget.winfo_height() + 2 * self.PAD)
        # A widget that isn't laid out yet (or is off-window) gets no hole rather than a broken one.
        self.hole = (x, y, w, h) if w > 2 * self.PAD and h > 2 * self.PAD else None

    def render(self) -> None:
        try:
            cx, cy, cw, ch = _client_rect(self.frame)
        except tk.TclError:
            return
        image = None
        if Image is not None and self.blur_ok:
            try:
                shot = _snapshot(self.frame)
                if shot is not None:
                    blurred = shot.filter(ImageFilter.GaussianBlur(radius=7))
                    image = Image.blend(blurred, Image.new("RGB", shot.size, _rgb(th.INK)), 0.58)
                    if self.hole:
                        x, y, w, h = self.hole
                        ImageDraw.Draw(image).rounded_rectangle([x - 4, y - 4, x + w + 3, y + h + 3], radius=12,
                                                                outline=_rgb(th.BRAND), width=3)
            except Exception:
                # never let the decoration take the tour down: fall back to a plain dark cover
                diag.log.exception("tour backdrop: blur failed, using a plain dark cover")
                self.blur_ok, image = False, None
        if self.hole:
            x, y, w, h = self.hole
            boxes = [(0, 0, cw, y), (0, y + h, cw, ch - y - h), (0, y, x, h), (x + w, y, cw - x - w, h)]
        else:
            boxes = [(0, 0, cw, ch), (0, 0, 0, 0), (0, 0, 0, 0), (0, 0, 0, 0)]
        self._images = []
        for (win, lbl), (bx, by, bw, bh) in zip(self.pieces, boxes):
            if bw <= 0 or bh <= 0:
                win.withdraw()
                continue
            if image is not None:
                try:
                    photo = ImageTk.PhotoImage(image.crop((bx, by, bx + bw, by + bh)), master=win)
                    lbl.configure(image=photo)
                    self._images.append(photo)
                except Exception:
                    diag.log.exception("tour backdrop: could not show the blurred image")
                    self.blur_ok = False
                    lbl.configure(image="")
            win.geometry(f"{bw}x{bh}+{cx + bx}+{cy + by}")
            if self.visible and win.state() == "withdrawn":  # deiconify also raises, so only when hidden
                win.deiconify()
        if self.hole and not self.click_through and self.visible:
            x, y, w, h = self.hole
            self.blocker.geometry(f"{w}x{h}+{cx + x}+{cy + y}")
            if self.blocker.state() == "withdrawn":
                self.blocker.deiconify()
        else:
            self.blocker.withdraw()

    def show(self) -> None:
        self.visible = True
        self.render()
        for win, _ in self.pieces:
            _set_owner(win, self.frame)
            _no_activate(win)
        _set_owner(self.blocker, self.frame)
        _no_activate(self.blocker)
        self.render()

    def hide(self) -> None:
        self.visible = False
        for win, _ in self.pieces:
            win.withdraw()
        self.blocker.withdraw()

    def owner_window(self) -> tk.Misc:
        return self.pieces[0][0]

    def destroy(self) -> None:
        for win, _ in self.pieces:
            win.destroy()
        self.blocker.destroy()


# ---------------------------------------------------------------- tour

class Tour:
    REFRESH_MS = 700  # keeps the blurred backdrop in step with what the window shows

    def __init__(self, app, on_close=None, open_editor=None):
        self.app, self.root, self.on_close = app, app.root, on_close
        self.open_editor = open_editor  # () -> a non-modal Editor on the sample
        self.editor = None
        self.index = 0
        self._target = None
        self._action_restore = None
        self._jobs: list = []
        self.closed = False

        self.main_backdrop = Backdrop(self.root, self._nudge)
        self.editor_backdrop: Backdrop | None = None

        # A CTk window (not a plain Toplevel): it hosts CTk widgets, and CTk's DPI tracker only handles
        # windows it created itself — a plain Toplevel made it fail and stop tracking DPI app-wide.
        self.win = ctk.CTkToplevel(self.root, fg_color=th.FOCUS)
        self.win.withdraw()
        self.win.overrideredirect(True)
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
        self._binds = [(self.root, "<Configure>", self.root.bind("<Configure>", self._on_frame_change, add="+")),
                       (self.root, "<Unmap>", self.root.bind("<Unmap>", lambda _e: self._hide_all(), add="+")),
                       (self.root, "<Map>", self.root.bind("<Map>", self._on_frame_change, add="+"))]

    # ------------------------------------------------------------------ navigation
    def start(self):
        self.main_backdrop.show()
        self.show(0)
        self._jobs.append(self.root.after(self.REFRESH_MS, self._refresh))

    def next(self):
        if STEPS[self.index][2] == "click":
            return self._action_done()  # Enter / → on a "click here" step does what the click would
        if self.index + 1 < len(STEPS):
            self.show(self.index + 1)
        else:
            self.finish()

    def back(self):
        if self.index > 0:
            self.show(self.index - 1)

    def finish(self):
        if self.closed:
            return
        self.closed = True
        self._end_action()
        if getattr(self, "_relayout_job", None):
            self._jobs.append(self._relayout_job)
        for job in self._jobs:
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
        for widget, seq, funcid in self._binds:
            try:
                widget.unbind(seq, funcid)
            except tk.TclError:
                pass
        self._close_editor()
        for w in (self.win,):
            try:
                w.destroy()
            except tk.TclError:
                pass
        try:
            self.main_backdrop.destroy()
        except tk.TclError:
            pass
        if self.on_close:
            self.on_close()

    def show(self, index: int):
        self._end_action()
        self.index = index
        key, target, action = STEPS[index]
        diag.log.info("tour: step %d %s", index + 1, key)
        sample = self.app.store.get(SAMPLE_ID)
        self.step_chip.configure(text=f"  {t('tour.step', n=index + 1, total=len(STEPS))}  ")
        self.title.configure(text=t(f"tour.{key}.title"))
        self.text.configure(text=t(f"tour.{key}.body", sample=sample["title"] if sample else t("sample.title")))
        last = index == len(STEPS) - 1
        self.next_btn.configure(text=t("tour.finish") if last else t("tour.next"))
        if action == "click":
            self.next_btn.pack_forget()  # the highlighted button is the way forward
        elif not self.next_btn.winfo_ismapped():
            self.next_btn.pack(side="right", before=self.back_btn)
        th.set_enabled(self.back_btn, index > 0)
        if last:
            self.skip_btn.pack_forget()
        elif not self.skip_btn.winfo_ismapped():
            self.skip_btn.pack(side="left")

        in_editor = bool(target and target.startswith("editor."))
        if in_editor and not self._editor_alive():
            self.win.withdraw()
            self._open_editor()
            self.root.after(450, lambda: self._finish_show(target, action))  # let the editor lay out first
            return
        if not in_editor:
            self._close_editor()
        self._finish_show(target, action)

    def _finish_show(self, target, action):
        if self.closed:
            return
        in_editor = bool(target and target.startswith("editor."))
        widget = None
        if in_editor and self._editor_alive():
            widget = getattr(self.editor, target.split(".", 1)[1], None)
        elif target and not in_editor:
            widget = getattr(self.app, target, None)
        self._target = widget
        if action == "click" and widget is not None:
            self._begin_action(widget)

        frame = self.editor if in_editor and self._editor_alive() else self.root
        main_hole = widget if frame is self.root else None
        self.main_backdrop.set_hole(main_hole, click_through=action == "click")
        self.main_backdrop.render()
        if self.editor_backdrop is not None:
            self.editor_backdrop.set_hole(widget, click_through=False)
            self.editor_backdrop.render()
        _set_owner(self.win, frame)
        self._place()
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def _nudge(self):
        """A click on the blocked area: bring the card back to the front."""
        if not self.closed:
            self.win.lift()
            self.win.focus_force()

    # ------------------------------------------------------------------ "click here" steps
    def _begin_action(self, button):
        original = button.cget("command")
        self._action_restore = (button, original)
        th.set_enabled(button, True)  # e.g. Edit is disabled while the sample's audio is still being made
        button.configure(command=self._action_done)

    def _end_action(self):
        if self._action_restore:
            button, original = self._action_restore
            self._action_restore = None
            try:
                button.configure(command=original)
                self.app._update_buttons()
            except tk.TclError:
                pass

    def _action_done(self):
        if self.index + 1 < len(STEPS):
            self.show(self.index + 1)

    # ------------------------------------------------------------------ editor
    def _editor_alive(self) -> bool:
        try:
            return self.editor is not None and bool(self.editor.winfo_exists())
        except tk.TclError:
            return False

    def _open_editor(self):
        if self.open_editor is None:
            return
        self.main_backdrop.set_hole(None, click_through=False)
        self.main_backdrop.render()
        self.editor = self.open_editor()
        self.editor.update_idletasks()
        _set_owner(self.editor, self.main_backdrop.owner_window())  # editor above the dimmed main window
        self.editor.protocol("WM_DELETE_WINDOW", lambda: None)  # closed by the tour, not mid-step
        self.editor.bind("<Configure>", self._on_frame_change, add="+")
        self.editor_backdrop = Backdrop(self.editor, self._nudge)
        self.editor.after(300, self.editor_backdrop.show)

    def _close_editor(self):
        # Windows destroys owned windows together with their owner: hand the card back to the main
        # window first, or closing the editor would silently take the tour card with it.
        try:
            _set_owner(self.win, self.root)
        except tk.TclError:
            pass
        if self.editor_backdrop is not None:
            try:
                self.editor_backdrop.destroy()
            except tk.TclError:
                pass
            self.editor_backdrop = None
        if self._editor_alive():
            self.editor.destroy()  # nothing is saved: the tour only shows the editor
        self.editor = None

    # ------------------------------------------------------------------ keeping things in place
    def _hide_all(self):
        self.win.withdraw()
        self.main_backdrop.hide()
        if self.editor_backdrop is not None:
            self.editor_backdrop.hide()

    def _on_frame_change(self, event=None):
        # Toplevel bindings also fire for every child widget; only the window itself moving/resizing matters.
        if self.closed or (event is not None and event.widget not in (self.root, self.editor)):
            return
        if getattr(self, "_relayout_job", None):
            try:
                self.root.after_cancel(self._relayout_job)
            except tk.TclError:
                pass
        self._relayout_job = self.root.after(80, self._relayout)

    def _relayout(self):
        if self.closed or self.root.state() == "iconic":
            return
        if not self.main_backdrop.visible:
            self.main_backdrop.show()
        if self.editor_backdrop is not None and self._editor_alive() and not self.editor_backdrop.visible:
            self.editor_backdrop.show()
        key, target, action = STEPS[self.index]
        frame_is_editor = bool(target and target.startswith("editor.")) and self._editor_alive()
        self.main_backdrop.set_hole(None if frame_is_editor else self._target, click_through=action == "click")
        self.main_backdrop.render()
        if self.editor_backdrop is not None and frame_is_editor:
            self.editor_backdrop.set_hole(self._target, click_through=False)
            self.editor_backdrop.render()
        self._place()
        self.win.deiconify()
        self.win.lift()

    def _refresh(self):
        if self.closed:
            return
        try:
            if self.root.state() != "iconic":
                self.main_backdrop.render()
                if self.editor_backdrop is not None and self.editor_backdrop.visible:
                    self.editor_backdrop.render()
                self.win.lift()
        except tk.TclError:
            return
        self._jobs = self._jobs[-20:]
        self._jobs.append(self.root.after(self.REFRESH_MS, self._refresh))

    def _place(self):
        try:
            if not self.win.winfo_exists():
                return
        except tk.TclError:
            return
        self.win.update_idletasks()
        bw, bh = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        frame = self._target.winfo_toplevel() if self._target is not None else self.root
        rx, ry = frame.winfo_rootx(), frame.winfo_rooty()
        rw, rh = frame.winfo_width(), frame.winfo_height()
        gap = 18
        target = self._target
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
