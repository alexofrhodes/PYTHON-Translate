from __future__ import annotations

import os
import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from translator import clipboard, documents, hotkeys, log_util, ocr, packages, richtext, speak, tray
from translator.version import __version__
from rewrite.gemini import estimate_rewrite_cost
from translator.capture import enable_dpi_awareness
from translator.config import (
    ROOT,
    append_history,
    clear_history,
    delete_history_entries,
    load_config,
    load_history,
    save_config,
    save_history,
    _order_history,
)
from translator.ocr_engines import EngineNotInstalled
from rewrite import rewrite_text
from rewrite.gemini import list_gemini_models, normalize_model
from rewrite.ollama import list_ollama_models
from rewrite.presets import effective_presets, preset_instruction
from translator.translate import detect_lang, translate_text
from translator.ui.rewrite_presets_dialog import RewritePresetsDialog
from translator.ui.ocr_dialog import OcrEnginesDialog
from translator.ui.overlay import select_region
from translator.ui.popup import show_result_popup
from translator.ui.win import BusyPopup, center_on_screen, present_dialog


def sort_language_rows(rows: list, sort_by: str, sort_az: bool) -> list:
    labeled = list(rows)
    rank = {"installed": 0, "partial": 1, "available": 2}
    if sort_by == "status":
        labeled.sort(
            key=lambda r: (rank.get(r[1], 9) if sort_az else -rank.get(r[1], 9), r[0].lower())
        )
    else:
        labeled.sort(key=lambda r: r[0].lower(), reverse=not sort_az)
    return labeled


def ocr_confirm_follows(cfg: dict) -> tuple[bool, bool]:
    return (not bool(cfg.get("ocr_only")), bool(cfg.get("ocr_copy")))


def all_preset_names(cfg: dict) -> list[str]:
    return sorted(effective_presets(cfg.get("rewrite_presets")).keys())


def lookup_preset_instruction(cfg: dict, preset: str) -> str | None:
    return preset_instruction(cfg.get("rewrite_presets"), preset)


def rewrite_ready(
    cfg: dict,
    *,
    engine: str | None = None,
    api_key: str | None = None,
) -> str | None:
    """None if rewrite can run; else a short status message."""
    eng = (engine if engine is not None else cfg.get("rewrite_engine") or "gemini").strip().lower()
    if eng == "ollama":
        return None
    key = api_key if api_key is not None else str(cfg.get("gemini_api_key") or "").strip()
    if key and not key.startswith("AIza"):
        return "Gemini API key should start with AIza — check for typos"
    if key or os.environ.get("GEMINI_API_KEY", "").strip():
        return None
    return "Gemini API key missing — Options → Rewrite"


def parse_drop_data(data: str, items: list[str]) -> tuple[list[str], str]:
    files: list[str] = []
    for item in items:
        p = str(item).strip()
        if p.startswith("file:///"):
            p = p[8:]
        elif p.startswith("file://"):
            p = p[7:]
        if Path(p).is_file():
            files.append(p)
    if files and len(files) == len(items):
        return files, ""
    return [], data

LIGHT = {
    "bg": "#f3f4f6",
    "surface": "#ffffff",
    "accent": "#3b82f6",
    "accent_dark": "#2563eb",
    "text": "#1f2937",
    "text_muted": "#6b7280",
    "border": "#e5e7eb",
    "heading": "#111827",
    "link": "#3b82f6",
    "link_hover": "#2563eb",
}
DARK = {
    "bg": "#111827",
    "surface": "#1f2937",
    "accent": "#3b82f6",
    "accent_dark": "#2563eb",
    "text": "#e5e7eb",
    "text_muted": "#9ca3af",
    "border": "#374151",
    "heading": "#f9fafb",
    "link": "#93c5fd",
    "link_hover": "#bfdbfe",
}
COLORS = dict(LIGHT)

APP_INFO = {
    "name": "Alex of Rhodes",
    "email": "alexofrhodes@gmail.com",
    "github": "https://github.com/alexofrhodes",
    "description": (
        "Local translator — Argos offline first, optional LibreTranslate fallback, "
        "region OCR, clipboard, and format-preserving bold/italic/underline/color."
    ),
}

AUTO = "auto"
SIDEBAR_PX = 400
DEFAULT_GEOM = "1200x620"
ENGINE_LABEL = {
    "local": "local",
    "pivot": "pivot via en",
    "online": "online",
    "identity": "same language",
    "error": "error",
}


def _apply_styles(root: tk.Tk) -> None:
    root.configure(bg=COLORS["bg"])
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(".", background=COLORS["bg"], foreground=COLORS["text"], font=("Segoe UI", 9))
    style.configure("TFrame", background=COLORS["bg"])
    style.configure("TLabel", background=COLORS["bg"], foreground=COLORS["text"])
    style.configure("Muted.TLabel", foreground=COLORS["text_muted"], font=("Segoe UI", 8))
    style.configure("TCheckbutton", background=COLORS["bg"])
    style.configure("TButton", padding=(3, 1), font=("Segoe UI", 8))
    style.configure("Accent.TButton", background=COLORS["accent"], foreground="#ffffff", padding=(5, 1))
    style.map("Accent.TButton", background=[("active", COLORS["accent_dark"])])
    style.configure(
        "Help.TButton",
        padding=(4, 1),
        font=("Segoe UI", 9),
        width=3,
    )
    style.configure(
        "TCombobox",
        padding=2,
        fieldbackground="#ffffff",
        background="#ffffff",
        foreground="#1f2937",
        arrowcolor="#1f2937",
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", "#ffffff"), ("disabled", COLORS["bg"])],
        foreground=[("readonly", "#1f2937"), ("disabled", COLORS["text_muted"])],
        background=[("readonly", "#ffffff")],
    )
    # Popdown list (not controlled by ttk Style on Windows/clam)
    root.option_add("*TCombobox*Listbox.background", "#ffffff")
    root.option_add("*TCombobox*Listbox.foreground", "#1f2937")
    root.option_add("*TCombobox*Listbox.selectBackground", COLORS["accent"])
    root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
    style.configure("Treeview", font=("Segoe UI", 9), rowheight=20)
    style.configure("Status.TLabel", foreground=COLORS["text_muted"], font=("Segoe UI", 8))


def _make_link(parent, text: str, url: str, bg: str) -> tk.Label:
    lbl = tk.Label(
        parent,
        text=text,
        fg=COLORS["link"],
        bg=bg,
        cursor="hand2",
        font=("Segoe UI", 9, "underline"),
        anchor="w",
    )
    lbl.bind("<Enter>", lambda _e: lbl.config(fg=COLORS["link_hover"]))
    lbl.bind("<Leave>", lambda _e: lbl.config(fg=COLORS["link"]))
    lbl.bind("<Button-1>", lambda _e: webbrowser.open(url))
    return lbl


def _tooltip(widget: tk.Widget, text: str) -> None:
    state: dict = {"win": None}

    def show(_event=None):
        if state["win"] is not None:
            return
        x = widget.winfo_rootx() + 8
        y = widget.winfo_rooty() + widget.winfo_height() + 4
        tip = tk.Toplevel(widget)
        tip.wm_overrideredirect(True)
        tip.attributes("-topmost", True)
        tip.wm_geometry(f"+{x}+{y}")
        tk.Label(
            tip,
            text=text,
            bg="#111827",
            fg="#ffffff",
            font=("Segoe UI", 8),
            padx=6,
            pady=3,
            wraplength=280,
            justify="left",
        ).pack()
        state["win"] = tip

    def hide(_event=None):
        win = state["win"]
        if win is not None:
            win.destroy()
            state["win"] = None

    widget.bind("<Enter>", show)
    widget.bind("<Leave>", hide)


def _lang_choices() -> list[tuple[str, str]]:
    names = packages.installed_language_map()
    items = [(AUTO, "Auto detect")]
    for code, name in sorted(names.items(), key=lambda kv: kv[1].lower()):
        items.append((code, f"{name} ({code})"))
    return items


def _choice_label(code: str) -> str:
    if code == AUTO:
        return "Auto detect"
    names = packages.installed_language_map()
    name = names.get(code, code)
    return f"{name} ({code})"


class LanguagesDialog(tk.Toplevel):
    def __init__(self, parent: tk.Tk, on_changed) -> None:
        super().__init__(parent)
        self.title("Languages")
        self.configure(bg=COLORS["bg"])
        self.transient(parent)
        self.geometry("640x480")
        center_on_screen(self, "640x480")
        self.on_changed = on_changed
        self._busy = False
        self._sort_by = "pair"
        self._sort_az = True

        bar = ttk.Frame(self, padding=8)
        bar.pack(fill="x")
        ttk.Label(bar, text="Filter").pack(side="left")
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add("write", lambda *_: self.refresh_rows())
        ttk.Entry(bar, textvariable=self.filter_var, width=24).pack(side="left", padx=6)
        self.sort_btn = ttk.Button(bar, text="A-Z", command=self.sort_pair, width=5)
        self.sort_btn.pack(side="left")
        self.installed_only = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Installed only", variable=self.installed_only, command=self.refresh_rows).pack(
            side="left", padx=8
        )
        ttk.Button(bar, text="Refresh catalog", command=self.update_index).pack(side="right")

        ttk.Label(
            self,
            text="Each row is a language pair (A↔B). Install / Remove always applies both directions.",
            style="Muted.TLabel",
        ).pack(anchor="w", padx=8, pady=(0, 4))

        cols = ("pair", "status")
        tree_wrap = ttk.Frame(self)
        tree_wrap.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("pair", text="Pair", command=self.sort_pair)
        self.tree.heading("status", text="Status", command=self.sort_status)
        self.tree.column("pair", width=360)
        self.tree.column("status", width=120)
        yscroll = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        yscroll.pack(side="right", fill="y")
        self._sync_headings()

        btns = ttk.Frame(self, padding=(8, 0, 8, 8))
        btns.pack(fill="x")
        ttk.Button(btns, text="Install", command=self.install_selected).pack(side="left")
        ttk.Button(btns, text="Remove", command=self.remove_selected).pack(side="left", padx=6)
        self.status = ttk.Label(btns, text="Argos pairs, not a single language pack.", style="Muted.TLabel")
        self.status.pack(side="left", padx=8)

        self._available: list[dict] = []
        self.refresh_rows()
        self.after(100, self.update_index)
        present_dialog(self, parent)

    def _sync_headings(self) -> None:
        arrow = " ▼" if self._sort_az else " ▲"
        pair = "Pair" + (arrow if self._sort_by == "pair" else "")
        status = "Status" + (arrow if self._sort_by == "status" else "")
        self.tree.heading("pair", text=pair, command=self.sort_pair)
        self.tree.heading("status", text=status, command=self.sort_status)
        if self._sort_by == "pair":
            self.sort_btn.configure(text="A-Z" if self._sort_az else "Z-A")
        else:
            self.sort_btn.configure(text="A-Z")

    def _click_sort(self, key: str) -> None:
        if self._sort_by == key:
            self._sort_az = not self._sort_az
        else:
            self._sort_by = key
            self._sort_az = True
        self._sync_headings()
        self.refresh_rows()

    def sort_pair(self) -> None:
        self._click_sort("pair")

    def sort_status(self) -> None:
        self._click_sort("status")

    def _installed_set(self) -> set[tuple[str, str]]:
        return {(p["from_code"], p["to_code"]) for p in packages.installed_pairs()}

    def _pair_status(self, a: str, b: str, installed: set[tuple[str, str]]) -> str:
        ab = (a, b) in installed
        ba = (b, a) in installed or a == b
        if ab and ba:
            return "installed"
        if ab or ba:
            return "partial"
        return "available"

    def refresh_rows(self) -> None:
        needle = self.filter_var.get().strip().lower()
        installed = self._installed_set()
        only_inst = bool(self.installed_only.get())
        directed = list(self._available) if self._available else []
        # Always include installed directions so partial one-ways remain visible/removable.
        have = {(p["from_code"], p["to_code"]) for p in directed}
        for p in packages.installed_pairs():
            if (p["from_code"], p["to_code"]) not in have:
                directed.append(
                    {
                        "from_code": p["from_code"],
                        "to_code": p["to_code"],
                        "from_name": p["from_name"],
                        "to_name": p["to_name"],
                    }
                )
        rows = packages.undirected_pairs(directed) if directed else []
        labeled = []
        for p in rows:
            label = f"{p['a_name']} ↔ {p['b_name']}  ({p['a_code']}↔{p['b_code']})"
            if needle and needle not in label.lower():
                continue
            status = self._pair_status(p["a_code"], p["b_code"], installed)
            if only_inst and status == "available":
                continue
            labeled.append((label, status, p["a_code"], p["b_code"]))
        labeled = sort_language_rows(labeled, self._sort_by, self._sort_az)
        self.tree.delete(*self.tree.get_children())
        for label, status, a, b in labeled:
            self.tree.insert("", "end", iid=f"{a}|{b}", values=(label, status))

    def _selected_pair(self) -> tuple[str, str] | None:
        sel = self.tree.selection()
        if not sel:
            return None
        a, b = sel[0].split("|", 1)
        return a, b

    def update_index(self) -> None:
        if self._busy:
            return
        self.status.configure(text="Refreshing catalog…")

        def work():
            err = ""
            rows = []
            try:
                packages.update_index()
                rows = packages.bidirectional_pairs(packages.available_pairs())
            except Exception as exc:
                err = str(exc)
            self.after(0, lambda: self._index_done(rows, err))

        threading.Thread(target=work, daemon=True).start()

    def _index_done(self, rows, err):
        if err:
            self.status.configure(text=f"Catalog: {err} (showing installed)")
        else:
            self._available = rows
            n = len(packages.undirected_pairs(rows))
            self.status.configure(text=f"{n} pairs in catalog")
        self.refresh_rows()

    def install_selected(self) -> None:
        pair = self._selected_pair()
        if not pair or self._busy:
            return
        self._busy = True
        self.status.configure(text=f"Installing {pair[0]}↔{pair[1]}…")

        def work():
            err = ""
            msg = ""
            try:
                done = packages.install_both(*pair)
                msg = "Installed " + " and ".join(done)
            except Exception as exc:
                err = str(exc)
            self.after(0, lambda: self._op_done(err, msg or f"Installed {pair[0]}↔{pair[1]}"))

        threading.Thread(target=work, daemon=True).start()

    def remove_selected(self) -> None:
        pair = self._selected_pair()
        if not pair or self._busy:
            return
        self._busy = True
        self.status.configure(text=f"Removing {pair[0]}↔{pair[1]}…")

        def work():
            err = ""
            msg = ""
            try:
                done = packages.uninstall_both(*pair)
                msg = "Removed " + " and ".join(done)
            except Exception as exc:
                err = str(exc)
            self.after(0, lambda: self._op_done(err, msg or f"Removed {pair[0]}↔{pair[1]}"))

        threading.Thread(target=work, daemon=True).start()

    def _op_done(self, err, ok_msg):
        self._busy = False
        if err:
            self.status.configure(text=err)
        else:
            self.status.configure(text=ok_msg)
            self.on_changed()
        self.refresh_rows()


