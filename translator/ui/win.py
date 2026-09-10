"""Window placement and busy overlay."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk


def center_on_screen(win, size: str | None = None) -> None:
    if size:
        w_s, h_s = size.lower().split("x", 1)
        w, h = int(w_s), int(h_s.split("+")[0])
    else:
        win.update_idletasks()
        w, h = win.winfo_width(), win.winfo_height()
        if w <= 1 or h <= 1:
            w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    x = max(0, (sw - w) // 2)
    y = max(0, (sh - h) // 2)
    win.geometry(f"{w}x{h}+{x}+{y}")


def present_dialog(dlg, parent) -> None:
    """Raise modal dialog above parent (incl. always-on-top main window)."""
    dlg.transient(parent)
    dlg.update_idletasks()
    dlg.attributes("-topmost", True)
    dlg.lift(parent)
    dlg.grab_set()
    dlg.focus_force()


class BusyPopup:
    """Centered progress popup for long-running work."""

    def __init__(self, parent: tk.Tk | tk.Toplevel) -> None:
        self.parent = parent
        self._win: tk.Toplevel | None = None
        self._label: ttk.Label | None = None
        self._bar: ttk.Progressbar | None = None
        self._msg = tk.StringVar(value="Working…")

    def show(self, msg: str | None = None, *, pulse: bool = True, current: int = 0, total: int = 0) -> None:
        if msg is not None:
            self._msg.set(msg)
        if self._win is None or not self._win.winfo_exists():
            self._create()
        assert self._bar is not None
        if pulse:
            self._bar.stop()
            self._bar.configure(mode="indeterminate")
            self._bar.start(12)
        else:
            self._bar.stop()
            maximum = max(1, int(total) or 100)
            self._bar.configure(mode="determinate", maximum=maximum, value=int(current))
        try:
            self._win.lift(self.parent)
        except tk.TclError:
            pass

    def close(self) -> None:
        win = self._win
        self._win = None
        self._label = None
        bar = self._bar
        self._bar = None
        if bar is not None:
            try:
                bar.stop()
            except tk.TclError:
                pass
        if win is not None:
            try:
                win.grab_release()
            except tk.TclError:
                pass
            try:
                win.destroy()
            except tk.TclError:
                pass

    def _create(self) -> None:
        win = tk.Toplevel(self.parent)
        win.title("Working")
        win.resizable(False, False)
        win.transient(self.parent)
        win.protocol("WM_DELETE_WINDOW", lambda: None)
        body = ttk.Frame(win, padding=16)
        body.pack(fill="both", expand=True)
        self._label = ttk.Label(body, textvariable=self._msg, wraplength=280)
        self._label.pack(anchor="w")
        self._bar = ttk.Progressbar(body, mode="indeterminate", length=280)
        self._bar.pack(fill="x", pady=(10, 0))
        center_on_screen(win, "320x100")
        try:
            win.attributes("-topmost", True)
        except tk.TclError:
            pass
        win.lift(self.parent)
        try:
            win.grab_set()
        except tk.TclError:
            pass
        self._win = win
