"""Look & feel modelled on Ceiba Buddy's design tokens (violet / lavender palette, teal accent,
Inter font, rounded cards, primary/secondary/ghost/danger buttons)."""
from __future__ import annotations

import ctypes
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

import customtkinter as ctk

from paths import ASSETS_DIR

# Colour tokens (from Buddy's `aiColors` / CSS)
INK = "#231a33"
INK_SOFT = "#3d2b5a"
TEXT = "#1f1a29"
MUTED = "#6b6577"
BRAND = "#a17bca"
FOCUS = "#8d61c6"
VIOLET = "#6b45a8"
VIOLET_DEEP = "#4d3671"
TEAL = "#2fb5b3"
TEAL_DEEP = "#17686e"
TILE = "#f1e9fc"
TINT = "#faf7fe"
HAIRLINE = "#e8dff6"
PANEL_BORDER = "#e2d6f5"
BUBBLE_BORDER = "#ebe3f7"
FIELD_BORDER = "#dccff0"
HOVER_BORDER = "#cdb8ec"
DISABLED = "#e4ddef"
DISABLED_TEXT = "#8a8299"
PLACEHOLDER = "#9a93a6"
SUCCESS = "#22b55f"
SUCCESS_BG = "#e3f6ea"
SUCCESS_TEXT = "#16794a"
WARNING_BG = "#ffe7cc"
WARNING_TEXT = "#b54708"
DANGER = "#d92d20"
DANGER_DEEP = "#b42318"
NOTICE_BG = "#fef3f2"
NOTICE_BORDER = "#f5c6c2"
NOTICE_TEXT = "#912018"
LIVE_ROW = "#e4f6f5"   # row being played (teal tint)
PANEL = "#f6f1fc"      # window background (mid-point of Buddy's panel gradient)
WHITE = "#ffffff"
ICON_FG = "#5e4a80"

FONT = "Segoe UI"            # replaced by Inter when the bundled font loads
FONT_SEMIBOLD = "Segoe UI Semibold"
ICON_FONT = "Segoe MDL2 Assets"  # Windows' line-icon font; Fluent Icons on Windows 11
# Glyphs (same code points in Segoe Fluent Icons and Segoe MDL2 Assets)
ICONS = {"add": "", "edit": "", "delete": "", "refresh": "", "more": "",
         "doc": "", "people": "", "mic": "", "speaker": "", "headphones": ""}
ICON_FILE = ASSETS_DIR / "app.ico"
LOGO_FILE = ASSETS_DIR / "app_64.png"


def load_fonts() -> None:
    """Register the bundled Inter TTFs for this process only (no install needed). Call before Tk()."""
    try:
        for name in ("Inter-Regular.ttf", "Inter-SemiBold.ttf", "Inter-Bold.ttf"):
            ctypes.windll.gdi32.AddFontResourceExW(str(ASSETS_DIR / "fonts" / name), 0x10, 0)  # FR_PRIVATE
    except Exception:
        pass


def init(root: tk.Misc) -> None:
    """Pick the font families that are actually available and style the ttk parts."""
    global FONT, FONT_SEMIBOLD, ICON_FONT
    families = set(tkfont.families(root))
    if "Inter" in families:
        FONT = "Inter"
        FONT_SEMIBOLD = "Inter SemiBold" if "Inter SemiBold" in families else "Inter"
    if "Segoe Fluent Icons" in families:
        ICON_FONT = "Segoe Fluent Icons"
    ctk.set_appearance_mode("light")
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont"):
        tkfont.nametofont(name).configure(family=FONT, size=10)
    _style_ttk(root)


def font(size: int = 13, weight: str = "normal") -> ctk.CTkFont:
    if weight == "semibold":
        return ctk.CTkFont(family=FONT_SEMIBOLD, size=size)
    return ctk.CTkFont(family=FONT, size=size, weight="bold" if weight == "bold" else "normal")


def set_window_icon(win: tk.Misc) -> None:
    try:
        win.iconbitmap(str(ICON_FILE))
    except Exception:
        pass


# ------------------------------------------------------------------ components