class SettingsDialog(tk.Toplevel):
    def __init__(self, parent: tk.Tk, cfg: dict, on_save, on_ocr=None) -> None:
        super().__init__(parent)
        self.title("Options")
        self.configure(bg=COLORS["bg"])
        self.transient(parent)
        self.geometry("560x520")
        center_on_screen(self, "560x520")
        self.on_save = on_save
        self.on_ocr = on_ocr

        self.online = tk.BooleanVar(value=bool(cfg.get("online_fallback")))
        self.hotkeys = tk.BooleanVar(value=bool(cfg.get("hotkeys_enabled")))
        self.tray = tk.BooleanVar(value=bool(cfg.get("tray_enabled")))
        self.close_tray = tk.BooleanVar(value=bool(cfg.get("close_to_tray", True)))
        self.watch = tk.BooleanVar(value=bool(cfg.get("clipboard_watch")))
        self.dark = tk.BooleanVar(value=bool(cfg.get("dark_theme")))
        self.popup = tk.BooleanVar(value=bool(cfg.get("popup_on_ocr")))
        self.ocr_and_translate = tk.BooleanVar(value=not bool(cfg.get("ocr_only")))
        self.ocr_copy = tk.BooleanVar(value=bool(cfg.get("ocr_copy")))
        self.rewrite_before = tk.BooleanVar(value=bool(cfg.get("rewrite_before_translate")))
        self.rewrite_engine = tk.StringVar(value=cfg.get("rewrite_engine", "gemini"))
        self.gemini_key = tk.StringVar(value=cfg.get("gemini_api_key", ""))
        self.gemini_model = tk.StringVar(value=normalize_model(cfg.get("gemini_model")))
        self.url = tk.StringVar(value=cfg.get("fallback_url", ""))
        self.key = tk.StringVar(value=cfg.get("fallback_api_key", ""))
        self.hk_cap = tk.StringVar(value=cfg.get("hotkey_capture", ""))
        self.hk_cap_tr = tk.StringVar(value=cfg.get("hotkey_capture_translate", ""))
        self.hk_show = tk.StringVar(value=cfg.get("hotkey_show", ""))
        self.hk_rep = tk.StringVar(value=cfg.get("hotkey_replace", ""))
        self.hk_rw_sel = tk.StringVar(value=cfg.get("hotkey_rewrite_selection", ""))
        self.hk_rw = tk.StringVar(value=cfg.get("hotkey_rewrite", "ctrl+shift+w"))
        self.font_size = tk.IntVar(value=int(cfg.get("font_size") or 10))
        gloss = cfg.get("glossary") or []
        if isinstance(gloss, str):
            gloss = [ln for ln in gloss.splitlines() if ln.strip()]
        self._presets = effective_presets(cfg.get("rewrite_presets"))

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=8, pady=8)
        general = ttk.Frame(nb, padding=10)
        rewrite = ttk.Frame(nb, padding=10)
        keys = ttk.Frame(nb, padding=10)
        style = ttk.Frame(nb, padding=10)
        nb.add(general, text="General")
        nb.add(rewrite, text="Rewrite")
        nb.add(keys, text="Hotkeys")
        nb.add(style, text="Appearance")

        ttk.Checkbutton(general, text="Online fallback when a local pair is missing", variable=self.online).pack(anchor="w")
        ttk.Label(general, text="LibreTranslate URL").pack(anchor="w", pady=(8, 0))
        ttk.Entry(general, textvariable=self.url).pack(fill="x")
        ttk.Label(general, text="API key (optional)").pack(anchor="w", pady=(6, 0))
        ttk.Entry(general, textvariable=self.key, show="*").pack(fill="x")
        ttk.Checkbutton(general, text="Tray icon", variable=self.tray, command=self._sync_close_tray).pack(anchor="w", pady=(12, 0))
        self.close_tray_cb = ttk.Checkbutton(
            general,
            text="Minimize to tray when closing window (X)",
            variable=self.close_tray,
        )
        self.close_tray_cb.pack(anchor="w", padx=(18, 0))
        ttk.Label(
            general,
            text="When off, X quits the app. Requires tray icon.",
            style="Muted.TLabel",
            wraplength=480,
        ).pack(anchor="w", padx=(18, 0))
        self.start_min = tk.BooleanVar(value=bool(cfg.get("start_minimized")))
        self.start_min_cb = ttk.Checkbutton(
            general,
            text="Start minimized (tray if enabled, else taskbar)",
            variable=self.start_min,
        )
        self.start_min_cb.pack(anchor="w", padx=(18, 0), pady=(4, 0))
        self._sync_close_tray()
        ttk.Checkbutton(general, text="Watch clipboard and translate on change", variable=self.watch).pack(anchor="w")
        ttk.Checkbutton(general, text="Result popup near OCR snip", variable=self.popup).pack(anchor="w")
        ttk.Checkbutton(
            general,
            text="OCR & Translate",
            variable=self.ocr_and_translate,
        ).pack(anchor="w")
        ttk.Label(
            general,
            text="When off: after a snip, fill Original only — click Translate yourself.",
            style="Muted.TLabel",
            wraplength=480,
        ).pack(anchor="w", padx=(18, 0))
        ttk.Checkbutton(general, text="Copy OCR result to clipboard", variable=self.ocr_copy).pack(anchor="w")
        ttk.Button(general, text="OCR engines…", command=self._open_ocr).pack(anchor="w", pady=(10, 0))
        ttk.Label(general, text="Glossary — one term per line, left untranslated").pack(anchor="w", pady=(12, 0))

        ttk.Label(
            rewrite,
            text="Rewrite and Fix text run on demand. Rewrite before Translate runs automatically when you click Translate.",
            style="Muted.TLabel",
            wraplength=500,
        ).pack(anchor="w")
        self.rewrite_before_cb = ttk.Checkbutton(
            rewrite, text="Rewrite Original before Translate", variable=self.rewrite_before
        )
        self.rewrite_before_cb.pack(anchor="w", pady=(8, 0))
        self.rewrite_after = tk.BooleanVar(value=bool(cfg.get("rewrite_after_translate")))
        ttk.Checkbutton(
            rewrite, text="Rewrite Translation after Translate", variable=self.rewrite_after
        ).pack(anchor="w", pady=(4, 0))
        eng = ttk.Frame(rewrite)
        eng.pack(anchor="w", pady=(8, 0))
        ttk.Label(eng, text="Engine").pack(side="left")
        ttk.Combobox(
            eng, textvariable=self.rewrite_engine, values=("gemini", "ollama"), state="readonly", width=10
        ).pack(side="left", padx=6)
        ttk.Label(rewrite, text="Gemini API key (aistudio.google.com/apikey)").pack(anchor="w", pady=(8, 0))
        ttk.Entry(rewrite, textvariable=self.gemini_key, show="*").pack(fill="x")
        ttk.Label(rewrite, text="Model").pack(anchor="w", pady=(6, 0))
        self.gemini_model_cb = ttk.Combobox(rewrite, textvariable=self.gemini_model, state="readonly", width=36)
        self.gemini_model_cb.pack(fill="x")
        self.rewrite_hint = ttk.Label(rewrite, text="", style="Muted.TLabel", wraplength=500)
        self.rewrite_hint.pack(anchor="w", pady=(4, 0))
        for var in (self.rewrite_engine, self.gemini_key):
            var.trace_add("write", lambda *_: self._sync_rewrite_hint())
        self.rewrite_engine.trace_add("write", lambda *_: self._sync_model_choices())
        self._sync_model_choices()
        self._sync_rewrite_hint()
        ttk.Button(rewrite, text="Test rewrite", command=self._test_rewrite).pack(anchor="w", pady=(10, 0))
        ttk.Button(rewrite, text="Manage prompts…", command=self._open_presets).pack(anchor="w", pady=(12, 0))
        self.glossary = tk.Text(general, height=6, wrap="word", relief="solid", bd=1)
        self.glossary.pack(fill="both", expand=True, pady=(4, 0))
        if gloss:
            self.glossary.insert("1.0", "\n".join(gloss))

        ttk.Checkbutton(keys, text="Global hotkeys", variable=self.hotkeys).pack(anchor="w")
        ttk.Label(
            keys,
            text="Work from any app. For selection hotkeys, highlight text first — translation is pasted back in place.",
            style="Muted.TLabel",
            wraplength=500,
        ).pack(anchor="w", pady=(4, 4))
        ttk.Label(
            keys,
            text="Press a combo to set. Backspace/Delete or × clears. Escape undoes. Blank = disabled.",
            style="Muted.TLabel",
            wraplength=500,
        ).pack(anchor="w", pady=(0, 8))
        grid = ttk.Frame(keys)
        grid.pack(fill="x")
        self._hk_vars = (self.hk_cap, self.hk_cap_tr, self.hk_rep, self.hk_rw_sel, self.hk_show, self.hk_rw)
        for i, (label, var) in enumerate(
            (
                ("OCR capture → Original", self.hk_cap),
                ("OCR capture & translate", self.hk_cap_tr),
                ("Translate selection in place", self.hk_rep),
                ("Rewrite selection in place", self.hk_rw_sel),
                ("Show window", self.hk_show),
                ("Rewrite focused pane", self.hk_rw),
            )
        ):
            ttk.Label(grid, text=label).grid(row=i, column=0, sticky="w", pady=2)
            entry = ttk.Entry(grid, textvariable=var, width=24)
            entry.grid(row=i, column=1, sticky="ew", padx=6, pady=2)
            self._bind_record(entry, var)
            ttk.Button(grid, text="×", width=2, command=lambda v=var: self._clear_hotkey(v)).grid(
                row=i, column=2, padx=(0, 2)
            )
        grid.columnconfigure(1, weight=1)
        ttk.Button(keys, text="Clear all hotkeys", command=self._clear_all_hotkeys).pack(anchor="w", pady=(6, 0))

        self.conflict = ttk.Label(keys, text="", style="Muted.TLabel")
        self.conflict.pack(anchor="w", pady=(8, 0))

        ttk.Checkbutton(style, text="Dark theme", variable=self.dark).pack(anchor="w")
        row = ttk.Frame(style)
        row.pack(anchor="w", pady=(8, 0))
        ttk.Label(row, text="Font size").pack(side="left")
        ttk.Spinbox(row, from_=8, to=18, textvariable=self.font_size, width=5).pack(side="left", padx=6)

        ttk.Button(self, text="Save", style="Accent.TButton", command=self._save).pack(anchor="e", padx=8, pady=(0, 8))
        present_dialog(self, parent)

    def _sync_close_tray(self) -> None:
        if self.tray.get():
            self.close_tray_cb.state(["!disabled"])
        else:
            self.close_tray_cb.state(["disabled"])
            self.close_tray.set(False)

    def _all_hotkey_combos(self) -> list[str]:
        return [v.get().strip().lower() for v in self._hk_vars if v.get().strip()]

    def _check_hotkey_conflicts(self, var: tk.StringVar | None = None) -> None:
        combos = self._all_hotkey_combos()
        seen: dict[str, int] = {}
        for c in combos:
            seen[c] = seen.get(c, 0) + 1
        dupes = [c for c, n in seen.items() if n > 1]
        if dupes:
            self.conflict.configure(text=f"conflict: {dupes[0]} is used more than once")
        elif var is not None and var.get().strip():
            self.conflict.configure(text="")
        else:
            self.conflict.configure(text="")

    def _clear_hotkey(self, var: tk.StringVar) -> None:
        var.set("")
        self._check_hotkey_conflicts()

    def _clear_all_hotkeys(self) -> None:
        for var in self._hk_vars:
            var.set("")
        self._check_hotkey_conflicts()

    def _bind_record(self, entry, var) -> None:
        prev = [var.get()]
        edit_keys = frozenset(
            {
                "backspace",
                "delete",
                "left",
                "right",
                "home",
                "end",
                "shift_l",
                "shift_r",
                "control_l",
                "control_r",
                "alt_l",
                "alt_r",
            }
        )

        def on_focus(_e):
            prev[0] = var.get()

        def on_key(e):
            keysym = (e.keysym or "").lower()
            if keysym in edit_keys:
                entry.after_idle(lambda: self._check_hotkey_conflicts(var))
                return
            combo = hotkeys.combo_from_event(e)
            if combo is None:
                return "break"
            if combo == "escape":
                var.set(prev[0])
                self.conflict.configure(text="")
                return "break"
            var.set(combo)
            others = [v.get().strip().lower() for v in self._hk_vars if v is not var and v.get().strip()]
            if combo in others:
                self.conflict.configure(text=f"conflict: {combo} is already used")
            else:
                self._check_hotkey_conflicts(var)
            return "break"

        entry.bind("<FocusIn>", on_focus)
        entry.bind("<KeyPress>", on_key)

    def _open_ocr(self) -> None:
        if self.on_ocr:
            self.on_ocr()

    def _open_presets(self) -> None:
        def applied(presets: dict) -> None:
            self._presets = presets

        RewritePresetsDialog(self, dict(self._presets), on_apply=applied, colors=COLORS)

    def _sync_model_choices(self) -> None:
        eng = (self.rewrite_engine.get() or "gemini").strip().lower()
        models = list_ollama_models() if eng == "ollama" else list_gemini_models()
        self.gemini_model_cb["values"] = models
        current = normalize_model(self.gemini_model.get()) if eng == "gemini" else (self.gemini_model.get() or "").strip()
        if current in models:
            self.gemini_model.set(current)
        elif models:
            self.gemini_model.set(models[0])

    def _sync_rewrite_hint(self) -> None:
        err = rewrite_ready(
            {},
            engine=self.rewrite_engine.get(),
            api_key=self.gemini_key.get().strip() or None,
        )
        if err:
            self.rewrite_hint.configure(text=err)
            self.rewrite_before_cb.state(["disabled"])
            self.rewrite_before.set(False)
        else:
            eng = (self.rewrite_engine.get() or "gemini").strip().lower()
            hint = "Ollama must be running locally." if eng == "ollama" else "Gemini key set."
            self.rewrite_hint.configure(text=hint)
            self.rewrite_before_cb.state(["!disabled"])

    def _test_rewrite(self) -> None:
        err = rewrite_ready(
            {},
            engine=self.rewrite_engine.get(),
            api_key=self.gemini_key.get().strip() or None,
        )
        if err:
            messagebox.showwarning("Rewrite test", err, parent=self)
            return
        r = rewrite_text(
            "Helo wrld — fix typos only.",
            preset="fix_ocr",
            engine=self.rewrite_engine.get().strip() or "gemini",
            api_key=self.gemini_key.get().strip() or None,
            model=self.gemini_model.get().strip() or None,
        )
        if r.error:
            messagebox.showerror("Rewrite test", r.error, parent=self)
        else:
            messagebox.showinfo("Rewrite test", r.text, parent=self)

    def _save(self) -> None:
        gloss = [ln.strip() for ln in self.glossary.get("1.0", "end-1c").splitlines() if ln.strip()]
        self.on_save(
            {
                "online_fallback": self.online.get(),
                "fallback_url": self.url.get().strip(),
                "fallback_api_key": self.key.get(),
                "tray_enabled": self.tray.get(),
                "close_to_tray": bool(self.close_tray.get()),
                "start_minimized": bool(self.start_min.get()),
                "hotkeys_enabled": self.hotkeys.get(),
                "clipboard_watch": self.watch.get(),
                "hotkey_capture": self.hk_cap.get().strip().lower(),
                "hotkey_capture_translate": self.hk_cap_tr.get().strip().lower(),
                "hotkey_show": self.hk_show.get().strip().lower(),
                "hotkey_replace": self.hk_rep.get().strip().lower(),
                "hotkey_rewrite_selection": self.hk_rw_sel.get().strip().lower(),
                "glossary": gloss,
                "font_size": int(self.font_size.get() or 10),
                "dark_theme": bool(self.dark.get()),
                "popup_on_ocr": bool(self.popup.get()),
                "ocr_only": not bool(self.ocr_and_translate.get()),
                "ocr_copy": bool(self.ocr_copy.get()),
                "rewrite_before_translate": bool(self.rewrite_before.get()),
                "rewrite_after_translate": bool(self.rewrite_after.get()),
                "rewrite_engine": self.rewrite_engine.get().strip() or "gemini",
                "gemini_api_key": self.gemini_key.get(),
                "gemini_model": normalize_model(self.gemini_model.get()),
                "rewrite_presets": dict(self._presets),
                "hotkey_rewrite": self.hk_rw.get().strip().lower(),
            }
        )
        self.destroy()


