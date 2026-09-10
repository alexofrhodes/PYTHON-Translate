"""CLI pipeline: ocr → rewrite → translate."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from rewrite import rewrite_text
from rewrite.presets import preset_instruction
from translator.config import load_config
from translator.ocr import recognize
from translator.translate import translate_text

if TYPE_CHECKING:
    from PIL import Image


def run_pipeline(
    *,
    image: Path | None = None,
    pil_image: Image.Image | None = None,
    text: str | None = None,
    from_lang: str = "auto",
    to_lang: str = "en",
    preset: str = "fix_ocr",
    skip_rewrite: bool = False,
    skip_translate: bool = False,
    glossary: list[str] | None = None,
) -> tuple[str, str, str]:
    """Return (result_text, original_text, engine)."""
    cfg = load_config()
    body = (text or "").strip()
    if pil_image is not None:
        body, _eng = recognize(pil_image, from_lang, engine=cfg.get("ocr_engine", "winocr"))
        body = (body or "").strip()
    elif image:
        from PIL import Image as PILImage

        body, _eng = recognize(PILImage.open(image), from_lang, engine=cfg.get("ocr_engine", "winocr"))
        body = (body or "").strip()
    if not body:
        raise ValueError("no text to process")
    original = body
    if not skip_rewrite and rewrite_ready_cfg(cfg):
        instruction = preset_instruction(cfg.get("rewrite_presets"), preset)
        r = rewrite_text(
            body,
            preset,
            engine=cfg.get("rewrite_engine", "gemini"),
            api_key=cfg.get("gemini_api_key") or None,
            model=cfg.get("gemini_model"),
            instruction=instruction,
        )
        if r.error:
            raise RuntimeError(f"rewrite: {r.error}")
        body = r.text
    if skip_translate:
        return body, original, "rewrite" if body != original else "ocr"
    result = translate_text(
        body,
        from_lang,
        to_lang,
        online_fallback=bool(cfg.get("online_fallback")),
        fallback_url=cfg.get("fallback_url", ""),
        fallback_api_key=cfg.get("fallback_api_key", ""),
        glossary=glossary,
    )
    if result.engine == "error":
        raise RuntimeError(result.error or "translate failed")
    return result.text, original, result.engine


def rewrite_ready_cfg(cfg: dict) -> bool:
    eng = str(cfg.get("rewrite_engine") or "gemini").lower()
    if eng == "ollama":
        return True
    key = str(cfg.get("gemini_api_key") or "").strip()
    return bool(key)