_BUTTONS = {
    "primary": dict(fg_color=VIOLET, hover_color=VIOLET_DEEP, text_color=WHITE, border_width=0),
    "secondary": dict(fg_color=WHITE, hover_color=TINT, text_color=VIOLET_DEEP, border_width=1, border_color=FIELD_BORDER),
    "ghost": dict(fg_color="transparent", hover_color=TILE, text_color=VIOLET_DEEP, border_width=0),
    "danger": dict(fg_color=WHITE, hover_color=NOTICE_BG, text_color=DANGER, border_width=1, border_color=NOTICE_BORDER),
    "icon": dict(fg_color=TINT, hover_color=TILE, text_color=ICON_FG, border_width=0),
}
_SIZES = {"sm": (30, 12, 10), "md": (38, 13, 12), "lg": (44, 14, 12)}


def button(master, text: str, command=None, kind: str = "primary", size: str = "md", icon: str | None = None,
           **kw) -> ctk.CTkButton:
    """Text button, or an icon-only button when `icon` (a key of ICONS) is given."""
    height, fsize, radius = _SIZES[size]
    style = dict(_BUTTONS[kind])
    if kind == "icon":
        kw.setdefault("width", height)
        radius = height // 2
    if icon:
        text, f = ICONS[icon], ctk.CTkFont(family=ICON_FONT, size=fsize + 2)
        kw.setdefault("width", height)
    else:
        f = font(fsize, "semibold")
    btn = ctk.CTkButton(master, text=text, command=command, height=height, corner_radius=radius,
                        font=f, text_color_disabled=DISABLED_TEXT, **{**style, **kw})
    btn._ts_style = style
    return btn


def set_enabled(btn: ctk.CTkButton, enabled: bool) -> None:
    """Buddy-style disabled look: flat lilac-grey fill, no border."""
    style = btn._ts_style
    if enabled:
        btn.configure(state="normal", fg_color=style["fg_color"], border_width=style.get("border_width", 0))
    else:
        btn.configure(state="disabled", fg_color="transparent" if style["fg_color"] == "transparent" else DISABLED,
                      border_width=0)


def card(master, **kw) -> ctk.CTkFrame:
    return ctk.CTkFrame(master, fg_color=kw.pop("fg_color", WHITE), corner_radius=kw.pop("corner_radius", 14),
                        border_width=1, border_color=kw.pop("border_color", BUBBLE_BORDER), **kw)


def label(master, text: str = "", kind: str = "body", **kw) -> ctk.CTkLabel:
    styles = {
        "title": (font(15, "bold"), INK),
        "hero": (font(18, "bold"), INK),
        "body": (font(13), TEXT),
        "label": (font(12, "semibold"), INK_SOFT),
        "subtitle": (font(12), MUTED),
        "hint": (font(11), MUTED),
        "strong": (font(13, "semibold"), INK),
    }
    f, color = styles[kind]
    kw.setdefault("anchor", "w")
    kw.setdefault("justify", "left")
    return ctk.CTkLabel(master, text=text, font=f, text_color=kw.pop("text_color", color), **kw)


def chip(master, text: str = "", kind: str = "neutral", **kw) -> ctk.CTkLabel:
    colors = {"neutral": (TILE, VIOLET_DEEP), "success": (SUCCESS_BG, SUCCESS_TEXT),
              "warning": (WARNING_BG, WARNING_TEXT), "teal": ("#dff4f3", TEAL_DEEP)}
    bg, fg = colors[kind]
    return ctk.CTkLabel(master, text=f"  {text}  ", font=font(11, "semibold"), fg_color=bg, text_color=fg,
                        corner_radius=10, height=22, **kw)


def set_chip(chip_widget: ctk.CTkLabel, text: str, kind: str) -> None:
    colors = {"neutral": (TILE, VIOLET_DEEP), "success": (SUCCESS_BG, SUCCESS_TEXT),
              "warning": (WARNING_BG, WARNING_TEXT), "teal": ("#dff4f3", TEAL_DEEP)}
    bg, fg = colors[kind]
    chip_widget.configure(text=f"  {text}  ", fg_color=bg, text_color=fg)


