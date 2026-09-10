from __future__ import annotations

import json
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from rewrite.presets import builtin_presets, load_presets_file, save_presets_file
from translator.ui.win import center_on_screen, present_dialog


class RewritePresetsDialog(tk.Toplevel):
    """Edit rewrite prompts. One Save button writes them back to the app."""

    def __init__(self, parent: tk.Tk, presets: dict[str, str], on_apply=None, colors: dict | None = None) -> None:
        super().__init__(parent)
        self.title("Rewrite prompts")
        self.transient(parent)
        self.geometry("720x520")
        center_on_screen(self, "720x520")
        self.on_apply = on_apply
        self._presets = dict(presets)
        self._colors = colors or {}
        self._loading = False
        self._edit_key: str | None = None
        if self._colors.get("bg"):
            self.configure(bg=self._colors["bg"])

        body = ttk.Frame(self, padding=8)
        body.pack(fill="both", expand=True)
        ttk.Label(
            body,
            text="Instructions sent to Gemini/Ollama when you click Rewrite. Edit any preset, including defaults.",
            wraplength=680,
        ).pack(anchor="w", pady=(0, 8))

        self._split = ttk.Panedwindow(body, orient="horizontal")
        self._split.pack(fill="both", expand=True)

        left = ttk.Frame(self._split, padding=(0, 0, 4, 0))
        right = ttk.Frame(self._split, padding=(4, 0, 0, 0))
        self._split.add(left, weight=2)
        self._split.add(right, weight=3)
        try:
            self._split.pane(left, minsize=220)
        except tk.TclError:
            pass

        ttk.Label(left, text="Prompts").pack(anchor="w")
        lb_kw = {}
        if self._colors.get("surface"):
            lb_kw = {
                "bg": self._colors["surface"],
                "fg": self._colors.get("text", "black"),
                "selectbackground": self._colors.get("accent", "#2563eb"),
            }
        self.listbox = tk.Listbox(left, exportselection=False, activestyle="none", **lb_kw)
        self.listbox.pack(fill="both", expand=True, pady=(4, 0))
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        list_btns = ttk.Frame(left)
        list_btns.pack(fill="x", pady=(6, 0))
        ttk.Button(list_btns, text="New", command=self._new).pack(fill="x")
        ttk.Button(list_btns, text="Delete", command=self._delete).pack(fill="x", pady=(4, 0))

        ttk.Label(right, text="Name").pack(anchor="w")
        self.name_var = tk.StringVar()
        ttk.Entry(right, textvariable=self.name_var).pack(fill="x", pady=(2, 6))
        ttk.Label(right, text="Instruction").pack(anchor="w")
        ins_kw = {"relief": "solid", "bd": 1}
        if self._colors.get("surface"):
            ins_kw.update(bg=self._colors["surface"], fg=self._colors.get("text", "black"))
        self.instruction = tk.Text(right, wrap="word", height=12, **ins_kw)
        self.instruction.pack(fill="both", expand=True, pady=(2, 6))

        file_row = ttk.Frame(body)
        file_row.pack(fill="x", pady=(8, 0))
        ttk.Button(file_row, text="Load from file…", command=self._load_file).pack(side="left")
        ttk.Button(file_row, text="Export to file…", command=self._save_file).pack(side="left", padx=(6, 0))
        ttk.Button(file_row, text="Restore defaults", command=self._restore_defaults).pack(side="left", padx=(6, 0))

        foot = ttk.Frame(body)
        foot.pack(fill="x", pady=(10, 0))
        ttk.Button(foot, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(foot, text="Save", style="Accent.TButton", command=self._save).pack(side="right", padx=(0, 6))

        self._fill_list()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.after(80, self._place_sash)
        present_dialog(self, parent)

    def _place_sash(self) -> None:
        try:
            self._split.sashpos(0, 240)
        except (tk.TclError, AttributeError):
            pass

    def _fill_list(self, select: str | None = None) -> None:
        self._loading = True
        self.listbox.delete(0, "end")
        names = sorted(self._presets)
        for name in names:
            self.listbox.insert("end", name)
        if names:
            idx = names.index(select) if select in names else 0
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(idx)
            self.listbox.activate(idx)
            self.listbox.see(idx)
        self._loading = False
        self._load_editor()

    def _selected_name(self) -> str | None:
        sel = self.listbox.curselection()
        if not sel:
            return None
        return str(self.listbox.get(sel[0]))

    def _stash_editor(self) -> None:
        """Keep in-memory map in sync while browsing (skip incomplete drafts)."""
        name = self.name_var.get().strip()
        text = self.instruction.get("1.0", "end-1c").strip()
        if not name or not text:
            return
        if self._edit_key and self._edit_key != name:
            self._presets.pop(self._edit_key, None)
        self._presets[name] = text
        self._edit_key = name

    def _commit_editor(self) -> bool:
        name = self.name_var.get().strip()
        text = self.instruction.get("1.0", "end-1c").strip()
        if self._edit_key is None and not name and not text:
            return True
        if not name or not text:
            return False
        if self._edit_key and self._edit_key != name:
            self._presets.pop(self._edit_key, None)
        self._presets[name] = text
        self._edit_key = name
        return True

    def _load_editor(self) -> None:
        self._loading = True
        name = self._selected_name()
        self._edit_key = name
        if not name:
            self.name_var.set("")
            self.instruction.delete("1.0", "end")
        else:
            self.name_var.set(name)
            self.instruction.delete("1.0", "end")
            self.instruction.insert("1.0", self._presets.get(name, ""))
        self._loading = False

    def _on_select(self, _event=None) -> None:
        if self._loading:
            return
        self._stash_editor()
        self._load_editor()

    def _new(self) -> None:
        self._stash_editor()
        self._loading = True
        self.listbox.selection_clear(0, "end")
        self._edit_key = None
        self.name_var.set("")
        self.instruction.delete("1.0", "end")
        self._loading = False
        self.instruction.focus_set()

    def _delete(self) -> None:
        name = self._selected_name() or self._edit_key
        if not name:
            return
        if not messagebox.askyesno("Delete prompt", f"Delete preset “{name}”?", parent=self):
            return
        self._presets.pop(name, None)
        self._edit_key = None
        self._fill_list()

    def _save(self) -> None:
        if not self._commit_editor():
            messagebox.showwarning("Save prompts", "Each prompt needs a name and an instruction.", parent=self)
            return
        if not self._presets:
            messagebox.showwarning("Save prompts", "Add at least one prompt.", parent=self)
            return
        if self.on_apply:
            self.on_apply(dict(self._presets))
        self.destroy()

    def _load_file(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="Load rewrite prompts",
            filetypes=[("JSON", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            loaded = load_presets_file(path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            messagebox.showerror("Load prompts", str(exc), parent=self)
            return
        self._presets.update(loaded)
        self._fill_list()

    def _save_file(self) -> None:
        if not self._commit_editor():
            messagebox.showwarning("Export prompts", "Each prompt needs a name and an instruction.", parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Export rewrite prompts",
            defaultextension=".json",
            filetypes=[("JSON", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            save_presets_file(path, self._presets)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Export prompts", str(exc), parent=self)
            return
        messagebox.showinfo("Export prompts", f"Saved to {path}", parent=self)

    def _restore_defaults(self) -> None:
        if not messagebox.askyesno(
            "Restore defaults",
            "Replace all prompts with built-in defaults?",
            parent=self,
        ):
            return
        self._presets = builtin_presets()
        self._edit_key = None
        self._fill_list()
