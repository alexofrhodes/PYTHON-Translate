"""Unicode + optional HTML clipboard via Win32. No tk."""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
HWND = ctypes.c_void_p
HGLOBAL = ctypes.c_void_p

user32.OpenClipboard.argtypes = [HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = wintypes.BOOL
user32.EmptyClipboard.argtypes = []
user32.EmptyClipboard.restype = wintypes.BOOL
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = HGLOBAL
user32.SetClipboardData.argtypes = [wintypes.UINT, HGLOBAL]
user32.SetClipboardData.restype = HGLOBAL
user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
user32.RegisterClipboardFormatW.restype = wintypes.UINT

kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = HGLOBAL
kernel32.GlobalLock.argtypes = [HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [HGLOBAL]
kernel32.GlobalUnlock.restype = wintypes.BOOL
kernel32.GlobalFree.argtypes = [HGLOBAL]
kernel32.GlobalFree.restype = HGLOBAL
kernel32.GlobalSize.argtypes = [HGLOBAL]
kernel32.GlobalSize.restype = ctypes.c_size_t


def _open() -> bool:
    for _ in range(8):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.02)
    return False


def _html_format() -> int:
    return int(user32.RegisterClipboardFormatW("HTML Format"))


def _put(fmt: int, data: bytes) -> None:
    handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not handle:
        raise OSError("GlobalAlloc failed")
    ptr = kernel32.GlobalLock(handle)
    if not ptr:
        kernel32.GlobalFree(handle)
        raise OSError("GlobalLock failed")
    try:
        ctypes.memmove(ptr, data, len(data))
    finally:
        kernel32.GlobalUnlock(handle)
    if not user32.SetClipboardData(fmt, handle):
        kernel32.GlobalFree(handle)
        raise OSError("SetClipboardData failed")


def get_text() -> str:
    if not _open():
        return ""
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def get_html() -> str:
    if not _open():
        return ""
    try:
        handle = user32.GetClipboardData(_html_format())
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            size = int(kernel32.GlobalSize(handle))
            raw = ctypes.string_at(ptr, size)
            return raw.split(b"\x00", 1)[0].decode("utf-8", errors="replace")
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def set_text(text: str) -> None:
    set_content(text, html=None)


def set_content(text: str, html: str | None = None) -> None:
    uni = str(text).encode("utf-16-le") + b"\x00\x00"
    if not _open():
        raise OSError("OpenClipboard failed")
    try:
        user32.EmptyClipboard()
        _put(CF_UNICODETEXT, uni)
        if html:
            from translator.richtext import wrap_cf_html

            _put(_html_format(), wrap_cf_html(html) + b"\x00")
    finally:
        user32.CloseClipboard()


def stash() -> tuple[str, str]:
    return get_text(), get_html()


def restore(text: str, html: str = "") -> None:
    try:
        set_content(text or "", html=html or None)
    except OSError:
        if text:
            set_text(text)


def send_ctrl(letter: str) -> None:
    vk = ord(letter.upper())
    user32.keybd_event(0x11, 0, 0, 0)
    time.sleep(0.02)
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.02)
    user32.keybd_event(vk, 0, 2, 0)
    user32.keybd_event(0x11, 0, 2, 0)


def wait_clipboard_change(previous: str, timeout: float = 1.2) -> str:
    deadline = time.time() + timeout
    while time.time() < deadline:
        now = get_text()
        if now and now != previous:
            return now
        time.sleep(0.05)
    return get_text()


def copy_selection(timeout: float = 1.2) -> str:
    previous = get_text()
    send_ctrl("c")
    now = wait_clipboard_change(previous, timeout=timeout)
    return now if now.strip() else previous
