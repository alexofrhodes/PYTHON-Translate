from __future__ import annotations

import threading
import tkinter as tk
from tkinter import messagebox, ttk

from translator.ui.win import center_on_screen, present_dialog
from translator import ocr
from translator.ocr_engines import (
    ENGINES,
    LABELS,
    PIP_PACKAGES,
    download_language,
    estimate_install,
    estimate_lang_download,
    format_size,
    import_ok,
    list_languages,
    open_windows_language_settings,
    pip_install,
    probe,
    probe_all,
    remove_language,
)


class OcrEnginesDialog(tk.Toplevel):
    def __init__(self, parent: tk.Tk, cfg: dict, on_save, on_busy=None) -> None:
        super().__init__(parent)
        self.title("OCR engines")
        self.transient(parent)
        self.geometry("680x520")
        center_on_screen(self, "680x520")
        self.cfg = dict(cfg)
        self.on_save = on_save
        self.on_busy = on_busy
        self._busy = False
        self._probes = {p["id"]: p for p in probe_all()}

        engine = cfg.get("ocr_engine", "winocr")
        if engine not in ENGINES:
            engine = "winocr"
        self.engine = tk.StringVar(value=engine)

        body = ttk.Frame(self, padding=8)
        body.pack(fill="both", expand=True)

        ttk.Label(body, text="Engine").pack(anchor="w")
        radios = ttk.Frame(body)
        radios.pack(fill="x", pady=(2, 6))
        self._radio_status: dict[str, ttk.Label] = {}
        for i, name in enumerate(ENGINES):
            row = ttk.Frame(radios)
            row.grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 16), pady=2)
            ttk.Radiobutton(
                row,
                text=LABELS[name],
                value=name,
                variable=self.engine,
                command=self._on_engine,
            ).pack(side="left")
            lbl = ttk.Label(row, text="", style="Muted.TLabel")
            lbl.pack(side="left", padx=6)
            self._radio_status[name] = lbl

        self.detail = ttk.Label(body, text="", style="Muted.TLabel", wraplength=640)
        self.detail.pack(anchor="w", pady=(0, 6))

        btns = ttk.Frame(body)
        btns.pack(fill="x")
        self.install_btn = ttk.Button(btns, text="Install engine", command=self.install_engine)
        self.install_btn.pack(side="left")
        ttk.Button(btns, text="Use this engine", style="Accent.TButton", command=self.use_engine).pack(
            side="left", padx=6
        )
        self.settings_btn = ttk.Button(btns, text="Windows language settings", command=open_windows_language_settings)
        self.settings_btn.pack(side="left")

        lang_bar = ttk.Frame(body)
        lang_bar.pack(fill="x", pady=(10, 4))
        ttk.Label(lang_bar, text="Languages").pack(side="left")
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add("write", lambda *_: self.refresh_langs())
        ttk.Entry(lang_bar, textvariable=self.filter_var, width=24).pack(side="left", padx=6)

        cols = ("lang", "status", "size")
        tree_wrap = ttk.Frame(body)
        tree_wrap.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings", selectmode="browse", height=12)
        self.tree.heading("lang", text="Language")
        self.tree.heading("status", text="Status")
        self.tree.heading("size", text="Size")
        self.tree.column("lang", width=280)
        self.tree.column("status", width=140)
        self.tree.column("size", width=120)
        yscroll = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        yscroll.pack(side="right", fill="y")

        lang_btns = ttk.Frame(body)
        lang_btns.pack(fill="x", pady=(6, 0))
        self.dl_btn = ttk.Button(lang_btns, text="Download", command=self.download_lang)
        self.dl_btn.pack(side="left")
        self.rm_btn = ttk.Button(lang_btns, text="Remove", command=self.remove_lang)
        self.rm_btn.pack(side="left", padx=6)
        self.status = ttk.Label(lang_btns, text="", style="Muted.TLabel")
        self.status.pack(side="left", padx=8)
        self.progress = ttk.Progressbar(lang_btns, mode="determinate", length=120, maximum=100, value=0)

        self._refresh_status()
        self.refresh_langs()
        present_dialog(self, parent)

    def _current(self) -> str:
        return self.engine.get()

    def _set_busy(self, busy: bool, msg: str) -> None:
        self._busy = busy
        self.status.configure(text=msg)
        if busy:
            if not self.progress.winfo_ismapped():
                self.progress.pack(side="right")
            self.progress.configure(mode="indeterminate")
            self.progress.start(12)
        else:
            self.progress.stop()
            self.progress.configure(mode="determinate", value=0)
            self.progress.pack_forget()
        if self.on_busy:
            self.on_busy(busy, msg)

    def _on_engine(self) -> None:
        self._refresh_status()
        self.refresh_langs()

    def _refresh_status(self) -> None:
        self._probes = {p["id"]: p for p in probe_all()}
        for name, lbl in self._radio_status.items():
            p = self._probes.get(name) or {}
            lbl.configure(text=p.get("status", ""))
        name = self._current()
        p = self._probes.get(name) or {}
        self.detail.configure(text=p.get("detail") or "")
        need_pip = p.get("status") == "not installed"
        self.install_btn.configure(state="normal" if need_pip else "disabled")
        self.settings_btn.configure(state="normal" if name == "winocr" else "disabled")
        can_packs = name in ("easyocr", "paddleocr") and import_ok(name)
        self.dl_btn.configure(state="normal" if can_packs else "disabled")
        self.rm_btn.configure(state="normal" if can_packs else "disabled")

    def refresh_langs(self) -> None:
        needle = self.filter_var.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        for pack in list_languages(self._current()):
            label = f"{pack.name}  ({pack.code})"
            if pack.note:
                label = f"{label}  — {pack.note}"
            if needle and needle not in label.lower():
                continue
            status = "installed" if pack.installed else "available"
            size = "" if pack.installed or pack.size_bytes <= 0 else format_size(pack.size_bytes)
            self.tree.insert("", "end", iid=pack.code, values=(label, status, size))

    def _selected_code(self) -> str | None:
        sel = self.tree.selection()
        return sel[0] if sel else None

    def use_engine(self) -> None:
        name = self._current()
        if name in ("easyocr", "paddleocr") and not import_ok(name):
            messagebox.showinfo("OCR engines", f"{LABELS[name]} is not installed. Install it first.", parent=self)
            return
        self.cfg["ocr_engine"] = name
        self.on_save({"ocr_engine": name})
        self.status.configure(text=f"Using {LABELS[name]}")

    def install_engine(self) -> None:
        if self._busy:
            return
        name = self._current()
        self._set_busy(True, f"Estimating download size for {LABELS[name]}…")

        def work():
            err = ""
            est = None
            try:
                est = estimate_install(name)
            except Exception as exc:
                err = str(exc)
            self.after(0, lambda: self._confirm_install(name, est, err))

        threading.Thread(target=work, daemon=True).start()

    def _confirm_install(self, name, est, err) -> None:
        self._set_busy(False, "")
        if err:
            messagebox.showerror("OCR engines", err, parent=self)
            return
        bits = [f"{pkg}: {format_size(size)}" for pkg, size in est.packages]
        if est.models:
            bits.append(f"models: {format_size(est.models)}")
        msg = f"About {format_size(est.total)} download.\n\n" + "\n".join(bits)
        if est.note:
            msg += "\n\n" + est.note
        msg += "\n\nInstall now?"
        if not messagebox.askokcancel("Install " + LABELS[name], msg, parent=self):
            self.status.configure(text="Install cancelled")
            return
        self._set_busy(True, f"Installing {LABELS[name]}…")

        def work():
            fail = ""
            try:
                pip_install(PIP_PACKAGES[name])
            except Exception as exc:
                fail = str(exc)
            self.after(0, lambda: self._install_done(name, fail))

        threading.Thread(target=work, daemon=True).start()

    def _install_done(self, name, err) -> None:
        ocr.reset_engines()
        self._set_busy(False, "")
        if err:
            messagebox.showerror("OCR engines", err, parent=self)
            self.status.configure(text=err)
            return
        self.cfg["ocr_engine"] = name
        self.on_save({"ocr_engine": name})
        self.status.configure(text=f"Installed {LABELS[name]}")
        self._refresh_status()
        self.refresh_langs()

    def download_lang(self) -> None:
        if self._busy:
            return
        code = self._selected_code()
        if not code:
            return
        name = self._current()
        self._set_busy(True, f"Estimating size for {code}…")

        def work():
            err = ""
            est = None
            try:
                est = estimate_lang_download(name, code)
            except Exception as exc:
                err = str(exc)
            self.after(0, lambda: self._confirm_lang(name, code, est, err))

        threading.Thread(target=work, daemon=True).start()

    def _confirm_lang(self, name, code, est, err) -> None:
        self._set_busy(False, "")
        if err:
            messagebox.showerror("OCR engines", err, parent=self)
            return
        msg = f"About {format_size(est.total)} download for {code}."
        if est.note:
            msg += "\n\n" + est.note
        msg += "\n\nDownload now?"
        if not messagebox.askokcancel("Download language", msg, parent=self):
            self.status.configure(text="Download cancelled")
            return
        self._set_busy(True, f"Downloading {code}…")

        def work():
            fail = ""
            try:
                download_language(name, code)
            except Exception as exc:
                fail = str(exc)
            self.after(0, lambda: self._lang_done(fail, f"Downloaded {code}"))

        threading.Thread(target=work, daemon=True).start()

    def remove_lang(self) -> None:
        if self._busy:
            return
        code = self._selected_code()
        if not code:
            return
        if not messagebox.askokcancel("Remove language", f"Remove local files for {code}?", parent=self):
            return
        name = self._current()
        self._set_busy(True, f"Removing {code}…")

        def work():
            fail = ""
            try:
                remove_language(name, code)
            except Exception as exc:
                fail = str(exc)
            self.after(0, lambda: self._lang_done(fail, f"Removed {code}"))

        threading.Thread(target=work, daemon=True).start()

    def _lang_done(self, err, ok_msg) -> None:
        ocr.reset_engines()
        self._set_busy(False, "")
        if err:
            messagebox.showerror("OCR engines", err, parent=self)
            self.status.configure(text=err)
            return
        self.status.configure(text=ok_msg)
        self._refresh_status()
        self.refresh_langs()
