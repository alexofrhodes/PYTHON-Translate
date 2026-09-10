from __future__ import annotations

import threading
from typing import Callable

_icon = None
_thread: threading.Thread | None = None


def _make_icon_image():
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((2, 2, 61, 61), radius=14, fill=(37, 99, 235, 255))
    try:
        font = ImageFont.truetype("segoeui.ttf", 36)
    except OSError:
        font = ImageFont.load_default()
    draw.text((18, 8), "T", fill="white", font=font)
    return img


def start(
    *,
    on_show: Callable[[], None],
    on_capture: Callable[[], None],
    on_replace: Callable[[], None],
    on_quit: Callable[[], None],
    dispatch: Callable[[Callable[[], None]], None],
    get_ocr_only: Callable[[], bool],
    get_ocr_copy: Callable[[], bool],
    get_watch: Callable[[], bool],
    on_toggle_ocr_only: Callable[[], None],
    on_toggle_ocr_copy: Callable[[], None],
    on_toggle_watch: Callable[[], None],
) -> None:
    global _icon, _thread
    stop()

    import pystray

    def wrap(cb):
        return lambda *_: dispatch(cb)

    menu = pystray.Menu(
        pystray.MenuItem("Show", wrap(on_show), default=True),
        pystray.MenuItem("Capture OCR", wrap(on_capture)),
        pystray.MenuItem("Translate selection", wrap(on_replace)),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("OCR only", wrap(on_toggle_ocr_only), checked=lambda *_: get_ocr_only()),
        pystray.MenuItem("Copy OCR result", wrap(on_toggle_ocr_copy), checked=lambda *_: get_ocr_copy()),
        pystray.MenuItem("Watch clipboard", wrap(on_toggle_watch), checked=lambda *_: get_watch()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", wrap(on_quit)),
    )
    _icon = pystray.Icon("translate", _make_icon_image(), "Translate", menu)

    def _run():
        _icon.run()

    _thread = threading.Thread(target=_run, daemon=True, name="tray")
    _thread.start()


def stop() -> None:
    global _icon
    if _icon is not None:
        try:
            _icon.stop()
        except Exception:
            pass
        _icon = None