class OcrPreviewDialog(tk.Toplevel):
    def __init__(self, parent, image, text: str, engine: str, on_ok, on_again, on_fix=None) -> None:
        super().__init__(parent)
        self.title("OCR preview")
        self.transient(parent)
        self.configure(bg=COLORS["bg"])
        self.geometry("520x420")
        center_on_screen(self, "520x420")
        self.on_ok = on_ok
        self.on_again = on_again
        self.on_fix = on_fix
        self._photo = None

        body = ttk.Frame(self, padding=8)
        body.pack(fill="both", expand=True)
        if image is not None:
            from PIL import ImageTk

            preview = image.copy()
            preview.thumbnail((480, 160))
            self._photo = ImageTk.PhotoImage(preview)
            tk.Label(body, image=self._photo, bg=COLORS["surface"]).pack(pady=(0, 6))
        ttk.Label(body, text=f"Engine: {engine}", style="Muted.TLabel").pack(anchor="w")
        self.box = tk.Text(body, wrap="word", height=10, relief="solid", bd=1)
        self.box.pack(fill="both", expand=True, pady=6)
        self.box.insert("1.0", text)
        btns = ttk.Frame(body)
        btns.pack(fill="x")
        ttk.Button(btns, text="Recapture", command=self._again).pack(side="left")
        ttk.Button(btns, text="Copy", command=self._copy).pack(side="left", padx=6)
        if on_fix:
            ttk.Button(btns, text="Fix text", command=lambda: on_fix(self)).pack(side="left", padx=6)
        ttk.Button(btns, text="Confirm", style="Accent.TButton", command=self._ok).pack(side="right")
        present_dialog(self, parent)

    def _copy(self) -> None:
        text = self.box.get("1.0", "end-1c")
        try:
            clipboard.set_text(text)
        except OSError:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update_idletasks()

    def _ok(self) -> None:
        text = self.box.get("1.0", "end-1c")
        self.destroy()
        self.on_ok(text)

    def _again(self) -> None:
        self.destroy()
        self.on_again()


class TranslateApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.cfg = load_config()
        self.busy = False
        self.capturing = False
        self._ignore_clipboard = ""
        self._last_clip = clipboard.get_text()
        self._hotkeys = hotkeys.HotkeyListener()
        self._closing = False
        self._history_items: list = []
        self._popup_after_translate = False
        self._speak_active = None
        self._undo_snapshot: tuple[str, str] | None = None
        self._force_translate_after_capture = False
        self._busy_popup = BusyPopup(root)

        root.title("Translate")
        root.minsize(980, 520)
        self._restore_window_geom()
        _apply_styles(root)

        self.from_var = tk.StringVar()
        self.to_var = tk.StringVar()
        self.always_on_top = tk.BooleanVar(value=bool(self.cfg.get("always_on_top")))
        self.ocr_and_translate = tk.BooleanVar(value=not bool(self.cfg.get("ocr_only")))
        preset = self.cfg.get("rewrite_preset", "fix_ocr")
        if preset not in all_preset_names(self.cfg):
            preset = "fix_ocr"
        self.rewrite_preset = tk.StringVar(value=preset)
        self.rewrite_preset.trace_add("write", self._persist_rewrite_preset)
        preset_tgt = self.cfg.get("rewrite_preset_target", "clearer")
        if preset_tgt not in all_preset_names(self.cfg):
            preset_tgt = "clearer" if "clearer" in all_preset_names(self.cfg) else preset
        self.rewrite_preset_target = tk.StringVar(value=preset_tgt)
        self.rewrite_preset_target.trace_add("write", self._persist_rewrite_preset_target)
        self.status_var = tk.StringVar(value="Ready")

        self._build_menu()
        self._build_toolbar()
        self._build_body()
        self._build_status()
        self._enable_drops()

        self.refresh_languages()
        self._set_combo(self.from_combo, self.from_var, self.cfg.get("from_lang", AUTO))
        self._set_combo(self.to_combo, self.to_var, self.cfg.get("to_lang", "en"))
        self._apply_on_top()
        self._apply_theme()
        self.reload_history()

        root.bind("<Control-Return>", self._ctrl_enter)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.apply_services()
        self.root.after(600, self._poll_clipboard)
        if self.cfg.get("ocr_only"):
            self.set_status("Snip → Original only (" + str(self.cfg.get("ocr_engine", "winocr")) + ")")
        self._maybe_first_run()
        if self.cfg.get("start_minimized"):
            self.root.after(0, self._apply_start_minimized)

    def _apply_start_minimized(self) -> None:
        if self.cfg.get("tray_enabled"):
            self.root.withdraw()
            self.set_status("Started minimized to tray")
        else:
            self.root.iconify()
            self.set_status("Started minimized")

    def _build_menu(self) -> None:
        menu = tk.Menu(self.root)
        self.root.config(menu=menu)
        self._root_menu = menu

        file_m = tk.Menu(menu, tearoff=0)
        file_m.add_command(label="Save Original…", command=lambda: self.save_pane("source"), underline=5)
        file_m.add_command(label="Save Translation…", command=lambda: self.save_pane("target"), underline=5)
        file_m.add_separator()
        file_m.add_command(label="Quit", command=self.quit_app, accelerator="Alt+F4", underline=0)
        menu.add_cascade(label="File", menu=file_m, underline=0)

        edit_m = tk.Menu(menu, tearoff=0)
        edit_m.add_command(label="Translate", command=self.do_translate, accelerator="Ctrl+Enter", underline=0)
        edit_m.add_command(label="Undo", command=self.undo_last, underline=0)
        edit_m.add_separator()
        edit_m.add_command(label="Paste into Original", command=self.paste_source, underline=0)
        edit_m.add_command(label="Swap panes", command=self.swap_pane_contents, underline=0)
        edit_m.add_command(label="Clear all", command=self.clear_both_panes, underline=0)
        edit_m.add_command(label="Copy pair", command=self.copy_pipeline, underline=0)
        menu.add_cascade(label="Edit", menu=edit_m, underline=0)

        tools_m = tk.Menu(menu, tearoff=0)
        tools_m.add_command(label="Capture OCR", command=self.start_capture, underline=0)
        tools_m.add_command(label="Translate file…", command=self.translate_file, underline=10)
        tools_m.add_command(
            label="Rewrite pane", command=self.hotkey_rewrite, accelerator="Ctrl+Shift+W", underline=0
        )
        menu.add_cascade(label="Tools", menu=tools_m, underline=0)

        menu.add_command(label="Languages…", command=self.open_languages, underline=0)
        menu.add_command(label="OCR engines…", command=self.open_ocr_engines, underline=0)
        menu.add_command(label="Rewrite prompts…", command=self.open_rewrite_presets, underline=0)
        menu.add_command(label="Options…", command=self.open_settings, underline=2)

        self._menu_cascades = (file_m, edit_m, tools_m)
        self._menu_commands = {
            "l": self.open_languages,
            "o": self.open_ocr_engines,
            "r": self.open_rewrite_presets,
            "p": self.open_settings,
        }
        self.root.bind_all("<Alt-KeyPress>", self._alt_menu_key, add="+")

    def _alt_menu_key(self, event) -> str | None:
        if not (event.state & 0x20000 or event.state & 0x8):
            return None
        key = (event.keysym or "").lower()
        if key == "f":
            self._post_menu_cascade(0)
            return "break"
        if key == "e":
            self._post_menu_cascade(1)
            return "break"
        if key == "t":
            self._post_menu_cascade(2)
            return "break"
        cmd = self._menu_commands.get(key)
        if cmd:
            cmd()
            return "break"
        return None

    def _post_menu_cascade(self, index: int) -> None:
        submenu = self._menu_cascades[index]
        menu = self._root_menu
        try:
            x, y, _w, h = menu.bbox(index)
            submenu.post(menu.winfo_rootx() + x, menu.winfo_rooty() + y + h)
        except tk.TclError:
            submenu.post(self.root.winfo_rootx() + index * 48, self.root.winfo_rooty() + 24)

    def _toolbar_vsep(self, parent: ttk.Frame) -> None:
        box = ttk.Frame(parent)
        box.pack(side="left", fill="y", padx=5, pady=1)
        ttk.Separator(box, orient="vertical").pack(fill="y", expand=True)

    def _build_toolbar(self) -> None:
        outer = ttk.Frame(self.root, padding=(6, 4, 6, 2))
        outer.pack(fill="x")

        lang = ttk.Frame(outer)
        lang.pack(fill="x", pady=(0, 4))
        ttk.Label(lang, text="From").pack(side="left")
        self.from_combo = ttk.Combobox(lang, textvariable=self.from_var, state="readonly", width=12)
        self.from_combo.pack(side="left", padx=(4, 4))
        swap_btn = ttk.Button(lang, text="⇄", command=self.swap_langs, width=2)
        swap_btn.pack(side="left")
        _tooltip(swap_btn, "Swap languages")
        ttk.Label(lang, text="To").pack(side="left", padx=(8, 0))
        self.to_combo = ttk.Combobox(lang, textvariable=self.to_var, state="readonly", width=12)
        self.to_combo.pack(side="left", padx=(4, 0))

        self._toolbar_vsep(lang)

        primary = ttk.Frame(lang)
        primary.pack(side="left", padx=(2, 0))
        ttk.Button(primary, text="Translate", style="Accent.TButton", command=self.do_translate).pack(
            side="left", padx=(0, 6)
        )
        ocr_btn = ttk.Button(primary, text="OCR", command=self.start_capture)
        ocr_btn.pack(side="left", padx=(0, 4))
        _tooltip(ocr_btn, "Capture a screen region for OCR")
        file_btn = ttk.Button(primary, text="File", command=self.translate_file)
        file_btn.pack(side="left")
        _tooltip(file_btn, "Translate a PDF or DOCX")

        actions = ttk.Frame(outer)
        actions.pack(fill="x")

        input_grp = ttk.Frame(actions)
        input_grp.pack(side="left")
        paste_btn = ttk.Button(input_grp, text="Paste", command=self.paste_source)
        paste_btn.pack(side="left")
        _tooltip(
            paste_btn,
            "Paste clipboard into Original. Keeps bold, italic, underline, and color if the source copied HTML.",
        )

        self._toolbar_vsep(actions)

        edit_grp = ttk.Frame(actions)
        edit_grp.pack(side="left")
        swap_panes_btn = ttk.Button(edit_grp, text="Swap", command=self.swap_pane_contents)
        swap_panes_btn.pack(side="left")
        _tooltip(swap_panes_btn, "Swap Original and Translation")
        clear_btn = ttk.Button(edit_grp, text="Clear", command=self.clear_both_panes)
        clear_btn.pack(side="left", padx=(4, 0))
        _tooltip(clear_btn, "Clear both panes")
        copy_btn = ttk.Button(edit_grp, text="Copy", command=self.copy_pipeline)
        copy_btn.pack(side="left", padx=(4, 0))
        _tooltip(copy_btn, "Copy Original + Translation")
        ttk.Button(edit_grp, text="Undo", command=self.undo_last).pack(side="left", padx=(4, 0))

        ttk.Frame(actions).pack(side="left", fill="x", expand=True)

        _OCR_TOOLTIP = (
            "When checked: after OCR, also run Translate. "
            "When unchecked: snip fills Original only — translate manually later."
        )
        opts_grp = ttk.Frame(actions)
        opts_grp.pack(side="right")
        self.ocr_translate_cb = ttk.Checkbutton(
            opts_grp,
            text="OCR+Trans",
            variable=self.ocr_and_translate,
            command=self._persist_ocr_only,
        )
        self.ocr_translate_cb.pack(side="left")
        _tooltip(self.ocr_translate_cb, _OCR_TOOLTIP)
        ttk.Checkbutton(opts_grp, text="On top", variable=self.always_on_top, command=self._apply_on_top).pack(
            side="left", padx=(10, 0)
        )
        ttk.Button(opts_grp, text="?", command=self.show_about, style="Help.TButton").pack(side="left", padx=(8, 0))

    def _pane_header(self, parent: ttk.Frame, kind: str) -> ttk.Frame:
        """Two-row header for Original or Translation pane."""
        outer = ttk.Frame(parent)
        is_source = kind == "source"
        title = "Original" if is_source else "Translation"

        title_row = ttk.Frame(outer)
        title_row.pack(fill="x")
        ttk.Label(title_row, text=title, font=("Segoe UI", 9, "bold")).pack(side="left")

        rewrite_row = ttk.Frame(title_row)
        rewrite_row.pack(side="right")
        if is_source:
            self.rewrite_btn = ttk.Button(rewrite_row, text="Rewrite", command=self.do_rewrite)
            prompts_btn = ttk.Button(rewrite_row, text="…", width=2, command=self.open_rewrite_presets)
            prompts_btn.pack(side="right", padx=(2, 0))
            _tooltip(prompts_btn, "Manage rewrite prompts")
            self.rewrite_preset_cb = ttk.Combobox(
                rewrite_row,
                textvariable=self.rewrite_preset,
                values=all_preset_names(self.cfg),
                state="readonly",
                width=9,
            )
            _tooltip(self.rewrite_preset_cb, "Rewrite instruction preset (system prompt for Gemini/Ollama)")
        else:
            self.tgt_rewrite_btn = ttk.Button(rewrite_row, text="Rewrite", command=self.do_rewrite_target)
            self.tgt_preset_cb = ttk.Combobox(
                rewrite_row,
                textvariable=self.rewrite_preset_target,
                values=all_preset_names(self.cfg),
                state="readonly",
                width=7,
            )
            _tooltip(self.tgt_preset_cb, "Rewrite preset for Translation pane")
        preset_cb = self.rewrite_preset_cb if is_source else self.tgt_preset_cb
        rewrite_btn = self.rewrite_btn if is_source else self.tgt_rewrite_btn
        preset_cb.pack(side="right", padx=(4, 0))
        rewrite_btn.pack(side="right")

        actions_row = ttk.Frame(outer)
        actions_row.pack(fill="x", pady=(2, 0))

        if is_source:
            fmt = ttk.Frame(actions_row)
            fmt.pack(side="left")
            ttk.Button(fmt, text="B", width=2, command=lambda: richtext.toggle_tag(self.source, "bold")).pack(side="left")
            ttk.Button(fmt, text="I", width=2, command=lambda: richtext.toggle_tag(self.source, "italic")).pack(
                side="left", padx=(2, 0)
            )
            ttk.Button(fmt, text="U", width=2, command=lambda: richtext.toggle_tag(self.source, "underline")).pack(
                side="left", padx=(2, 0)
            )

        actions_right = ttk.Frame(actions_row)
        actions_right.pack(side="right")
        copy_cmd = self.copy_source if is_source else self.copy_target
        clear_cmd = self.clear_source if is_source else self.clear_target
        ttk.Button(actions_right, text="Copy", command=copy_cmd).pack(side="left")
        save_cmd = (lambda: self.save_pane("source")) if is_source else (lambda: self.save_pane("target"))
        ttk.Button(actions_right, text="Save", command=save_cmd).pack(side="left", padx=(6, 0))
        ttk.Button(actions_right, text="Clear", command=clear_cmd).pack(side="left", padx=(6, 0))
        if is_source:
            speak_cmd = lambda: self.speak_widget(self.source)
        else:
            speak_cmd = lambda: self.speak_widget(self.target)
        speak_btn = ttk.Button(actions_right, text="Speak", command=speak_cmd)
        speak_btn.pack(side="left", padx=(8, 0))
        stop_btn = ttk.Button(actions_right, text="Stop", command=self.stop_speak)
        if is_source:
            self.src_speak = speak_btn
            self.src_stop = stop_btn
        else:
            self.tgt_speak = speak_btn
            self.tgt_stop = stop_btn

        return outer

    def _build_body(self) -> None:
        paned = ttk.Panedwindow(self.root, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=6, pady=(4, 0))
        self._paned = paned

        left = ttk.Frame(paned)
        right = ttk.Frame(paned)
        paned.add(left, weight=3)
        paned.add(right, weight=1)
        try:
            paned.pane(right, minsize=360)
        except tk.TclError:
            pass

        left.columnconfigure(0, weight=1)
        left.columnconfigure(1, weight=1)
        left.rowconfigure(1, weight=1)

        orig = self._pane_header(left, "source")
        orig.grid(row=0, column=0, sticky="ew")
        trans = self._pane_header(left, "target")
        trans.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        self._sync_rewrite_controls()

        self.source = tk.Text(
            left, wrap="word", relief="flat", bd=0, padx=6, pady=6, undo=True, highlightthickness=2
        )
        self.target = tk.Text(
            left, wrap="word", relief="flat", bd=0, padx=6, pady=6, undo=True, highlightthickness=2
        )
        richtext.configure_tags(self.source, 10)
        richtext.configure_tags(self.target, 10)
        self.source.grid(row=1, column=0, sticky="nsew", padx=(0, 4))
        self.target.grid(row=1, column=1, sticky="nsew", padx=(4, 0))
        self.source.bind("<Control-Return>", self._ctrl_enter)
        self.target.bind("<Control-Return>", self._ctrl_enter)
        self.source.bind("<Control-b>", lambda e: (richtext.toggle_tag(self.source, "bold"), "break")[-1])
        self.source.bind("<Control-i>", lambda e: (richtext.toggle_tag(self.source, "italic"), "break")[-1])
        self.source.bind("<Control-u>", lambda e: (richtext.toggle_tag(self.source, "underline"), "break")[-1])
        self.source.bind("<FocusIn>", lambda _e: self._highlight_pane(self.source))
        self.target.bind("<FocusIn>", lambda _e: self._highlight_pane(self.target))
        self.source.bind("<Tab>", self._pane_tab)
        self.target.bind("<Tab>", self._pane_tab)
        self.source.bind("<Shift-Tab>", self._pane_tab)
        self.target.bind("<Shift-Tab>", self._pane_tab)
        self._highlight_pane(self.source)

        head = ttk.Frame(right)
        head.pack(fill="x")
        ttk.Label(head, text="History", style="Muted.TLabel").pack(side="left")
        btns = ttk.Frame(head)
        btns.pack(side="right")
        ttk.Button(btns, text="Clear", command=self.clear_history, width=5).pack(side="left")
        ttk.Button(btns, text="Pin", command=self.pin_history, width=4).pack(side="left", padx=(2, 0))
        self.hist_filter = tk.StringVar()
        self.hist_filter.trace_add("write", lambda *_: self._fill_history(self._history_items))
        ttk.Entry(right, textvariable=self.hist_filter).pack(fill="x", pady=(2, 4))
        self.history = tk.Listbox(right, font=("Segoe UI", 8), activestyle="none", width=44, selectmode=tk.EXTENDED)
        self.history.pack(fill="both", expand=True)
        self.history.bind("<<ListboxSelect>>", self._restore_history)
        self.root.after(80, self._place_sash)

    def _geom_has_pos(self, geom: str) -> bool:
        tail = geom.lower().split("x", 1)[-1]
        return any(ch in "+-" and i > 0 for i, ch in enumerate(tail))

    def _restore_window_geom(self) -> None:
        geom = str(self.cfg.get("window_geom") or "").strip()
        if geom and "x" in geom.lower():
            try:
                self.root.geometry(geom)
                if self._geom_has_pos(geom):
                    return
                w, h = geom.lower().split("x", 1)
                h = "".join(ch for ch in h if ch.isdigit())
                center_on_screen(self.root, f"{w}x{h}")
                return
            except (tk.TclError, ValueError, IndexError):
                pass
        self.root.geometry(DEFAULT_GEOM)
        center_on_screen(self.root, DEFAULT_GEOM)

    def _persist_layout(self) -> None:
        try:
            self.cfg["window_geom"] = self.root.geometry()
            self.cfg["sash"] = int(self._paned.sashpos(0))
        except (tk.TclError, TypeError, ValueError, AttributeError):
            pass

    def _place_sash(self) -> None:
        try:
            width = max(self.root.winfo_width(), 980)
            default_pos = max(520, width - SIDEBAR_PX)
            saved = self.cfg.get("sash")
            if saved:
                pos = int(saved)
                if width - pos >= 360:
                    self._paned.sashpos(0, max(200, min(pos, width - 180)))
                    return
            self._paned.sashpos(0, default_pos)
        except (tk.TclError, TypeError, ValueError):
            pass

    def _ctrl_enter(self, _event=None):
        self.do_translate()
        return "break"

    def _enable_drops(self) -> None:
        from tkinterdnd2 import CF_HDROP, CF_TEXT, CF_UNICODETEXT, DND_FILES, DND_TEXT

        def on_drop(event, widget):
            data = event.data if event.data is not None else ""
            try:
                items = list(self.root.tk.splitlist(data)) if data else []
            except tk.TclError:
                items = [data] if data else []
            paths, text = parse_drop_data(data, items)
            if paths:
                self._drop_paths(widget, paths)
            elif str(text).strip():
                self._drop_done(widget, text, "", "")

        for w in (self.source, self.target):
            w.drop_target_register(DND_FILES, DND_TEXT, CF_HDROP, CF_UNICODETEXT, CF_TEXT)
            w.dnd_bind("<<Drop>>", lambda e, widget=w: on_drop(e, widget))

    def _drop_paths(self, widget, paths: list[str]) -> None:
        self.set_busy_progress(True, "Opening dropped file…")

        def work():
            err = ""
            html = ""
            parts: list[str] = []
            try:
                for path in paths:
                    plain, markup = self._text_from_path(path)
                    if markup and len(paths) == 1:
                        html = markup
                    if plain:
                        parts.append(plain)
            except Exception as exc:
                err = str(exc)
            self.dispatch(lambda: self._drop_done(widget, "\n\n".join(parts), html, err))

        threading.Thread(target=work, daemon=True).start()

    def _text_from_path(self, path: str) -> tuple[str, str]:
        p = Path(path)
        suf = p.suffix.lower()
        if suf in {".html", ".htm"}:
            raw = p.read_text(encoding="utf-8", errors="replace")
            return richtext.strip_html(raw), raw
        if suf in {".txt", ".md", ".csv", ".log", ".json", ".xml"}:
            return p.read_text(encoding="utf-8", errors="replace"), ""
        if suf == ".pdf":
            chunks: list[str] = []
            lang = self._from_code()
            if lang == AUTO:
                lang = "auto"
            for kind, payload in documents.pdf_units(p):
                if kind == "text":
                    chunks.append(str(payload))
                    continue
                try:
                    text, _eng = ocr.recognize(payload, lang, engine=self.cfg.get("ocr_engine", "winocr"))
                except Exception:
                    text = ""
                if text:
                    chunks.append(text)
            return "\n\n".join(chunks), ""
        if suf == ".docx":
            _root, paras, _others = documents.load_docx(p)
            lines = [documents.paragraph_text(para) for para in paras]
            return "\n".join(line for line in lines if line.strip()), ""
        if suf in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}:
            from PIL import Image

            lang = self._from_code()
            if lang == AUTO:
                lang = "auto"
            text, _eng = ocr.recognize(Image.open(p), lang, engine=self.cfg.get("ocr_engine", "winocr"))
            return text, ""
        return p.read_text(encoding="utf-8", errors="replace"), ""

    def _drop_done(self, widget, text: str, html: str, err: str) -> None:
        self.set_busy_progress(False)
        if err:
            self.set_status(f"Drop: {err}")
            return
        if not (text or html).strip():
            self.set_status("Dropped file had no text")
            return
        if html.strip():
            if widget.get("1.0", "end-1c").strip():
                widget.insert("end", "\n" + text)
            else:
                richtext.html_to_widget(widget, html)
        elif widget.get("1.0", "end-1c").strip():
            widget.insert("end", "\n" + text)
        else:
            widget.delete("1.0", "end")
            widget.insert("1.0", text)
        where = "Original" if widget is self.source else "Translation"
        self.set_status(f"Dropped into {where}")

    def _build_status(self) -> None:
        bar = ttk.Frame(self.root, padding=(6, 2, 6, 4))
        bar.pack(fill="x")
        ttk.Label(bar, textvariable=self.status_var, style="Status.TLabel").pack(side="left", fill="x", expand=True)
        self.folder_btn = ttk.Button(bar, text="Folder", command=self.open_project_folder, width=7)
        self.folder_btn.pack(side="right")
        _tooltip(self.folder_btn, "Open this project folder in Explorer")

    def show_about(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title("About")
        dlg.configure(bg=COLORS["bg"])
        dlg.geometry("420x260")
        center_on_screen(dlg, "420x260")
        card = tk.Frame(dlg, bg=COLORS["surface"], padx=14, pady=14)
        card.pack(fill="both", expand=True, padx=10, pady=10)
        tk.Label(card, text=APP_INFO["name"], bg=COLORS["surface"], fg=COLORS["heading"], font=("Segoe UI", 12, "bold")).pack(
            anchor="w"
        )
        _make_link(card, APP_INFO["email"], f"mailto:{APP_INFO['email']}", COLORS["surface"]).pack(anchor="w", pady=(6, 0))
        _make_link(card, APP_INFO["github"], APP_INFO["github"], COLORS["surface"]).pack(anchor="w", pady=(4, 0))
        tk.Label(
            card,
            text=f"Version {__version__}",
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(4, 0))
        ttk.Separator(card, orient="horizontal").pack(fill="x", pady=10)
        tk.Label(
            card,
            text=APP_INFO["description"],
            bg=COLORS["surface"],
            fg=COLORS["text"],
            wraplength=360,
            justify="left",
            font=("Segoe UI", 9),
        ).pack(anchor="w")
        ttk.Button(card, text="Close", style="Accent.TButton", command=dlg.destroy).pack(anchor="e", pady=(12, 0))
        present_dialog(dlg, self.root)

    def refresh_languages(self) -> None:
        prev_from = self._from_code() if getattr(self, "_from_map", None) else None
        prev_to = self._to_code() if getattr(self, "_to_map", None) else None
        choices = _lang_choices()
        labels = [label for _, label in choices]
        self._from_map = {label: code for code, label in choices}
        self.from_combo["values"] = labels
        to_labels = [label for code, label in choices if code != AUTO]
        self.to_combo["values"] = to_labels
        self._to_map = {label: code for code, label in choices if code != AUTO}
        if prev_from:
            self._set_combo(self.from_combo, self.from_var, prev_from)
        if prev_to:
            self._set_combo(self.to_combo, self.to_var, prev_to)

    def _set_combo(self, combo, var, code: str) -> None:
        label = _choice_label(code)
        values = list(combo["values"])
        if label not in values and values:
            label = values[0]
        var.set(label)
        combo.set(label)

    def _from_code(self) -> str:
        return self._from_map.get(self.from_var.get(), AUTO)

    def _to_code(self) -> str:
        return self._to_map.get(self.to_var.get(), "en")

    def _apply_on_top(self) -> None:
        self.root.attributes("-topmost", bool(self.always_on_top.get()))
        self.cfg["always_on_top"] = bool(self.always_on_top.get())
        save_config(self.cfg)

    def _pane_tab(self, _event=None):
        other = self.target if self.root.focus_get() is self.source else self.source
        other.focus_set()
        return "break"

    def _highlight_pane(self, widget: tk.Text) -> None:
        self._focused_pane = widget
        accent = COLORS["accent"]
        border = COLORS["border"]
        for w in (self.source, self.target):
            color = accent if w is widget else border
            w.configure(
                highlightthickness=2,
                highlightbackground=color,
                highlightcolor=color,
            )

    def _push_undo(self) -> None:
        self._undo_snapshot = (
            richtext.widget_to_html(self.source),
            richtext.widget_to_html(self.target),
        )

    def undo_last(self) -> None:
        if not self._undo_snapshot:
            self.set_status("Nothing to undo")
            return
        src, tgt = self._undo_snapshot
        self._undo_snapshot = None
        if "<" in src:
            richtext.html_to_widget(self.source, src)
        else:
            self.set_source(src)
        if "<" in tgt:
            richtext.html_to_widget(self.target, tgt)
        else:
            self.set_target(tgt)
        self.set_status("Undone last change")

    def clear_source(self) -> None:
        self._push_undo()
        self.set_source("")

    def clear_target(self) -> None:
        self._push_undo()
        self.set_target("")

    def clear_both_panes(self) -> None:
        self._push_undo()
        self.set_source("")
        self.set_target("")

    def swap_pane_contents(self) -> None:
        self._push_undo()
        src_html, tgt_html = richtext.widget_to_html(self.source), richtext.widget_to_html(self.target)
        self.set_source("", html=tgt_html)
        self.set_target("", html=src_html)
        self.set_status("Swapped Original and Translation")

    def copy_pipeline(self) -> None:
        src = self.source.get("1.0", "end-1c").strip()
        tgt = self.target.get("1.0", "end-1c").strip()
        if not src and not tgt:
            self.set_status("Nothing to copy")
            return
        text = f"--- Original ---\n{src}\n\n--- Translation ---\n{tgt}"
        try:
            clipboard.set_text(text)
        except OSError:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update_idletasks()
        self.set_status("Copied Original + Translation")

    def hotkey_rewrite(self) -> None:
        focus = self.root.focus_get()
        if focus is self.target:
            self.do_rewrite(widget=self.target)
        else:
            self.do_rewrite()

    def _maybe_first_run(self) -> None:
        if self.cfg.get("setup_done"):
            return

        def done() -> None:
            self.cfg["setup_done"] = True
            save_config(self.cfg)

        dlg = tk.Toplevel(self.root)
        dlg.title("Welcome")
        dlg.transient(self.root)
        dlg.geometry("440x220")
        center_on_screen(dlg, "440x220")
        body = ttk.Frame(dlg, padding=12)
        body.pack(fill="both", expand=True)
        ttk.Label(
            body,
            text="Quick setup:\n"
            "1. Languages → install your pairs (e.g. el↔en)\n"
            "2. Options → Rewrite → Gemini API key (optional)\n"
            "3. Actions row: OCR & Translate off = snip to Original only",
            justify="left",
        ).pack(anchor="w")
        row = ttk.Frame(body)
        row.pack(fill="x", pady=(12, 0))
        ttk.Button(row, text="Languages…", command=lambda: (dlg.destroy(), self.open_languages())).pack(side="left")
        ttk.Button(row, text="Options…", command=lambda: (dlg.destroy(), self.open_settings())).pack(side="left", padx=6)
        ttk.Button(row, text="Got it", style="Accent.TButton", command=lambda: (done(), dlg.destroy())).pack(side="right")
        present_dialog(dlg, self.root)

    def _persist_ocr_only(self) -> None:
        self.cfg["ocr_only"] = not bool(self.ocr_and_translate.get())
        save_config(self.cfg)
        eng = str(self.cfg.get("ocr_engine", "winocr"))
        if self.cfg["ocr_only"]:
            self.set_status(f"Snip → Original only ({eng})")
        else:
            self.set_status(f"OCR & Translate on snip ({eng})")

    def _toggle_flag(self, key: str) -> None:
        if key == "ocr_only":
            self.ocr_and_translate.set(not self.ocr_and_translate.get())
            self._persist_ocr_only()
            return
        self.cfg[key] = not bool(self.cfg.get(key))
        save_config(self.cfg)

    def set_status(self, text: str) -> None:
        self.status_var.set(text)

    def set_busy_progress(self, busy: bool, msg: str | None = None) -> None:
        self.set_progress(pulse=busy, done=not busy, msg=msg)

    def set_progress(
        self, *, pulse: bool = False, done: bool = False, current: int = 0, total: int = 0, msg: str | None = None
    ) -> None:
        if msg is not None:
            self.set_status(msg)
        if done:
            self._busy_popup.close()
            return
        self._busy_popup.show(msg, pulse=pulse, current=current, total=total)

    def _apply_theme(self) -> None:
        COLORS.clear()
        COLORS.update(DARK if self.cfg.get("dark_theme") else LIGHT)
        _apply_styles(self.root)
        size = int(self.cfg.get("font_size") or 10)
        fg, bg = COLORS["text"], COLORS["surface"]
        for w in (self.source, self.target):
            richtext.configure_tags(w, size, fg=fg, bg=bg)
        self.history.configure(bg=bg, fg=fg, highlightbackground=COLORS["border"])
        if getattr(self, "source", None):
            self._highlight_pane(self._focused_pane or self.source)

    def _refresh_preset_combobox(self) -> None:
        names = all_preset_names(self.cfg)
        self.rewrite_preset_cb["values"] = names
        self.tgt_preset_cb["values"] = names
        if self.rewrite_preset.get() not in names:
            self.rewrite_preset.set(names[0] if names else "fix_ocr")
        if self.rewrite_preset_target.get() not in names:
            self.rewrite_preset_target.set(
                "clearer" if "clearer" in names else (names[0] if names else "fix_ocr")
            )

    def _persist_rewrite_preset_target(self, *_args) -> None:
        preset = self.rewrite_preset_target.get()
        if preset in all_preset_names(self.cfg):
            self.cfg["rewrite_preset_target"] = preset
            save_config(self.cfg)

    def _sync_rewrite_controls(self) -> None:
        err = rewrite_ready(self.cfg)
        state = ["disabled"] if err else ["!disabled"]
        self.rewrite_btn.state(state)
        self.tgt_rewrite_btn.state(state)

    def _save_settings(self, cfg: dict) -> None:
        self.cfg.update(cfg)
        save_config(self.cfg)
        self.ocr_and_translate.set(not bool(self.cfg.get("ocr_only")))
        self._refresh_preset_combobox()
        self._sync_rewrite_controls()
        self.apply_services()
        self._apply_theme()
        self.set_status(
            "Snip → Original only (" + str(self.cfg.get("ocr_engine", "winocr")) + ")"
            if self.cfg.get("ocr_only")
            else "Options saved"
        )

    def source_text(self) -> str:
        return self.source.get("1.0", "end-1c")

    def set_source(self, text: str, html: str | None = None) -> None:
        if html:
            richtext.html_to_widget(self.source, html)
        else:
            self.source.delete("1.0", "end")
            self.source.insert("1.0", text)

    def set_target(self, text: str, html: str | None = None) -> None:
        if html:
            richtext.html_to_widget(self.target, html)
        else:
            self.target.delete("1.0", "end")
            self.target.insert("1.0", text)

    def dispatch(self, fn) -> None:
        self.root.after(0, fn)

    def _hotkey_bindings(self) -> dict[str, Callable]:
        bindings: dict[str, Callable] = {}

        def add(combo: str, fn: Callable | None) -> None:
            if fn is None:
                return
            key = (combo or "").strip().lower()
            if key:
                bindings[key] = fn

        add(self.cfg.get("hotkey_capture", "ctrl+shift+o"), self.start_capture)
        add(self.cfg.get("hotkey_capture_translate", "ctrl+shift+alt+o"), self.capture_and_translate)
        add(self.cfg.get("hotkey_replace", "ctrl+shift+r"), self.replace_selection)
        add(self.cfg.get("hotkey_rewrite_selection", "ctrl+shift+alt+r"), self.rewrite_selection)
        add(self.cfg.get("hotkey_show", "ctrl+shift+a"), self.show_window)
        add(self.cfg.get("hotkey_rewrite", "ctrl+shift+w"), self.hotkey_rewrite)
        return bindings

    def apply_services(self) -> None:
        if self.cfg.get("tray_enabled"):
            tray.start(
                on_show=self.show_window,
                on_capture=self.start_capture,
                on_replace=self.replace_selection,
                on_quit=self.quit_app,
                dispatch=self.dispatch,
                get_ocr_only=lambda: bool(self.cfg.get("ocr_only")),
                get_ocr_copy=lambda: bool(self.cfg.get("ocr_copy")),
                get_watch=lambda: bool(self.cfg.get("clipboard_watch")),
                on_toggle_ocr_only=lambda: self._toggle_flag("ocr_only"),
                on_toggle_ocr_copy=lambda: self._toggle_flag("ocr_copy"),
                on_toggle_watch=lambda: self._toggle_flag("clipboard_watch"),
            )
        else:
            tray.stop()
        self._hotkeys.stop()
        if self.cfg.get("hotkeys_enabled"):
            combos = self._hotkey_bindings()
            errs = self._hotkeys.start(combos, self.dispatch)
            if errs:
                msg = "Hotkeys: " + "; ".join(errs)
                self.set_status(msg)
                print(msg, flush=True)
                if self._hotkeys.registered_count() == 0 and combos:
                    hint = msg + "\n\nAnother app may be using the same combos — try Options → Hotkeys."
                    self.root.after(200, lambda h=hint: messagebox.showwarning("Hotkeys unavailable", h, parent=self.root))
            elif combos and self._hotkeys.registered_count() == 0:
                self.set_status("Hotkeys: none registered — check Options → Hotkeys")

    def _report_hotkeys(self) -> None:
        errs = self._hotkeys.errors()
        if errs:
            self.set_status("Hotkeys: " + "; ".join(errs))

    def show_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def open_languages(self) -> None:
        LanguagesDialog(self.root, on_changed=self.refresh_languages)

    def open_ocr_engines(self) -> None:
        OcrEnginesDialog(self.root, self.cfg, on_save=self._save_settings, on_busy=self.set_busy_progress)

    def open_rewrite_presets(self) -> None:
        def on_apply(presets: dict) -> None:
            self.cfg["rewrite_presets"] = presets
            save_config(self.cfg)
            self._refresh_preset_combobox()
            self.set_status("Rewrite prompts saved")

        RewritePresetsDialog(
            self.root,
            effective_presets(self.cfg.get("rewrite_presets")),
            on_apply=on_apply,
            colors=COLORS,
        )

    def open_settings(self) -> None:
        SettingsDialog(self.root, self.cfg, on_save=self._save_settings, on_ocr=self.open_ocr_engines)

    def swap_langs(self) -> None:
        src_html, dst_html = richtext.widget_to_html(self.source), richtext.widget_to_html(self.target)
        from_code, to_code = self._from_code(), self._to_code()
        if from_code == AUTO:
            from_code = detect_lang(self.source_text())
        self._set_combo(self.from_combo, self.from_var, to_code)
        self._set_combo(self.to_combo, self.to_var, from_code if from_code != AUTO else "en")
        self.set_source("", html=dst_html)
        self.set_target("", html=src_html)

    def _clipboard_get_plain(self) -> str:
        text = clipboard.get_text()
        if text:
            return text
        try:
            return self.root.clipboard_get()
        except tk.TclError:
            return ""

    def paste_source(self) -> None:
        payload = clipboard.get_html()
        if payload:
            frag = richtext.extract_cf_html_fragment(payload)
            if frag.strip():
                richtext.html_to_widget(self.source, frag)
                self.set_status("Pasted")
                return
        text = self._clipboard_get_plain()
        if not text:
            self.set_status("Clipboard is empty")
            return
        self.set_source(text)
        self.set_status("Pasted")

    def copy_target(self) -> None:
        plain = self.target.get("1.0", "end-1c")
        if not plain.strip():
            self.set_status("Nothing to copy")
            return
        markup = richtext.widget_to_html(self.target)
        try:
            clipboard.set_content(plain, html=markup if "<" in markup else None)
        except OSError:
            self.root.clipboard_clear()
            self.root.clipboard_append(plain)
            self.root.update_idletasks()
        self._ignore_clipboard = plain
        self.set_status("Copied translation")

    def save_pane(self, which: str) -> None:
        widget = self.source if which == "source" else self.target
        text = widget.get("1.0", "end-1c")
        if not text.strip():
            self.set_status("Nothing to save")
            return
        path = filedialog.asksaveasfilename(
            title="Save Original" if which == "source" else "Save Translation",
            defaultextension=".txt",
            filetypes=[("Text", "*.txt"), ("All files", "*.*")],
        )
        if not path:
            return
        Path(path).write_text(text, encoding="utf-8")
        self.set_status(f"Wrote {path}")

    def copy_source(self) -> None:
        plain = self.source.get("1.0", "end-1c")
        if not plain.strip():
            self.set_status("Nothing to copy")
            return
        markup = richtext.widget_to_html(self.source)
        try:
            clipboard.set_content(plain, html=markup if "<" in markup else None)
        except OSError:
            self.root.clipboard_clear()
            self.root.clipboard_append(plain)
            self.root.update_idletasks()
        self._ignore_clipboard = plain
        self.set_status("Copied original")

    def speak_widget(self, widget) -> None:
        if self._speak_active is widget and speak.paused():
            speak.resume()
            self._sync_speak_buttons()
            self.set_status("Speaking…")
            return
        if self._speak_active is widget and speak.playing():
            speak.pause()
            self._sync_speak_buttons()
            self.set_status("Paused")
            return
        text = widget.get("1.0", "end-1c")
        if not text.strip():
            self.set_status("Nothing to speak")
            return
        self._speak_active = widget
        speak.speak(text, on_done=lambda: self.dispatch(self._speak_finished))
        self._sync_speak_buttons()
        self.set_status("Speaking…")

    def stop_speak(self) -> None:
        speak.stop()
        self._speak_finished()

    def _speak_finished(self) -> None:
        self._speak_active = None
        self._sync_speak_buttons()
        if not self.busy:
            self.set_status("Ready")

    def _sync_speak_buttons(self) -> None:
        active = speak.playing() or speak.paused()
        for w, btn, stop in (
            (self.source, self.src_speak, self.src_stop),
            (self.target, self.tgt_speak, self.tgt_stop),
        ):
            mine = active and self._speak_active is w
            if mine:
                btn.configure(text="Resume" if speak.paused() else "Pause")
                if not stop.winfo_ismapped():
                    stop.pack(side="left", padx=(2, 0), after=btn)
            else:
                btn.configure(text="Speak")
                stop.pack_forget()

    def translate_clipboard(self) -> None:
        if self.busy:
            return
        text = clipboard.copy_selection()
        if not text.strip():
            self.set_status("Nothing to copy")
            return
        self.set_status("Translating selection…")
        self.set_busy_progress(True)
        from_code, to_code = self._from_code(), self._to_code()
        cfg = dict(self.cfg)

        def work():
            result = translate_text(
                text,
                from_code,
                to_code,
                online_fallback=bool(cfg.get("online_fallback")),
                fallback_url=cfg.get("fallback_url", ""),
                fallback_api_key=cfg.get("fallback_api_key", ""),
                glossary=list(cfg.get("glossary") or []),
            )
            if result.engine != "error" and result.text:
                try:
                    clipboard.set_text(result.text)
                except OSError:
                    pass
            self.dispatch(lambda: self._clipboard_done(result))

        threading.Thread(target=work, daemon=True).start()

    def _clipboard_done(self, result) -> None:
        self.set_busy_progress(False)
        if result.engine == "error":
            self.set_status(result.error or "translate failed")
            return
        self._ignore_clipboard = result.text
        self.set_status(f"Translation on clipboard ({ENGINE_LABEL.get(result.engine, result.engine)})")

    def replace_selection(self) -> None:
        # ponytail: simulated Ctrl+C / translate / Ctrl+V in the focused app
        if self.busy:
            return
        old_text, old_html = clipboard.stash()
        clipboard.send_ctrl("c")
        copied = clipboard.wait_clipboard_change(old_text)
        if not copied.strip() or copied == old_text:
            clipboard.restore(old_text, old_html)
            self.set_status("Translate selection: highlight text in another app first")
            return
        self.set_busy_progress(True, "Translating selection…")
        from_code, to_code = self._from_code(), self._to_code()
        cfg = dict(self.cfg)

        def work():
            err = ""
            out = ""
            try:
                result = translate_text(
                    copied,
                    from_code,
                    to_code,
                    online_fallback=bool(cfg.get("online_fallback")),
                    fallback_url=cfg.get("fallback_url", ""),
                    fallback_api_key=cfg.get("fallback_api_key", ""),
                    glossary=list(cfg.get("glossary") or []),
                )
                if result.engine == "error":
                    err = result.error
                else:
                    out = result.text
                    clipboard.set_text(out)
                    clipboard.send_ctrl("v")
                    import time as _time

                    _time.sleep(0.2)
            except Exception as exc:
                err = str(exc)
            try:
                clipboard.restore(old_text, old_html)
            except Exception:
                pass
            self.dispatch(lambda: self._replace_done(err, bool(out)))

        threading.Thread(target=work, daemon=True).start()

    def _replace_done(self, err, ok) -> None:
        self.set_busy_progress(False)
        self.set_status(err or ("Translated selection in place" if ok else "Translate selection failed"))

    def rewrite_selection(self) -> None:
        if self.busy:
            return
        err = rewrite_ready(self.cfg)
        if err:
            self.set_status(err)
            return
        old_text, old_html = clipboard.stash()
        clipboard.send_ctrl("c")
        copied = clipboard.wait_clipboard_change(old_text)
        if not copied.strip() or copied == old_text:
            clipboard.restore(old_text, old_html)
            self.set_status("Rewrite selection: highlight text in another app first")
            return
        preset = self.rewrite_preset.get()
        names = all_preset_names(self.cfg)
        if preset not in names:
            preset = names[0] if names else "fix_ocr"
        instruction = lookup_preset_instruction(self.cfg, preset)
        kwargs = self._rewrite_kwargs()
        self.set_busy_progress(True, "Rewriting selection…")

        def work():
            err_msg = ""
            ok = False
            try:
                result = rewrite_text(copied, preset=preset, instruction=instruction, **kwargs)
                if result.error:
                    err_msg = result.error
                else:
                    clipboard.set_text(result.text)
                    clipboard.send_ctrl("v")
                    import time as _time

                    _time.sleep(0.2)
                    ok = True
            except Exception as exc:
                err_msg = str(exc)
            try:
                clipboard.restore(old_text, old_html)
            except Exception:
                pass
            self.dispatch(lambda: self._rewrite_selection_done(err_msg, ok))

        threading.Thread(target=work, daemon=True).start()

    def _rewrite_selection_done(self, err: str, ok: bool) -> None:
        self.set_busy_progress(False)
        if err:
            log_util.log(f"rewrite selection error: {err}")
            self.set_status(f"Rewrite selection: {err}")
        else:
            self.set_status("Rewrote selection" if ok else "Rewrite selection failed")

    def capture_and_translate(self) -> None:
        self._force_translate_after_capture = True
        self.start_capture()

    def start_capture(self) -> None:
        if self.capturing:
            return
        self.capturing = True
        self.set_status("Select a region  ·  Esc to cancel")
        self.root.withdraw()
        self.root.update()

        def done(image):
            self.capturing = False
            self.show_window()
            if image is None:
                self._force_translate_after_capture = False
                self.set_status("Capture cancelled")
                return
            self.set_status("Running OCR…")
            self.set_busy_progress(True)

            def work():
                err = ""
                text = ""
                engine = ""
                try:
                    lang = self._from_code()
                    if lang == AUTO:
                        lang = "auto"
                    text, engine = ocr.recognize(image, lang, engine=self.cfg.get("ocr_engine", "winocr"))
                except EngineNotInstalled as exc:
                    err = str(exc)
                except Exception as exc:
                    err = str(exc)
                self.dispatch(lambda t=text, e=engine, err=err, img=image: self._ocr_done(t, e, err, img))

            threading.Thread(target=work, daemon=True).start()

        self.root.after(120, lambda: select_region(self.root, done))

    def _ocr_done(self, text, engine, err, image=None):
        self.set_busy_progress(False)
        if err:
            self.set_status(f"OCR: {err}")
            return

        def confirm(edited):
            self.set_source(edited)
            translate_after, copy_ocr = ocr_confirm_follows(self.cfg)
            if self._force_translate_after_capture:
                translate_after = True
                self._force_translate_after_capture = False
            if copy_ocr:
                try:
                    clipboard.set_text(edited)
                except OSError:
                    self.root.clipboard_clear()
                    self.root.clipboard_append(edited)
                    self.root.update_idletasks()
                self._ignore_clipboard = edited
            if not translate_after:
                items = append_history(
                    {
                        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "kind": "ocr",
                        "from": self._from_code() or "ocr",
                        "to": "",
                        "source": edited,
                        "target": "",
                        "engine": engine,
                    },
                    limit=int(self.cfg.get("history_limit", 50)),
                )
                self._fill_history(items)
                self.set_status(f"OCR only ({engine})")
                return
            self.set_status(f"OCR ({engine})")
            self._popup_after_translate = bool(self.cfg.get("popup_on_ocr"))
            self.do_translate()

        OcrPreviewDialog(
            self.root,
            image,
            text,
            engine,
            on_ok=confirm,
            on_again=self.start_capture,
            on_fix=self._ocr_preview_fix,
        )

    def _persist_rewrite_preset(self, *_args) -> None:
        preset = self.rewrite_preset.get()
        if preset in all_preset_names(self.cfg):
            self.cfg["rewrite_preset"] = preset
            save_config(self.cfg)

    def _rewrite_kwargs(self) -> dict:
        cfg = self.cfg
        model = normalize_model(str(cfg.get("gemini_model") or ""))
        return {
            "engine": str(cfg.get("rewrite_engine") or "gemini").strip(),
            "api_key": str(cfg.get("gemini_api_key") or "").strip() or None,
            "model": model or None,
            "ollama_model": model or "llama3.2:1b",
        }

    def do_rewrite(self, on_done=None, widget=None, text_box: tk.Text | None = None) -> None:
        if self.busy:
            return
        err = rewrite_ready(self.cfg)
        if err:
            self.set_status(err)
            return
        widget = text_box or widget or self.source
        if widget is self.source:
            plain = richtext.strip_html(richtext.widget_to_html(self.source))
        else:
            plain = widget.get("1.0", "end-1c")
        if not plain.strip():
            self.set_status("Nothing to rewrite")
            return
        if text_box is None:
            self._push_undo()
        if widget is self.target:
            preset = self.rewrite_preset_target.get()
        else:
            preset = self.rewrite_preset.get()
        names = all_preset_names(self.cfg)
        if preset not in names:
            preset = names[0] if names else "fix_ocr"
        instruction = lookup_preset_instruction(self.cfg, preset)
        kwargs = self._rewrite_kwargs()
        pane = "Translation" if widget is self.target else "Original"
        cost = estimate_rewrite_cost(plain)

        def work():
            result = rewrite_text(plain, preset=preset, instruction=instruction, **kwargs)

            def done():
                self.busy = False
                self.set_busy_progress(False)
                if result.error:
                    log_util.log(f"rewrite error: {result.error}")
                    self.set_status(f"Rewrite: {result.error}")
                elif widget is self.source:
                    self.set_source(result.text)
                    self.set_status(f"Rewritten ({result.engine})" + (f" · {cost}" if cost else ""))
                elif widget is self.target:
                    self.set_target(result.text)
                    self.set_status(f"{pane} rewritten ({result.engine})")
                else:
                    widget.delete("1.0", "end")
                    widget.insert("1.0", result.text)
                    self.set_status(f"OCR text fixed ({result.engine})")
                if on_done:
                    on_done(result)

            self.dispatch(done)

        self.busy = True
        msg = "Rewriting…" + (f" ({cost})" if cost else "")
        self.set_busy_progress(True, msg)
        threading.Thread(target=work, daemon=True).start()

    def do_rewrite_target(self) -> None:
        self.do_rewrite(widget=self.target)

    def _ocr_preview_fix(self, dlg: OcrPreviewDialog) -> None:
        self.do_rewrite(text_box=dlg.box)

    def do_translate(self) -> None:
        if self.busy:
            return
        markup = richtext.widget_to_html(self.source)
        plain = richtext.strip_html(markup)
        if not plain.strip():
            self.set_status("Nothing to translate")
            return
        if self.cfg.get("rewrite_before_translate") and rewrite_ready(self.cfg) is None:

            def after_rewrite(result):
                if not result.error:
                    self._run_translate(push_undo=False)

            self.do_rewrite(on_done=after_rewrite)
            return
        self._run_translate()

    def _run_translate(self, *, push_undo: bool = True) -> None:
        markup = richtext.widget_to_html(self.source)
        plain = richtext.strip_html(markup)
        if push_undo:
            self._push_undo()
        self.busy = True
        self.set_busy_progress(True, "Translating…")
        from_code, to_code = self._maybe_auto_swap(plain)
        cfg = dict(self.cfg)
        gloss = list(cfg.get("glossary") or [])
        wrapped, tags = richtext.protect(markup)
        html_online = bool(cfg.get("online_fallback")) and "<" in markup

        def work():
            payload = wrapped if tags else plain
            result = translate_text(
                payload,
                from_code,
                to_code,
                online_fallback=False,
                fallback_url=cfg.get("fallback_url", ""),
                fallback_api_key=cfg.get("fallback_api_key", ""),
                glossary=gloss,
            )
            restored = None
            lost = False
            if result.engine == "error" and cfg.get("online_fallback"):
                src = markup if html_online else payload
                result = translate_text(
                    src,
                    from_code,
                    to_code,
                    online_fallback=True,
                    fallback_url=cfg.get("fallback_url", ""),
                    fallback_api_key=cfg.get("fallback_api_key", ""),
                    html=html_online,
                    glossary=gloss,
                )
                if result.engine != "error" and html_online:
                    restored = result.text
            elif result.engine != "error" and tags:
                restored = richtext.restore(result.text, tags)
                if restored is None:
                    lost = True
                    result = translate_text(
                        plain,
                        from_code,
                        to_code,
                        online_fallback=bool(cfg.get("online_fallback")),
                        fallback_url=cfg.get("fallback_url", ""),
                        fallback_api_key=cfg.get("fallback_api_key", ""),
                        glossary=gloss,
                    )
            self.dispatch(lambda: self._translate_done(result, restored, lost, markup))

        threading.Thread(target=work, daemon=True).start()

    def _translate_done(self, result, restored, lost, source_html) -> None:
        self.busy = False
        self.set_busy_progress(False)
        if result.engine == "error":
            log_util.log(f"translate error: {result.error}")
            self.set_status(result.error or "translate failed")
            return
        if restored:
            self.set_target("", html=restored)
        else:
            self.set_target(result.text)
        label = ENGINE_LABEL.get(result.engine, result.engine)
        extra = "  (style dropped)" if lost else ""
        self.set_status(f"{label}  {result.from_code}→{result.to_code}{extra}")
        shown = result.text if not restored else richtext.strip_html(restored)
        if self._popup_after_translate:
            self._popup_after_translate = False
            show_result_popup(self.root, shown)
        target_html = restored or result.text
        items = append_history(
            {
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "kind": "translate",
                "from": result.from_code,
                "to": result.to_code,
                "source": richtext.strip_html(source_html),
                "target": result.text if not restored else richtext.strip_html(restored),
                "source_html": source_html,
                "target_html": target_html,
                "engine": result.engine,
            },
            limit=int(self.cfg.get("history_limit", 50)),
        )
        self._fill_history(items)
        if self.cfg.get("rewrite_after_translate") and rewrite_ready(self.cfg) is None:
            self.do_rewrite(widget=self.target)

    def reload_history(self) -> None:
        self._fill_history(load_history())

    def clear_history(self) -> None:
        sel = self.history.curselection()
        vis = self._visible_history()
        if sel:
            chosen = [vis[i] for i in sel if i < len(vis)]
            if not chosen:
                return
            n = len(chosen)
            if not messagebox.askyesno(
                "Clear history",
                f"Delete {n} selected item{'s' if n != 1 else ''}?",
                parent=self.root,
            ):
                return
            items = delete_history_entries(self._history_items, chosen)
            self._fill_history(items)
            self.set_status(f"Deleted {n} history item{'s' if n != 1 else ''}")
            return

        if not self._history_items:
            self.set_status("History is empty")
            return
        if not messagebox.askyesno("Clear history", "Clear all history?", parent=self.root):
            return
        keep_pinned = False
        if any(i.get("pinned") for i in self._history_items):
            ans = messagebox.askyesnocancel("Clear history", "Clear pinned items too?", parent=self.root)
            if ans is None:
                return
            keep_pinned = not ans
        items = clear_history(keep_pinned=keep_pinned)
        self._fill_history(items)
        self.set_status("Unpinned history cleared" if items else "History cleared")

    def open_project_folder(self) -> None:
        path = os.path.normpath(str(ROOT))
        os.startfile(path)

    def _fill_history(self, items: list) -> None:
        self._history_items = items or []
        vis = self._visible_history(self._history_items)
        self.history.delete(0, "end")
        for item in vis[:80]:
            src = (item.get("source") or "").replace("\n", " ")
            preview = src[:48] + ("…" if len(src) > 48 else "")
            mark = "★ " if item.get("pinned") else ""
            if item.get("kind") == "ocr":
                label = f"{mark}OCR  {preview}"
            else:
                label = f"{mark}{item.get('from')}→{item.get('to')}  {preview}"
            self.history.insert("end", label)

    def _visible_history(self, items: list | None = None) -> list:
        items = items if items is not None else self._history_items
        needle = ""
        if getattr(self, "hist_filter", None):
            needle = self.hist_filter.get().strip().lower()
        if not needle:
            return list(items)
        return [
            i
            for i in items
            if needle in (i.get("source") or "").lower() or needle in (i.get("target") or "").lower()
        ]

    def pin_history(self) -> None:
        sel = self.history.curselection()
        vis = self._visible_history()
        if not sel or sel[0] >= len(vis):
            return
        item = vis[sel[0]]
        item["pinned"] = not bool(item.get("pinned"))
        ordered = _order_history(self._history_items)
        save_history(ordered)
        self._fill_history(ordered)

    def _restore_history(self, _event=None) -> None:
        sel = self.history.curselection()
        vis = self._visible_history()
        if not sel or sel[0] >= len(vis):
            return
        # Multi-select: restore the most recently clicked (first in curselection for Tk is first selected).
        item = vis[sel[-1]]
        if item.get("kind") == "ocr":
            self.set_source(item.get("source", ""), html=item.get("source_html") or None)
            self.set_target("")
            return
        self.set_source(item.get("source", ""), html=item.get("source_html") or None)
        self.set_target(item.get("target", ""), html=item.get("target_html") or None)
        self._set_combo(self.from_combo, self.from_var, item.get("from", AUTO))
        self._set_combo(self.to_combo, self.to_var, item.get("to", "en"))

    def _maybe_auto_swap(self, plain: str) -> tuple[str, str]:
        from_code, to_code = self._from_code(), self._to_code()
        detected = detect_lang(plain)
        if detected == to_code:
            other = from_code if from_code not in (AUTO, detected) else self._other_lang(to_code)
            if other and other != to_code:
                self._set_combo(self.from_combo, self.from_var, to_code)
                self._set_combo(self.to_combo, self.to_var, other)
                return to_code, other
        return from_code, to_code

    def _other_lang(self, current: str) -> str | None:
        codes = [c for c in self._to_map.values() if c != current]
        if len(codes) == 1:
            return codes[0]
        return codes[0] if codes else None

    def translate_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Translate file",
            filetypes=[
                (
                    "Documents",
                    "*.pdf *.docx *.odt *.odp *.pptx *.epub *.html *.htm *.srt *.txt *.md *.csv *.log *.json *.xml",
                ),
                ("PDF", "*.pdf"),
                ("Office / OpenDocument", "*.docx *.odt *.odp *.pptx"),
                ("Text / Markdown", "*.txt *.md *.csv *.log *.json *.xml"),
                ("HTML / EPUB / SRT", "*.html *.htm *.epub *.srt"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        self.set_busy_progress(True, "Translating file…")
        from_code, to_code = self._from_code(), self._to_code()
        cfg = dict(self.cfg)
        src = Path(path)

        def work():
            err = ""
            dest = ""
            try:
                dest = self._translate_path(src, from_code, to_code, cfg)
            except Exception as exc:
                err = str(exc)
            self.dispatch(lambda: self._file_done(err, dest))

        threading.Thread(target=work, daemon=True).start()

    def _translate_path(self, src: Path, from_code: str, to_code: str, cfg: dict) -> str:
        def progress(i, total, msg):
            self.dispatch(lambda: self.set_progress(current=i, total=total, msg=msg))

        return str(documents.translate_path(src, from_code, to_code, cfg, progress=progress))

    def _file_done(self, err, dest) -> None:
        self.set_busy_progress(False)
        if err:
            self.set_status(f"File: {err}")
            return
        self.set_status(f"Wrote {dest}")

    def _poll_clipboard(self) -> None:
        if self._closing:
            return
        if self.cfg.get("clipboard_watch") and not self.busy and not self.capturing:
            try:
                text = clipboard.get_text()
            except Exception:
                text = ""
            if text and text != self._last_clip and text != self._ignore_clipboard:
                self._last_clip = text
                self.paste_source()
                self.do_translate()
            else:
                self._last_clip = text
        self.root.after(700, self._poll_clipboard)

    def on_close(self) -> None:
        self._persist_layout()
        if self.cfg.get("close_to_tray") and self.cfg.get("tray_enabled"):
            save_config(self.cfg)
            self.root.withdraw()
            self.set_status("Hidden to tray")
            return
        self.quit_app()

    def quit_app(self) -> None:
        self._closing = True
        self._busy_popup.close()
        self._persist_layout()
        self.cfg["from_lang"] = self._from_code()
        self.cfg["to_lang"] = self._to_code()
        save_config(self.cfg)
        speak.shutdown()
        self._hotkeys.stop()
        tray.stop()
        self.root.destroy()


def self_check() -> bool:
    rows = [
        ("Zebra → English  (zu→en)", "available", "zu", "en"),
        ("Greek → English  (el→en)", "installed", "el", "en"),
        ("English → Greek  (en→el)", "available", "en", "el"),
    ]
    by_pair = sort_language_rows(rows, "pair", True)
    assert by_pair[0][2] == "en" and by_pair[-1][2] == "zu"
    by_status = sort_language_rows(rows, "status", True)
    assert by_status[0][1] == "installed"
    rev = sort_language_rows(rows, "status", False)
    assert rev[0][1] == "available"
    trans, copy = ocr_confirm_follows({"ocr_only": True, "ocr_copy": True})
    assert trans is False and copy is True
    trans, copy = ocr_confirm_follows({})
    assert trans is True and copy is False
    names = all_preset_names({})
    assert "fix_ocr" in names
    names = all_preset_names({"rewrite_presets": {"formal": "Be formal."}})
    assert "formal" in names
    assert lookup_preset_instruction({"rewrite_presets": {"formal": "Be formal."}}, "formal") == "Be formal."
    from translator.packages import bidirectional_pairs, undirected_pairs

    sample = [
        {"from_code": "el", "to_code": "en", "from_name": "Greek", "to_name": "English"},
        {"from_code": "en", "to_code": "el", "from_name": "English", "to_name": "Greek"},
        {"from_code": "fr", "to_code": "en", "from_name": "French", "to_name": "English"},
    ]
    bi = bidirectional_pairs(sample)
    assert len(bi) == 2 and all((p["from_code"], p["to_code"]) in {("el", "en"), ("en", "el")} for p in bi)
    und = undirected_pairs(bi)
    assert len(und) == 1 and und[0]["a_code"] == "en" and und[0]["b_code"] == "el"
    assert rewrite_ready({"rewrite_engine": "ollama"}) is None
    assert rewrite_ready({"rewrite_engine": "gemini", "gemini_api_key": "AIzaSy_test"}) is None
    assert rewrite_ready({"rewrite_engine": "gemini"}) is not None
    import tempfile

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".txt")
    tmp.write(b"hi")
    tmp.close()
    try:
        paths, text = parse_drop_data(tmp.name, [tmp.name])
        assert paths == [tmp.name] and text == ""
        paths, text = parse_drop_data("hello world", ["hello", "world"])
        assert paths == [] and text == "hello world"
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    print("ui self-check ok")
    return True


def main() -> None:
    enable_dpi_awareness()
    from tkinterdnd2 import TkinterDnD

    root = TkinterDnD.Tk()
    TranslateApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
