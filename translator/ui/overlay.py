"""Live dimmed overlay. Selection uses Win32 cursor pos so DPI cannot skew the crop."""
from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from translator.capture import cursor_pos, grab_screen, virtual_screen_bbox

LAST_BBOX: tuple[int, int, int, int] | None = None


def last_snip_pos() -> tuple[int, int] | None:
    if not LAST_BBOX:
        return None
    x0, y0, x1, y1 = LAST_BBOX
    return (x1 + 8, y0)


def select_region(parent: tk.Tk, on_done: Callable) -> None:
    left, top, right, bottom = virtual_screen_bbox()
    width, height = right - left, bottom - top

    overlay = tk.Toplevel(parent)
    overlay.overrideredirect(True)
    overlay.attributes("-topmost", True)
    overlay.attributes("-alpha", 0.28)
    overlay.geometry(f"{width}x{height}+{left}+{top}")
    overlay.configure(cursor="crosshair", bg="black")
    overlay.focus_force()
    overlay.grab_set()

    canvas = tk.Canvas(overlay, bg="black", highlightthickness=0, cursor="crosshair")
    canvas.pack(fill="both", expand=True)
    canvas.create_text(
        width // 2,
        28,
        text="Drag a rectangle  ·  Esc to cancel",
        fill="white",
        font=("Segoe UI", 14, "bold"),
    )

    state: dict = {"origin": None, "rect": None}

    def finish(image=None):
        try:
            overlay.grab_release()
        except tk.TclError:
            pass
        overlay.destroy()
        on_done(image)

    def on_press(_event):
        state["origin"] = cursor_pos()
        cx, cy = _event.x, _event.y
        if state["rect"] is not None:
            canvas.delete(state["rect"])
        state["rect"] = canvas.create_rectangle(cx, cy, cx, cy, outline="#60a5fa", width=2)
        state["canvas_origin"] = (cx, cy)

    def on_move(event):
        if state["rect"] is None or "canvas_origin" not in state:
            return
        x0, y0 = state["canvas_origin"]
        canvas.coords(state["rect"], x0, y0, event.x, event.y)

    def on_release(_event):
        origin = state.get("origin")
        if origin is None:
            finish(None)
            return
        x0, y0 = origin
        x1, y1 = cursor_pos()
        bbox = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        global LAST_BBOX
        LAST_BBOX = bbox
        try:
            overlay.grab_release()
        except tk.TclError:
            pass
        overlay.destroy()
        if bbox[2] - bbox[0] < 8 or bbox[3] - bbox[1] < 8:
            on_done(None)
            return

        def grab():
            try:
                on_done(grab_screen(bbox))
            except Exception:
                on_done(None)

        parent.after(80, grab)

    def on_escape(_event=None):
        finish(None)

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_move)
    canvas.bind("<ButtonRelease-1>", on_release)
    overlay.bind("<Escape>", on_escape)
    overlay.protocol("WM_DELETE_WINDOW", on_escape)


def snip():
    """Blocking region select for CLI. Returns a PIL Image or None."""
    from translator.capture import enable_dpi_awareness

    enable_dpi_awareness()
    root = tk.Tk()
    root.withdraw()
    result = {"img": None}

    def done(image=None):
        result["img"] = image
        root.quit()

    select_region(root, done)
    root.mainloop()
    try:
        root.destroy()
    except tk.TclError:
        pass
    return result["img"]
