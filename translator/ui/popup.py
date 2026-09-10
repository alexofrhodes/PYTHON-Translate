from __future__ import annotations

import tkinter as tk

from translator.ui.overlay import last_snip_pos


def show_result_popup(parent: tk.Tk, text: str) -> None:
    snippet = (text or "").strip()
    if not snippet:
        return
    pos = last_snip_pos()
    dlg = tk.Toplevel(parent)
    dlg.overrideredirect(True)
    dlg.attributes("-topmost", True)
    dlg.configure(bg="#111827")
    body = tk.Frame(dlg, bg="#111827", padx=10, pady=8)
    body.pack()
    tk.Label(
        body,
        text=snippet[:400] + ("…" if len(snippet) > 400 else ""),
        bg="#111827",
        fg="#f9fafb",
        font=("Segoe UI", 10),
        wraplength=320,
        justify="left",
    ).pack(anchor="w")
    tk.Button(body, text="Close", command=dlg.destroy, relief="flat", bg="#374151", fg="white").pack(
        anchor="e", pady=(6, 0)
    )
    dlg.update_idletasks()
    if pos:
        x, y = pos
    else:
        x = parent.winfo_rootx() + 40
        y = parent.winfo_rooty() + 40
    dlg.geometry(f"+{x}+{y}")
    dlg.after(12000, dlg.destroy)