def tile(master, icon: str, size: int = 28) -> ctk.CTkLabel:
    """Lavender rounded square with a violet line icon (Buddy's `.ai-tile`)."""
    return ctk.CTkLabel(master, text=ICONS[icon], width=size, height=size, corner_radius=max(8, size // 4),
                        fg_color=TILE, text_color=VIOLET, font=ctk.CTkFont(family=ICON_FONT, size=max(12, size // 2)))


def entry(master, textvariable=None, width: int = 140, **kw) -> ctk.CTkEntry:
    return ctk.CTkEntry(master, textvariable=textvariable, width=width, height=36, corner_radius=10,
                        border_width=1, border_color=FIELD_BORDER, fg_color=WHITE, text_color=TEXT,
                        placeholder_text_color=PLACEHOLDER, font=font(13), **kw)


def select(master, variable: tk.StringVar, values: list[str], width: int = 180, command=None, height: int = 34) -> ctk.CTkComboBox:
    """Read-only dropdown that opens when clicked anywhere (like a Mantine Select)."""
    box = ctk.CTkComboBox(master, variable=variable, values=values, width=width, height=height, state="readonly",
                          corner_radius=10, border_width=1, border_color=FIELD_BORDER, fg_color=WHITE,
                          button_color=TILE, button_hover_color=PANEL_BORDER, text_color=TEXT,
                          dropdown_fg_color=WHITE, dropdown_hover_color=TILE, dropdown_text_color=TEXT,
                          font=font(13), dropdown_font=font(13),
                          command=(lambda _v: command()) if command else None)
    try:
        box._entry.bind("<Button-1>", lambda _e: box._clicked(), add=True)
    except Exception:
        pass
    return box


def checkbox(master, variable: tk.BooleanVar, text: str = "", command=None) -> ctk.CTkCheckBox:
    return ctk.CTkCheckBox(master, text=text, variable=variable, onvalue=True, offvalue=False, command=command,
                           checkbox_width=20, checkbox_height=20, corner_radius=6, border_width=2,
                           fg_color=VIOLET, hover_color=VIOLET_DEEP, border_color=FIELD_BORDER,
                           checkmark_color=WHITE, text_color=TEXT, font=font(13))


def separator(master) -> ctk.CTkFrame:
    return ctk.CTkFrame(master, height=1, fg_color=HAIRLINE, corner_radius=0)


def progress(master, width: int = 180) -> ctk.CTkProgressBar:
    bar = ctk.CTkProgressBar(master, width=width, height=6, corner_radius=3, fg_color=HAIRLINE,
                             progress_color=TEAL, mode="determinate")
    bar.set(0)
    return bar


def scrollbar(master, command) -> ctk.CTkScrollbar:
    return ctk.CTkScrollbar(master, command=command, button_color=PANEL_BORDER, button_hover_color=HOVER_BORDER,
                            fg_color="transparent", width=12)


def style_menu(menu: tk.Menu) -> tk.Menu:
    menu.configure(bg=WHITE, fg=TEXT, activebackground=TILE, activeforeground=VIOLET_DEEP, bd=0,
                   relief="flat", font=(FONT, 10), activeborderwidth=6)
    return menu


def _style_ttk(root: tk.Misc) -> None:
    scale = root.winfo_fpixels("1i") / 96.0
    s = ttk.Style(root)
    s.theme_use("clam")
    s.layout("Buddy.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    s.configure("Buddy.Treeview", background=WHITE, fieldbackground=WHITE, foreground=TEXT,
                rowheight=int(32 * scale), borderwidth=0, relief="flat", font=(FONT, 10))
    s.map("Buddy.Treeview", background=[("selected", TILE)], foreground=[("selected", VIOLET_DEEP)])
    s.configure("Buddy.Treeview.Heading", background=TINT, foreground=INK_SOFT, relief="flat", borderwidth=0,
                font=(FONT_SEMIBOLD, 9), padding=(6, int(6 * scale)))
    s.map("Buddy.Treeview.Heading", background=[("active", TILE)], relief=[("active", "flat")])
