"""Global hotkeys via Win32 RegisterHotKey. No extra pip package."""
from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes
from typing import Callable

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

LRESULT = ctypes.c_ssize_t

user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
user32.UnregisterClassW.restype = wintypes.BOOL

WM_HOTKEY = 0x0312
WM_DESTROY = 0x0002
WM_QUIT = 0x0012
HWND_MESSAGE = wintypes.HWND(-3)
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
ERROR_HOTKEY_ALREADY_REGISTERED = 1409

WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HANDLE),
        ("hIcon", wintypes.HANDLE),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HANDLE),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


_VK = {c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz"}
_VK.update({str(i): 0x30 + i for i in range(10)})
_VK.update({f"f{i}": 0x6F + i for i in range(1, 13)})


def combo_from_event(event) -> str | None:
    """Map a tk KeyPress to a parse_combo string. None = modifier-only. 'escape' = cancel."""
    key = (event.keysym or "").lower()
    if key == "escape":
        return "escape"
    if key in ("control_l", "control_r", "shift_l", "shift_r", "alt_l", "alt_r", "super_l", "super_r"):
        return None
    state = int(getattr(event, "state", 0) or 0)
    parts: list[str] = []
    if state & 0x4:
        parts.append("ctrl")
    if state & 0x1:
        parts.append("shift")
    if state & 0x20000 or state & 0x8:
        parts.append("alt")
    if key.startswith("control") or key.startswith("shift") or key.startswith("alt"):
        return None
    if len(key) == 1 and (key.isalnum()):
        parts.append(key)
    elif key in _VK:
        parts.append(key)
    else:
        return None
    return "+".join(parts)


def parse_combo(combo: str) -> tuple[int, int]:
    mods = 0
    key = None
    for part in (combo or "").lower().replace(" ", "").split("+"):
        if part in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif part == "shift":
            mods |= MOD_SHIFT
        elif part == "alt":
            mods |= MOD_ALT
        elif part in ("win", "windows", "super"):
            mods |= MOD_WIN
        elif part in _VK:
            key = _VK[part]
        elif len(part) == 1:
            key = ord(part.upper())
    if key is None:
        raise ValueError(f"bad hotkey: {combo!r}")
    return mods | MOD_NOREPEAT, key


def _register_error(combo: str) -> str:
    code = kernel32.GetLastError()
    if code == ERROR_HOTKEY_ALREADY_REGISTERED:
        return f"{combo} already in use (close other apps or pick another combo)"
    return f"could not register {combo} (Win32 error {code})"


class HotkeyListener:
    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._hwnd = None
        self._bindings: dict[int, Callable[[], None]] = {}
        self._registered: list[str] = []
        self._dispatch: Callable[[Callable[[], None]], None] | None = None
        self._wndproc = None
        self._errors: list[str] = []
        self._ready = threading.Event()
        self._class_name = f"TranslateHotkeys_{id(self)}"
        self._hinst = None

    def start(
        self,
        combos: dict[str, Callable[[], None]],
        dispatch: Callable[[Callable[[], None]], None],
    ) -> list[str]:
        self.stop()
        self._dispatch = dispatch
        self._errors = []
        self._registered = []
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, args=(combos,), daemon=True, name="hotkeys")
        self._thread.start()
        if not self._ready.wait(timeout=3.0):
            self._errors.append("hotkey listener timed out")
        return list(self._errors)

    def errors(self) -> list[str]:
        return list(self._errors)

    def registered_count(self) -> int:
        return len(self._registered)

    def stop(self) -> None:
        hwnd = self._hwnd
        thread = self._thread
        if hwnd:
            user32.PostMessageW(hwnd, WM_DESTROY, 0, 0)
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3.0)
        self._hwnd = None
        self._bindings = {}
        self._thread = None

    def _run(self, combos: dict[str, Callable[[], None]]) -> None:
        class_name = self._class_name
        hinst = kernel32.GetModuleHandleW(None)
        self._hinst = hinst
        hwnd = None

        def _proc(hwnd, msg, wparam, lparam):
            if msg == WM_HOTKEY:
                cb = self._bindings.get(int(wparam))
                if cb and self._dispatch:
                    self._dispatch(cb)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        try:
            self._wndproc = WNDPROC(_proc)
            wc = WNDCLASSW()
            wc.lpfnWndProc = self._wndproc
            wc.hInstance = hinst
            wc.lpszClassName = class_name
            if not user32.RegisterClassW(ctypes.byref(wc)):
                self._errors.append(f"RegisterClass failed ({kernel32.GetLastError()})")
                return

            hwnd = user32.CreateWindowExW(
                0, class_name, "TranslateHotkeys", 0, 0, 0, 0, 0, HWND_MESSAGE, None, hinst, None
            )
            if not hwnd:
                hwnd = user32.CreateWindowExW(0, class_name, "TranslateHotkeys", 0, 0, 0, 0, 0, None, None, hinst, None)
            if not hwnd:
                self._errors.append(f"CreateWindow failed ({kernel32.GetLastError()})")
                return

            self._hwnd = hwnd
            self._bindings = {}
            for hid, (combo, callback) in enumerate(combos.items(), start=1):
                try:
                    mods, vk = parse_combo(combo)
                except ValueError as exc:
                    self._errors.append(str(exc))
                    continue
                if not user32.RegisterHotKey(hwnd, hid, mods, vk):
                    self._errors.append(_register_error(combo))
                    continue
                self._bindings[hid] = callback
                self._registered.append(combo)
        finally:
            self._ready.set()

        if not hwnd:
            return

        msg = MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        for hid in list(self._bindings):
            user32.UnregisterHotKey(hwnd, hid)
        user32.DestroyWindow(hwnd)
        self._hwnd = None
        if class_name and hinst:
            user32.UnregisterClassW(class_name, hinst)


def self_check() -> bool:
    mods, vk = parse_combo("ctrl+shift+o")
    assert mods & MOD_CONTROL and mods & MOD_SHIFT, mods
    assert vk == ord("O"), vk

    class _E:
        def __init__(self, keysym, state):
            self.keysym = keysym
            self.state = state

    assert combo_from_event(_E("Escape", 0)) == "escape"
    assert combo_from_event(_E("Control_L", 0x4)) is None
    assert combo_from_event(_E("o", 0x4 | 0x1)) == "ctrl+shift+o"
    print("hotkeys self-check ok")
    return True
