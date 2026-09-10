from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_MIN_PY = (3, 12)
_MAX_PY = (3, 13)  # ponytail: Argos/Pillow stack tested on 3.12; 3.14+ often missing wheels


def _version_ok() -> bool:
    v = sys.version_info
    return _MIN_PY <= (v.major, v.minor) < _MAX_PY


def _die(msg: str) -> None:
    print(msg, file=sys.stderr)
    # Double-click / pythonw: no console stays open — show a dialog.
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, msg, "PYTHON-Translate", 0x10)
        except Exception:
            pass
    raise SystemExit(1)


def _ensure_runtime() -> None:
    v = sys.version_info
    if not _version_ok():
        _die(
            f"Need Python 3.12.x (this is {v.major}.{v.minor}.{v.micro}):\n  {sys.executable}\n\n"
            "Double-click Translate.vbs (GUI) or Translate.cmd (menu),\n"
            "or run:  py -3.12 translate_app.py"
        )
    try:
        import argostranslate  # noqa: F401
        return
    except ImportError:
        _die(
            f"Missing dependencies in:\n  {sys.executable}\n\n"
            f"  {sys.executable} -m pip install -r requirements.txt\n\n"
            "Or:  py -3.12 -m pip install -r requirements.txt\n"
            "Then double-click Translate.vbs or Translate.cmd"
        )


def main() -> None:
    _ensure_runtime()
    from translator.ui.main import main as run

    run()


if __name__ == "__main__":
    _ensure_runtime()
    if "--self-check" in sys.argv:
        from translator.cli_io import self_check as cli_io_check
        from translator.config import self_check as config_check
        from translator.documents import self_check as docs_check
        from translator.hotkeys import self_check as hotkey_check
        from translator.ocr import self_check as ocr_check
        from translator.ocr_engines import self_check as ocr_engines_check
        from translator.richtext import self_check as rich_check
        from rewrite import self_check as rewrite_check
        from translator.speak import self_check as speak_check
        from translator.translate import self_check as translate_check
        from translator.ui.main import self_check as ui_check

        ok = (
            rewrite_check()
            and translate_check()
            and ocr_engines_check()
            and ocr_check()
            and rich_check()
            and hotkey_check()
            and docs_check()
            and speak_check()
            and ui_check()
            and cli_io_check()
            and config_check()
        )
        raise SystemExit(0 if ok else 1)
    main()
