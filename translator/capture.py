"""Screen grab via Pillow. Overlay UI lives in translator.ui.overlay."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


def enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def cursor_pos() -> tuple[int, int]:
    """Physical screen pixels. Matches ImageGrab when DPI-aware."""
    pt = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def virtual_screen_bbox() -> tuple[int, int, int, int]:
    user32 = ctypes.windll.user32
    left = int(user32.GetSystemMetrics(SM_XVIRTUALSCREEN))
    top = int(user32.GetSystemMetrics(SM_YVIRTUALSCREEN))
    width = int(user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
    height = int(user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
    return left, top, left + width, top + height


def grab_screen(bbox: tuple[int, int, int, int] | None = None):
    from PIL import ImageGrab

    box = bbox or virtual_screen_bbox()
    try:
        return ImageGrab.grab(bbox=box, all_screens=True)
    except TypeError:
        return ImageGrab.grab(bbox=box)


def crop_image(image: Image.Image, bbox: tuple[int, int, int, int]):
    left, top, right, bottom = bbox
    if right - left < 2 or bottom - top < 2:
        return None
    return image.crop((left, top, right, bottom))
