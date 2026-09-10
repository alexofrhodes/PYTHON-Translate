from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CONFIG_PATH = DATA_DIR / "config.json"
HISTORY_PATH = DATA_DIR / "history.json"

DEFAULTS = {
    "from_lang": "auto",
    "to_lang": "en",
    "online_fallback": False,
    "fallback_url": "http://127.0.0.1:5000",
    "fallback_api_key": "",
    "hotkeys_enabled": True,
    "tray_enabled": True,
    "clipboard_watch": False,
    "always_on_top": False,
    "hotkey_capture": "ctrl+shift+o",
    "hotkey_capture_translate": "ctrl+shift+alt+o",
    "hotkey_show": "ctrl+shift+a",
    "hotkey_replace": "ctrl+shift+r",
    "hotkey_rewrite_selection": "ctrl+shift+alt+r",
    "history_limit": 50,
    "ocr_engine": "winocr",
    "ocr_only": False,
    "ocr_copy": False,
    "glossary": [],
    "font_size": 10,
    "dark_theme": False,
    "popup_on_ocr": True,
    "window_geom": "",
    "sash": 0,
    "rewrite_preset": "fix_ocr",
    "rewrite_preset_target": "clearer",
    "gemini_api_key": "",
    "gemini_model": "gemini-2.5-flash",
    "rewrite_before_translate": False,
    "rewrite_after_translate": False,
    "rewrite_engine": "gemini",
    "rewrite_presets": {},
    "hotkey_rewrite": "ctrl+shift+w",
    "close_to_tray": True,
    "start_minimized": False,
    "setup_done": False,
}


def _ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def load_config() -> dict:
    _ensure_data_dir()
    if not CONFIG_PATH.exists():
        save_config(dict(DEFAULTS))
        return dict(DEFAULTS)
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    out = dict(DEFAULTS)
    out["glossary"] = list(DEFAULTS.get("glossary") or [])
    out.update({k: v for k, v in data.items() if k in DEFAULTS})
    gloss = out.get("glossary") or []
    if isinstance(gloss, str):
        gloss = [ln.strip() for ln in gloss.splitlines() if ln.strip()]
    else:
        gloss = [str(x) for x in gloss if str(x).strip()]
    out["glossary"] = gloss
    custom = out.get("rewrite_custom_presets") or {}
    stored = out.get("rewrite_presets") or {}
    if custom and not stored:
        stored = custom
    from rewrite.presets import effective_presets

    out["rewrite_presets"] = effective_presets(stored if stored else None)
    from rewrite.gemini import normalize_model

    out["gemini_model"] = normalize_model(str(out.get("gemini_model") or ""))
    return out


def save_config(cfg: dict) -> None:
    _ensure_data_dir()
    merged = dict(DEFAULTS)
    merged.update({k: v for k, v in cfg.items() if k in DEFAULTS})
    CONFIG_PATH.write_text(json.dumps(merged, indent=2), encoding="utf-8")


def load_history() -> list[dict]:
    _ensure_data_dir()
    if not HISTORY_PATH.exists():
        return []
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


def save_history(items: list[dict]) -> None:
    _ensure_data_dir()
    HISTORY_PATH.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")


def _order_history(items: list[dict]) -> list[dict]:
    pinned = [i for i in items if i.get("pinned")]
    rest = [i for i in items if not i.get("pinned")]
    return pinned + rest


def append_history(entry: dict, limit: int = 50) -> list[dict]:
    items = load_history()
    unpinned = [i for i in items if not i.get("pinned")]
    newest = unpinned[0] if unpinned else None
    if (
        newest
        and newest.get("source") == entry.get("source")
        and newest.get("target") == entry.get("target")
        and newest.get("kind", "translate") == entry.get("kind", "translate")
    ):
        return _order_history(items)
    pinned = [i for i in items if i.get("pinned")]
    rest = [i for i in items if not i.get("pinned")]
    rest.insert(0, entry)
    cap = max(1, int(limit))
    rest = rest[: max(1, cap - len(pinned))]
    items = _order_history(pinned + rest)
    save_history(items)
    return items


def toggle_pin(index: int) -> list[dict]:
    items = load_history()
    ordered = _order_history(items)
    if 0 <= index < len(ordered):
        ordered[index]["pinned"] = not bool(ordered[index].get("pinned"))
        ordered = _order_history(ordered)
        save_history(ordered)
    return ordered


def clear_history(*, keep_pinned: bool = False) -> list[dict]:
    items = [i for i in load_history() if i.get("pinned")] if keep_pinned else []
    save_history(items)
    return items


def delete_history_entries(all_items: list[dict], to_remove: list[dict]) -> list[dict]:
    """Drop selected entries (by object identity) and persist the remainder."""
    if not to_remove:
        return list(all_items)
    remove_ids = {id(x) for x in to_remove}
    items = [i for i in all_items if id(i) not in remove_ids]
    save_history(items)
    return items


def self_check() -> bool:
    """ponytail: assert-based check for history helpers (uses temp file)."""
    import tempfile

    global HISTORY_PATH
    prev = HISTORY_PATH
    try:
        with tempfile.TemporaryDirectory() as tmp:
            HISTORY_PATH = Path(tmp) / "history.json"
            save_history([])
            a = append_history({"kind": "ocr", "source": "hello", "target": "", "engine": "winocr", "ts": "1"})
            assert len(a) == 1 and a[0]["kind"] == "ocr"
            b = append_history({"kind": "ocr", "source": "hello", "target": "", "engine": "winocr", "ts": "2"})
            assert len(b) == 1  # dedup newest unpinned
            a[0]["pinned"] = True
            save_history(_order_history(a))
            c = append_history({"kind": "translate", "source": "x", "target": "y", "ts": "3"})
            assert len(c) == 2
            ordered = _order_history(c)
            assert ordered[0].get("pinned")
            d = delete_history_entries(ordered, [ordered[1]])
            assert len(d) == 1 and d[0].get("pinned")
            clear_history(keep_pinned=False)
            assert load_history() == []
    finally:
        HISTORY_PATH = prev
    print("config history self-check ok")
    return True
