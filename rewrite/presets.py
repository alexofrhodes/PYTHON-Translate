"""Preset merge — built-ins from code, overrides from app config."""
from __future__ import annotations

import json
from pathlib import Path

from rewrite.gemini import PRESETS as BUILTIN_PRESETS


def builtin_presets() -> dict[str, str]:
    return dict(BUILTIN_PRESETS)


def effective_presets(stored: dict | None) -> dict[str, str]:
    if not stored:
        return builtin_presets()
    return {
        str(k).strip(): str(v).strip()
        for k, v in stored.items()
        if str(k).strip() and str(v).strip()
    }


def preset_names(stored: dict | None) -> list[str]:
    return sorted(effective_presets(stored).keys())


def preset_instruction(stored: dict | None, name: str) -> str | None:
    text = effective_presets(stored).get(name)
    return text if text else None


def normalize_preset_dict(data: object) -> dict[str, str]:
    if not isinstance(data, dict):
        raise ValueError("expected JSON object of preset name → instruction")
    return {
        str(k).strip(): str(v).strip()
        for k, v in data.items()
        if str(k).strip() and str(v).strip()
    }


def load_presets_file(path: Path | str) -> dict[str, str]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    presets = normalize_preset_dict(raw)
    if not presets:
        raise ValueError("no presets in file")
    return presets


def save_presets_file(path: Path | str, presets: dict[str, str]) -> None:
    Path(path).write_text(
        json.dumps(normalize_preset_dict(presets), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def self_check() -> bool:
    assert "fix_ocr" in effective_presets(None)
    custom = effective_presets({"formal": "Be formal."})
    assert custom == {"formal": "Be formal."}
    assert preset_instruction({"formal": "Be formal."}, "formal") == "Be formal."
    import tempfile

    with tempfile.NamedTemporaryFile(delete=False, suffix=".json") as f:
        tmp = Path(f.name)
    try:
        save_presets_file(tmp, {"test": "Do it."})
        assert load_presets_file(tmp) == {"test": "Do it."}
    finally:
        tmp.unlink(missing_ok=True)
    print("rewrite presets self-check ok")
    return True
