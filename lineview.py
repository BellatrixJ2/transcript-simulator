"""Transcript line list for the details panel: like a table, but the text column word-wraps to the
available width, so every row shows its whole line (rows get different heights).

Built on a single tk.Text (one logical line per row, tab stops for the columns, a hanging indent so
wrapped text stays in the text column) — fast even for transcripts with hundreds of lines.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont

import customtkinter as ctk

import theme as th

# column widths in pixels at 100% scaling: #, speaker, channel, length; the text column takes the rest
_COLS = (44, 130, 170, 64)
_LEFT = 12


class LineView(ctk.CTkFrame):
    def __init__(self, master, headings: tuple[str, str, str, str, str], on_activate=None, on_channel=None):
        """headings: (#, speaker, channel, length, text). on_activate(i): double-click on a row.
        on_channel(i): click in a row's channel cell."""
        super().__init__(master, fg_color=th.WHITE, corner_radius=0)
        self.on_activate, self.on_channel = on_activate, on_channel
        self.selected: int | None = None
        self.live: int | None = None
        self._rows = 0

        scale = self.winfo_fpixels("1i") / 96.0
        stops, x = [], _LEFT * scale
        for w in _COLS:
            x += w * scale
            stops.append(int(x))
        self._text_x = stops[-1]
        self._col_px = [int(w * scale) - 10 for w in _COLS]
        self.font = tkfont.Font(family=th.FONT, size=10)
        head_font = tkfont.Font(family=th.FONT_SEMIBOLD, size=9)
        pad = int(8 * scale)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self.head = tk.Text(self, height=1, wrap="none", bd=0, highlightthickness=0, bg=th.TINT, fg=th.INK_SOFT,
                            font=head_font, tabs=stops, padx=0, pady=int(7 * scale), cursor="arrow")
        self.head.insert("1.0", "\t".join(headings))
        self.head.tag_add("all", "1.0", "end")
        self.head.tag_configure("all", lmargin1=int(_LEFT * scale))
        self.head.configure(state="disabled")
        self.head.grid(row=0, column=0, columnspan=2, sticky="ew")

        self.text = tk.Text(self, wrap="word", bd=0, highlightthickness=0, bg=th.WHITE, fg=th.TEXT, font=self.font,
                            tabs=stops, padx=0, pady=0, cursor="arrow", spacing1=0, spacing3=0,
                            selectbackground=th.WHITE, inactiveselectbackground=th.WHITE, insertwidth=0,
                            exportselection=False, takefocus=0)
        self.text.grid(row=1, column=0, sticky="nsew")
        self.sb = th.scrollbar(self, self.text.yview)
        self.sb.grid(row=1, column=1, sticky="ns", padx=(0, 2), pady=4)
        self.text.configure(yscrollcommand=self.sb.set)

        t = self.text
        t.tag_configure("row", lmargin1=int(_LEFT * scale), lmargin2=self._text_x, rmargin=int(12 * scale),
                        spacing1=pad, spacing3=pad)
        t.tag_configure("alt", background="#fcfaff")
        t.tag_configure("pause", foreground=th.MUTED)
        t.tag_configure("chan", foreground=th.VIOLET_DEEP)
        t.tag_configure("muted", foreground=th.MUTED)
        t.tag_configure("sel_row", background=th.TILE, foreground=th.VIOLET_DEEP)
        t.tag_configure("live", background=th.LIVE_ROW, foreground=th.TEAL_DEEP)
        for tag in ("alt", "pause", "chan", "muted", "sel_row", "live"):  # later = higher priority
            t.tag_raise(tag)
        t.tag_bind("chan", "<Enter>", lambda _e: t.configure(cursor="hand2"))
        t.tag_bind("chan", "<Leave>", lambda _e: t.configure(cursor="arrow"))
        t.bind("<Button-1>", self._on_click)
        t.bind("<Double-Button-1>", self._on_double)
        for seq in ("<B1-Motion>", "<Shift-Button-1>", "<Triple-Button-1>"):
            t.bind(seq, lambda _e: "break")  # no text selection: this is a list, not an editor
        t.configure(state="disabled")

    # ------------------------------------------------------------------ content
    def _fit(self, text: str, col: int) -> str:
        """Truncate a short cell so it never spills into the next column."""
        limit = self._col_px[col]
        if self.font.measure(text) <= limit:
            return text
        while text and self.font.measure(text + "…") > limit:
            text = text[:-1]
        return text + "…"

    def set_rows(self, rows: list[dict]) -> None:
        """rows: dicts with n, speaker, channel, duration, text and optional pause=True."""
        t = self.text
        t.configure(state="normal")
        t.delete("1.0", "end")
        for i, r in enumerate(rows):
            line = i + 1
            start = f"{line}.0"
            t.insert("end", f"{r['n']}\t{self._fit(r.get('speaker', ''), 1)}\t")
            chan_start = t.index("end-1c")
            t.insert("end", self._fit(r.get("channel", ""), 2))
            chan_end = t.index("end-1c")
            t.insert("end", f"\t")
            dur_start = t.index("end-1c")
            t.insert("end", f"{r.get('duration', '')}\t")
            dur_end = t.index("end-1c")
            t.insert("end", f"{r['text']}\n")
            t.tag_add("row", start, f"{line + 1}.0")
            if i % 2:
                t.tag_add("alt", start, f"{line + 1}.0")
            if r.get("pause"):
                t.tag_add("pause", start, f"{line + 1}.0")
            elif r.get("channel"):
                t.tag_add("chan", chan_start, chan_end)
            t.tag_add("muted", dur_start, dur_end)
        t.configure(state="disabled")
        self._rows = len(rows)
        self.selected = self.live = None

    # ------------------------------------------------------------------ selection / playing row
    def _row_at(self, event) -> int | None:
        index = self.text.index(f"@{event.x},{event.y}")
        line = int(index.split(".")[0])
        # clicks below the last row land on the trailing empty line
        return line - 1 if 1 <= line <= self._rows else None

    def _on_click(self, event):
        row = self._row_at(event)
        if row is not None:
            if "chan" in self.text.tag_names(self.text.index(f"@{event.x},{event.y}")) and self.on_channel:
                self.on_channel(row)
            else:
                self.select(row)
        return "break"

    def _on_double(self, event):
        row = self._row_at(event)
        if row is not None and "chan" not in self.text.tag_names(self.text.index(f"@{event.x},{event.y}")):
            self.select(row)
            if self.on_activate:
                self.on_activate(row)
        return "break"

    def _paint(self, tag: str, row: int | None) -> None:
        self.text.tag_remove(tag, "1.0", "end")
        if row is not None and 0 <= row < self._rows:
            self.text.tag_add(tag, f"{row + 1}.0", f"{row + 2}.0")

    def select(self, row: int | None) -> None:
        self.selected = row
        self._paint("sel_row", row)

    def highlight(self, row: int | None) -> None:
        """Mark the line being played and keep it in view."""
        self.live = row
        self._paint("live", row)
        if row is not None and 0 <= row < self._rows:
            self.text.see(f"{row + 1}.0")
